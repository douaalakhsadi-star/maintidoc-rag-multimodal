"""Ajouter un passage encodeur complet, sans modifier le lot de depart."""

import hashlib
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
DOC = "50dbccbdf5d734c4ffb2d8f3af750f8b05110d2c2cbcb9a76d2c2afa80db2cf8"
source = ROOT / "datasets" / "lot_01_revu_assistant.jsonl"
pdf = ROOT / "data" / DOC / "attention is all you need (2).pdf"
assert hashlib.sha256(pdf.read_bytes()).hexdigest() == DOC, (
    "Le PDF ne correspond pas au document attendu."
)
rows = [
    json.loads(line)
    for line in source.read_text(encoding="utf-8-sig").splitlines()
    if line.strip()
]
assert len(rows) == 60, "Le lot de depart doit contenir 60 exemples."
with pymupdf.open(pdf) as doc:
    a, b = doc[1].get_text(), doc[2].get_text()
a = re.sub(r"\s+", " ", a)
b = re.sub(r"\s+", " ", b)
start = a.index("The encoder is composed of a stack of N = 6 identical layers.")
first = a[start:]
first = re.sub(r"\s+2\s*$", "", first).strip()
assert first.endswith("position-"), "Fin de page inattendue."
start_b = b.index("wise fully connected feed-forward network.")
end_b = start_b + len("wise fully connected feed-forward network.")
passage = first[:-1] + b[start_b:end_b]
assert "two sub-layers" in passage and "multi-head self-attention" in passage.replace(
    "\ufb01", "fi"
)
template = next(r for r in rows if r["query_id"].endswith(":encoder"))
new = {
    k: template[k]
    for k in ("query_id", "query", "document_id", "source", "pipeline_signature")
}
new.update(
    passage_id=DOC + ":supplement_encoder_pages_2_3",
    passage=passage,
    page=2,
    pages=[2, 3],
    kind="text",
    relevance=2,
    verified=True,
    human_verified=None,
    annotation_status="assistant_reviewed",
    reviewed_by="AI assistant",
    candidate_method="manual_supplement",
    annotation_reason="Contient les six couches et les deux sous-couches de chaque couche.",
    review_scope="provided_pdf_extraction",
    assembly_method="Join page 2 encoder paragraph to its page 3 continuation; remove page number and figure caption; normalize whitespace and line-end hyphen.",
    available_in_current_index=False,
)
rows.append(new)
target = ROOT / "datasets" / "lot_02_complete_encodeur.jsonl"
with target.open("x", encoding="utf-8") as stream:
    stream.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
print("Cree :", target)
print("61 exemples. Le lot de 60 exemples est conserve.")
print("Passage ajoute (pages 2 et 3) :", passage)
print("Le passage ajoute est un supplement manuel, absent de l index actuel.")
