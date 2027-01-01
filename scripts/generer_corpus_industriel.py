"""Génération du corpus industriel synthétique MaintiDoc."""

import csv
import hashlib
from pathlib import Path

import pymupdf


def texte(page, x, y, contenu):
    page.insert_text((x, y), contenu, fontsize=12)


def generer():
    racine = Path("data/corpus_demo")
    lignes = []

    for famille, prefixe in [
        ("pompes", "PX"),
        ("moteurs", "MX"),
    ]:
        dossier = racine / famille
        dossier.mkdir(parents=True, exist_ok=True)

        for i in range(1, 16):
            modele = f"{prefixe}-{100 + i}"
            fichier = dossier / f"{modele}.pdf"

            pompe = famille == "pompes"
            piece = "Turbine" if pompe else "Rotor"

            valeurs = [
                ("Modele", modele),
                (
                    "Puissance fictive",
                    f"{2 * i + int(pompe)} kW",
                ),
                (
                    "Debit" if pompe else "Vitesse",
                    (f"{12 * i} m3/h" if pompe else f"{900 + 60 * i} tr/min"),
                ),
                (
                    "Reference roulement",
                    f"RB-{prefixe}-{500 + i}",
                ),
            ]

            with pymupdf.open() as pdf:
                for numero in range(1, 4):
                    page = pdf.new_page()

                    texte(
                        page,
                        45,
                        45,
                        f"MaintiDoc | {famille} | {modele} | Page {numero}",
                    )

                    texte(
                        page,
                        45,
                        75,
                        "Simulation uniquement - aucune utilisation technique reelle.",
                    )

                    # PAGE 1 : caractéristiques techniques
                    if numero == 1:
                        texte(page, 45, 120, "FICHE TECHNIQUE")

                        for j, (nom, valeur) in enumerate(valeurs):
                            y = 145 + 40 * j

                            page.draw_rect((45, y, 525, y + 40))

                            page.draw_line(
                                (280, y),
                                (280, y + 40),
                            )

                            texte(page, 55, y + 25, nom)
                            texte(page, 290, y + 25, valeur)

                    # PAGE 2 : schéma vectoriel
                    elif numero == 2:
                        texte(
                            page,
                            45,
                            120,
                            "SCHEMA SIMPLIFIE",
                        )

                        page.draw_rect((80, 170, 490, 360))

                        page.draw_circle(
                            (180, 255),
                            55,
                        )

                        page.draw_line(
                            (235, 255),
                            (440, 255),
                            width=6,
                        )

                        texte(page, 155, 260, piece)
                        texte(page, 315, 235, "Arbre")

                        texte(
                            page,
                            45,
                            410,
                            f"Figure 1 - {piece} et arbre du modele {modele}.",
                        )

                    # PAGE 3 : historique et anomalies
                    else:
                        texte(
                            page,
                            45,
                            120,
                            "HISTORIQUE SIMULE",
                        )

                        texte(
                            page,
                            45,
                            160,
                            f"Ticket TK-{modele} - anomalie signalee au compteur {130 * i} h.",
                        )

                        texte(
                            page,
                            45,
                            200,
                            f"Code E{100 + i} - "
                            + ("debit faible" if pompe else "vibration elevee"),
                        )

                        texte(
                            page,
                            45,
                            240,
                            f"Code E{200 + i} - "
                            + ("pression basse" if pompe else "temperature elevee"),
                        )

                        texte(
                            page,
                            45,
                            280,
                            "Statut du ticket - en attente de validation humaine.",
                        )

                data = pdf.tobytes(no_new_id=True)

            if fichier.exists() and fichier.read_bytes() != data:
                raise ValueError(f"Fichier existant different : {fichier}")

            fichier.write_bytes(data)

            digest = hashlib.sha256(data).hexdigest()

            lignes.append(
                [
                    famille,
                    modele,
                    fichier.name,
                    3,
                    len(data),
                    digest,
                    "synthetique",
                ]
            )

            print(f"PDF genere : {fichier.name}")

    inventaire = racine / "inventaire.csv"

    with inventaire.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as fichier_csv:
        writer = csv.writer(
            fichier_csv,
            delimiter=";",
        )

        writer.writerow(
            [
                "Famille",
                "Modele",
                "Fichier",
                "Pages",
                "Octets",
                "SHA256",
                "Origine",
            ]
        )

        writer.writerows(lignes)

    print("\n========== BILAN ==========")
    print("Documents generes :", len(lignes))
    print("Pompes : 15")
    print("Moteurs : 15")
    print("Pages :", len(lignes) * 3)
    print("Tableaux :", len(lignes))
    print("Schemas :", len(lignes))
    print("Inventaire :", inventaire)
    print("Generation terminee avec succes.")


if __name__ == "__main__":
    generer()
