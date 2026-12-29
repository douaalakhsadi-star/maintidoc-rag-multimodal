"""Nouvelles questions pour evaluer le reranker sans le reentrainer."""

import sys
from pathlib import Path

import preparer_lot_reranker as preparation

QUESTIONS = [
    (
        "eval02_adam",
        "Quels parametres beta1, beta2 et epsilon sont utilises pour Adam ?",
        "Adam optimizer beta 0.9 0.98 epsilon",
    ),
    (
        "eval02_warmup",
        "Combien de pas de warmup sont utilises pour le taux d apprentissage ?",
        "learning rate warmup steps 4000",
    ),
    (
        "eval02_batch",
        "Comment les exemples sont-ils regroupes en lots et combien de tokens contient un lot ?",
        "training batches sentence pairs source target tokens 25000",
    ),
    (
        "eval02_bpe",
        "Comment le vocabulaire anglais-allemand est-il construit et quelle est sa taille ?",
        "English German byte pair encoding shared vocabulary 37000 tokens",
    ),
    (
        "eval02_hardware",
        "Quel materiel est utilise pour entrainer les modeles et combien de temps dure l entrainement du modele de base ?",
        "hardware schedule eight NVIDIA P100 GPUs base models 100000 12 hours",
    ),
    (
        "eval02_beam",
        "Quelle taille de faisceau et quelle penalite de longueur sont utilisees pour la traduction ?",
        "beam search size 4 length penalty 0.6",
    ),
    (
        "eval02_checkpoints",
        "Combien de checkpoints sont moyennes pour les modeles de base et les grands modeles ?",
        "averaging last 5 checkpoints big models last 20 checkpoints ten minute",
    ),
    (
        "eval02_ffn",
        "Quelles transformations et quelle activation composent le reseau feed-forward ?",
        "feed forward two linear transformations ReLU activation FFN",
    ),
    (
        "eval02_weights",
        "Quelles matrices de poids sont partagees entre les embeddings et la sortie ?",
        "share same weight matrix embedding layers pre softmax linear transformation",
    ),
    (
        "eval02_complexity",
        "Comment les complexites par couche de la self-attention et des couches recurrentes se comparent-elles ?",
        "Table 1 complexity per layer self attention recurrent n squared d n d squared",
    ),
]


if __name__ == "__main__":
    preparation.QUESTIONS = QUESTIONS
    root = Path(__file__).resolve().parents[2]
    sys.argv = [
        sys.argv[0],
        "--document-id",
        "50dbccbdf5d734c4ffb2d8f3af750f8b05110d2c2cbcb9a76d2c2afa80db2cf8",
        "--out",
        str(root / "datasets/evaluation_02_a_annoter.jsonl"),
    ]
    preparation.main()
    print("Lot d evaluation supplementaire : conserver les deux modeles figes.")
    print("Candidats issus de l index actuel, sans passage ajoute manuellement.")
