"""Tests reels du transport MCP, avec utilisateurs et base jetables.

L'approbation est simulee par le test, sans intervention utilisateur reelle.
Ce script ne valide pas encore le raccordement a l'interface Streamlit.
"""

import json
import os
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from maintidoc.security.authorization import AuthorizationStore

ROOT = Path(__file__).resolve().parents[1]
EQUIPMENT = "POMPE-DEMO-01"
TITLE = "Controle fictif des vibrations"
DESCRIPTION = (
    "Vibrations signalees. Cause a determiner par un technicien. Demonstration."
)


def payload(result):
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    for block in result.content:
        if getattr(block, "type", "") == "text":
            value = json.loads(block.text)
            if isinstance(value, dict):
                return value
    raise AssertionError("Reponse MCP sans objet JSON.")


class MCPAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="maintidoc_mcp_conformite_")
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "maintenance.sqlite3"
        self.store = AuthorizationStore(self.db)
        self.owner = self.store.provision_user(
            "validateur-test", EQUIPMENT, can_create=True
        )
        self.other = self.store.provision_user(
            "autre-validateur-test", EQUIPMENT, can_create=True
        )
        self.reader = self.store.provision_user("lecteur-test", EQUIPMENT)

    @asynccontextmanager
    async def session(self, key):
        env = dict(os.environ)
        env.update(MAINTIDOC_ETAPE3_DB=str(self.db), MAINTIDOC_ETAPE3_USER_KEY=key)
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "maintidoc.maintenance.server"],
            env=env,
            cwd=str(ROOT),
        )
        async with (
            stdio_client(parameters) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            yield client

    def approve(self, *, workflow="workflow-test", credential=None):
        return self.store.approve(
            credential or self.owner,
            workflow,
            EQUIPMENT,
            TITLE,
            DESCRIPTION,
            consent=True,
        )

    async def create(self, client, token, **changes):
        args = {
            "equipment_id": EQUIPMENT,
            "title": TITLE,
            "description": DESCRIPTION,
            "approval_token": token,
        }
        args.update(changes)
        return await client.call_tool("create_ticket", args)

    async def test_consultation_et_outils_exacts(self):
        async with self.session(self.reader) as client:
            tools = await client.list_tools()
            self.assertEqual(
                {tool.name for tool in tools.tools},
                {"get_equipment_history", "get_open_tickets", "create_ticket"},
            )
            history = await client.call_tool(
                "get_equipment_history", {"equipment_id": EQUIPMENT}
            )
            self.assertFalse(history.isError)
            self.assertEqual(len(payload(history)["interventions"]), 2)
            opened = await client.call_tool(
                "get_open_tickets", {"equipment_id": EQUIPMENT}
            )
            self.assertFalse(opened.isError)
            self.assertEqual(payload(opened)["tickets"], [])
            refused = await client.call_tool(
                "get_equipment_history", {"equipment_id": "AUTRE"}
            )
            self.assertTrue(refused.isError)

    async def test_approbation_contenu_utilisateur_et_idempotence(self):
        with self.assertRaises(PermissionError):
            self.store.approve(
                self.owner, "sans-consentement", EQUIPMENT, TITLE, DESCRIPTION
            )
        with self.assertRaises(PermissionError):
            self.approve(credential=self.reader)
        token = self.approve()
        async with self.session(self.other) as client:
            self.assertTrue((await self.create(client, token)).isError)
        async with self.session(self.owner) as client:
            self.assertTrue((await self.create(client, "jeton-invalide")).isError)
            self.assertTrue(
                (await self.create(client, token, title=TITLE + " modifie")).isError
            )
            self.assertEqual(self.store.get_open_tickets(self.owner, EQUIPMENT), [])
            first = await self.create(client, token)
            self.assertFalse(first.isError)
            replay = await self.create(client, token)
            self.assertFalse(replay.isError)
            self.assertEqual(
                payload(first)["ticket"]["id"], payload(replay)["ticket"]["id"]
            )
            self.assertEqual(payload(first)["ticket"]["approved_by"], "validateur-test")
            opened = await client.call_tool(
                "get_open_tickets", {"equipment_id": EQUIPMENT}
            )
            self.assertEqual(len(payload(opened)["tickets"]), 1)

    async def test_role_expiration_et_cle_invalide(self):
        token = self.approve()
        async with self.session(self.reader) as client:
            self.assertTrue((await self.create(client, token)).isError)
        async with self.session("cle-invalide") as client:
            result = await client.call_tool(
                "get_open_tickets", {"equipment_id": EQUIPMENT}
            )
            self.assertTrue(result.isError)
        with self.store.connect() as conn:
            conn.execute("UPDATE approvals SET expires=0")
        async with self.session(self.owner) as client:
            self.assertTrue((await self.create(client, token)).isError)
        self.assertEqual(self.store.get_open_tickets(self.owner, EQUIPMENT), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
