"""Comparer les modeles figes sur evaluation_02, sans entrainement."""

import hashlib
import json
import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from scripts.training.entrainer_reranker_cpu import MODEL, REVISION, ranking_metrics


def read(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def normal(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def main():
    root = Path(__file__).resolve().parents[2]
    data = root / "datasets/evaluation_02_revue_assistant.jsonl"
    training = root / "datasets/split_pilote/train_final.jsonl"
    model_dir = root / "artifacts/reranker_cpu_pilote/model"
    run_report = root / "artifacts/reranker_cpu_pilote/rapport.json"
    report_path = root / "artifacts/comparaison_evaluation_02_tokenizer_commun.json"
    if report_path.exists():
        raise FileExistsError(
            "Le rapport de comparaison existe deja ; aucun fichier remplace."
        )
    if not model_dir.is_dir():
        raise FileNotFoundError(f"Modele adapte absent : {model_dir}")
    rows, train = read(data), read(training)
    if len(rows) != 60:
        raise ValueError("60 exemples attendus pour cette evaluation.")
    if len({(r["query_id"], r["passage_id"]) for r in rows}) != len(rows):
        raise ValueError("Paires dupliquees dans l evaluation.")
    for r in rows:
        if type(r.get("relevance")) is not int or r["relevance"] not in (0, 1, 2):
            raise ValueError("Score non valide.")
        if r.get("annotation_status") != "assistant_reviewed":
            raise ValueError("Annotation non relue.")
    if {r["query_id"] for r in rows} & {r["query_id"] for r in train}:
        raise ValueError("Question d evaluation presente dans l entrainement.")
    if {normal(r["query"]) for r in rows} & {normal(r["query"]) for r in train}:
        raise ValueError("Texte de question deja vu a l entrainement.")
    original = json.loads(run_report.read_text(encoding="utf-8"))
    if (
        original["data_sha256"]["train_final.jsonl"]
        != hashlib.sha256(training.read_bytes()).hexdigest()
    ):
        raise ValueError("Le fichier d entrainement a change depuis le fine-tuning.")
    if original["base_model"] != MODEL or original["revision"] != REVISION:
        raise ValueError(
            "La reference du modele initial ne correspond pas au rapport de fine-tuning."
        )
    shared_ids = {r["passage_id"] for r in rows} & {r["passage_id"] for r in train}
    shared_texts = {normal(r["passage"]) for r in rows} & {
        normal(r["passage"]) for r in train
    }
    by_query = defaultdict(list)
    for row in rows:
        by_query[row["query_id"]].append(row)
    coverage = sum(
        any(r["relevance"] == 2 for r in group) for group in by_query.values()
    )
    print(
        f"Evaluation : {len(rows)} candidats / {len(by_query)} nouvelles questions.",
        flush=True,
    )
    print(
        f"Questions avec une reponse suffisante dans les candidats : {coverage}/{len(by_query)}.",
        flush=True,
    )
    print(
        f"Passages deja vus a l entrainement : {len(shared_ids)} identifiants ; {len(shared_texts)} textes.",
        flush=True,
    )
    print(
        "Ces passages restent visibles dans le rapport : ce test n est pas independant au niveau document.",
        flush=True,
    )
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))

    def evaluate(location, revision=None):
        options = {"revision": revision} if revision else {"local_files_only": True}
        tokenizer = AutoTokenizer.from_pretrained(
            MODEL, revision=REVISION, trust_remote_code=False
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            location, trust_remote_code=False, use_safetensors=True, **options
        ).to("cpu")
        model.eval()
        results = []
        with torch.inference_mode():
            for qid, group in sorted(by_query.items()):
                scores = []
                for i in range(0, len(group), 2):
                    batch = group[i : i + 2]
                    encoded = tokenizer(
                        [r["query"] for r in batch],
                        [r["passage"] for r in batch],
                        padding=True,
                        truncation=True,
                        max_length=256,
                        return_tensors="pt",
                    )
                    scores.extend(model(**encoded).logits.reshape(-1).tolist())
                metrics = ranking_metrics([r["relevance"] for r in group], scores)
                sufficient = any(r["relevance"] == 2 for r in group)
                if not sufficient:
                    metrics["mrr_at_5_label_2"] = None
                order = sorted(range(len(group)), key=lambda i: (-scores[i], i))
                results.append(
                    {
                        "query_id": qid,
                        "query": group[0]["query"],
                        **metrics,
                        "has_sufficient_candidate": sufficient,
                        "has_training_passage": any(
                            r["passage_id"] in shared_ids
                            or normal(r["passage"]) in shared_texts
                            for r in group
                        ),
                        "ranking": [
                            {
                                "passage_id": group[i]["passage_id"],
                                "label": group[i]["relevance"],
                                "score": scores[i],
                                "seen_in_training": group[i]["passage_id"] in shared_ids
                                or normal(group[i]["passage"]) in shared_texts,
                            }
                            for i in order
                        ],
                    }
                )
        eligible = [r for r in results if r["mrr_at_5_label_2"] is not None]
        summary = {
            "ndcg_at_5_all_questions": sum(r["ndcg_at_5"] for r in results)
            / len(results),
            "mrr_at_5_on_questions_with_label_2": sum(
                r["mrr_at_5_label_2"] for r in eligible
            )
            / len(eligible)
            if eligible
            else None,
            "mrr_eligible_questions": len(eligible),
            "questions_without_seen_training_passages": sum(
                not r["has_training_passage"] for r in results
            ),
        }
        del model
        import gc

        gc.collect()
        return {"summary": summary, "per_query": results}

    print("Classement par le modele initial...", flush=True)
    before = evaluate(MODEL, REVISION)
    print("Classement par le modele adapte...", flush=True)
    after = evaluate(str(model_dir))
    report = {
        "base_model": MODEL,
        "base_revision": REVISION,
        "trained_model": str(model_dir),
        "tokenizer_policy": "Same original tokenizer and pinned revision for both models; saved local tokenizer not loaded.",
        "dataset_sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
        "sufficient_candidate_coverage": coverage / len(by_query),
        "shared_training_passage_ids": sorted(shared_ids),
        "before": before,
        "after": after,
        "limitations": [
            "Assistant labels, not independent human validation.",
            "Same document as training and some passages previously seen.",
            "MRR excludes queries with no label-2 candidate; nDCG uses graded 0/1/2 gains.",
            "Lexical/random fixed candidates; not an end-to-end retrieval evaluation.",
            "No retraining or automatic model replacement.",
        ],
    }
    with report_path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    print("INITIAL :", before["summary"], flush=True)
    print("ADAPTE  :", after["summary"], flush=True)
    print("Rapport :", report_path, flush=True)
    print("Aucun modele modifie. Aucun entrainement effectue.", flush=True)


if __name__ == "__main__":
    main()
