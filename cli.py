"""Commandes reproductibles d'extraction, d'indexation et de vérification."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    extract = sub.add_parser("extract", help="Extraction sans modèles et sans base")
    extract.add_argument("pdf", type=Path)
    extract.add_argument("--out", type=Path, default=Path("data/extraction"))
    index = sub.add_parser("index", help="Indexation multimodale complète")
    index.add_argument("pdf", type=Path)
    sub.add_parser("doctor", help="Vérifier PGVector et les modèles Ollama")
    args = parser.parse_args()
    if args.command == "extract":
        from maintidoc.extract import extract_pdf

        result = extract_pdf(args.pdf, args.out)
        from collections import Counter

        print(json.dumps(dict(Counter(r["kind"] for r in result["records"])), indent=2))
        print("Manifest:", (args.out / "extraction.json").resolve())
        return
    from maintidoc.store import Store

    store = Store()
    store.initialize()
    if args.command == "index":
        from maintidoc.ingest import ingest

        print(
            json.dumps(
                ingest(args.pdf, store, lambda n, m: print(f"{n:.0%} {m}")),
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        import requests

        from maintidoc.config import CHAT_MODEL, OLLAMA_URL, VISION_MODEL

        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=10)
        response.raise_for_status()
        available = {m["name"] for m in response.json()["models"]}
        missing = {CHAT_MODEL, VISION_MODEL} - available
        print("PGVector : OK")
        print("Modèles Ollama :", ", ".join(sorted(available)) or "aucun")
        if missing:
            raise SystemExit(
                "À télécharger avec ollama pull : " + ", ".join(sorted(missing))
            )
        print(
            "Services prêts. Les embeddings/CLIP seront téléchargés au premier usage."
        )


if __name__ == "__main__":
    main()
