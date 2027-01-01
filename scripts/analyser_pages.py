"""Analyse locale des pages PDF sans texte natif."""

import csv
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "corpus"
OUTPUT = ROOT / "data" / "analyse_pages"
INVENTAIRE = CORPUS / "inventaire_maintidoc_30.csv"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    resultats = []
    total_pages = 0

    with INVENTAIRE.open(encoding="utf-8-sig", newline="") as fichier:
        documents = list(csv.DictReader(fichier, delimiter=";"))

    print("===== ANALYSE DES PAGES SANS TEXTE =====")

    for document in documents:
        chemin = (CORPUS / document["Famille"] / document["Fichier"]).resolve()

        if not chemin.is_relative_to(CORPUS.resolve()):
            raise ValueError("Chemin de document invalide")

        with pymupdf.open(chemin) as pdf:
            total_pages += len(pdf)

            for numero, page in enumerate(pdf, start=1):
                texte = page.get_text("text").strip()

                if texte:
                    continue

                images = len(page.get_images(full=True))
                dessins = len(page.get_drawings())

                pix = page.get_pixmap(
                    dpi=72,
                    colorspace=pymupdf.csGRAY,
                    alpha=False,
                )

                pixels = pix.samples

                taux_contenu = sum(pixel < 245 for pixel in pixels) / len(pixels) * 100

                if taux_contenu < 0.05:
                    statut = "Probablement blanche"
                elif images > 0:
                    statut = "Image ou scan a examiner"
                elif dessins > 0:
                    statut = "Schema vectoriel possible"
                else:
                    statut = "Verification manuelle"

                nom_image = f"{chemin.stem}_page_{numero:03d}.png"

                rendu = page.get_pixmap(
                    dpi=120,
                    alpha=False,
                )

                rendu.save(str(OUTPUT / nom_image))

                resultats.append(
                    {
                        "Fichier": chemin.name,
                        "Famille": document["Famille"],
                        "Page": numero,
                        "Images": images,
                        "Dessins": dessins,
                        "Contenu_pourcent": round(taux_contenu, 3),
                        "Statut": statut,
                        "Apercu": nom_image,
                    }
                )

                print(
                    f"{chemin.name} | Page {numero} | {statut} | {taux_contenu:.3f} %"
                )

    rapport = OUTPUT / "rapport_pages.csv"

    with rapport.open("w", encoding="utf-8-sig", newline="") as fichier:
        writer = csv.DictWriter(
            fichier,
            fieldnames=[
                "Fichier",
                "Famille",
                "Page",
                "Images",
                "Dessins",
                "Contenu_pourcent",
                "Statut",
                "Apercu",
            ],
            delimiter=";",
        )

        writer.writeheader()
        writer.writerows(resultats)

    print("\n========== BILAN ==========")
    print("Documents :", len(documents))
    print("Pages analysees :", total_pages)
    print("Pages sans texte :", len(resultats))

    for statut in sorted({r["Statut"] for r in resultats}):
        nombre = sum(r["Statut"] == statut for r in resultats)
        print(f"{statut} : {nombre}")

    print("Rapport :", rapport)
    print("Apercus :", OUTPUT)


if __name__ == "__main__":
    main()
