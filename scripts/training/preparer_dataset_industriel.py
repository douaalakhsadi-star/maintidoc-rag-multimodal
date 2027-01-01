"""Préparation du dataset de démonstration depuis Qdrant et BGE-M3."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PDF_PATH = ROOT / "data" / "tests" / "maintenance_fictive.pdf"

OUTPUT = ROOT / "data" / "travail_reranker" / "demo" / "candidats.jsonl"

QUESTIONS = [
    "Quelle est la puissance nominale du moteur MX-150 ?",
    "Quel est le code documentaire de cette notice ?",
    "Quelle est la fréquence du contrôle périodique ?",
    "Quels éléments sont vérifiés pendant le contrôle ?",
    "Quelle est la référence du roulement ?",
    "Quel est le ticket associé au roulement ?",
    "Que signifie le code E17 ?",
    "Que signifie le code E24 ?",
]

COMPOSE_FILES = [
    "compose.yaml",
    "compose.override.yaml",
    "compose.qdrant.yaml",
    "compose.reranker.yaml",
    "compose.verification.yaml",
]


# Code exécuté dans le conteneur API.
WORKER = """
import json
import os
import httpx

from scripts.run_container import load_settings
from maintidoc.models import BGE
from maintidoc.qdrant_store import QdrantStore
from maintidoc.ingest import SIGNATURE


def run():
    if os.getenv("MAINTIDOC_INDEX") != "qdrant":
        raise ValueError("Qdrant doit etre actif.")

    settings = load_settings(
        os.environ["MAINTIDOC_SESSION_FILE"]
    )

    with httpx.Client(
        base_url="http://127.0.0.1:8004",
        trust_env=False,
        timeout=60,
        headers={
            "Authorization": "Bearer " + settings["web_key"]
        },
    ) as client:

        def post(route):
            response = client.post(
                route,
                json={
                    "external_user_id": settings["external_user_id"]
                },
            )
            response.raise_for_status()
            return response.json()

        if post("/session")["user_id"] != settings["user_id"]:
            raise ValueError("Session incorrecte.")

        documents = post("/documents")["documents"]

        allowed = {
            item["id"] for item in documents
        }

        if DOCUMENT_ID not in allowed:
            raise ValueError(
                "PDF fictif absent ou non accessible."
            )

        store = QdrantStore()

        try:
            active = store.active(DOCUMENT_ID)

            if not active:
                raise ValueError("Document non indexe.")

            manifests = list(
                store.scroll(
                    role="manifest",
                    id=DOCUMENT_ID,
                )
            )

            if len(manifests) != 1:
                raise ValueError("Manifeste introuvable.")

            manifest = manifests[0]

            if manifest["signature"] != SIGNATURE:
                raise ValueError(
                    "Signature du pipeline incompatible."
                )

            model = BGE()

            vectors = model.get_text_embedding_batch(
                QUESTIONS
            )

            for question, vector in zip(
                QUESTIONS,
                vectors,
                strict=True,
            ):
                results = store.search(
                    vector,
                    DOCUMENT_ID,
                    kind="text",
                    k=10,
                )

                if not results:
                    raise ValueError(
                        "Aucun passage retrouve."
                    )

                for rank, row in enumerate(results, 1):
                    metadata = row["metadata"]

                    if metadata["document_id"] != DOCUMENT_ID:
                        raise ValueError(
                            "Provenance incorrecte."
                        )

                    result = {
                        "query": question,
                        "passage_id": row["id"],
                        "passage": row["content"],
                        "document_id": DOCUMENT_ID,
                        "source": manifest["name"],
                        "page": metadata["page"],
                        "kind": metadata["kind"],
                        "generation": active["generation"],
                        "retrieval_rank": rank,
                        "retrieval_score": row["score"],
                        "pipeline_signature": SIGNATURE,
                    }

                    print(
                        "MDJSON "
                        + json.dumps(result, ensure_ascii=True),
                        flush=True,
                    )

            if store.active(DOCUMENT_ID) != active:
                raise ValueError(
                    "Index modifie pendant la recherche."
                )

            if DOCUMENT_ID not in {
                item["id"]
                for item in post("/documents")["documents"]
            }:
                raise ValueError("Acces retire.")

        finally:
            store.client.close()


run()
"""


def main():
    print("===== PREPARATION DU DATASET =====")

    if not PDF_PATH.exists():
        raise FileNotFoundError(f"PDF non trouve : {PDF_PATH}")

    if OUTPUT.exists():
        raise FileExistsError(f"Le dataset existe deja : {OUTPUT}")

    document_id = hashlib.sha256(PDF_PATH.read_bytes()).hexdigest()

    print("Document :", PDF_PATH.name)
    print("Questions :", len(QUESTIONS))
    print("Connexion a Docker et Qdrant...")

    command = ["docker", "compose"]

    for filename in COMPOSE_FILES:
        command.extend(["-f", filename])

    command.extend(
        [
            "exec",
            "-T",
            "api",
            "python",
            "-",
        ]
    )

    code = f"DOCUMENT_ID = {document_id!r}\nQUESTIONS = {QUESTIONS!r}\n" + WORKER

    process = subprocess.run(
        command,
        input=code.encode("utf-8"),
        stdout=subprocess.PIPE,
        check=True,
        cwd=ROOT,
    )

    output = process.stdout.decode("utf-8")

    examples = []
    seen = set()
    retrieved_questions = set()

    for line in output.splitlines():
        if not line.startswith("MDJSON "):
            continue

        row = json.loads(line[7:])

        question = row["query"]

        query_id = hashlib.sha256(
            (document_id + "\n" + question).encode("utf-8")
        ).hexdigest()

        key = (query_id, row["passage_id"])

        if key in seen:
            raise ValueError("Paire question-passage dupliquee.")

        seen.add(key)
        retrieved_questions.add(question)

        example = {
            "query_id": query_id,
            **row,
            "relevance": None,
            "verified": False,
            "human_verified": False,
            "candidate_method": "bge_m3_qdrant",
            "annotation_status": "pending",
            "annotation_reason": "",
            "dataset": "demo",
        }

        examples.append(example)

        if row["retrieval_rank"] == 1:
            print(f"Question : {question} -> Page {row['page']}")

    if not examples:
        raise ValueError("Aucun exemple genere.")

    if retrieved_questions != set(QUESTIONS):
        raise ValueError("Certaines questions sont manquantes.")

    OUTPUT.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT.open(
        "x",
        encoding="utf-8",
    ) as file:
        for example in examples:
            file.write(
                json.dumps(
                    example,
                    ensure_ascii=False,
                )
                + "\n"
            )

    print("\n========== BILAN ==========")
    print("Documents :", 1)
    print("Questions :", len(QUESTIONS))
    print("Paires candidates :", len(examples))
    print("Exemples verifies :", 0)
    print("Fichier :", OUTPUT)
    print("Generation terminee avec succes.")


if __name__ == "__main__":
    main()
