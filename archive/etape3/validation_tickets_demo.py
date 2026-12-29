"""Validation locale DEMO ; cette fonction n'est pas exposee comme outil MCP."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from archive.etape3.serveur_mcp_maintenance import connect, validate_draft_references


def get_draft(draft_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if row is None:
        raise ValueError("Brouillon introuvable.")
    return dict(row)


def snapshot(draft):
    return {
        k: draft[k]
        for k in (
            "id",
            "equipment_id",
            "title",
            "description",
            "priority",
            "created_at",
        )
    }


def fingerprint(draft):
    return hashlib.sha256(
        json.dumps(snapshot(draft), ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def approve(draft_id, expected_fingerprint, approver, consent=False):
    if (
        consent is not True
        or not isinstance(approver, str)
        or not 2 <= len(approver.strip()) <= 100
    ):
        raise ValueError("Confirmation explicite et nom du validateur requis.")
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if row is None:
            raise ValueError("Brouillon introuvable.")
        draft = dict(row)
        if fingerprint(draft) != expected_fingerprint:
            raise ValueError(
                "Le brouillon a change. Relire le contenu avant de confirmer."
            )
        validate_draft_references(
            conn, draft["equipment_id"], draft["title"] + "\n" + draft["description"]
        )
        conn.execute("""CREATE TABLE IF NOT EXISTS tickets (
            id TEXT PRIMARY KEY, draft_id TEXT NOT NULL UNIQUE,
            snapshot_json TEXT NOT NULL, approved_by TEXT NOT NULL,
            approved_at TEXT NOT NULL, environment TEXT NOT NULL)""")
        existing = conn.execute(
            "SELECT * FROM tickets WHERE draft_id=?", (draft_id,)
        ).fetchone()
        if existing is not None:
            return dict(existing)
        if draft["status"] != "pending_human_approval":
            raise ValueError("Ce brouillon n est pas en attente de validation.")
        ticket_id = "TICKET-DEMO-" + uuid4().hex
        record = (
            ticket_id,
            draft_id,
            json.dumps(snapshot(draft), ensure_ascii=False),
            approver.strip(),
            datetime.now(UTC).isoformat(),
            "DEMONSTRATION",
        )
        conn.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?)", record)
        conn.execute("UPDATE drafts SET status='approved_demo' WHERE id=?", (draft_id,))
        return dict(
            conn.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        )
