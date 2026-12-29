"""Test du vrai moteur LangGraph avec services simules, sans Ollama ni MCP.

Ne valide pas les autorisations serveur : elles feront l'objet d'autres tests.
Toutes les bases sont temporaires ; aucun ticket reel n'est cree.
"""

import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from maintidoc.maintenance.workflow import build_workflow


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="maintidoc_graph_test_")
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "checkpoints.sqlite3"
        self.created = []
        self.calls = []
        self.config = {"configurable": {"thread_id": "test-approval"}}

    def history(self, state):
        self.calls.append("history")
        return {"interventions": [{"id": "INT-DEMO-001"}]}

    def open_tickets(self, state):
        self.calls.append("open_tickets")
        return {"tickets": []}

    def draft(self, state):
        self.calls.append("draft")
        return {
            "equipment_id": state["equipment_id"],
            "title": "Controle de demonstration",
            "description": "Vibrations signalees ; cause a determiner.",
        }

    def create(self, state):
        # Simulation uniquement. Le futur serveur devra verifier le jeton.
        self.created.append(dict(state["draft"]))
        return {"id": "TICKET-TEST-001", "environment": "DEMONSTRATION"}

    @contextmanager
    def graph(self):
        conn = sqlite3.connect(self.db, check_same_thread=False)
        try:
            yield build_workflow(
                get_history=self.history,
                get_open_tickets=self.open_tickets,
                prepare_draft=self.draft,
                create_approved_ticket=self.create,
                checkpointer=SqliteSaver(conn),
            )
        finally:
            conn.close()

    def start(self, graph):
        return graph.invoke(
            {
                "equipment_id": "POMPE-DEMO-01",
                "user_id": "utilisateur-test",
                "request": "Preparer un brouillon de controle.",
            },
            self.config,
        )

    def test_pause_persistante_puis_approbation(self):
        with self.graph() as graph:
            result = self.start(graph)
            self.assertTrue(result.get("__interrupt__"))
            self.assertEqual(self.created, [])
            self.assertEqual(graph.get_state(self.config).next, ("human_approval",))
            saved_draft = dict(result["draft"])
        # Nouvelle connexion et nouveau graphe : reprise depuis le disque.
        with self.graph() as graph:
            self.assertEqual(graph.get_state(self.config).values["draft"], saved_draft)
            result = graph.invoke(Command(resume={"approved": True}), self.config)
            self.assertEqual(result["status"], "created_demo")
            self.assertEqual(self.created, [saved_draft])
            self.assertEqual(graph.get_state(self.config).next, ())
        self.assertEqual(self.calls, ["history", "open_tickets", "draft"])

    def test_refus_ne_cree_rien(self):
        with self.graph() as graph:
            self.start(graph)
            result = graph.invoke(Command(resume={"approved": False}), self.config)
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(graph.get_state(self.config).next, ())
        self.assertEqual(self.created, [])

    def test_decision_ambigue_refusee(self):
        with self.graph() as graph:
            self.start(graph)
            with self.assertRaisesRegex(ValueError, "decision explicite"):
                graph.invoke(Command(resume={"approved": "oui"}), self.config)
        self.assertEqual(self.created, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
