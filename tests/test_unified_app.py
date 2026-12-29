"""Tests du raccordement Web/API. Le RAG est simule ici, pas evalue."""

import base64
import os
import secrets
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from maintidoc.api.backend import create_app
from maintidoc.security.identities import IdentityDirectory

DOC = "a" * 64
OTHER = "b" * 64


class DocumentDouble:
    def __init__(self):
        self.calls = []
        self.photo_path = None
        self.directory = None
        self.revoke_during_answer = False
        self.cross_document_source = False

    def list_documents(self):
        return [
            {"id": DOC, "name": "autorise.pdf", "stats": {"pages": 3, "chunks": 8}},
            {"id": OTHER, "name": "confidentiel.pdf", "stats": {"pages": 2}},
        ]

    def ask(self, question, document_id, photo=None):
        self.calls.append(("ask", document_id))
        if photo:
            self.photo_path = Path(photo)
            assert self.photo_path.is_file()
        if self.revoke_during_answer:
            self.directory.revoke_document("alice-web", DOC)
        source_document = OTHER if self.cross_document_source else document_id
        return {
            "answer": "La figure presente une architecture. [S1]",
            "sources": [
                {
                    "id": source_document + ":1",
                    "label": "S1",
                    "content": "Extrait de test.",
                    "metadata": {
                        "source": "autorise.pdf",
                        "page": 3,
                        "kind": "text",
                        "image_path": "/chemin/prive/a/ne/pas/divulguer",
                    },
                }
            ],
        }

    def import_pdf(self, data, filename):
        self.calls.append(("import", filename))
        return {"id": DOC, "name": "autorise.pdf", "stats": {"pages": 3, "chunks": 8}}


class UnifiedAPITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="maintidoc_unified_")
        self.addCleanup(temp.cleanup)
        database = Path(temp.name) / "maintenance.sqlite3"
        self.directory = IdentityDirectory(database)
        self.directory.register("alice-web", 1, platform="web", can_create=True)
        self.directory.register("bob-telegram", 1)
        self.directory.grant_document("alice-web", DOC)
        self.service = DocumentDouble()
        self.service.directory = self.directory
        self.bot_key, self.web_key = (
            secrets.token_urlsafe(32),
            secrets.token_urlsafe(32),
        )
        app = create_app(
            database,
            Path(temp.name) / "checkpoints.sqlite3",
            self.bot_key,
            web_key=self.web_key,
            document_admins=("alice-web",),
            document_service=self.service,
        )
        self.client = self.enterContext(TestClient(app))

    def post(self, path, *, web=True, **values):
        key = self.web_key if web else self.bot_key
        return self.client.post(
            path,
            headers={"Authorization": "Bearer " + key},
            json={"external_user_id": 1, **values},
        )

    def test_identites_web_et_telegram_distinctes(self):
        self.assertEqual(self.post("/session").json()["user_id"], "alice-web")
        self.assertEqual(
            self.post("/session", web=False).json()["user_id"], "bob-telegram"
        )
        self.assertEqual(
            self.post("/session", platform="web", web=False).status_code, 422
        )

    def test_bibliotheque_et_ask_filtres(self):
        response = self.post("/documents")
        self.assertEqual([row["id"] for row in response.json()["documents"]], [DOC])
        self.assertNotIn("confidentiel", response.text)
        refused = self.post(
            "/ask", web=False, document_id=DOC, question="Question de test"
        )
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(self.service.calls, [])
        answer = self.post(
            "/ask", document_id=DOC, question="Que represente la figure ?"
        )
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(answer.json()["sources"][0]["metadata"]["page"], 3)
        self.assertNotIn("/chemin/prive", answer.text)

    def test_revocation_pendant_inference(self):
        self.service.revoke_during_answer = True
        answer = self.post("/ask", document_id=DOC, question="Question de test")
        self.assertEqual(answer.status_code, 403)
        self.assertNotIn("Extrait de test", answer.text)

    def test_source_provenant_autre_document_refusee(self):
        self.service.cross_document_source = True
        answer = self.post("/ask", document_id=DOC, question="Question de test")
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["sources"], [])
        self.assertNotIn("La figure presente", answer.json()["answer"])

    def test_import_reserve_administrateur(self):
        encoded = base64.b64encode(b"%PDF-donnees-simulees").decode()
        self.assertEqual(
            self.post(
                "/documents/import", web=False, filename="test.pdf", pdf_base64=encoded
            ).status_code,
            403,
        )
        self.assertEqual(self.service.calls, [])
        self.assertEqual(
            self.post(
                "/documents/import", filename="test.pdf", pdf_base64=encoded
            ).status_code,
            200,
        )

    def test_photo_validee_et_supprimee(self):
        from PIL import Image

        image = BytesIO()
        Image.new("RGB", (8, 8)).save(image, format="PNG")
        encoded = base64.b64encode(image.getvalue()).decode()
        result = self.post(
            "/analyze",
            document_id=DOC,
            question="Comparer cette photo au PDF.",
            image_base64=encoded,
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIsNotNone(self.service.photo_path)
        self.assertFalse(self.service.photo_path.exists())
        self.assertEqual(
            self.post(
                "/analyze",
                document_id=DOC,
                question="Question de test",
                image_base64="!!!!",
            ).status_code,
            400,
        )

    def test_taille_requete_bornee(self):
        response = self.client.post(
            "/ask",
            content=b"x" * 70_000,
            headers={
                "Authorization": "Bearer " + self.web_key,
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.service.calls, [])

    def test_un_meme_utilisateur_peut_avoir_deux_clients(self):
        self.directory.link_account("alice-web", 555555)
        self.assertEqual(
            self.directory.resolve(555555).user_id,
            self.directory.resolve(1, platform="web").user_id,
        )
        with self.assertRaises(PermissionError):
            self.directory.link_account("alice-web", 1)


class UnifiedUITests(unittest.TestCase):
    def test_documents_photos_et_maintenance_visibles(self):
        from streamlit.testing.v1 import AppTest

        class FakeClient:
            def __init__(self, *args):
                pass

            def post(self, path, **values):
                if path == "/session":
                    return {
                        "user_id": "web-test",
                        "can_upload": True,
                        "can_create": True,
                        "equipment_id": "POMPE-DEMO-01",
                        "document_ids": [DOC],
                    }
                if path == "/documents":
                    return {
                        "documents": [
                            {
                                "id": DOC,
                                "name": "test.pdf",
                                "stats": {"pages": 3, "chunks": 8},
                            }
                        ]
                    }
                raise AssertionError("Appel inattendu : " + path)

        with (
            patch.dict(
                os.environ,
                {
                    "MAINTIDOC_WEB_BACKEND_KEY": "test-only",
                    "MAINTIDOC_WEB_USER_ID": "1",
                },
            ),
            patch("maintidoc.web.backend_client.BackendClient", FakeClient),
        ):
            ui = AppTest.from_file(
                str(Path(__file__).resolve().parents[1] / "app_maintidoc.py"),
                default_timeout=15,
            ).run()
            self.assertFalse(ui.exception)
            self.assertEqual(len(ui.get("file_uploader")), 2)
            self.assertTrue(
                any(area.label == "Question documentaire" for area in ui.text_area)
            )
            ui.segmented_control(key="unified_space").set_value("Maintenance").run()
            self.assertFalse(ui.exception)
            labels = [button.label for button in ui.button]
            self.assertIn("Consulter l historique", labels)
            self.assertIn("Consulter et preparer un brouillon", labels)


class CaptionRegressionTests(unittest.TestCase):
    def test_question_simple_restitue_la_legende_sans_details_generes(self):
        from unittest.mock import Mock

        from maintidoc.api.documents import DocumentService, safe_answer

        service = DocumentService()
        service._store = Mock()
        service._store.figure_caption.return_value = [
            {
                "id": DOC + ":38",
                "content": "Figure 1: The Transformer - model architecture.\n"
                "Texte voisin : connexion residuelle [10] et normalisation [1].",
                "metadata": {"source": "test.pdf", "page": 3, "kind": "text"},
            }
        ]
        result = service.ask(
            "Que represente la figure 1 du document selectionne ? Cite la page.", DOC
        )
        final = safe_answer(result, DOC)
        self.assertIn("The Transformer - model architecture.", final["answer"])
        self.assertIn("page 3", final["answer"])
        self.assertNotIn("connexion residuelle", final["answer"])
        self.assertNotIn("[10]", final["answer"])
        service._store.figure_caption.assert_called_once_with(DOC, 1)

    def test_legende_absente_ne_declenche_pas_de_reconstruction(self):
        from unittest.mock import Mock

        from maintidoc.api.documents import DocumentService

        service = DocumentService()
        service._store = Mock()
        service._store.figure_caption.return_value = []
        self.assertEqual(
            service.ask("Que represente la figure 99 ?", DOC)["sources"], []
        )

    def test_questions_explicatives_et_combinees_ne_sont_pas_reduites_a_la_legende(
        self,
    ):
        from maintidoc.api.documents import simple_figure_number

        self.assertEqual(
            simple_figure_number("Que représente la figure 1 ? Cite la page."), 1
        )
        self.assertIsNone(
            simple_figure_number("Explique comment fonctionne la figure 1.")
        )
        self.assertIsNone(
            simple_figure_number("Que represente la figure 1 et pourquoi ?")
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
