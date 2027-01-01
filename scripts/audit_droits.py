"""Audit des mentions de droits du corpus industriel MaintiDoc."""

import csv
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "corpus"

INVENTORY = CORPUS / "inventaire_maintidoc_30.csv"
OUTPUT = CORPUS / "audit_droits.csv"

PATTERN = re.compile(
    r"reproduction|copyright|droits réservés|"
    r"autorisation écrite|propriété intellectuelle|"
    r"creative commons|licence ouverte|"
    r"extraction de données|tous droits|"
    r"diffusion interdite|copie interdite|©",
    re.IGNORECASE,
)


def main():
    results = []
    detected = 0
    total_pages = 0
    pages_without_text = 0

    with INVENTORY.open(
        encoding="utf-8-sig",
        newline="",
    ) as file:
        documents = list(csv.DictReader(file, delimiter=";"))

    for doc in documents:
        path = CORPUS / doc["Famille"] / doc["Fichier"]

        mentions = []
        empty_pages = []

        with pymupdf.open(path) as pdf:
            total_pages += len(pdf)

            for number, page in enumerate(pdf, 1):
                text = page.get_text("text").strip()

                if not text:
                    empty_pages.append(number)
                    pages_without_text += 1
                    continue

                text = " ".join(text.split())

                for match in PATTERN.finditer(text):
                    start = max(0, match.start() - 80)
                    end = min(len(text), match.end() + 120)

                    excerpt = text[start:end]

                    mentions.append(f"Page {number} - {excerpt}")

        if mentions:
            detected += 1
            status = "Mention detectee"
        else:
            status = "Aucune mention detectee"

        results.append(
            {
                "Famille": doc["Famille"],
                "Modele": doc["Modele"],
                "Fichier": doc["Fichier"],
                "Source": doc["Source"],
                "SHA256": doc["SHA256"],
                "Pages": doc["Pages"],
                "Statut": status,
                "Pages_sans_texte": str(empty_pages),
                "Mentions": " | ".join(mentions),
                "Decision": "A verifier",
            }
        )

        print(f"{doc['Fichier']} : {status}")

    with OUTPUT.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "Famille",
                "Modele",
                "Fichier",
                "Source",
                "SHA256",
                "Pages",
                "Statut",
                "Pages_sans_texte",
                "Mentions",
                "Decision",
            ],
            delimiter=";",
        )

        writer.writeheader()
        writer.writerows(results)

    print("\n========== BILAN ==========")
    print("Documents analyses :", len(results))
    print("Pages analysees :", total_pages)
    print("Avec mentions :", detected)
    print("Sans mention :", len(results) - detected)
    print("Pages sans texte :", pages_without_text)
    print("Rapport :", OUTPUT)


if __name__ == "__main__":
    main()
