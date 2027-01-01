"""MaintiDoc - Annotation, fine-tuning CPU et evaluation."""

import argparse
import hashlib
import json
import math
import os
import random
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
from statistics import mean
from time import perf_counter

DATA = Path("data/travail_reranker/industrie")

SPLIT = DATA / "splits"

OUT = Path("artifacts/reranker_synthetique_v1")

COUNTS = {
    "train": 840,
    "validation": 180,
    "test": 180,
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lire(path):
    if not path.exists():
        raise FileNotFoundError(f"Fichier introuvable : {path}")

    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def sauvegarder(path, lignes):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    contenu = "".join(
        json.dumps(
            ligne,
            ensure_ascii=False,
        )
        + "\n"
        for ligne in lignes
    )

    if path.exists():
        if path.read_text(encoding="utf-8") != contenu:
            raise FileExistsError(f"Fichier different deja present : {path}")
        return

    with path.open("x", encoding="utf-8") as fichier:
        fichier.write(contenu)


def grouper(lignes):
    groupes = defaultdict(list)

    for ligne in lignes:
        groupes[ligne["query_id"]].append(ligne)

    return groupes


# ==========================================================
# CONTROLE DU DATASET
# ==========================================================


def verifier(lignes, annote=False):
    repartition = Counter(ligne["split"] for ligne in lignes)

    if repartition != COUNTS:
        raise ValueError(f"Repartition incorrecte : {repartition}")

    documents = {}

    groupes = grouper(lignes)

    if len(groupes) != 204:
        raise ValueError("204 questions attendues.")

    for identifiant, passages in groupes.items():
        lot = passages[0]["split"]

        nombre = 5 if lot == "train" else 10

        if len(passages) != nombre:
            raise ValueError(f"Nombre de passages incorrect : {identifiant}")

        if len({p["passage_id"] for p in passages}) != nombre:
            raise ValueError("Passage duplique.")

        if (
            len(
                {
                    (
                        p["split"],
                        p["query"],
                        p["target_document_id"],
                    )
                    for p in passages
                }
            )
            != 1
        ):
            raise ValueError("Question incoherente.")

        for passage in passages:
            for document in (
                passage["document_id"],
                passage["target_document_id"],
            ):
                if documents.setdefault(document, lot) != lot:
                    raise ValueError("Fuite de donnees entre les lots.")

            if lot != "train" and passage.get("injected", False):
                raise ValueError("Injection interdite dans le test.")

            if passage["origin"] != "synthetique":
                raise ValueError("Origine incorrecte.")

            if not passage["passage"].strip():
                raise ValueError("Passage vide.")

            if annote and (
                passage["verified"] is not True
                or passage["human_verified"] is not True
                or type(passage["relevance"]) is not int
                or passage["relevance"] not in (0, 1, 2)
            ):
                raise ValueError("Annotation humaine incomplete.")

        if lot != "train":
            rangs = sorted(p["retrieval_rank"] for p in passages)

            if rangs != list(range(1, 11)):
                raise ValueError("Classement initial incomplet.")

    if Counter(documents.values()) != {
        "train": 24,
        "validation": 3,
        "test": 3,
    }:
        raise ValueError("Repartition documentaire incorrecte.")


# ==========================================================
# ANNOTATION RAPIDE
# ==========================================================


def annotation(reviewer):
    source = DATA / "candidats.jsonl"
    sortie = DATA / "verifies.jsonl"

    if not source.exists():
        print("Le dataset n'est pas encore disponible.")
        print("Attendre la fin de la generation.")
        return

    lignes = lire(source)

    verifier(lignes)

    if sortie.exists():
        print("Dataset deja annote.")
        print(sortie)
        return

    journal = DATA / ("revue_" + digest(source))

    journal.mkdir(
        parents=True,
        exist_ok=True,
    )

    groupes = grouper(lignes)

    resultats = []

    raisons = {
        0: "Passage non pertinent.",
        1: "Contexte partiellement pertinent.",
        2: "Passage contenant une reponse suffisante.",
    }

    print("\n===== ANNOTATION RAPIDE MAINTIDOC =====")
    print("Questions :", len(groupes))
    print("Paires :", len(lignes))
    print("Relecteur :", reviewer)

    print("\n0 = non pertinent")
    print("1 = partiellement pertinent")
    print("2 = reponse suffisante")
    print("v = confirmer les suggestions du train")
    print("q = quitter et reprendre plus tard")

    for numero, (qid, passages) in enumerate(groupes.items(), 1):
        fichier = journal / f"{numero:03d}.json"

        if not fichier.exists():
            print("\n" + "=" * 65)

            print(f"QUESTION {numero}/{len(groupes)}")

            print("Lot :", passages[0]["split"])
            print(passages[0]["query"])

            for index, passage in enumerate(passages, 1):
                print("\n" + "-" * 55)

                print(f"PASSAGE {index} | {passage['source']} | Page {passage['page']}")

                print(passage["passage"])

            suggestions = "".join(str(p["suggested_relevance"]) for p in passages)

            entrainement = passages[0]["split"] == "train"

            if entrainement:
                print(
                    "\nSuggestions automatiques :",
                    suggestions,
                )

                print("v = confirmer apres verification")

            while True:
                valeur = (
                    input(f"\nEntrer {len(passages)} notes ou q : ").strip().lower()
                )

                if valeur == "q":
                    print("Progression sauvegardee.")
                    return

                if valeur == "v" and entrainement:
                    valeur = suggestions

                if len(valeur) == len(passages) and set(valeur) <= set("012"):
                    break

                print("Saisie incorrecte.")

            decision = {
                "query_id": qid,
                "notes": valeur,
                "reviewer": reviewer,
            }

            temporaire = fichier.with_suffix(".tmp")

            temporaire.write_text(
                json.dumps(
                    decision,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            temporaire.replace(fichier)

        decision = json.loads(fichier.read_text(encoding="utf-8"))

        if decision["query_id"] != qid:
            raise ValueError("Progression incompatible.")

        for passage, note in zip(
            passages,
            decision["notes"],
            strict=True,
        ):
            resultat = {
                **passage,
                "relevance": int(note),
                "verified": True,
                "human_verified": True,
                "annotation_status": "human_reviewed",
                "annotation_reason": raisons[int(note)],
                "reviewed_by": decision["reviewer"],
                "review_method": (
                    "grouped_assisted"
                    if passage["split"] == "train"
                    else "grouped_blind"
                ),
            }

            resultats.append(resultat)

    verifier(resultats, annote=True)

    sauvegarder(sortie, resultats)

    statistiques = Counter(r["relevance"] for r in resultats)

    print("\n========== BILAN ANNOTATION ==========")
    print("Questions :", len(groupes))
    print("Paires verifiees :", len(resultats))
    print("Non pertinentes :", statistiques[0])
    print("Partielles :", statistiques[1])
    print("Pertinentes :", statistiques[2])
    print("Fichier :", sortie)

    separer()


# ==========================================================
# SEPARATION TRAIN / VALIDATION / TEST
# ==========================================================


def separer():
    lignes = lire(DATA / "verifies.jsonl")

    verifier(lignes, annote=True)

    SPLIT.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("\n===== SEPARATION DU DATASET =====")

    for lot in COUNTS:
        partie = [r for r in lignes if r["split"] == lot]

        sauvegarder(
            SPLIT / f"{lot}.jsonl",
            partie,
        )

        sans_positif = sum(
            not any(p["relevance"] == 2 for p in groupe)
            for groupe in grouper(partie).values()
        )

        print(
            lot,
            ":",
            len(partie),
            "paires",
        )

        print(
            "Questions sans reponse suffisante :",
            sans_positif,
        )

    print("Separation terminee.")


def charger_lots():
    lots = {nom: lire(SPLIT / f"{nom}.jsonl") for nom in COUNTS}

    for nom, lignes in lots.items():
        if any(ligne["split"] != nom for ligne in lignes):
            raise ValueError("Lot incorrect.")

    verifier(
        [ligne for lignes in lots.values() for ligne in lignes],
        annote=True,
    )

    return lots


# ==========================================================
# METRIQUES
# ==========================================================


def metriques(labels, scores):
    if not labels or len(labels) != len(scores) or not all(map(math.isfinite, scores)):
        raise ValueError("Scores incorrects.")

    ordre = sorted(
        range(len(labels)),
        key=lambda i: -scores[i],
    )

    classement = [labels[i] for i in ordre]

    def dcg(valeurs):
        return sum(
            (2**valeur - 1) / math.log2(i + 2) for i, valeur in enumerate(valeurs[:5])
        )

    ideal = dcg(sorted(labels, reverse=True))

    ndcg = dcg(classement) / ideal if ideal else 0.0

    rr = next(
        (1 / i for i, valeur in enumerate(classement[:10], 1) if valeur == 2),
        0.0,
    )

    return {
        "ndcg_at_5": ndcg,
        "mrr_at_10": rr,
        "hit_at_1": int(classement[0] == 2),
    }


def evaluer(lignes, fonction_score=None):
    resultats = []

    debut = perf_counter()

    for qid, passages in grouper(lignes).items():
        passages.sort(key=lambda r: r["retrieval_rank"])

        labels = [r["relevance"] for r in passages]

        if fonction_score:
            scores = fonction_score(passages)
        else:
            scores = [r["retrieval_score"] for r in passages]

        resultats.append(
            {
                "query_id": qid,
                "scores": scores,
                "sufficient": 2 in labels,
                **metriques(labels, scores),
            }
        )

    duree = perf_counter() - debut

    return {
        "questions": len(resultats),
        "seconds": duree,
        "seconds_per_query": (duree / len(resultats)),
        "ndcg_at_5": mean(r["ndcg_at_5"] for r in resultats),
        "mrr_at_10": mean(r["mrr_at_10"] for r in resultats),
        "hit_at_1": mean(r["hit_at_1"] for r in resultats),
        "no_sufficient": sum(not r["sufficient"] for r in resultats),
        "details": resultats,
    }


# ==========================================================
# FINE-TUNING SUR CPU
# ==========================================================


def entrainer(args):
    if args.epochs < 1:
        raise ValueError("Nombre d'epoques incorrect.")

    lots = charger_lots()

    paires = [
        (a, b)
        for groupe in grouper(lots["train"]).values()
        for a in groupe
        for b in groupe
        if a["relevance"] > b["relevance"]
    ]

    print("\n===== FINE-TUNING CPU =====")
    print("Exemples :", len(lots["train"]))
    print("Preferences :", len(paires))
    print("Epoques :", args.epochs)

    if not paires:
        raise ValueError("Aucune preference exploitable.")

    if not args.run:
        print("Controle termine.")
        print("Ajouter --run pour entrainer.")
        return

    if OUT.exists():
        raise FileExistsError(f"Modele deja present : {OUT}")

    import torch

    from maintidoc.reranker import (
        BASE_MODEL,
        BASE_REVISION,
        load_reranker,
    )

    random.seed(42)
    torch.manual_seed(42)

    torch.set_num_threads(min(4, os.cpu_count() or 1))

    print("Chargement du Cross-Encoder...")

    load_reranker.cache_clear()

    tokenizer, model = load_reranker("base")

    model.requires_grad_(False)

    couches = model.base_model.encoder.layer

    for couche in couches[-2:]:
        couche.requires_grad_(True)

    model.classifier.requires_grad_(True)

    parametres = [p for p in model.parameters() if p.requires_grad]

    print(
        "Parametres entrainables :",
        sum(p.numel() for p in parametres),
    )

    optimiseur = torch.optim.AdamW(
        parametres,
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

        return model(**inputs).logits.reshape(-1)

    def score(lignes):
        with torch.inference_mode():
            return [
                valeur
                for i in range(0, len(lignes), 2)
                for valeur in forward(lignes[i : i + 2]).tolist()
            ]

    OUT.mkdir(
        parents=True,
        exist_ok=False,
    )

    rapport = {
        "model": BASE_MODEL,
        "revision": BASE_REVISION,
        "seed": 42,
        "lr": 1e-5,
        "device": "cpu",
        "dataset": "synthetique",
        "hashes": {nom: digest(SPLIT / f"{nom}.jsonl") for nom in lots},
        "epochs": [],
    }

    meilleur = (-1.0, -1.0)

    for epoch in range(1, args.epochs + 1):
        print(f"\n===== EPOQUE {epoch} =====")

        random.shuffle(paires)

        model.eval()

        for couche in couches[-2:]:
            couche.train()

        model.classifier.train()

        total = 0.0
        compteur = 0

        debut = perf_counter()

        iteration = iter(paires)

        while batch := list(islice(iteration, 8)):
            optimiseur.zero_grad(set_to_none=True)

            for paire in batch:
                positif, negatif = forward(paire)

                loss = torch.nn.functional.softplus(negatif - positif)

                (loss / len(batch)).backward()

                total += loss.item()
                compteur += 1

            torch.nn.utils.clip_grad_norm_(
                parametres,
                1.0,
                error_if_nonfinite=True,
            )

            optimiseur.step()

            if compteur % 40 == 0:
                print(
                    f"Progression : {compteur}/{len(paires)}"
                    f" | Loss : {total / compteur:.5f}",
                    flush=True,
                )

        model.eval()

        validation = evaluer(
            lots["validation"],
            score,
        )

        resultat = (
            validation["ndcg_at_5"],
            validation["mrr_at_10"],
        )

        duree = perf_counter() - debut

        rapport["epochs"].append(
            {
                "epoch": epoch,
                "loss": total / len(paires),
                "duration_seconds": duree,
                **validation,
            }
        )

        if resultat > meilleur:
            meilleur = resultat

            rapport["selected_epoch"] = epoch

            model.save_pretrained(
                OUT / "model",
                safe_serialization=True,
            )

            tokenizer.save_pretrained(OUT / "model")

        print("Loss :", total / len(paires))
        print("nDCG@5 :", resultat[0])
        print("MRR@10 :", resultat[1])
        print("Duree :", round(duree, 2), "secondes")

        (OUT / "validation.json").write_text(
            json.dumps(
                rapport,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    print("\n===== ENTRAINEMENT TERMINE =====")
    print("Modele sauvegarde :", OUT / "model")


# ==========================================================
# COMPARAISON FINALE
# ==========================================================


def tester():
    import torch

    from maintidoc.reranker import (
        load_reranker,
        score_passages,
    )

    torch.set_num_threads(min(4, os.cpu_count() or 1))

    lots = charger_lots()
    test = lots["test"]

    rapport_path = OUT / "validation.json"

    if not rapport_path.exists():
        raise FileNotFoundError("Entrainement non realise.")

    destination = OUT / "test.json"

    if destination.exists():
        raise FileExistsError("Rapport de test deja present.")

    rapport = json.loads(rapport_path.read_text(encoding="utf-8"))

    for nom, empreinte in rapport["hashes"].items():
        if digest(SPLIT / f"{nom}.jsonl") != empreinte:
            raise ValueError("Dataset modifie apres entrainement.")

    resultats = {"off": evaluer(test)}

    for mode in ("base", "finetuned"):
        print("\nEvaluation :", mode)

        chemin = str(OUT / "model") if mode == "finetuned" else None

        load_reranker.cache_clear()

        load_reranker(mode, chemin)

        # Prechauffage avant chronometrage.
        score_passages(
            test[0]["query"],
            [{"content": test[0]["passage"]}],
            mode,
            chemin,
        )

        def score(
            passages,
            current=mode,
            model_path=chemin,
        ):
            return score_passages(
                passages[0]["query"],
                [{"content": r["passage"]} for r in passages],
                current,
                model_path,
            )

        resultats[mode] = evaluer(
            test,
            score,
        )

    with destination.open(
        "x",
        encoding="utf-8",
    ) as fichier:
        json.dump(
            resultats,
            fichier,
            ensure_ascii=False,
            indent=2,
        )

    print("\n===== COMPARAISON FINALE =====")

    for mode, resultat in resultats.items():
        print("\nConfiguration :", mode.upper())

        print(
            "nDCG@5 :",
            round(resultat["ndcg_at_5"], 4),
        )

        print(
            "MRR@10 :",
            round(resultat["mrr_at_10"], 4),
        )

        print(
            "Hit@1 :",
            round(resultat["hit_at_1"] * 100, 2),
            "%",
        )

        print(
            "Temps moyen :",
            round(resultat["seconds_per_query"], 4),
            "secondes",
        )

    print("\nRapport sauvegarde :", destination)


# ==========================================================
# PROGRAMME PRINCIPAL
# ==========================================================


def main():
    parser = argparse.ArgumentParser(description="Pipeline MaintiDoc CPU")

    parser.add_argument(
        "action",
        choices=[
            "review",
            "split",
            "train",
            "test",
        ],
    )

    parser.add_argument(
        "--reviewer",
        default="",
    )

    parser.add_argument(
        "--epochs",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--run",
        action="store_true",
    )

    args = parser.parse_args()

    if args.action == "review":
        if not args.reviewer.strip():
            parser.error("Le nom du relecteur est obligatoire.")

        annotation(args.reviewer.strip())

    elif args.action == "split":
        separer()

    elif args.action == "train":
        entrainer(args)

    elif args.action == "test":
        tester()


if __name__ == "__main__":
    main()
