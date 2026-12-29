"""Fine-tuning partiel sur CPU et evaluation d'un petit lot de reranking.

Depuis le dossier contenant pyproject.toml :
    uv run python entrainer_reranker_cpu.py
Verification sans telechargement :
    uv run python entrainer_reranker_cpu.py --self-test
"""

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import random
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION = "d4be7629a38de7d68378c2f0de8d7ddd8cd756dd"


def groups(rows):
    result = defaultdict(list)
    for row in rows:
        result[row["query_id"]].append(row)
    return result


def normalize(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def read(path):
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if not rows:
        raise ValueError(f"Fichier vide : {path}")
    seen = set()
    for row in rows:
        for field in ("query_id", "query", "passage_id", "passage"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"Champ absent ou vide : {field}")
        if type(row.get("relevance")) is not int or row["relevance"] not in (0, 1, 2):
            raise ValueError("Les scores doivent etre des entiers 0, 1 ou 2.")
        if row.get("annotation_status") != "assistant_reviewed":
            raise ValueError("Exemple sans statut de relecture attendu.")
        key = row["query_id"], row["passage_id"]
        if key in seen:
            raise ValueError("Paire question-passage dupliquee.")
        seen.add(key)
    for records in groups(rows).values():
        if len({r["query"] for r in records}) != 1:
            raise ValueError("Textes de question incoherents pour un meme identifiant.")
        if not any(r["relevance"] == 2 for r in records):
            raise ValueError("Question sans passage de score 2.")
        if not any(r["relevance"] == 0 for r in records):
            raise ValueError("Question sans exemple negatif de score 0.")
    return rows


def ranking_metrics(labels, scores, k=5):
    # Les egalites de score sont departagees par l'ordre initial du lot.
    order = sorted(range(len(labels)), key=lambda i: (-scores[i], i))

    def dcg(values):
        return sum((2**y - 1) / math.log2(i + 2) for i, y in enumerate(values[:k]))

    ideal = dcg(sorted(labels, reverse=True))
    ndcg = dcg([labels[i] for i in order]) / ideal if ideal else 0.0
    # MRR strict : seul le score 2 est une reponse suffisante.
    rr = next(
        (1.0 / rank for rank, i in enumerate(order[:k], 1) if labels[i] == 2), 0.0
    )
    return {"ndcg_at_5": ndcg, "mrr_at_5_label_2": rr}


def self_test():
    assert ranking_metrics([0, 2, 1], [0, 2, 1]) == {
        "ndcg_at_5": 1.0,
        "mrr_at_5_label_2": 1.0,
    }
    bad = ranking_metrics([2, 0, 0], [0, 2, 1])
    assert math.isclose(bad["mrr_at_5_label_2"], 1 / 3)
    assert bad["ndcg_at_5"] < 1
    assert normalize("a\n b") == "a b"
    print("Verification des metriques : OK. Aucun modele telecharge.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--output", default="artifacts/reranker_cpu_pilote")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if args.epochs < 1:
        raise ValueError("Le nombre d epoques doit etre positif.")
    root = Path(__file__).resolve().parents[2]
    train_path = root / "datasets/split_pilote/train_final.jsonl"
    eval_path = root / "datasets/split_pilote/evaluation.jsonl"
    train, evaluation = read(train_path), read(eval_path)
    if set(groups(train)) & set(groups(evaluation)):
        raise ValueError("Questions partagees entre entrainement et evaluation.")
    if {r["passage_id"] for r in train} & {r["passage_id"] for r in evaluation}:
        raise ValueError("Identifiants de passages partages entre les deux lots.")
    if {normalize(r["passage"]) for r in train} & {
        normalize(r["passage"]) for r in evaluation
    }:
        raise ValueError("Textes de passages identiques entre les deux lots.")
    output = root / args.output
    if output.exists():
        raise FileExistsError(
            f"Le dossier existe deja : {output}. Utiliser --output avec un nouveau nom."
        )
    print(
        f"Donnees : {len(train)} exemples / {len(groups(train))} questions pour entrainer ; "
        f"{len(evaluation)} exemples / {len(groups(evaluation))} questions pour evaluer.",
        flush=True,
    )
    print(
        "Premier lancement : telechargement du modele public depuis Hugging Face.",
        flush=True,
    )
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    random.seed(42)
    torch.manual_seed(42)
    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL, revision=REVISION, trust_remote_code=False
    )
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL, revision=REVISION, trust_remote_code=False, use_safetensors=True
    ).to("cpu")
    if model.config.num_labels != 1:
        raise ValueError("Un modele de reranking a un seul score est attendu.")
    # Limiter la memoire du CPU : adapter uniquement les deux dernieres couches et la tete.
    for parameter in model.parameters():
        parameter.requires_grad = False
    for layer in model.base_model.encoder.layer[-2:]:
        for parameter in layer.parameters():
            parameter.requires_grad = True
    for parameter in model.classifier.parameters():
        parameter.requires_grad = True
    print(
        "Mode CPU : adaptation des deux dernieres couches et de la tete de classement.",
        flush=True,
    )

    def encode(records):
        return tokenizer(
            [r["query"] for r in records],
            [r["passage"] for r in records],
            padding=True,
            truncation=True,
            max_length=256,
            return_tensors="pt",
        )

    def evaluate():
        model.eval()
        per_query = []
        with torch.no_grad():
            for qid, records in sorted(groups(evaluation).items()):
                scores = []
                for start in range(0, len(records), 2):
                    scores.extend(
                        model(**encode(records[start : start + 2]))
                        .logits.reshape(-1)
                        .tolist()
                    )
                metrics = ranking_metrics([r["relevance"] for r in records], scores)
                per_query.append(
                    {
                        "query_id": qid,
                        "query": records[0]["query"],
                        **metrics,
                        "candidates": [
                            {
                                "passage_id": r["passage_id"],
                                "label": r["relevance"],
                                "score": s,
                                "manual_supplement": r.get("available_in_current_index")
                                is False,
                            }
                            for r, s in zip(records, scores)
                        ],
                    }
                )
        return {
            "mean": {
                key: sum(r[key] for r in per_query) / len(per_query)
                for key in ("ndcg_at_5", "mrr_at_5_label_2")
            },
            "per_query": per_query,
        }

    output.mkdir(parents=True, exist_ok=False)
    print("Evaluation du modele avant adaptation...", flush=True)
    before = evaluate()
    (output / "avant.json").write_text(
        json.dumps(before, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Avant :", before["mean"], flush=True)
    pairs = [
        (a, b)
        for records in groups(train).values()
        for a in records
        for b in records
        if a["relevance"] > b["relevance"]
    ]
    if not pairs:
        raise ValueError("Aucune paire de preference pour entrainer.")
    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad], lr=1e-5
    )
    losses = []
    for epoch in range(args.epochs):
        model.train()
        random.shuffle(pairs)
        total = 0.0
        for step, (positive, negative) in enumerate(pairs, 1):
            optimizer.zero_grad(set_to_none=True)
            scores = model(**encode([positive, negative])).logits.reshape(-1)
            loss = torch.nn.functional.softplus(scores[1] - scores[0])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                [p for p in model.parameters() if p.requires_grad], 1.0
            )
            optimizer.step()
            total += loss.item()
            if step == 1 or step % 10 == 0 or step == len(pairs):
                print(
                    f"Epoque {epoch + 1}/{args.epochs} ; paire {step}/{len(pairs)} ; perte {loss.item():.4f}",
                    flush=True,
                )
        losses.append(total / len(pairs))
    print("Evaluation apres adaptation...", flush=True)
    after = evaluate()
    model.save_pretrained(output / "model", safe_serialization=True)
    tokenizer.save_pretrained(output / "model")
    report = {
        "base_model": MODEL,
        "revision": REVISION,
        "seed": 42,
        "epochs": args.epochs,
        "device": "cpu",
        "trainable_layers": "last 2 encoder layers and classifier",
        "max_length": 256,
        "learning_rate": 1e-5,
        "loss": "pairwise softplus(negative_score - positive_score)",
        "training_pairs": len(pairs),
        "train_examples": len(train),
        "eval_examples": len(evaluation),
        "train_queries": len(groups(train)),
        "eval_queries": len(groups(evaluation)),
        "epoch_losses": losses,
        "before": before,
        "after": after,
        "versions": {
            p: importlib.metadata.version(p)
            for p in ("torch", "transformers", "sentence-transformers")
        },
        "data_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (train_path, eval_path)
        },
        "limitations": [
            "Assistant-reviewed labels; not independent human validation.",
            "Tiny single-document pilot; two evaluation queries do not establish generalization.",
            "Fixed candidate reranking includes manual supplements absent from the current index.",
            "No identical passages across splits; overlapping fragments may still exist.",
            "Final epoch used without selecting a checkpoint on the evaluation set.",
            "Training success does not imply improved metrics; no RAG integration performed.",
        ],
    }
    (output / "rapport.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "apres.json").write_text(
        json.dumps(after, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Avant :", before["mean"], flush=True)
    print("Apres :", after["mean"], flush=True)
    print("Modele et rapport sauvegardes dans :", output, flush=True)
    print("Essai termine. Le modele du RAG existant n a pas ete remplace.", flush=True)


if __name__ == "__main__":
    main()
