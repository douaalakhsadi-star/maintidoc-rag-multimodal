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
    """Les vues de page conservent aussi les diagrammes vectoriels non embarqués."""
    output.mkdir(parents=True, exist_ok=True)
    records, warnings = [], []
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with pymupdf.open(path) as pdf:
        if pdf.needs_pass or not 0 < len(pdf) <= 100:
            raise ValueError(
                "PDF chiffré, vide ou supérieur à 100 pages : non pris en charge."
            )
        for number, page in enumerate(pdf, 1):
            common = {"document_id": digest, "source": path.name, "page": number}
            text = page.get_text("text", sort=True).strip()
            if text:
                records.append(dict(common, kind="text", text=text))
            else:
                warnings.append(
                    f"Page {number} sans texte natif : description visuelle uniquement (pas d’OCR)."
                )
            # Extraction des tableaux à bordures ; repli géométrique pour les tableaux sans bordure.
            # Les PDF réédités peuvent aplatir les tableaux en paragraphes. La stratégie
            # géométrique "text" découperait alors artificiellement les mots en colonnes.
            captions = list(re.finditer(r"(?m)^(?:Table|Tableau)\s+\d+\s*[:.]", text))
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
            for index, match in enumerate(captions):
                end = (
                    captions[index + 1].start()
                    if index + 1 < len(captions)
                    else len(text)
                )
                section = text[match.start() : end]
                boundary = re.search(
                    r"(?m)^\d+(?:\.\d+)*\s+[A-Z][A-Za-z ]{3,}", section
                )
                last_page = number
                if boundary:
                    section = section[: boundary.start()]
                elif number < len(pdf):
                    # Une légende peut être en bas de page et les lignes sur la suivante.
                    continuation = pdf[number].get_text("text", sort=True).strip()
                    next_heading = re.search(
                        r"(?m)^\d+(?:\.\d+)*\s+[A-Z][A-Za-z ]{3,}", continuation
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
                    f"Page {number} : zone de tableau conservée en texte natif ; colonnes non reconstruites. Vérifier la vue de page."
                )
            # Une vue de chaque page : essentielle pour les figures vectorielles de l'article.
            image = output / f"page-{number:03d}.png"
            page.get_pixmap(dpi=110, alpha=False).save(str(image))
            records.append(
                dict(
                    common,
                    kind="image",
                    text="",
                    image_path=str(image.resolve()),
                    image_type="page_render",
                )
            )
            # Extraire également les images raster originales, lorsqu'elles existent.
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
    manifest = {"document_id": digest, "records": records, "warnings": warnings}
    (output / "extraction.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
