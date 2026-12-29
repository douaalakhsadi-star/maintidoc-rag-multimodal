"""Controleur local de confiance : LangGraph -> MCP, approbation hors LLM."""

import asyncio
import json
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from maintidoc.maintenance.workflow import build_workflow
from maintidoc.security.authorization import AuthorizationStore

ROOT = Path(__file__).resolve().parents[2]


class MaintenanceController:
    def __init__(self, database, checkpoints, credential):
        self.database = Path(database).resolve()
        self.checkpoints = Path(checkpoints).resolve()
        self.credential = credential
        self.authorization = AuthorizationStore(self.database)

    async def _call(self, tool, args):
        env = dict(os.environ)
        env.update(
            MAINTIDOC_ETAPE3_DB=str(self.database),
            MAINTIDOC_ETAPE3_USER_KEY=self.credential,
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "maintidoc.maintenance.server"],
            env=env,
            cwd=str(ROOT),
        )
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            response = await session.call_tool(tool, args)
            if response.isError:
                # Ne pas inclure arguments ou secrets dans le message d'erreur.
                raise PermissionError(
                    "Le serveur MCP a refuse cette operation : " + tool
                )
            data = getattr(response, "structuredContent", None)
            if isinstance(data, dict):
                return data
            for block in response.content:
                if getattr(block, "type", "") == "text":
                    data = json.loads(block.text)
                    if isinstance(data, dict):
                        return data
            raise ValueError("Reponse MCP invalide.")

    def call(self, tool, args):
        # API synchrone du controleur, notamment pour les callbacks LangGraph.
        return asyncio.run(self._call(tool, args))

    @contextmanager
    def graph(self, approval_token=None):
        self.checkpoints.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.checkpoints, check_same_thread=False)
        try:

            def prepare(state):
                references = ", ".join(
                    row["id"] for row in state["history"]["interventions"]
                )
                return {
                    "equipment_id": state["equipment_id"],
                    "title": "Controle demande - " + state["equipment_id"],
                    "description": "DEMONSTRATION. Signalement utilisateur :\n"
                    + state["request"]
                    + "\nHistorique fictif consulte : "
                    + references
                    + "\nLa cause reste a determiner par un technicien.",
                }

            def create(state):
                if not approval_token:
                    raise PermissionError(
                        "Approbation serveur requise pour creer le ticket."
                    )
                args = dict(state["draft"])
                args["approval_token"] = approval_token
                return self.call("create_ticket", args)["ticket"]

            yield build_workflow(
                get_history=lambda state: self.call(
                    "get_equipment_history", {"equipment_id": state["equipment_id"]}
                ),
                get_open_tickets=lambda state: self.call(
                    "get_open_tickets", {"equipment_id": state["equipment_id"]}
                ),
                prepare_draft=prepare,
                create_approved_ticket=create,
                checkpointer=SqliteSaver(conn),
            )
        finally:
            conn.close()

    @staticmethod
    def config(workflow_id):
        return {"configurable": {"thread_id": workflow_id}}

    def start(self, equipment_id, request):
        if not isinstance(request, str) or not 1 <= len(request.strip()) <= 2500:
            raise ValueError("Signalement requis, limite a 2500 caracteres.")
        user_id = self.authorization.identity(self.credential, equipment_id)
        workflow_id = uuid4().hex
        with self.graph() as graph:
            graph.invoke(
                {"equipment_id": equipment_id, "user_id": user_id, "request": request},
                self.config(workflow_id),
            )
        return workflow_id

    def review(self, workflow_id):
        with self.graph() as graph:
            state = graph.get_state(self.config(workflow_id))
        if not state.values:
            raise ValueError("Workflow introuvable.")
        user_id = self.authorization.identity(
            self.credential, state.values["equipment_id"]
        )
        if user_id != state.values["user_id"]:
            raise PermissionError("Ce workflow appartient a un autre utilisateur.")
        return dict(state.values)

    def resume(self, workflow_id, *, approved, reviewed_draft):
        if type(approved) is not bool:
            raise ValueError("Decision booleenne explicite requise.")
        state = self.review(workflow_id)
        if state["draft"] != reviewed_draft:
            raise PermissionError("Le contenu a change : relire avant de confirmer.")
        if state["status"] in ("created_demo", "rejected"):
            return state
        draft = state["draft"]
        token = None
        if approved:
            token = self.authorization.approve(
                self.credential, workflow_id, **draft, consent=True
            )
        with self.graph(token) as graph:
            current = graph.get_state(self.config(workflow_id))
            if current.next == ("human_approval",):
                graph.invoke(
                    Command(resume={"approved": approved}), self.config(workflow_id)
                )
            elif approved and current.next == ("create_ticket",):
                # Reprendre une creation interrompue ; idempotence cote serveur.
                graph.invoke(None, self.config(workflow_id))
            else:
                raise ValueError("Le workflow ne peut pas etre repris dans cet etat.")
        return self.review(workflow_id)
