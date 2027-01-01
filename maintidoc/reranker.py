"""Reclassement des passages documentaires par Cross-Encoder."""

import math
from functools import lru_cache
from pathlib import Path

BASE_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
BASE_REVISION = "d4be7629a38de7d68378c2f0de8d7ddd8cd756dd"


@lru_cache(maxsize=2)
def load_reranker(mode, model_path=None):
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
    )

    if mode == "base":
        location = BASE_MODEL
        options = {"revision": BASE_REVISION}

    elif mode == "finetuned":
        if not model_path or not Path(model_path).is_dir():
            raise FileNotFoundError("Modele fine-tune introuvable.")

        location = model_path
        options = {"local_files_only": True}

    else:
        raise ValueError(f"Mode reranker inconnu : {mode}")

    tokenizer = AutoTokenizer.from_pretrained(
        BASE_MODEL,
        revision=BASE_REVISION,
        trust_remote_code=False,
    )

    model = (
        AutoModelForSequenceClassification.from_pretrained(
            location,
            trust_remote_code=False,
            use_safetensors=True,
            **options,
        )
        .to("cpu")
        .eval()
    )

    if model.config.num_labels != 1:
        raise ValueError("Le reranker doit produire un seul score.")

    return tokenizer, model


def score_passages(query, rows, mode, model_path=None):
    import torch

    tokenizer, model = load_reranker(mode, model_path)
    scores = []

    with torch.inference_mode():
        for start in range(0, len(rows), 2):
            batch = rows[start : start + 2]

            inputs = tokenizer(
                [query] * len(batch),
                [row["content"] for row in batch],
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )

            scores.extend(model(**inputs).logits.reshape(-1).tolist())

    return scores


def rerank(query, rows, mode="off", top_k=5, model_path=None):
    """Reclasser sans modifier les sources originales."""

    if mode not in {"off", "base", "finetuned"}:
        raise ValueError("Mode reranker invalide.")

    if top_k < 1:
        raise ValueError("top_k doit etre positif.")

    if not rows:
        return []

    if mode == "off":
        return rows[:top_k]

    scores = score_passages(query, rows, mode, model_path)

    if len(scores) != len(rows):
        raise ValueError("Nombre de scores incorrect.")

    if not all(math.isfinite(score) for score in scores):
        raise ValueError("Score de reranking invalide.")

    ranked = [
        {
            **row,
            "reranker_score": float(score),
        }
        for row, score in zip(rows, scores)
    ]

    ranked.sort(
        key=lambda row: row["reranker_score"],
        reverse=True,
    )

    return ranked[:top_k]
