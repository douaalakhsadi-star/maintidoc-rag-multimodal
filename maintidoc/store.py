"""PGVector : deux espaces séparés, 384 dimensions texte et 512 CLIP."""

import json

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from .config import DATA, DATABASE_URL, INDEX_BACKEND


def original_table(document_id, metadata):
    """Lire le tableau avant découpage, sans reconstruire ou inventer de valeurs."""
    import re

    if not re.fullmatch(r"[0-9a-f]{64}", document_id):
        return None
    manifest = DATA / document_id / "assets" / "extraction.json"
    try:
        records = json.loads(manifest.read_text(encoding="utf-8"))["records"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    for record in records:
        if (
            record.get("kind") == "table"
            and record.get("page") == metadata.get("page")
            and record.get("table_index") == metadata.get("table_index")
        ):
            return record.get("text") or None
    return None


def vector(values):
    return "[" + ",".join(str(float(x)) for x in values) + "]"


class Store:
    def __new__(cls):
        if cls is Store and INDEX_BACKEND == "qdrant":
            from .qdrant_store import QdrantStore

            return QdrantStore()
        return super().__new__(cls)

    def connect(self):
        parameters = conninfo_to_dict(DATABASE_URL)
        # Docker publie PostgreSQL sur 127.0.0.1 ; ne pas tenter ::1 via localhost.
        if parameters.get("host") == "localhost" and not parameters.get("hostaddr"):
            parameters["hostaddr"] = "127.0.0.1"
        parameters["connect_timeout"] = "8"
        return psycopg.connect(**parameters, row_factory=dict_row)

    def initialize(self):
        with self.connect() as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute("""CREATE TABLE IF NOT EXISTS documents (
                id text PRIMARY KEY, name text NOT NULL, signature text NOT NULL,
                stats jsonb NOT NULL, created_at timestamptz DEFAULT now())""")
            conn.execute("""CREATE TABLE IF NOT EXISTS chunks (
                id text PRIMARY KEY, document_id text NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                content text NOT NULL, metadata jsonb NOT NULL,
                embedding vector(384) NOT NULL, clip_embedding vector(512))""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS chunks_document ON chunks(document_id)"
            )

    def documents(self):
        with self.connect() as conn:
            return conn.execute(
                "SELECT * FROM documents ORDER BY created_at DESC"
            ).fetchall()

    def figure_caption(self, document_id, number):
        """Recherche exacte d'une légende numérotée, limitée au PDF sélectionné."""
        number = int(number)
        if not 1 <= number <= 1000:
            return []
        pattern = rf"Figure[[:space:]]+{number}[[:space:]]*[:.]"
        with self.connect() as conn:
            return conn.execute(
                """SELECT id,content,metadata,1.0 AS score FROM chunks
                WHERE document_id=%s AND metadata->>'kind'='text' AND content ~* %s
                ORDER BY (metadata->>'page')::integer LIMIT 3""",
                (document_id, pattern),
            ).fetchall()

    def replace(self, document_id, name, signature, stats, records):
        # Une seule transaction : l'ancien index survit à une erreur d'insertion.
        with self.connect() as conn:
            conn.execute("DELETE FROM documents WHERE id=%s", (document_id,))
            conn.execute(
                "INSERT INTO documents(id,name,signature,stats) VALUES (%s,%s,%s,%s::jsonb)",
                (document_id, name, signature, json.dumps(stats)),
            )
            with conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO chunks VALUES (%s,%s,%s,%s::jsonb,%s::vector,%s::vector)""",
                    [
                        (
                            r["id"],
                            document_id,
                            r["text"],
                            json.dumps(r["metadata"]),
                            vector(r["embedding"]),
                            vector(r["clip"]) if r.get("clip") is not None else None,
                        )
                        for r in records
                    ],
                )

    def search(self, embedding, document_id, kind=None, visual=False, k=5):
        # Le nom de colonne vient uniquement de ce booléen interne ; toutes les valeurs sont paramétrées.
        column = "clip_embedding" if visual else "embedding"
        query = f"""SELECT id,content,metadata,1-({column} <=> %s::vector) AS score
            FROM chunks WHERE document_id=%s AND {column} IS NOT NULL"""
        params = [vector(embedding), document_id]
        if kind:
            query += " AND metadata->>'kind'=%s"
            params.append(kind)
        query += f" ORDER BY {column} <=> %s::vector LIMIT %s"
        params.extend([vector(embedding), max(1, min(k, 10))])
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            if kind != "table":
                return rows
            # Le découpage peut séparer les en-têtes des valeurs : reconstruire le
            # contexte de chaque tableau depuis les fragments déjà persistés.
            expanded, seen = [], set()
            for row in rows:
                meta = row["metadata"]
                identity = (meta["page"], meta.get("table_index"))
                if identity in seen:
                    continue
                seen.add(identity)
                complete_text = original_table(document_id, meta)
                if complete_text:
                    expanded.append(row | {"content": complete_text})
                    continue
                match = {"kind": "table", "page": meta["page"]}
                if "table_index" in meta:
                    match["table_index"] = meta["table_index"]
                parts = conn.execute(
                    """SELECT content FROM chunks
                    WHERE document_id=%s AND metadata @> %s::jsonb
                    ORDER BY split_part(id, ':', 2)::integer""",
                    (document_id, json.dumps(match)),
                ).fetchall()
                # Le chevauchement du découpeur peut répéter quelques mots ; aucune
                # valeur ni structure de colonne n'est inventée ici.
                expanded.append(
                    row
                    | {
                        "content": "\n\n".join(p["content"] for p in parts)
                        or row["content"]
                    }
                )
            return expanded
