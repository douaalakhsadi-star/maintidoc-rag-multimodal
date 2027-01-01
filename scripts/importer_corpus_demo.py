"""Import automatique du corpus synthétique dans MaintiDoc."""

import argparse
import csv
import hashlib
import os
from pathlib import Path

from scripts.corpus import importer

ROOT = Path("/app/data/corpus_demo")


def verifier_corpus():
    inventaire = ROOT / "inventaire.csv"

    if not inventaire.is_file():
        raise FileNotFoundError(f"Inventaire introuvable : {inventaire}")

    fichiers = {}

    with inventaire.open(
        encoding="utf-8-sig",
        newline="",
    ) as fichier:
        lignes = list(csv.DictReader(fichier, delimiter=";"))

    for ligne in lignes:
        if ligne["Origine"] != "synthetique":
            raise ValueError("Origine non autorisee")

        if ligne["Famille"] not in {"pompes", "moteurs"}:
            raise ValueError("Famille incorrecte")

        chemin = (ROOT / ligne["Famille"] / ligne["Fichier"]).resolve()

        if (
            not chemin.is_relative_to(ROOT.resolve())
            or chemin.suffix.lower() != ".pdf"
            or chemin.name != ligne["Fichier"]
        ):
            raise ValueError("Chemin PDF incorrect")

        if not chemin.is_file():
            raise FileNotFoundError(chemin)

        data = chemin.read_bytes()
        digest = hashlib.sha256(data).hexdigest()

        if digest != ligne["SHA256"]:
            raise ValueError(f"PDF modifie : {chemin.name}")

        if digest in fichiers:
            raise ValueError(f"Doublon : {chemin.name}")

        fichiers[digest] = chemin

    if len(fichiers) != 30:
        raise ValueError(f"30 PDF attendus, {len(fichiers)} trouves")

    return fichiers


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--check",
        action="store_true",
    )

    args = parser.parse_args()

    if not 1 <= args.limit <= 30:
        parser.error("Limite comprise entre 1 et 30")

    print("===== IMPORT CORPUS SYNTHETIQUE =====")

    fichiers = verifier_corpus()

    print("Documents verifies :", len(fichiers))
    print("Integrite SHA256 : OK")
    print("Doublons : 0")

    if args.check:
        print("Verification terminee sans import.")
        return

    if os.getenv("MAINTIDOC_INDEX") != "qdrant":
        raise SystemExit("Qdrant doit etre active.")

    print("Backend : Qdrant")
    print("Limite :", args.limit)
    print("Debut de l'indexation...", flush=True)

    importer(fichiers, args.limit)

    print("Traitement termine.")


if __name__ == "__main__":
    main()
