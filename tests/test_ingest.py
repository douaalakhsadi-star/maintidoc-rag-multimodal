import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from maintidoc.ingest import ingest


class FakeEmbedding:
    def get_text_embedding_batch(self, texts, **kwargs):
        return [[0.01] * 384 for _ in texts]


class RecordingStore:
    def documents(self):
        return []

    def replace(self, document_id, name, signature, stats, records):
        self.records = records
        self.stats = stats


class IngestTests(unittest.TestCase):
    @patch("maintidoc.ingest.text_model", return_value=FakeEmbedding())
    @patch("maintidoc.ingest.clip_vector", return_value=[0.02] * 512)
    @patch("maintidoc.ingest.caption", return_value="Description visuelle.")
    def test_text_only_pdf(self, caption, clip, embeddings):
        """Un PDF textuel ne necessite aucune analyse visuelle."""

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "text_only.pdf"

            with pymupdf.open() as pdf:
                page = pdf.new_page()

                page.insert_text(
                    (72, 72),
                    "Maintenance pump: inspect the filter before servicing.",
                )

                pdf.save(path)

            store = RecordingStore()

            with patch("maintidoc.ingest.DATA", root / "data"):
                stats = ingest(path, store)

            self.assertEqual(stats["pages"], 1)

            self.assertEqual(
                {r["metadata"]["kind"] for r in store.records},
                {"text"},
            )

            self.assertTrue(all(len(r["embedding"]) == 384 for r in store.records))

            self.assertTrue(all(r["clip"] is None for r in store.records))

            caption.assert_not_called()
            clip.assert_not_called()
            embeddings.assert_called_once()

    @patch("maintidoc.ingest.text_model", return_value=FakeEmbedding())
    @patch("maintidoc.ingest.clip_vector", return_value=[0.02] * 512)
    @patch(
        "maintidoc.ingest.caption",
        return_value="Un schema de pompe a verifier sur la page.",
    )
    def test_pdf_through_real_llamaindex_reader_and_splitter(
        self, caption, clip, embeddings
    ):
        """Un PDF avec schema conserve le traitement multimodal."""

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "multimodal.pdf"

            with pymupdf.open() as pdf:
                page = pdf.new_page()

                page.insert_text(
                    (72, 72),
                    "Maintenance pump: inspect the filter before servicing.",
                )

                # Creation d'un schema vectoriel.
                page.draw_rect(
                    pymupdf.Rect(72, 120, 220, 220),
                    color=(0, 0, 0),
                    width=2,
                )

                page.draw_circle(
                    pymupdf.Point(146, 170),
                    30,
                    color=(0, 0, 0),
                    width=2,
                )

                page.insert_text(
                    (72, 250),
                    "Figure 1: Pump diagram.",
                )

                pdf.save(path)

            store = RecordingStore()

            with patch("maintidoc.ingest.DATA", root / "data"):
                stats = ingest(path, store)

            self.assertEqual(stats["pages"], 1)

            self.assertEqual(
                {r["metadata"]["kind"] for r in store.records},
                {"text", "image"},
            )

            self.assertTrue(all(len(r["embedding"]) == 384 for r in store.records))

            visual = [r for r in store.records if r["metadata"]["kind"] == "image"]

            self.assertEqual(len(visual[0]["clip"]), 512)

            self.assertEqual(
                visual[0]["metadata"]["page"],
                1,
            )

            caption.assert_called_once()
            clip.assert_called_once()
            embeddings.assert_called_once()
