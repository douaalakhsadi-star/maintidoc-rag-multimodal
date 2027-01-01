"""Creation d'un document industriel fictif pour les tests."""

from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "tests" / "maintenance_fictive.pdf"

PAGES = [
    (
        "MAINTIDOC - DOCUMENT DE TEST",
        (
            "Notice fictive du moteur MX-150.\n\n"
            "Ce document est uniquement destine aux tests logiciels.\n"
            "Il ne constitue pas une notice de maintenance reelle.\n\n"
            "Puissance nominale : 15 kW.\n"
            "Reference du moteur : MX-150.\n"
            "Code documentaire : MD-TEST-2027."
        ),
    ),
    (
        "CONTROLE PERIODIQUE",
        (
            "Dans ce scenario fictif, le controle est programme "
            "toutes les 250 heures.\n\n"
            "Le controle porte sur les vibrations, le bruit "
            "et la temperature du moteur.\n\n"
            "Le code de controle est CT-250."
        ),
    ),
    (
        "ROULEMENTS",
        (
            "La reference fictive du roulement est RB-6205-MD.\n\n"
            "Le remplacement doit etre confie a un technicien "
            "habilite suivant la notice officielle du fabricant.\n\n"
            "Le ticket de maintenance associe porte le code RB-07."
        ),
    ),
    (
        "DIAGNOSTIC",
        (
            "Le code fictif E17 correspond a une anomalie "
            "de temperature.\n\n"
            "Le code fictif E24 correspond a une anomalie "
            "de vibration.\n\n"
            "Toute intervention necessite une validation humaine."
        ),
    ),
]


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with pymupdf.open() as document:
        for title, content in PAGES:
            page = document.new_page()

            page.insert_text(
                (50, 60),
                title,
                fontsize=18,
            )

            page.insert_textbox(
                pymupdf.Rect(50, 100, 545, 780),
                content,
                fontsize=12,
                lineheight=1.5,
            )

        document.save(OUTPUT)

    print("PDF cree :", OUTPUT)
    print("Nombre de pages :", len(PAGES))


if __name__ == "__main__":
    main()
