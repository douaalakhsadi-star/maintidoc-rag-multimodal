"""Serveur MCP local de demonstration. Aucun outil ne cree de ticket definitif."""

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
DB = Path(
    os.environ.get("MAINTIDOC_MCP_DB", str(ROOT / "data/maintenance_demo.sqlite3"))
)
mcp = FastMCP("MaintiDoc maintenance DEMO")


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize():
    with connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS equipment (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS interventions (
                id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, date TEXT NOT NULL,
                description TEXT NOT NULL, outcome TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, title TEXT NOT NULL,
                description TEXT NOT NULL, priority TEXT NOT NULL, created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending_human_approval');
        """)
        conn.execute(
            "INSERT OR IGNORE INTO equipment VALUES (?,?,?)",
            ("POMPE-DEMO-01", "Pompe fictive de demonstration", "Atelier fictif"),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO interventions VALUES (?,?,?,?,?)",
            [
                (
                    "INT-DEMO-001",
                    "POMPE-DEMO-01",
                    "2026-01-12",
                    "EXEMPLE FICTIF : signalement de vibrations ; controle realise par un technicien.",
                    "EXEMPLE FICTIF : controle termine ; aucun seuil constructeur fourni.",
                ),
                (
                    "INT-DEMO-002",
                    "POMPE-DEMO-01",
                    "2026-02-03",
                    "EXEMPLE FICTIF : verification periodique et nettoyage.",
                    "EXEMPLE FICTIF : intervention consignee dans l historique de demonstration.",
                ),
            ],
        )


def envelope(**data):
    return {
        "environment": "DEMONSTRATION",
        "synthetic_data": True,
        "notice": "Donnees fictives. Aucune connexion a une GMAO reelle ni a un equipement.",
        **data,
    }


def require_equipment(conn, equipment_id):
    if (
        conn.execute("SELECT id FROM equipment WHERE id=?", (equipment_id,)).fetchone()
        is None
    ):
        raise ValueError("Equipement inconnu. Consulter lister_equipements.")


def validate_draft_references(conn, equipment_id, text):
    """Controles limites : references exactes et quelques affirmations absolues."""
    known = {
        row["id"]
        for row in conn.execute(
            "SELECT id FROM interventions WHERE equipment_id=?", (equipment_id,)
        ).fetchall()
    }
    references = set(re.findall(r"\bINT-DEMO-[A-Za-z0-9-]+", text, flags=re.IGNORECASE))
    invalid = references - known
    if invalid:
        raise ValueError(
            "References d interventions inconnues : "
            + ", ".join(sorted(invalid))
            + ". Recopier les identifiants exacts depuis consulter_interventions."
        )
    if re.search(
        r"aucun(?:e)?\s+(?:panne|diagnostic)\b|jamais\s+(?:ete\s+)?diagnostiqu",
        text,
        flags=re.IGNORECASE,
    ):
        raise ValueError(
            "Ne pas affirmer une absence generale de panne ou de diagnostic. "
            "Indiquer seulement : la cause des nouvelles vibrations reste a determiner par un technicien."
        )


@mcp.tool()
def lister_equipements() -> dict:
    """Liste les equipements fictifs disponibles et leurs identifiants exacts."""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM equipment ORDER BY id").fetchall()
    return envelope(equipments=[dict(r) for r in rows])


@mcp.tool()
def consulter_interventions(equipment_id: str, limit: int = 5) -> dict:
    """Consulte l historique fictif d un equipement ; ne donne aucune instruction machine."""
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("limit doit etre compris entre 1 et 20.")
    with connect() as conn:
        require_equipment(conn, equipment_id)
        rows = conn.execute(
            "SELECT * FROM interventions WHERE equipment_id=? ORDER BY date DESC,id DESC LIMIT ?",
            (equipment_id, limit),
        ).fetchall()
    return envelope(equipment_id=equipment_id, interventions=[dict(r) for r in rows])


@mcp.tool()
def preparer_brouillon_ticket(
    equipment_id: str,
    title: str,
    description: str,
    priority: Literal["basse", "normale", "haute"] = "normale",
) -> dict:
    """Enregistre uniquement un brouillon DEMO en attente d approbation humaine ; ne cree pas de ticket."""
    if not 3 <= len(title.strip()) <= 160:
        raise ValueError("Le titre doit contenir entre 3 et 160 caracteres.")
    if not 10 <= len(description.strip()) <= 4000:
        raise ValueError("La description doit contenir entre 10 et 4000 caracteres.")
    if priority not in ("basse", "normale", "haute"):
        raise ValueError("Priorite invalide.")
    draft_id = "DRAFT-" + uuid4().hex
    created_at = datetime.now(UTC).isoformat()
    with connect() as conn:
        require_equipment(conn, equipment_id)
        validate_draft_references(conn, equipment_id, title + "\n" + description)
        conn.execute(
            "INSERT INTO drafts (id,equipment_id,title,description,priority,created_at) VALUES (?,?,?,?,?,?)",
            (
                draft_id,
                equipment_id,
                title.strip(),
                description.strip(),
                priority,
                created_at,
            ),
        )
    return envelope(
        draft_id=draft_id,
        equipment_id=equipment_id,
        title=title.strip(),
        description=description.strip(),
        priority=priority,
        status="pending_human_approval",
        ticket_created=False,
    )


if __name__ == "__main__":
    initialize()
    # stdout est reserve aux messages du protocole MCP.
    mcp.run(transport="stdio")
