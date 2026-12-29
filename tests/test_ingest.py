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
    @patch(
        "maintidoc.ingest.caption",
        return_value="Un schéma de pompe à vérifier sur la page.",
    )
    def test_pdf_through_real_llamaindex_reader_and_splitter(
        self, caption, clip, embeddings
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "test.pdf"
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text(
                    (72, 72), "Maintenance pump: inspect the filter before servicing."
                )
                pdf.save(path)
            store = RecordingStore()
            with patch("maintidoc.ingest.DATA", root / "data"):
                stats = ingest(path, store)
            self.assertEqual(stats["pages"], 1)
            self.assertEqual(
                {r["metadata"]["kind"] for r in store.records}, {"text", "image"}
            )
            self.assertTrue(all(len(r["embedding"]) == 384 for r in store.records))
            visual = [r for r in store.records if r["metadata"]["kind"] == "image"]
            self.assertEqual(len(visual[0]["clip"]), 512)
            self.assertEqual(visual[0]["metadata"]["page"], 1)
