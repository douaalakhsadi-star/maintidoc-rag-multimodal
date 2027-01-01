"""Generation de 1200 paires synthetiques depuis Qdrant."""

import argparse
import csv
import hashlib
import json
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path("/app/data")
CORPUS = ROOT / "corpus_demo"

OUTPUT = ROOT / "travail_reranker" / "industrie" / "candidats.jsonl"


def normaliser(text):
    text = unicodedata.normalize("NFKD", text.casefold())

    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def inventaire():
    documents = {}

    with (CORPUS / "inventaire.csv").open(
        encoding="utf-8-sig",
        newline="",
    ) as fichier:
        lignes = csv.DictReader(fichier, delimiter=";")

        for ligne in lignes:
            modele = ligne["Modele"]

            if not re.fullmatch(
                r"[PM]X-1(?:0[1-9]|1[0-5])",
                modele,
            ):
                raise ValueError("Modele incorrect")

            famille = "pompes" if modele.startswith("P") else "moteurs"

            chemin = CORPUS / famille / f"{modele}.pdf"

            if (
                ligne["Origine"] != "synthetique"
                or ligne["Famille"] != famille
                or ligne["Fichier"] != chemin.name
                or not chemin.resolve().is_relative_to(CORPUS.resolve())
            ):
                raise ValueError("Origine incorrecte")

            digest = hashlib.sha256(chemin.read_bytes()).hexdigest()

            if digest != ligne["SHA256"]:
                raise ValueError(f"PDF modifie : {modele}")

            if digest in documents or modele in documents.values():
                raise ValueError("Doublon detecte")

            documents[digest] = modele

    if len(documents) != 30:
        raise ValueError("30 PDF attendus")

    return documents


def split(modele):
    if modele in {
        "PX-103",
        "MX-108",
        "PX-114",
    }:
        return "validation"

    if modele in {
        "MX-103",
        "PX-108",
        "MX-114",
    }:
        return "test"

    return "train"


def questions(modele):
    i = int(modele[-3:]) - 100
    pompe = modele.startswith("P")

    puissance = 2 * i + int(pompe)

    if pompe:
        caracteristique = "debit"
        valeur = f"{12 * i} m3/h"
        piece = "Turbine"
        anomalie1 = "debit faible"
        anomalie2 = "pression basse"
        question = f"Quel est le débit de {modele} ?"

    else:
        caracteristique = "vitesse"
        valeur = f"{900 + 60 * i} tr/min"
        piece = "Rotor"
        anomalie1 = "vibration elevee"
        anomalie2 = "temperature elevee"
        question = f"Quelle est la vitesse de {modele} ?"

    return [
        (
            f"Quelle puissance est indiquée pour {modele} ?",
            1,
            "puissance",
            f"{puissance} kW",
        ),
        (
            question,
            1,
            caracteristique,
            valeur,
        ),
        (
            f"Quelle est la référence du roulement de {modele} ?",
            1,
            "roulement",
            f"RB-{modele[:2]}-{500 + i}",
        ),
        (
            f"Quelle pièce accompagne l'arbre sur la figure de {modele} ?",
            2,
            "arbre",
            piece,
        ),
        (
            f"Quel ticket est associé à {modele} ?",
            3,
            "ticket",
            f"TK-{modele}",
        ),
        (
            f"Que signifie le code E{100 + i} pour {modele} ?",
            3,
            f"E{100 + i}",
            anomalie1,
        ),
        (
            f"Sur {modele}, à quoi correspond E{200 + i} ?",
            3,
            f"E{200 + i}",
            anomalie2,
        ),
    ]


def proposer_annotation(passage, cible, question):
    _, page, mot_cle, valeur = question

    if passage["document_id"] != cible:
        return 0, "Document concernant un autre modele."

    texte = normaliser(passage["content"])

    if normaliser(mot_cle) not in texte:
        return 0, "Caracteristique non reperee."

    expression = r"(?<!\w)" + re.escape(normaliser(valeur)) + r"(?!\w)"

    if passage["metadata"]["page"] == page and re.search(expression, texte):
        return 2, "Caracteristique et valeur retrouvees."

    return 1, "Information partielle a verifier."


def generer(store, model, documents, generations, signature):
    from maintidoc.qdrant_store import condition

    exemples = []

    for numero, (cible, modele) in enumerate(documents.items(), 1):
        groupe = split(modele)
        entrainement = groupe == "train"

        nombre = 5 if entrainement else 10

        sous_ensemble = {
            identifiant: nom
            for identifiant, nom in documents.items()
            if split(nom) == groupe
        }

        filtres = {
            "should": [
                condition(
                    document_id=identifiant,
                    generation=generations[identifiant],
                )
                for identifiant in sous_ensemble
            ],
            "must": [
                {
                    "key": "kind",
                    "match": {"any": ["text", "table"]},
                }
            ],
        }

        liste_questions = questions(modele)

        if not entrainement:
            liste_questions = liste_questions[:6]

        vecteurs = model.get_text_embedding_batch([q[0] for q in liste_questions])

        for question, vecteur in zip(
            liste_questions,
            vecteurs,
            strict=True,
        ):
            resultats = store.call(
                "POST",
                "points/query",
                {
                    "query": list(map(float, vecteur)),
                    "using": "text",
                    "filter": filtres,
                    "limit": 256 if entrainement else nombre,
                    "with_payload": True,
                    "params": {"exact": True},
                },
            )

            candidats = []
            vus = set()

            query_id = hashlib.sha256(question[0].encode("utf-8")).hexdigest()

            for position, resultat in enumerate(resultats["points"], 1):
                passage = resultat["payload"]
                identifiant = passage["document_id"]
                metadata = passage["metadata"]

                if (
                    identifiant not in sous_ensemble
                    or metadata["document_id"] != identifiant
                    or passage["generation"] != generations[identifiant]
                    or not passage["id"].startswith(identifiant + ":")
                    or passage["kind"] not in ("text", "table")
                    or passage["id"] in vus
                ):
                    raise ValueError("Provenance incorrecte ou doublon")

                vus.add(passage["id"])

                pertinence, raison = proposer_annotation(
                    passage,
                    cible,
                    question,
                )

                exemple = {
                    "query_id": query_id,
                    "query": question[0],
                    "target_document_id": cible,
                    "target_model": modele,
                    "passage_id": passage["id"],
                    "passage": passage["content"],
                    "document_id": identifiant,
                    "source": (sous_ensemble[identifiant] + ".pdf"),
                    "page": metadata["page"],
                    "kind": passage["kind"],
                    "generation": generations[identifiant],
                    "pipeline_signature": signature,
                    "retrieval_rank": position,
                    "retrieval_score": resultat["score"],
                    "candidate_method": "bge_m3_qdrant",
                    "injected": False,
                    "dataset": "industrie",
                    "origin": "synthetique",
                    "split": groupe,
                    "suggested_relevance": pertinence,
                    "suggested_reason": raison,
                    "relevance": None,
                    "verified": False,
                    "human_verified": False,
                    "annotation_status": "pending",
                    "annotation_reason": "",
                }

                candidats.append(exemple)

            if len(candidats) < nombre:
                raise ValueError(f"Passages insuffisants pour {modele}")

            selection = candidats[:nombre]

            # Ajouter un passage positif uniquement
            # pour les exemples d'entrainement.
            if entrainement and not any(
                r["suggested_relevance"] == 2 for r in selection
            ):
                positif = next(
                    (r for r in candidats[nombre:] if r["suggested_relevance"] == 2),
                    None,
                )

                if positif:
                    selection[-1] = {
                        **positif,
                        "injected": True,
                        "candidate_method": "train_evidence_added",
                    }

            exemples.extend(selection)

        print(
            f"{numero}/30 | {modele} | {groupe} | {len(exemples)} paires",
            flush=True,
        )

    statistiques = Counter(r["split"] for r in exemples)

    if statistiques != {
        "train": 840,
        "validation": 180,
        "test": 180,
    }:
        raise ValueError("Repartition incorrecte")

    if len({r["query_id"] for r in exemples}) != 204:
        raise ValueError("Nombre de questions incorrect")

    if len({(r["query_id"], r["passage_id"]) for r in exemples}) != 1200:
        raise ValueError("Paires dupliquees")

    return exemples


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--check",
        action="store_true",
    )

    args = parser.parse_args()

    if os.getenv("MAINTIDOC_INDEX") != "qdrant":
        raise SystemExit("Executer dans le conteneur API Qdrant.")

    from maintidoc.ingest import SIGNATURE
    from maintidoc.models import BGE
    from maintidoc.qdrant_store import QdrantStore
    from scripts.run_container import load_settings

    print("===== DATASET INDUSTRIEL MAINTIDOC =====")

    documents = inventaire()

    if not args.check and (
        OUTPUT.exists() or OUTPUT.with_name("verifies.jsonl").exists()
    ):
        raise SystemExit("Dataset deja present. Aucun ecrasement.")

    settings = load_settings(os.environ["MAINTIDOC_SESSION_FILE"])

    with httpx.Client(
        base_url="http://127.0.0.1:8004",
        trust_env=False,
        timeout=60,
        headers={"Authorization": "Bearer " + settings["web_key"]},
    ) as api:

        def post(route):
            response = api.post(
                route,
                json={"external_user_id": (settings["external_user_id"])},
            )

            response.raise_for_status()
            return response.json()

        def verifier_acces():
            if post("/session")["user_id"] != settings["user_id"]:
                raise ValueError("Session incorrecte")

            autorises = {item["id"] for item in post("/documents")["documents"]}

            absents = [
                nom
                for identifiant, nom in documents.items()
                if identifiant not in autorises
            ]

            print(f"{30 - len(absents)}/30 PDF visibles")

            if absents:
                raise SystemExit("Absents ou sans acces : " + ", ".join(absents))

        verifier_acces()

        store = QdrantStore()

        try:
            generations = {}

            for identifiant, nom in documents.items():
                manifestes = list(
                    store.scroll(
                        role="manifest",
                        id=identifiant,
                    )
                )

                if (
                    len(manifestes) != 1
                    or manifestes[0]["signature"] != SIGNATURE
                    or manifestes[0]["name"] != nom + ".pdf"
                ):
                    raise ValueError(f"Manifeste incorrect : {nom}")

                generations[identifiant] = manifestes[0]["generation"]

            print("30 manifestes compatibles.")

            if args.check:
                print("Verification terminee.")
                return

            print("Chargement BGE-M3...")

            exemples = generer(
                store,
                BGE(),
                documents,
                generations,
                SIGNATURE,
            )

            verifier_acces()

            for identifiant, generation in generations.items():
                if store.active(identifiant) != {
                    "document_id": identifiant,
                    "generation": generation,
                }:
                    raise ValueError("Index modifie pendant la generation.")

        finally:
            store.client.close()

    OUTPUT.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT.open("x", encoding="utf-8") as fichier:
        for exemple in exemples:
            fichier.write(
                json.dumps(
                    exemple,
                    ensure_ascii=False,
                    allow_nan=False,
                )
                + "\n"
            )

    stats = Counter(r["suggested_relevance"] for r in exemples)

    positifs = {r["query_id"] for r in exemples if r["suggested_relevance"] == 2}

    print("\n========== BILAN ==========")
    print("Documents : 30")
    print("Questions : 204")
    print("Paires candidates :", len(exemples))
    print("Entrainement : 840")
    print("Validation : 180")
    print("Test : 180")
    print("Suggestions non pertinentes :", stats[0])
    print("Suggestions partielles :", stats[1])
    print("Suggestions pertinentes :", stats[2])
    print("Questions sans positif detecte :", 204 - len(positifs))
    print("Annotations humaines : 0")
    print("Fichier :", OUTPUT)
    print("Generation terminee avec succes.")


if __name__ == "__main__":
    main()
