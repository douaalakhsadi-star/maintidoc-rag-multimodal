"""Test reel du transport MCP stdio, dans une base temporaire isolee."""

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    server = (
        Path(__file__).resolve().parents[2]
        / "archive"
        / "etape3"
        / "serveur_mcp_maintenance.py"
    )
    if not server.is_file():
        raise FileNotFoundError("Serveur MCP historique absent de archive/etape3/.")
    with tempfile.TemporaryDirectory(prefix="maintidoc_mcp_test_") as tmp:
        db = Path(tmp) / "demo.sqlite3"
        env = dict(os.environ, MAINTIDOC_MCP_DB=str(db), PYTHONIOENCODING="utf-8")
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "archive.etape3.serveur_mcp_maintenance"],
            env=env,
            cwd=str(server.parents[2]),
        )
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            assert names == {
                "lister_equipements",
                "consulter_interventions",
                "preparer_brouillon_ticket",
            }, names
            print("Connexion MCP : OK")
            print("Outils disponibles :", ", ".join(sorted(names)))

            async def call(name, arguments):
                result = await session.call_tool(name, arguments=arguments)
                assert not result.isError, str(result)
                if getattr(result, "structuredContent", None):
                    return result.structuredContent
                texts = [
                    c.text for c in result.content if getattr(c, "type", None) == "text"
                ]
                return json.loads("".join(texts))

            equipment = await call("lister_equipements", {})
            assert equipment["synthetic_data"] is True
            assert equipment["equipments"][0]["id"] == "POMPE-DEMO-01"
            history = await call(
                "consulter_interventions", {"equipment_id": "POMPE-DEMO-01"}
            )
            assert len(history["interventions"]) == 2
            print("Historique fictif : 2 interventions retrouvees")
            invalid = await session.call_tool(
                "consulter_interventions", arguments={"equipment_id": "INCONNU"}
            )
            assert invalid.isError
            bad_reference = await session.call_tool(
                "preparer_brouillon_ticket",
                arguments={
                    "equipment_id": "POMPE-DEMO-01",
                    "title": "Test reference invalide",
                    "description": "Consulter intervention INT-DEMO-01 pour cet exemple fictif.",
                },
            )
            assert bad_reference.isError
            unsupported_claim = await session.call_tool(
                "preparer_brouillon_ticket",
                arguments={
                    "equipment_id": "POMPE-DEMO-01",
                    "title": "Test affirmation absolue",
                    "description": "Aucune panne n'a ete diagnostiquee a ce jour.",
                },
            )
            assert unsupported_claim.isError
            print("References incorrectes et affirmation absolue testees : refusees")
            draft = await call(
                "preparer_brouillon_ticket",
                {
                    "equipment_id": "POMPE-DEMO-01",
                    "title": "Essai de brouillon",
                    "description": "Brouillon fictif cree uniquement pour verifier le protocole MCP.",
                },
            )
            assert draft["ticket_created"] is False
            assert draft["status"] == "pending_human_approval"
            print("Brouillon : en attente de validation humaine")
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 1
            assert (
                conn.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='tickets'"
                ).fetchone()[0]
                == 0
            )
    print("Test termine : aucun ticket definitif cree. Base temporaire supprimee.")


if __name__ == "__main__":
    asyncio.run(check())
