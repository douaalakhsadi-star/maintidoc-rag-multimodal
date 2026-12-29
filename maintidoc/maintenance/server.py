"""Serveur MCP de conformite, donnees exclusivement fictives.

Le client de confiance transmet une cle utilisateur par l'environnement du
processus stdio. Cette cle et les jetons ne doivent pas entrer dans le prompt.
Le fichier SQLite et le lancement des processus restent dans le perimetre
de confiance local ; ceci n'est pas un serveur multiutilisateur de production.
"""

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from maintidoc.security.authorization import AuthorizationStore

ROOT = Path(__file__).resolve().parents[2]
mcp = FastMCP("MaintiDoc etape 3 - maintenance fictive controlee")


def store():
    return AuthorizationStore(
        os.environ.get(
            "MAINTIDOC_ETAPE3_DB", str(ROOT / "data" / "maintenance_etape3.sqlite3")
        )
    )


def credential():
    value = os.environ.get("MAINTIDOC_ETAPE3_USER_KEY", "")
    if not value:
        raise PermissionError("Cle utilisateur absente du client MCP.")
    return value


def envelope(**values):
    return {
        "environment": "DEMONSTRATION",
        "synthetic_data": True,
        "notice": "Donnees fictives. Aucun equipement ni aucune GMAO reelle connecte.",
        **values,
    }


def initialize(database):
    with database.connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS equipment (
                id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS interventions (
                id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL,
                date TEXT NOT NULL, description TEXT NOT NULL, outcome TEXT NOT NULL);
        """)
        conn.execute(
            "INSERT OR IGNORE INTO equipment VALUES (?,?)",
            ("POMPE-DEMO-01", "Pompe fictive de demonstration"),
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


def require_equipment(database, key, equipment_id):
    with database.connect() as conn:
        database.principal(conn, key, equipment_id)
        if (
            conn.execute(
                "SELECT id FROM equipment WHERE id=?", (equipment_id,)
            ).fetchone()
            is None
        ):
            raise ValueError("Equipement fictif inconnu.")


@mcp.tool()
def get_equipment_history(equipment_id: str) -> dict:
    """Consulte l'historique fictif de l'equipement autorise pour cet utilisateur."""
    database, key = store(), credential()
    require_equipment(database, key, equipment_id)
    with database.connect() as conn:
        # Recontrole dans la transaction de lecture.
        database.principal(conn, key, equipment_id)
        rows = conn.execute(
            """SELECT * FROM interventions WHERE equipment_id=?
                               ORDER BY date DESC,id DESC""",
            (equipment_id,),
        ).fetchall()
    return envelope(
        equipment_id=equipment_id, interventions=[dict(row) for row in rows]
    )


@mcp.tool()
def get_open_tickets(equipment_id: str) -> dict:
    """Liste les tickets locaux de demonstration ouverts pour l'equipement autorise."""
    database, key = store(), credential()
    require_equipment(database, key, equipment_id)
    return envelope(
        equipment_id=equipment_id, tickets=database.get_open_tickets(key, equipment_id)
    )


@mcp.tool()
def create_ticket(
    equipment_id: str, title: str, description: str, approval_token: str
) -> dict:
    """Cree un ticket DEMO apres controle serveur d'une approbation humaine.

    Reserve au controleur deterministe apres la pause du graphe. Ne pas exposer
    cet outil a un LLM. Le jeton doit correspondre au contenu exact et a l'utilisateur.
    Un rejeu identique avec une approbation valide renvoie le meme ticket.
    """
    database, key = store(), credential()
    require_equipment(database, key, equipment_id)
    ticket = database.create_ticket(
        key, equipment_id, title, description, approval_token
    )
    return envelope(ticket=ticket, ticket_created=True)


if __name__ == "__main__":
    # Aucun utilisateur ni droit de creation n'est provisionne automatiquement.
    credential()
    initialize(store())
    mcp.run(transport="stdio")
