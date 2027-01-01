"""Comparaison des trois configurations du RAG MaintiDoc."""

import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

from maintidoc.reranker import load_reranker, score_passages

ROOT = Path(__file__).resolve().parents[2]

DATASET = ROOT / "data" / "travail_reranker" / "demo" / "verifies.jsonl"

MODEL_PATH = ROOT / "artifacts" / "reranker_cpu_pilote" / "model"

OUTPUT = ROOT / "artifacts" / "evaluation_demo.json"


def load_dataset():
    groups = defaultdict(list)
    seen = set()

    with DATASET.open(encoding="utf-8-sig") as file:
        for line in file:
            if not line.strip():
                continue

            row = json.loads(line)

            if row.get("verified") is not True:
                raise ValueError("Exemple non verifie.")

            if type(row["relevance"]) is not int or row["relevance"] not in (0, 1, 2):
                raise ValueError("Annotation invalide.")

            key = (
                row["query_id"],
                row["passage_id"],
            )

            if key in seen:
                raise ValueError("Paire dupliquee.")

            seen.add(key)

            groups[row["query_id"]].append(row)

    if not groups:
        raise ValueError("Dataset vide.")

    for rows in groups.values():
        rows.sort(key=lambda row: row["retrieval_rank"])

    return groups


def dcg(labels, k=5):
    return sum(
        (2**label - 1) / math.log2(index + 2) for index, label in enumerate(labels[:k])
    )


def calculate_metrics(labels, scores):
    if len(labels) != len(scores):
        raise ValueError("Nombre de scores incorrect.")

    if not all(math.isfinite(s) for s in scores):
        raise ValueError("Score invalide.")

    order = sorted(
        range(len(scores)),
        key=lambda i: -scores[i],
    )

    ranked_labels = [labels[i] for i in order]

    ideal_labels = sorted(
        labels,
        reverse=True,
    )

    ideal_dcg = dcg(ideal_labels, 5)

    ndcg = dcg(ranked_labels, 5) / ideal_dcg if ideal_dcg else 0.0

    reciprocal_rank = 0.0

    for rank, label in enumerate(
        ranked_labels[:10],
        1,
    ):
        if label == 2:
            reciprocal_rank = 1.0 / rank
            break

    hit_at_1 = int(ranked_labels[0] == 2)

    return {
        "ndcg_at_5": ndcg,
        "mrr_at_10": reciprocal_rank,
        "hit_at_1": hit_at_1,
        "ranked_labels": ranked_labels,
    }


def evaluate(groups, mode):
    print("\n" + "=" * 60)
    print("MODE :", mode.upper())
    print("=" * 60)

    model_path = str(MODEL_PATH) if mode == "finetuned" else None

    # Chargement avant la mesure du reclassement.
    if mode != "off":
        load_reranker(mode, model_path)

    results = []

    for query_id, rows in groups.items():
        query = rows[0]["query"]

        labels = [row["relevance"] for row in rows]

        start = perf_counter()

        if mode == "off":
            scores = [row["retrieval_score"] for row in rows]

        else:
            passages = [
                {
                    "content": row["passage"],
                }
                for row in rows
            ]

            scores = score_passages(
                query,
                passages,
                mode,
                model_path,
            )

        elapsed = perf_counter() - start

        metrics = calculate_metrics(
            labels,
            scores,
        )

        results.append(
            {
                "query_id": query_id,
                "query": query,
                "candidates": len(rows),
                "time_seconds": elapsed,
                "scores": scores,
                **metrics,
            }
        )

        print("\nQuestion :", query)

        print(
            "nDCG@5 :",
            round(metrics["ndcg_at_5"], 4),
        )

        print(
            "RR@10 :",
            round(metrics["mrr_at_10"], 4),
        )

    summary = {
        "ndcg_at_5": mean(r["ndcg_at_5"] for r in results),
        "mrr_at_10": mean(r["mrr_at_10"] for r in results),
        "hit_at_1_percent": 100 * mean(r["hit_at_1"] for r in results),
        "mean_time_seconds": mean(r["time_seconds"] for r in results),
    }

    return {
        "summary": summary,
        "details": results,
    }


def main():
    groups = load_dataset()

    print("===== EVALUATION MAINTIDOC =====")
    print("Questions :", len(groups))
    print(
        "Paires :",
        sum(len(rows) for rows in groups.values()),
    )

    report = {}

    for mode in ("off", "base", "finetuned"):
        report[mode] = evaluate(
            groups,
            mode,
        )

    print("\n========== COMPARAISON FINALE ==========")

    for mode, result in report.items():
        summary = result["summary"]

        print("\nConfiguration :", mode.upper())

        print(
            "nDCG@5 :",
            round(summary["ndcg_at_5"], 4),
        )

        print(
            "MRR@10 :",
            round(summary["mrr_at_10"], 4),
        )

        print(
            "Hit@1 :",
            round(summary["hit_at_1_percent"], 2),
            "%",
        )

        print(
            "Temps moyen de reclassement :",
            round(summary["mean_time_seconds"], 4),
            "secondes",
        )

    OUTPUT.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    OUTPUT.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\nRapport sauvegarde :", OUTPUT)

    print("Attention : evaluation de demonstration sur quatre candidats par question.")


if __name__ == "__main__":
    main()
