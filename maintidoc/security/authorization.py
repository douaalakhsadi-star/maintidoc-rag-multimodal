"""Autorisations locales DEMO, base distincte de l'ancienne demonstration.

Les cles sont des justificatifs secrets provisionnes par l'administrateur local.
L'acces au fichier SQLite et au provisionnement doit rester reserve a cet
administrateur. Ce module n'est pas un service d'identite de production.
Les jetons d'approbation ne doivent jamais etre transmis au modele de langage.
"""

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


class AuthorizationStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS principals (
                    user_id TEXT PRIMARY KEY, key_hash TEXT UNIQUE NOT NULL,
                    equipment_id TEXT NOT NULL, can_create INTEGER NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
                    user_id TEXT NOT NULL, payload TEXT NOT NULL,
                    workflow_id TEXT NOT NULL, expires REAL NOT NULL,
                    approved_at TEXT NOT NULL, UNIQUE(user_id,workflow_id));
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY, approval_id TEXT UNIQUE NOT NULL,
                    equipment_id TEXT NOT NULL, title TEXT NOT NULL,
                    description TEXT NOT NULL, approved_by TEXT NOT NULL,
                    approved_at TEXT NOT NULL, created_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open');
            """)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def digest(secret):
        if not isinstance(secret, str) or not secret:
            raise PermissionError("Justificatif secret requis.")
        return hashlib.sha256(secret.encode("utf-8")).hexdigest()

    def provision_user(self, user_id, equipment_id, *, can_create=False):
        """Operation administrateur locale, jamais exposee comme outil MCP."""
        if not user_id.strip() or not equipment_id.strip():
            raise ValueError("Utilisateur et equipement requis.")
        key = secrets.token_urlsafe(32)
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO principals VALUES (?,?,?,?,1)",
                (user_id, self.digest(key), equipment_id, int(can_create)),
            )
        return key

    def principal(self, conn, credential, equipment_id, *, creation=False):
        row = conn.execute(
            "SELECT * FROM principals WHERE key_hash=? AND active=1",
            (self.digest(credential),),
        ).fetchone()
        if row is None or row["equipment_id"] != equipment_id:
            raise PermissionError("Acces refuse pour cet equipement.")
        if creation and not row["can_create"]:
            raise PermissionError("Cet utilisateur ne peut pas approuver de ticket.")
        return row

    def identity(self, credential, equipment_id):
        with self.connect() as conn:
            return self.principal(conn, credential, equipment_id)["user_id"]

    @staticmethod
    def payload(equipment_id, title, description):
        # Aucune normalisation apres approbation : comparaison du contenu exact.
        if not isinstance(title, str) or not 3 <= len(title.strip()) <= 160:
            raise ValueError("Titre invalide.")
        if (
            not isinstance(description, str)
            or not 10 <= len(description.strip()) <= 4000
        ):
            raise ValueError("Description invalide.")
        return json.dumps(
            {"equipment_id": equipment_id, "title": title, "description": description},
            sort_keys=True,
            ensure_ascii=False,
        )

    def approve(
        self,
        credential,
        workflow_id,
        equipment_id,
        title,
        description,
        *,
        consent=False,
        ttl=600,
    ):
        """Appelee par le controleur humain de confiance, jamais par le LLM.

        workflow_id doit provenir de l'etat persistant appartenant a l'utilisateur.
        Une nouvelle approbation ne peut pas modifier un contenu deja approuve.
        """
        if consent is not True:
            raise PermissionError("Approbation humaine explicite requise.")
        if not isinstance(workflow_id, str) or not workflow_id.strip():
            raise ValueError("Identifiant de workflow requis.")
        if type(ttl) is not int or not 1 <= ttl <= 3600:
            raise ValueError("Duree de validite invalide.")
        payload = self.payload(equipment_id, title, description)
        token = secrets.token_urlsafe(32)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = self.principal(conn, credential, equipment_id, creation=True)
            previous = conn.execute(
                "SELECT * FROM approvals WHERE user_id=? AND workflow_id=?",
                (user["user_id"], workflow_id),
            ).fetchone()
            now = datetime.now(UTC).isoformat()
            if previous:
                if previous["payload"] != payload:
                    raise PermissionError(
                        "Contenu modifie : nouvelle relecture et nouveau workflow requis."
                    )
                conn.execute(
                    "UPDATE approvals SET token_hash=?,expires=? WHERE id=?",
                    (self.digest(token), time.time() + ttl, previous["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO approvals VALUES (?,?,?,?,?,?,?)",
                    (
                        uuid4().hex,
                        self.digest(token),
                        user["user_id"],
                        payload,
                        workflow_id,
                        time.time() + ttl,
                        now,
                    ),
                )
        return token

    def create_ticket(
        self, credential, equipment_id, title, description, approval_token
    ):
        payload = self.payload(equipment_id, title, description)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = self.principal(conn, credential, equipment_id, creation=True)
            approval = conn.execute(
                "SELECT * FROM approvals WHERE token_hash=?",
                (self.digest(approval_token),),
            ).fetchone()
            if (
                approval is None
                or approval["user_id"] != user["user_id"]
                or approval["payload"] != payload
            ):
                raise PermissionError(
                    "Approbation absente, autre utilisateur ou contenu modifie."
                )
            if approval["expires"] < time.time():
                raise PermissionError("Approbation expiree : confirmer a nouveau.")
            previous = conn.execute(
                "SELECT * FROM tickets WHERE approval_id=?", (approval["id"],)
            ).fetchone()
            if previous:
                return dict(previous)  # Rejeu identique : aucun doublon.
            ticket_id = "TICKET-DEMO-" + uuid4().hex
            conn.execute(
                """INSERT INTO tickets
                (id,approval_id,equipment_id,title,description,approved_by,approved_at,created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (
                    ticket_id,
                    approval["id"],
                    equipment_id,
                    title,
                    description,
                    user["user_id"],
                    approval["approved_at"],
                    datetime.now(UTC).isoformat(),
                ),
            )
            return dict(
                conn.execute(
                    "SELECT * FROM tickets WHERE id=?", (ticket_id,)
                ).fetchone()
            )

    def get_open_tickets(self, credential, equipment_id):
        with self.connect() as conn:
            self.principal(conn, credential, equipment_id)
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM tickets WHERE equipment_id=? AND status='open' ORDER BY created_at DESC,id",
                    (equipment_id,),
                )
            ]
