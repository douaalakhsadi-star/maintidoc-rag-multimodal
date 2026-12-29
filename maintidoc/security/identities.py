"""Identites applicatives et droits, geres par un administrateur de confiance.

Le bot transmet l'identifiant verifie par sa plateforme (Telegram ou Discord),
via une liaison backend authentifiee. Aucun nom fourni en message ne vaut
preuve d'identite. Le fichier SQLite contient des justificatifs serveur : il
doit rester prive, hors Git et hors des reponses et journaux applicatifs.
"""

import re
import secrets
from dataclasses import dataclass, field

from maintidoc.security.authorization import AuthorizationStore


@dataclass(frozen=True)
class ApplicationIdentity:
    user_id: str
    equipment_id: str
    can_create: bool
    credential: str = field(repr=False)


class IdentityDirectory:
    def __init__(self, database):
        self.authorization = AuthorizationStore(database)
        with self.authorization.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS messaging_accounts (
                    platform TEXT NOT NULL, external_id TEXT NOT NULL,
                    user_id TEXT NOT NULL, PRIMARY KEY(platform,external_id));
                CREATE TABLE IF NOT EXISTS service_credentials (
                    user_id TEXT PRIMARY KEY, credential TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS document_permissions (
                    user_id TEXT NOT NULL, document_id TEXT NOT NULL,
                    PRIMARY KEY(user_id,document_id));
            """)

    @staticmethod
    def telegram_id(value):
        # Refuser aussi bool, nombres negatifs, noms publics et IDs de groupes.
        if type(value) is not int or not 1 <= value < 2**63:
            raise ValueError("Identifiant numerique personnel requis.")
        return str(value)

    @staticmethod
    def document_id(value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("Identifiant documentaire SHA-256 attendu.")
        return value

    def register(
        self,
        user_id,
        telegram_id,
        *,
        equipment_id="POMPE-DEMO-01",
        can_create=False,
        platform="telegram",
    ):
        """Provisionnement administrateur uniquement, jamais une route publique."""
        if not isinstance(user_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{2,80}", user_id
        ):
            raise ValueError("Identifiant applicatif invalide.")
        if not isinstance(equipment_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{2,80}", equipment_id
        ):
            raise ValueError("Identifiant equipement invalide.")
        if type(can_create) is not bool:
            raise ValueError("Droit de creation booleen requis.")
        if platform not in ("telegram", "discord", "web"):
            raise ValueError("Plateforme inconnue.")
        external_id = self.telegram_id(telegram_id)
        key = secrets.token_urlsafe(32)
        with self.authorization.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute(
                "SELECT 1 FROM messaging_accounts WHERE platform=? AND external_id=?",
                (platform, external_id),
            ).fetchone():
                raise ValueError("Ce compte de messagerie est deja associe.")
            if conn.execute(
                "SELECT 1 FROM principals WHERE user_id=?", (user_id,)
            ).fetchone():
                raise ValueError(
                    "Cet utilisateur existe deja : aucune reattribution automatique."
                )
            conn.execute(
                "INSERT INTO principals VALUES (?,?,?,?,1)",
                (
                    user_id,
                    self.authorization.digest(key),
                    equipment_id,
                    int(can_create),
                ),
            )
            conn.execute("INSERT INTO service_credentials VALUES (?,?)", (user_id, key))
            conn.execute(
                "INSERT INTO messaging_accounts VALUES (?,?,?)",
                (platform, external_id, user_id),
            )

    def resolve(self, telegram_id, *, platform="telegram"):
        if platform not in ("telegram", "discord", "web"):
            raise ValueError("Plateforme inconnue.")
        external_id = self.telegram_id(telegram_id)
        with self.authorization.connect() as conn:
            row = conn.execute(
                """SELECT p.*,s.credential FROM messaging_accounts m
                JOIN principals p ON p.user_id=m.user_id
                JOIN service_credentials s ON s.user_id=p.user_id
                WHERE m.platform=? AND m.external_id=? AND p.active=1""",
                (platform, external_id),
            ).fetchone()
            if row is None:
                raise PermissionError("Compte non associe ou desactive.")
            # Revalider le justificatif stocke avec les controles MCP existants.
            self.authorization.principal(conn, row["credential"], row["equipment_id"])
            return ApplicationIdentity(
                row["user_id"],
                row["equipment_id"],
                bool(row["can_create"]),
                row["credential"],
            )

    def link_account(self, user_id, external_id, *, platform="telegram"):
        """Associer explicitement un second client au meme utilisateur (administrateur)."""
        if platform not in ("telegram", "discord", "web"):
            raise ValueError("Plateforme inconnue.")
        external_id = self.telegram_id(external_id)
        with self.authorization.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute(
                "SELECT 1 FROM principals WHERE user_id=? AND active=1", (user_id,)
            ).fetchone():
                raise ValueError("Utilisateur actif introuvable.")
            previous = conn.execute(
                "SELECT user_id FROM messaging_accounts WHERE platform=? AND external_id=?",
                (platform, external_id),
            ).fetchone()
            if previous:
                if previous["user_id"] != user_id:
                    raise PermissionError(
                        "Ce compte est deja attribue a un autre utilisateur."
                    )
                return
            conn.execute(
                "INSERT INTO messaging_accounts VALUES (?,?,?)",
                (platform, external_id, user_id),
            )

    def grant_document(self, user_id, document_id):
        document_id = self.document_id(document_id)
        with self.authorization.connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM principals WHERE user_id=? AND active=1", (user_id,)
            ).fetchone():
                raise ValueError("Utilisateur actif introuvable.")
            conn.execute(
                "INSERT OR IGNORE INTO document_permissions VALUES (?,?)",
                (user_id, document_id),
            )

    def require_document(self, telegram_id, document_id, *, platform="telegram"):
        document_id = self.document_id(document_id)
        identity = self.resolve(telegram_id, platform=platform)
        with self.authorization.connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM document_permissions WHERE user_id=? AND document_id=?",
                (identity.user_id, document_id),
            ).fetchone():
                raise PermissionError("Document non autorise.")
        return identity

    def allowed_documents(self, telegram_id, *, platform="telegram"):
        identity = self.resolve(telegram_id, platform=platform)
        with self.authorization.connect() as conn:
            return [
                row["document_id"]
                for row in conn.execute(
                    "SELECT document_id FROM document_permissions WHERE user_id=? ORDER BY document_id",
                    (identity.user_id,),
                )
            ]

    def revoke_document(self, user_id, document_id):
        with self.authorization.connect() as conn:
            conn.execute(
                "DELETE FROM document_permissions WHERE user_id=? AND document_id=?",
                (user_id, self.document_id(document_id)),
            )

    def deactivate(self, user_id):
        with self.authorization.connect() as conn:
            conn.execute("UPDATE principals SET active=0 WHERE user_id=?", (user_id,))
