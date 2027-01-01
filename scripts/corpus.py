"""Audit local par défaut. Import explicite via la session Web de l'API."""

import argparse
import base64
import csv
import hashlib
import os
from pathlib import Path

import httpx
import pymupdf

ROOT = Path(__file__).resolve().parents[1] / "data" / "corpus"


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def audit(root=ROOT):
    permission = root / "autorisations.csv"
    allowed = (
        {r["SHA256"] for r in rows(permission) if r["Justification"].strip()}
        if permission.is_file()
        else set()
    )
    checked = {}
    pages = 0
    for r in rows(root / "inventaire_maintidoc_30.csv"):
        path = (root / r["Famille"] / r["Fichier"]).resolve()
        if (
            not path.is_relative_to(root.resolve())
            or path.suffix.lower() != ".pdf"
            or path.name != r["Fichier"]
        ):
            raise ValueError("Chemin de notice interdit")
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != r["SHA256"] or len(data) != int(r["Octets"]) or digest in checked:
            raise ValueError(f"Fichier modifié ou en double : {path.name}")
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or len(pdf) != int(r["Pages"]):
                raise ValueError(f"PDF à vérifier : {path.name}")
            pages += len(pdf)
        checked[digest] = path
    if not allowed.issubset(checked):
        raise ValueError("Autorisation sans PDF correspondant")
    print(
        f"{len(checked)} PDF distincts, {pages} pages, {len(allowed)} autorisés pour import."
    )
    return {k: v for k, v in checked.items() if k in allowed}


def smoke():
    from maintidoc.models import BGE
    from maintidoc.qdrant_store import QdrantStore

    with pymupdf.open() as pdf:
        pdf.new_page().insert_text(
            (45, 60), "Figure 1: Le filtre de la pompe est bleu."
        )
        data = pdf.tobytes(no_new_id=True)
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        text = pdf[0].get_text().strip()
    digest = hashlib.sha256(data).hexdigest()
    model = BGE()
    index = QdrantStore(smoke=True)
    try:
        index.initialize()
        record = {
            "id": digest + ":0",
            "text": text,
            "metadata": {"document_id": digest, "kind": "text", "page": 1},
            "embedding": model.get_query_embedding(text),
        }
        index.replace(digest, "test.pdf", "smoke", {"pages": 1}, [record])
        hits = index.search(
            model.get_query_embedding("Quelle couleur a le filtre ?"), digest
        )
        if (
            not hits
            or hits[0]["content"] != text
            or not index.figure_caption(digest, 1)
        ):
            raise ValueError("Passage ou légende introuvable")
        print("PDF fictif, BGE-M3, écriture et recherche Qdrant : OK")
    finally:
        index.client.close()


def importer(files, limit):
    from scripts.run_container import load_settings

    if not files:
        raise SystemExit("Aucune autorisation enregistrée. Aucun envoi.")
    settings = load_settings(os.environ["MAINTIDOC_SESSION_FILE"])
    with httpx.Client(
        base_url="http://127.0.0.1:8004",
        trust_env=False,
        timeout=14400,
        headers={"Authorization": "Bearer " + settings["web_key"]},
    ) as client:

        def post(route, **body):
            response = client.post(
                route, json=dict(external_user_id=settings["external_user_id"], **body)
            )
            response.raise_for_status()
            return response.json()

        if post("/session").get("user_id") != settings["user_id"]:
            raise ValueError("Session incorrecte")
        existing = {item["id"] for item in post("/documents")["documents"]}
        for digest in [key for key in files if key not in existing][:limit]:
            path = files[digest]
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("PDF modifié après audit")
            print("Import", path.name, flush=True)
            result = post(
                "/documents/import",
                filename=path.name,
                pdf_base64=base64.b64encode(data).decode(),
            )
            if result["id"] != digest:
                raise ValueError("Identifiant inattendu")
            print("OK", path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--importer", action="store_true")
    parser.add_argument("--limit", type=int, default=1)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("Limite positive requise")
    if (args.smoke or args.importer) and os.getenv("MAINTIDOC_INDEX") != "qdrant":
        parser.error("Utiliser le conteneur API configuré pour Qdrant.")
    if args.smoke:
        smoke()
    elif args.importer:
        importer(audit(), args.limit)
    else:
        audit()


if __name__ == "__main__":
    main()
