"""Annotation humaine des paires question-passage MaintiDoc."""

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data" / "travail_reranker"


def read_jsonl(path):
    with path.open("r", encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file if line.strip()]


def save_jsonl(path, records):
    with path.open("x", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Annotation du dataset MaintiDoc")

    parser.add_argument(
        "--dataset",
        choices=["demo", "industrie"],
        default="demo",
    )

    parser.add_argument(
        "--reviewer",
        required=True,
    )

    args = parser.parse_args()

    if not args.reviewer.strip():
        raise ValueError("Identifiant du relecteur obligatoire.")

    folder = BASE / args.dataset
    source = folder / "candidats.jsonl"
    output = folder / "verifies.jsonl"

    if not source.exists():
        raise FileNotFoundError(f"Dataset introuvable : {source}")

    if output.exists():
        print("Dataset deja verifie :", output)
        return

    digest = hashlib.sha256(source.read_bytes()).hexdigest()

    journal = folder / f"progression_{digest}.jsonl"

    records = read_jsonl(source)

    if not records:
        raise ValueError("Dataset vide.")

    groups = defaultdict(list)
    candidates = {}

    for row in records:
        key = (
            row["query_id"],
            row["passage_id"],
        )

        if key in candidates:
            raise ValueError("Paire dupliquee.")

        candidates[key] = row
        groups[row["query_id"]].append(row)

    completed = {}

    # Reprise des annotations précédentes.
    if journal.exists():
        for row in read_jsonl(journal):
            key = (
                row["query_id"],
                row["passage_id"],
            )

            if key not in candidates:
                raise ValueError("Annotation sans candidat correspondant.")

            if key in completed:
                raise ValueError("Annotation dupliquee.")

            if (
                row["passage"] != candidates[key]["passage"]
                or row["query"] != candidates[key]["query"]
                or row.get("human_verified") is not True
                or row.get("verified") is not True
                or type(row.get("relevance")) is not int
                or row["relevance"] not in (0, 1, 2)
            ):
                raise ValueError("Annotation invalide.")

            completed[key] = row

    print("\n===== ANNOTATION MAINTIDOC =====")
    print("Dataset :", args.dataset)
    print("Questions :", len(groups))
    print("Paires :", len(records))
    print("Deja verifiees :", len(completed))

    print("\nREGLES D'ANNOTATION")
    print("0 : Passage non pertinent")
    print("1 : Passage partiellement pertinent")
    print("2 : Passage contenant une reponse suffisante")
    print("q : Quitter et reprendre plus tard")

    for number, (qid, passages) in enumerate(
        groups.items(),
        1,
    ):
        # Mélange pour limiter le biais lié au classement initial.
        random.Random(qid).shuffle(passages)

        for passage in passages:
            key = (
                passage["query_id"],
                passage["passage_id"],
            )

            if key in completed:
                continue

            print("\n" + "=" * 65)

            print(f"QUESTION {number}/{len(groups)}")

            print(passage["query"])

            print("\nDOCUMENT :", passage["source"])
            print("PAGE :", passage["page"])

            print("\nPASSAGE :")
            print(passage["passage"])

            print(f"\nProgression : {len(completed)}/{len(records)}")

            while True:
                value = input("\nPertinence (0/1/2/q) : ").strip().lower()

                if value == "q":
                    print("Progression sauvegardee.")
                    return

                if value in ("0", "1", "2"):
                    break

                print("Entrer uniquement 0, 1, 2 ou q.")

            while True:
                reason = input("Justification courte : ").strip()

                if reason:
                    break

                print("Justification obligatoire.")

            annotated = {
                **passage,
                "relevance": int(value),
                "verified": True,
                "human_verified": True,
                "annotation_status": "human_reviewed",
                "annotation_reason": reason,
                "reviewed_by": args.reviewer.strip(),
                "annotation_rubric": (
                    "0=non pertinent; 1=partiel; 2=reponse suffisante"
                ),
            }

            # Sauvegarde après chaque annotation.
            with journal.open(
                "a",
                encoding="utf-8",
            ) as file:
                file.write(
                    json.dumps(
                        annotated,
                        ensure_ascii=False,
                    )
                    + "\n"
                )

            completed[key] = annotated

    # Restaurer l'ordre initial des candidats.
    verified = [completed[(row["query_id"], row["passage_id"])] for row in records]

    save_jsonl(output, verified)

    counts = Counter(row["relevance"] for row in verified)

    print("\n========== BILAN ==========")
    print("Questions :", len(groups))
    print("Paires verifiees :", len(verified))
    print("Non pertinentes :", counts[0])
    print("Partiellement pertinentes :", counts[1])
    print("Pertinentes :", counts[2])

    # Contrôle de la diversité des annotations.
    for qid, passages in groups.items():
        labels = {completed[(qid, row["passage_id"])]["relevance"] for row in passages}

        if 2 not in labels:
            print(
                "Attention : aucune reponse suffisante pour",
                passages[0]["query"],
            )

        if 0 not in labels:
            print(
                "Attention : aucun passage negatif pour",
                passages[0]["query"],
            )

    print("Fichier :", output)
    print("Annotation terminee.")


if __name__ == "__main__":
    main()
