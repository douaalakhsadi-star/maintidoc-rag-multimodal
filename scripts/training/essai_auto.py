"""Fine-tuning automatique du reranker MaintiDoc sur CPU."""

import argparse
import hashlib
import json
import random
from pathlib import Path

from scripts.training import pipeline_cpu as p

SHA = "5d65453fbf791f15071cd6c120b498067e851d791485d9bd7b21f1d7eaca9abb"

OUT = Path("artifacts/essai_auto_v1")


def dataset():
    path = p.DATA / "candidats.jsonl"

    raw = path.read_bytes()

    if hashlib.sha256(raw).hexdigest() != SHA:
        raise SystemExit("Le fichier differe de la version auditee.")

    rows = [json.loads(line) for line in raw.splitlines()]

    p.verifier(rows, annote=False)

    for r in rows:
        r["relevance"] = 2 if r["suggested_relevance"] == 2 else 0

        r["annotation_status"] = "synthetic_rule_checked"
        r["verified"] = False
        r["human_verified"] = False

    return {s: [r for r in rows if r["split"] == s] for s in p.COUNTS}


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--run",
        action="store_true",
    )

    args = parser.parse_args()

    print("\n===== MAINTIDOC FINE-TUNING CPU =====")

    data = dataset()

    print("Train :", len(data["train"]))
    print("Validation :", len(data["validation"]))
    print("Test :", len(data["test"]))

    result = {
        "source_sha256": SHA,
        "human_verified": False,
        "seed": 42,
        "epochs": 1,
        "lr": 1e-5,
        "off": p.evaluer(data["test"]),
    }

    print("\n===== MODE OFF =====")
    print("nDCG@5 :", result["off"]["ndcg_at_5"])
    print("MRR@10 :", result["off"]["mrr_at_10"])

    if not args.run:
        print("\nVerification terminee avec succes.")
        return

    if OUT.exists():
        raise SystemExit(f"Dossier deja present : {OUT}")

    import torch

    from maintidoc.reranker import (
        BASE_MODEL,
        BASE_REVISION,
        load_reranker,
    )

    torch.manual_seed(42)
    torch.set_num_threads(4)

    print("\nChargement du Cross-Encoder...")

    tokenizer, model = load_reranker("base")

    result.update(
        model=BASE_MODEL,
        revision=BASE_REVISION,
    )

    model.requires_grad_(False)

    layers = list(model.base_model.encoder.layer[-2:]) + [model.classifier]

    for layer in layers:
        layer.requires_grad_(True)

    params = [param for param in model.parameters() if param.requires_grad]

    print(
        "Parametres entrainables :",
        sum(param.numel() for param in params),
    )

    optimizer = torch.optim.AdamW(
        params,
        lr=1e-5,
    )

    def forward(batch):
        inputs = tokenizer(
            [r["query"] for r in batch],
            [r["passage"] for r in batch],
            padding=True,
            truncation=True,
            max_length=256,
            return_tensors="pt",
        )

        return model(**inputs).logits.flatten()

    @torch.inference_mode()
    def score(batch):
        return [
            valeur
            for i in range(0, len(batch), 2)
            for valeur in forward(batch[i : i + 2]).tolist()
        ]

    model.eval()

    print("\n===== EVALUATION BASE =====")

    score(data["validation"][:2])

    result["base"] = p.evaluer(
        data["test"],
        score,
    )

    print(
        "nDCG@5 :",
        result["base"]["ndcg_at_5"],
    )

    print(
        "MRR@10 :",
        result["base"]["mrr_at_10"],
    )

    groupes = list(p.grouper(data["train"]).values())

    random.Random(42).shuffle(groupes)

    for layer in layers:
        layer.train()

    print("\n===== DEBUT ENTRAINEMENT =====")

    total_loss = 0.0

    for i, batch in enumerate(groupes, 1):
        optimizer.zero_grad(set_to_none=True)

        scores = forward(batch)

        positifs = torch.tensor(
            [r["relevance"] == 2 for r in batch],
            dtype=torch.bool,
        )

        if not positifs.any() or positifs.all():
            raise ValueError("Groupe sans comparaison possible.")

        loss = torch.nn.functional.softplus(
            scores[~positifs][:, None] - scores[positifs]
        ).mean()

        loss.backward()

        torch.nn.utils.clip_grad_norm_(
            params,
            1.0,
            error_if_nonfinite=True,
        )

        optimizer.step()

        total_loss += loss.item()

        if i % 5 == 0 or i == len(groupes):
            print(
                f"Progression : {i}/{len(groupes)} | Loss : {total_loss / i:.5f}",
                flush=True,
            )

    result["training_loss"] = total_loss / len(groupes)

    model.eval()

    print("\n===== SAUVEGARDE DU MODELE =====")

    OUT.mkdir(
        parents=True,
        exist_ok=False,
    )

    model.save_pretrained(
        OUT / "model",
        safe_serialization=True,
    )

    tokenizer.save_pretrained(OUT / "model")

    print("Modele sauvegarde :", OUT / "model")

    print("\n===== VALIDATION =====")

    result["validation"] = p.evaluer(
        data["validation"],
        score,
    )

    print("\n===== EVALUATION FINETUNED =====")

    result["finetuned"] = p.evaluer(
        data["test"],
        score,
    )

    rapport = OUT / "rapport.json"

    rapport.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n===== COMPARAISON FINALE =====")

    for mode in ("off", "base", "finetuned"):
        mesures = result[mode]

        print("\nConfiguration :", mode.upper())

        print(
            "nDCG@5 :",
            round(mesures["ndcg_at_5"], 4),
        )

        print(
            "MRR@10 :",
            round(mesures["mrr_at_10"], 4),
        )

        print(
            "Hit@1 :",
            round(mesures["hit_at_1"] * 100, 2),
            "%",
        )

        print(
            "Temps moyen :",
            round(mesures["seconds_per_query"], 4),
            "secondes",
        )

    print("\n===== TERMINE =====")
    print("Rapport :", rapport)
    print("Modele :", OUT / "model")


if __name__ == "__main__":
    main()
