"""Comparaison réelle des trois modes du reranker."""

from pathlib import Path
from time import perf_counter

from maintidoc.reranker import rerank

ROOT = Path(__file__).resolve().parents[1]

MODEL_PATH = str(ROOT / "artifacts/reranker_cpu_pilote/model")

QUESTION = "Comment remplacer le roulement d'un moteur électrique ?"

ROWS = [
    {
        "id": "p1",
        "content": "Le moteur électrique possède une puissance nominale de 15 kW.",
        "metadata": {"page": 1},
        "score": 0.95,
    },
    {
        "id": "p2",
        "content": "La pompe centrifuge permet de transporter un liquide.",
        "metadata": {"page": 2},
        "score": 0.90,
    },
    {
        "id": "p3",
        "content": "Le remplacement du roulement nécessite une procédure de démontage et de remontage conforme à la notice du fabricant.",
        "metadata": {"page": 3},
        "score": 0.85,
    },
    {
        "id": "p4",
        "content": "La température ambiante maximale est de 40 degrés.",
        "metadata": {"page": 4},
        "score": 0.80,
    },
    {
        "id": "p5",
        "content": "Les roulements doivent être contrôlés régulièrement pour détecter les vibrations et les bruits anormaux.",
        "metadata": {"page": 5},
        "score": 0.75,
    },
]


def main():
    print("QUESTION :", QUESTION)

    for mode in ("off", "base", "finetuned"):
        print("\n" + "=" * 60)
        print("MODE :", mode.upper())
        print("=" * 60)

        start = perf_counter()

        results = rerank(
            QUESTION,
            ROWS,
            mode=mode,
            top_k=5,
            model_path=MODEL_PATH,
        )

        elapsed = perf_counter() - start

        for rank, row in enumerate(results, 1):
            print(f"\nRang {rank} - {row['id']}")
            print("Passage :", row["content"])
            print("Page :", row["metadata"]["page"])
            print("Score vectoriel :", row["score"])

            if "reranker_score" in row:
                print(
                    "Score reranker :",
                    round(row["reranker_score"], 4),
                )

        print(f"\nTemps total : {elapsed:.2f} secondes")
        print("Meilleur passage :", results[0]["id"])


if __name__ == "__main__":
    main()
