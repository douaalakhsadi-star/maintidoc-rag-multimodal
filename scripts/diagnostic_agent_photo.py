"""Diagnostic local du parcours photo reel, sans masquer les exceptions.

N'affiche aucune cle et ne cree aucun ticket. Utilise uniquement un document
autorise pour l'operateur Web local. La photo et le PDF restent sur le PC.
"""

import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photo", type=Path, required=True)
    parser.add_argument(
        "--document", required=True, help="Nom exact du PDF selectionne"
    )
    args = parser.parse_args()
    if not args.photo.is_file() or args.photo.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Photo introuvable ou superieure a 5 Mo.")
    from dotenv import load_dotenv

    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    data = Path(os.environ.get("MAINTIDOC_ETAPE4_DATA", str(root / "data" / "etape4")))
    settings = json.loads((data / "web_session.json").read_text(encoding="utf-8"))
    from maintidoc.security.identities import IdentityDirectory

    directory = IdentityDirectory(data / "maintenance.sqlite3")
    allowed = set(
        directory.allowed_documents(settings["external_user_id"], platform="web")
    )
    from maintidoc.store import Store

    store = Store()
    store.initialize()
    matches = [
        row
        for row in store.documents()
        if row["id"] in allowed and row["name"] == args.document
    ]
    if len(matches) != 1:
        raise PermissionError("PDF autorise introuvable ou nom ambigu.")
    document_id = matches[0]["id"]
    print("1/3 - Recherche photo CLIP dans PGVector...", flush=True)
    from maintidoc.models import clip_vector, text_model

    vector = clip_vector(image_path=args.photo)
    rows = store.search(vector, document_id, visual=True, k=3)
    print("Recherche photo : OK, " + str(len(rows)) + " extrait(s).", flush=True)
    print("2/3 - Recherche textuelle dans PGVector...", flush=True)
    vector = text_model().get_query_embedding("architecture et figures du document")
    rows = store.search(vector, document_id, kind="image")
    print("Recherche textuelle : OK, " + str(len(rows)) + " extrait(s).", flush=True)
    print("3/3 - Agent documentaire complet avec la photo...", flush=True)
    from maintidoc.agent import ask

    result = ask(
        "A quelle figure du PDF cette image correspond-elle ? "
        "Cite la page et indique les incertitudes.",
        document_id,
        store,
        photo=args.photo,
    )
    print(
        "Agent termine. Nombre de sources : " + str(len(result["sources"])), flush=True
    )
    print(
        "Trace des outils :",
        json.dumps(result["trace"], ensure_ascii=False),
        flush=True,
    )
    print("Reponse :", result["answer"], flush=True)


if __name__ == "__main__":
    main()
