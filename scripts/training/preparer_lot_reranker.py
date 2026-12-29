"""Créer un petit lot d'annotation depuis PGVector, sans inférence ni entraînement.

Depuis la racine : uv run python -m scripts.training.preparer_lot_reranker
Les candidats sont non annotés : relevance=null et verified=false.
"""

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

QUESTIONS = [
    (
        "figure1",
        "Que représente la figure 1 ?",
        "figure 1 transformer model architecture",
    ),
    (
        "bleu_big",
        "Quels scores BLEU le Transformer big obtient-il pour EN-DE et EN-FR ?",
        "transformer big BLEU EN-DE EN-FR",
    ),
    (
        "residual",
        "Comment les connexions résiduelles et la normalisation sont-elles appliquées ?",
        "residual connection layer normalization LayerNorm",
    ),
    (
        "heads",
        "Comment fonctionne l’attention multi-têtes ?",
        "multi-head attention heads concatenated projected",
    ),
    (
        "positions",
        "Comment le modèle représente-t-il la position des tokens ?",
        "positional encoding sine cosine position",
    ),
    (
        "encoder",
        "Combien de couches composent l’encodeur et quelles sont ses sous-couches ?",
        "encoder stack N 6 identical layers sub-layers",
    ),
    (
        "decoder",
        "Pourquoi le décodeur utilise-t-il un masquage de l’attention ?",
        "decoder masking subsequent positions auto-regressive",
    ),
    (
        "scaling",
        "Pourquoi les scores d’attention sont-ils divisés par la racine de dk ?",
        "scaled dot-product square root dk gradients softmax",
    ),
    (
        "dropout",
        "Où le dropout est-il appliqué dans le modèle ?",
        "dropout residual embeddings positional encodings",
    ),
    (
        "smoothing",
        "Quelle valeur de label smoothing est utilisée et quel effet est décrit ?",
        "label smoothing 0.1 perplexity accuracy BLEU",
    ),
]


def tokens(text):
    return set(re.findall(r"\w+", text.lower()))


def make_candidates(rows, document, signature):
    """Sélection lexicale de candidats, pas de labels automatiques de pertinence."""
    passages = {}
    for row in rows:
        content = row["content"].strip()
        if len(content) < 50:
            continue
        meta = row["metadata"]
        identity = (meta.get("page"), content)
        passages.setdefault(identity, row)
    passages = list(passages.values())
    if len(passages) < 6:
        raise ValueError("Au moins six passages textuels distincts sont nécessaires.")
    corpus_tokens = [tokens(r["content"]) for r in passages]
    digest = hashlib.sha256(document["id"].encode()).hexdigest()[:12]
    output = []
    for slug, question, keywords in QUESTIONS:
        query_tokens = tokens(keywords)
        scores = [len(query_tokens & words) for words in corpus_tokens]
        ranked = sorted(
            range(len(passages)), key=lambda i: (-scores[i], str(passages[i]["id"]))
        )
        chosen = ranked[:4]
        remaining = [i for i in range(len(passages)) if i not in chosen]
        # Les passages aléatoires peuvent être pertinents : leur label reste inconnu.
        rng = random.Random(f"{document['id']}:{slug}")
        chosen += rng.sample(remaining, min(2, len(remaining)))
        for index in chosen:
            row = passages[index]
            meta = row["metadata"]
            output.append(
                {
                    "query_id": f"{digest}:{slug}",
                    "query": question,
                    "passage_id": row["id"],
                    "passage": row["content"],
                    "document_id": document["id"],
                    "source": document["name"],
                    "page": meta["page"],
                    "kind": meta["kind"],
                    "relevance": None,
                    "verified": False,
                    "candidate_method": "lexical" if index in ranked[:4] else "random",
                    "pipeline_signature": signature,
                }
            )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--document-id",
        help="Identité exacte du PDF, facultative si un seul PDF complet est indexé",
    )
    parser.add_argument(
        "--out", type=Path, default=Path("datasets/lot_01_a_annoter.jsonl")
    )
    args = parser.parse_args()
    from maintidoc.store import Store

    store = Store()
    documents = store.documents()
    if args.document_id:
        documents = [d for d in documents if d["id"] == args.document_id]
    else:
        documents = [d for d in documents if d["stats"].get("pages", 0) > 2]
    if len(documents) != 1:
        print("Choisir un seul document complet avec --document-id :")
        for d in documents:
            print(d["name"], d["stats"].get("pages"), "pages", d["id"])
        raise SystemExit("Aucun document unique sélectionné ; aucun fichier écrit.")
    document = documents[0]
    with store.connect() as connection:
        rows = connection.execute(
            """SELECT id,content,metadata FROM chunks
            WHERE document_id=%s AND metadata->>'kind' IN ('text','table')
            ORDER BY id""",
            (document["id"],),
        ).fetchall()
    examples = make_candidates(rows, document, document["signature"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Refuser d'écraser des annotations humaines d'une exécution antérieure.
    with args.out.open("x", encoding="utf-8") as stream:
        for example in examples:
            stream.write(json.dumps(example, ensure_ascii=False) + "\n")
    print("Document :", document["name"])
    print("Questions :", len(QUESTIONS))
    print("Paires candidates :", len(examples))
    print("Exemples vérifiés : 0 (annotation humaine nécessaire)")
    print("Fichier :", args.out.resolve())
    print("Ne pas entraîner ni mesurer nDCG/MRR avec ces labels encore absents.")


if __name__ == "__main__":
    main()
