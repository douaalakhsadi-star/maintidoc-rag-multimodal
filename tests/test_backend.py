"""Tests HTTP FastAPI + identites + vrai workflow et serveur MCP temporaires.

Pas de Telegram, de modele de langage ni de donnees de production.
"""

import secrets
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from maintidoc.api.backend import create_app
from maintidoc.api.documents import safe_answer
from maintidoc.security.identities import IdentityDirectory


class CitationTests(unittest.TestCase):
    def test_api_expands_group_and_checks_document(self):
        rows = [
            {"label": label, "id": f"doc:{label}", "content": "Texte"}
            for label in ("S2", "S3")
        ]
        result = {"answer": "Fait [S2, S3]", "sources": rows}
        response = safe_answer(result, "doc")
        self.assertEqual(response["answer"], "Fait [S2] [S3]")
        self.assertEqual(len(response["sources"]), 2)
        rows[1]["id"] = "other:S3"
        self.assertEqual(safe_answer(result, "doc")["sources"], [])

    def test_api_rejects_missing_group_members(self):
        result = {
            "answer": "Fait [S2, S3]. Suite [S1].",
            "sources": [{"label": "S1", "id": "doc:1", "content": "Texte"}],
        }
        self.assertEqual(safe_answer(result, "doc")["sources"], [])


class BackendTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="maintidoc_api_test_")
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "maintenance.sqlite3"
        self.directory = IdentityDirectory(self.database)
        self.directory.register("alice", 111111, can_create=True)
        self.directory.register("bob", 222222)
        self.directory.register("charlie", 333333, can_create=True)
        self.bridge_key = secrets.token_urlsafe(32)
        self.headers = {"Authorization": "Bearer " + self.bridge_key}
        app = create_app(
            self.database, Path(temporary.name) / "checkpoints.sqlite3", self.bridge_key
        )
        self.client = self.enterContext(TestClient(app))

    def post(self, path, user=111111, **values):
        return self.client.post(
            path, json={"telegram_user_id": user, **values}, headers=self.headers
        )

    def draft(self):
        response = self.post(
            "/drafts",
            equipment_id="POMPE-DEMO-01",
            request="Vibrations signalees ; controle demande, cause a determiner.",
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_liaison_bot_obligatoire(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        for headers in ({}, {"Authorization": "Bearer fausse-cle"}):
            response = self.client.post(
                "/session", json={"telegram_user_id": 111111}, headers=headers
            )
            self.assertEqual(response.status_code, 401)

    def test_identite_stricte_et_pas_de_role_fourni_par_client(self):
        self.assertEqual(self.post("/session", user=444444).status_code, 403)
        self.assertEqual(self.post("/session", user="111111").status_code, 422)
        self.assertEqual(self.post("/session", can_create=True).status_code, 422)
        self.assertEqual(self.post("/session", user=True).status_code, 422)
        self.directory.deactivate("alice")
        self.assertEqual(self.post("/session").status_code, 403)

    def test_session_filtre_documents_et_ne_divulgue_pas_de_cle(self):
        document = "a" * 64
        self.directory.grant_document("alice", document)
        response = self.post("/session")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["document_ids"], [document])
        self.assertNotIn(self.directory.resolve(111111).credential, response.text)
        self.assertEqual(self.post("/session", user=222222).json()["document_ids"], [])

    def test_equipement_et_role_proteges(self):
        self.assertEqual(self.post("/history", equipment_id="AUTRE").status_code, 403)
        self.assertEqual(
            self.post(
                "/drafts",
                user=222222,
                equipment_id="POMPE-DEMO-01",
                request="Creer un brouillon de controle.",
            ).status_code,
            403,
        )

    def test_parcours_reel_approbation_rejeu_et_annulation(self):
        draft = self.draft()
        self.assertEqual(draft["status"], "pending_human_approval")
        self.assertEqual(len(draft["history"]["interventions"]), 2)
        workflow, review_id = draft["workflow_id"], draft["review_id"]
        path = "/workflows/" + workflow
        self.assertEqual(self.post(path + "/review", user=333333).status_code, 403)
        self.assertEqual(
            self.post(
                path + "/approve", user=333333, review_id=review_id, consent=True
            ).status_code,
            403,
        )
        self.assertEqual(
            self.post(
                path + "/approve", review_id=review_id, consent=False
            ).status_code,
            403,
        )
        self.assertEqual(
            self.post(
                path + "/approve", review_id=review_id, consent="oui"
            ).status_code,
            422,
        )
        with self.directory.authorization.connect() as conn:
            conn.execute(
                "UPDATE messaging_previews SET expires=0 WHERE id=?", (review_id,)
            )
        self.assertEqual(
            self.post(path + "/approve", review_id=review_id, consent=True).status_code,
            403,
        )
        review_id = self.post(path + "/review").json()["review_id"]
        approved = self.post(path + "/approve", review_id=review_id, consent=True)
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["ticket"]["approved_by"], "alice")
        replay = self.post(path + "/approve", review_id=review_id, consent=True)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(approved.json()["ticket"]["id"], replay.json()["ticket"]["id"])
        self.assertEqual(self.post(path + "/cancel").status_code, 409)
        second = self.draft()
        second_path = "/workflows/" + second["workflow_id"]
        self.assertEqual(
            self.post(second_path + "/cancel").json()["status"], "rejected"
        )
        self.assertEqual(
            self.post(
                second_path + "/approve", review_id=second["review_id"], consent=True
            ).status_code,
            409,
        )
        tickets = self.post("/tickets", equipment_id="POMPE-DEMO-01")
        self.assertEqual(len(tickets.json()["tickets"]), 1)

    def test_limite_de_commandes(self):
        # Fenetre fixe controlee par le test pour eviter un changement de minute.
        from unittest.mock import patch

        with patch("maintidoc.api.backend.time.time", return_value=1200):
            for _ in range(30):
                self.assertEqual(self.post("/session").status_code, 200)
            self.assertEqual(self.post("/session").status_code, 429)
            self.assertEqual(self.post("/session", user=222222).status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
