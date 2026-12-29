import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


class UITests(unittest.TestCase):
    def test_empty_library_shows_upload_instructions(self):
        with (
            patch("maintidoc.store.Store.initialize"),
            patch("maintidoc.store.Store.documents", return_value=[]),
        ):
            app = AppTest.from_file(
                str(
                    Path(__file__).resolve().parents[1]
                    / "archive"
                    / "etape1"
                    / "app.py"
                )
            ).run(timeout=20)
        self.assertEqual(len(app.exception), 0)
        self.assertIn("attention is all you need", app.info[0].value)

    def test_database_failure_shows_actionable_error(self):
        with patch(
            "maintidoc.store.Store.initialize",
            side_effect=ConnectionError("Test database unavailable"),
        ):
            app = AppTest.from_file(
                str(
                    Path(__file__).resolve().parents[1]
                    / "archive"
                    / "etape1"
                    / "app.py"
                )
            ).run(timeout=20)
        self.assertEqual(len(app.exception), 0)
        self.assertIn("PGVector", app.error[0].value)
