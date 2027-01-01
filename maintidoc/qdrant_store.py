"""Index Qdrant local. Un manifeste par PDF publie les lots complets uniquement."""

import os
import re
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx

from .store import original_table

SCHEMA = {
    "text": {"size": 1024, "distance": "Cosine"},
    "clip": {"size": 512, "distance": "Cosine"},
}


def point_id(key):
    return str(uuid5(NAMESPACE_URL, "maintidoc:" + key))


def condition(**values):
    return {"must": [{"key": k, "match": {"value": v}} for k, v in values.items()]}


class QdrantStore:
    def __init__(self, transport=None, *, smoke=False):
        self.collection = "maintidoc_smoke_v1" if smoke else "maintidoc_bge_m3_v1"
        url = os.getenv("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
        self.client = httpx.Client(
            base_url=url, timeout=60, trust_env=False, transport=transport
        )

    def call(self, method, path="", data=None, missing=False):
        endpoint = "/collections/" + self.collection + ("/" + path if path else "")
        response = self.client.request(method, endpoint, json=data)
        if missing and response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()["result"]

    def initialize(self):
        meta = self.call("GET", missing=True)
        if meta is None:
            self.call("PUT", data={"vectors": SCHEMA, "on_disk_payload": True})
            meta = self.call("GET")
        current = meta["config"]["params"]["vectors"]
        for name, spec in SCHEMA.items():
            if any(current.get(name, {}).get(k) != v for k, v in spec.items()):
                raise ValueError("Collection incompatible avec BGE-M3 et CLIP.")

    def scroll(self, **filters):
        offset = None
        while True:
            req = {
                "filter": condition(**filters),
                "limit": 128,
                "with_payload": True,
                "with_vector": False,
            }
            if offset is not None:
                req["offset"] = offset
            result = self.call("POST", "points/scroll", req)
            for p in result["points"]:
                yield p["payload"]
            offset = result.get("next_page_offset")
            if offset is None:
                break

    def documents(self):
        return sorted(
            self.scroll(role="manifest"), key=lambda m: m["created_at"], reverse=True
        )

    def active(self, doc):
        result = self.call(
            "POST",
            "points",
            {"ids": [point_id(doc)], "with_payload": True, "with_vector": False},
        )
        if not result:
            return None
        manifest = result[0]["payload"]
        if manifest["id"] != doc or manifest["role"] != "manifest":
            raise ValueError("Manifeste invalide.")
        return {"document_id": doc, "generation": manifest["generation"]}

    def replace(self, document_id, name, signature, stats, records):
        if not records or not re.fullmatch("[a-f0-9]{64}", document_id):
            raise ValueError("Document ou passages invalides.")
        generation = uuid4().hex
        for start in range(0, len(records), 32):
            points = []
            for i, r in enumerate(records[start : start + 32], start):
                if (
                    r["id"] != f"{document_id}:{i}"
                    or r["metadata"]["document_id"] != document_id
                ):
                    raise ValueError("Passage hors document.")
                vectors = {"text": r["embedding"]}
                if r.get("clip") is not None:
                    vectors["clip"] = r["clip"]
                if any(len(v) != SCHEMA[k]["size"] for k, v in vectors.items()):
                    raise ValueError("Dimension vectorielle incorrecte.")
                payload = {
                    "id": r["id"],
                    "content": r["text"],
                    "metadata": r["metadata"],
                    "generation": generation,
                    "document_id": document_id,
                    "kind": r["metadata"]["kind"],
                }
                points.append(
                    {
                        "id": point_id(generation + r["id"]),
                        "vector": vectors,
                        "payload": payload,
                    }
                )
            self.call("PUT", "points?wait=true", {"points": points})
        manifest = {
            "role": "manifest",
            "id": document_id,
            "generation": generation,
            "name": name,
            "signature": signature,
            "stats": stats,
            "created_at": datetime.now(UTC).isoformat(),
        }
        self.call(
            "PUT",
            "points?wait=true",
            {
                "points": [
                    {"id": point_id(document_id), "vector": {}, "payload": manifest}
                ]
            },
        )

    @staticmethod
    def row(p, score):
        return {
            "id": p["id"],
            "content": p["content"],
            "metadata": p["metadata"],
            "score": score,
        }

    def figure_caption(self, document_id, number):
        if not 1 <= int(number) <= 1000:
            return []
        active = self.active(document_id)
        if not active:
            return []
        pattern = re.compile(rf"\bfigure\s+{int(number)}\s*[:.]", re.IGNORECASE)
        rows = [
            self.row(p, 1.0)
            for p in self.scroll(**active, kind="text")
            if pattern.search(p["content"])
        ]
        return sorted(rows, key=lambda p: p["metadata"]["page"])[:3]

    def search(self, embedding, document_id, kind=None, visual=False, k=5):
        filters = self.active(document_id)
        if not filters:
            return []
        if kind:
            filters["kind"] = kind
        result = self.call(
            "POST",
            "points/query",
            {
                "query": embedding,
                "using": "clip" if visual else "text",
                "filter": condition(**filters),
                "limit": max(1, min(10, k)),
                "with_payload": True,
            },
        )
        rows = []
        seen = set()
        for point in result["points"]:
            p = point["payload"]
            if any(p[key] != v for key, v in filters.items()) or not p["id"].startswith(
                document_id + ":"
            ):
                raise ValueError("Provenance de passage invalide.")
            row = self.row(p, point["score"])
            if kind == "table":
                meta = row["metadata"]
                key = (meta["page"], meta.get("table_index"))
                if key in seen:
                    continue
                seen.add(key)
                row["content"] = original_table(document_id, meta) or row["content"]
            rows.append(row)
        return rows
