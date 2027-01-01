"""Extraction physique indépendante des modèles : texte, tableaux, vues visuelles."""

import hashlib
import json
import re
from pathlib import Path

import pymupdf


def markdown_table(rows):
    rows = [
        [str(c or "").replace("\n", " ").replace("|", "\\|") for c in r] for r in rows
    ]

    if not rows:
        return ""

    width = max(map(len, rows))
    rows = [r + [""] * (width - len(r)) for r in rows]

    line = lambda r: "| " + " | ".join(r) + " |"

    return "\n".join(
        [line(rows[0]), line(["---"] * width)] + [line(r) for r in rows[1:]]
    )


def extract_pdf(path: Path, output: Path):
    """Extraction du contenu avec analyse visuelle sélective."""

    output.mkdir(parents=True, exist_ok=True)

    records, warnings = [], []

    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    with pymupdf.open(path) as pdf:
        if pdf.needs_pass or not 0 < len(pdf) <= 100:
            raise ValueError(
                "PDF chiffré, vide ou supérieur à 100 pages : non pris en charge."
            )

        for number, page in enumerate(pdf, 1):
            common = {
                "document_id": digest,
                "source": path.name,
                "page": number,
            }

            # 1. Extraction du texte natif.
            text = page.get_text("text", sort=True).strip()

            if text:
                records.append(dict(common, kind="text", text=text))
            else:
                warnings.append(
                    f"Page {number} sans texte natif : "
                    "description visuelle uniquement (pas d’OCR)."
                )

            # 2. Extraction des tableaux.
            captions = list(
                re.finditer(
                    r"(?m)^(?:Table|Tableau)\s+\d+\s*[:.]",
                    text,
                )
            )

            tables = page.find_tables().tables if not captions else []

            for index, table in enumerate(tables):
                if table.row_count >= 2 and table.col_count >= 2:
                    records.append(
                        dict(
                            common,
                            kind="table",
                            text=markdown_table(table.extract()),
                            bbox=list(table.bbox),
                            strategy="lines",
                            table_index=index,
                        )
                    )

            # 3. Extraction des tableaux identifiés par leur légende.
            for index, match in enumerate(captions):
                end = (
                    captions[index + 1].start()
                    if index + 1 < len(captions)
                    else len(text)
                )

                section = text[match.start() : end]

                boundary = re.search(
                    r"(?m)^\d+(?:\.\d+)*\s+[A-Z][A-Za-z ]{3,}",
                    section,
                )

                last_page = number

                if boundary:
                    section = section[: boundary.start()]

                elif number < len(pdf):
                    continuation = pdf[number].get_text("text", sort=True).strip()

                    next_heading = re.search(
                        r"(?m)^\d+(?:\.\d+)*\s+[A-Z][A-Za-z ]{3,}",
                        continuation,
                    )

                    if next_heading:
                        continuation = continuation[: next_heading.start()]

                    section += "\n[Suite sur la page suivante]\n" + continuation

                    last_page = number + 1

                records.append(
                    dict(
                        common,
                        kind="table",
                        text=section.strip(),
                        strategy="caption_region",
                        structure_reliable=False,
                        page_end=last_page,
                        table_index=index,
                    )
                )

                warnings.append(
                    f"Page {number} : zone de tableau conservée "
                    "en texte natif ; colonnes non reconstruites. "
                    "Vérifier la vue de page."
                )

            # 4. Détection du contenu visuel.
            has_raster = bool(page.get_image_info())

            has_drawings = bool(page.get_drawings())

            has_figure = bool(
                re.search(
                    r"\b(?:figure|fig\.|schema|schéma|diagramme)\s*\d+",
                    text,
                    re.IGNORECASE,
                )
            )

            # Analyse visuelle uniquement si nécessaire.
            needs_visual = (
                not text
                or has_raster
                or has_drawings
                or has_figure
                or bool(captions)
                or bool(tables)
            )

            # 5. Génération sélective des vues de page.
            if needs_visual:
                image = output / f"page-{number:03d}.png"

                page.get_pixmap(
                    dpi=110,
                    alpha=False,
                ).save(str(image))

                records.append(
                    dict(
                        common,
                        kind="image",
                        text="",
                        image_path=str(image.resolve()),
                        image_type="page_render",
                    )
                )

            # 6. Extraction des images raster originales.
            for index, info in enumerate(page.get_images(full=True)):
                pix = pymupdf.Pixmap(pdf, info[0])

                if pix.width < 64 or pix.height < 64:
                    continue

                if pix.n != 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)

                asset = output / f"page-{number:03d}-image-{index:02d}.png"

                pix.save(str(asset))

                records.append(
                    dict(
                        common,
                        kind="image",
                        text="",
                        image_path=str(asset.resolve()),
                        image_type="embedded",
                    )
                )

    # 7. Enregistrement du manifeste d'extraction.
    manifest = {
        "document_id": digest,
        "records": records,
        "warnings": warnings,
    }

    (output / "extraction.json").write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return manifest
