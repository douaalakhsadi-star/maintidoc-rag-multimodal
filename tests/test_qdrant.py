import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import pymupdf

from maintidoc.models import BGE
from maintidoc.qdrant_store import SCHEMA, QdrantStore
from scripts.corpus import audit, smoke


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.points = {}
        self.paths = []
        self.index = QdrantStore(httpx.MockTransport(self.handle), smoke=True)
        self.addCleanup(self.index.client.close)

    def handle(self, request):
        path = request.url.path
        self.paths.append(path)
        body = json.loads(request.content or b"{}")
        result = True
        if path.endswith("/points") and request.method == "PUT":
            for point in body["points"]:
                self.points[point["id"]] = point
        elif path.endswith("/points"):
            result = [self.points[i] for i in body["ids"] if i in self.points]
        elif path.endswith(("/query", "/scroll")):
            filters = {c["key"]: c["match"]["value"] for c in body["filter"]["must"]}
            if path.endswith("/query"):
                self.assertTrue({"document_id", "generation"} <= filters.keys())
                self.assertEqual(len(body["query"]), SCHEMA[body["using"]]["size"])
            result = {
                "points": [
                    dict(p, score=1.0)
                    for p in self.points.values()
                    if all(p["payload"].get(k) == v for k, v in filters.items())
                ]
            }
        elif request.method == "GET":
            result = {"config": {"params": {"vectors": SCHEMA}}}
        return httpx.Response(200, json={"result": result})

    def test_pdf_smoke(self):
        with (
            patch(
                "maintidoc.qdrant_store.QdrantStore", return_value=self.index
            ) as ctor,
            patch("maintidoc.models.requests.post") as post,
        ):
            post.return_value.json.return_value = {"embeddings": [[1.0] * 1024]}
            smoke()
            ctor.assert_called_once_with(smoke=True)
            self.assertTrue(all("maintidoc_smoke_v1" in path for path in self.paths))
            self.assertTrue(
                any(
                    p["payload"].get("name") == "test.pdf" for p in self.points.values()
                )
            )

    def test_incomplete_replace(self):
        doc = "a" * 64

        def record(i):
            return {
                "id": f"{doc}:{i}",
                "text": str(i),
                "embedding": [1.0] * 1024,
                "clip": [1.0] * 512,
                "metadata": {"document_id": doc, "kind": "image", "page": 1},
            }

        self.index.replace(doc, "a", "v1", {}, [record(0)])
        batch = [record(i) for i in range(33)]
        batch[-1]["clip"] = []
        with self.assertRaises(ValueError):
            self.index.replace(doc, "a", "v2", {}, batch)
        self.assertEqual(self.index.documents()[0]["signature"], "v1")
        self.assertEqual(len(self.index.search([1.0] * 512, doc, "image", True)), 1)
        self.assertEqual(self.index.search([1.0] * 512, "b" * 64, visual=True), [])

    def test_bge_length(self):
        with patch("maintidoc.models.requests.post") as post:
            for vectors in ([], [[1.0] * 384]):
                post.return_value.json.return_value = {"embeddings": vectors}
                with self.assertRaises(ValueError):
                    BGE().get_query_embedding("test")

    def test_authorization_bound_to_content(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with pymupdf.open() as pdf:
                pdf.new_page()
                data = pdf.tobytes()
            path = root / "test.pdf"
            path.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            (root / "inventaire_maintidoc_30.csv").write_text(
                f"Famille;Fichier;SHA256;Octets;Pages\n.;test.pdf;{digest};{len(data)};1\n",
                encoding="utf8",
            )
            self.assertFalse(audit(root))
            (root / "autorisations.csv").write_text(
                f"SHA256;Justification\n{digest};PDF personnel\n", encoding="utf8"
            )
            self.assertIn(digest, audit(root))
            path.write_bytes(b"modified")
            with self.assertRaises(ValueError):
                audit(root)
