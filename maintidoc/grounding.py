"""Validation des citations et gestion des incertitudes documentaires."""

import re

UNKNOWN = (
    "Les documents retrouvés ne permettent pas de répondre "
    "avec des références vérifiables."
)

ABSENT = "Les extraits consultés ne donnent pas cette information."

CLARIFY = (
    "Pouvez-vous préciser l'équipement, le code ou la caractéristique recherchée ?"
)

NO_EVIDENCE = (UNKNOWN, ABSENT, CLARIFY)


# Détection des citations documentaires.
_GROUP = re.compile(r"\[\s*(S[0-9]+(?:\s*,\s*S[0-9]+)*)\s*\]")


def parse_citations(answer):
    """Uniformiser les citations et refuser les références mal formées."""

    body = _GROUP.sub(" ", answer)

    if re.search(r"\[\s*S\s*[0-9]", body) or not re.search(r"\w", body):
        return answer, set()

    labels = set()

    def expand(match):
        items = [item.strip() for item in match[1].split(",")]

        labels.update(items)

        return " ".join(f"[{item}]" for item in items)

    return _GROUP.sub(expand, answer), labels


def clean_answer(answer):
    """Supprimer un marqueur parasite après une réponse citée."""

    answer = answer.strip()

    # Exemple :
    # Puissance nominale : 15 kW [S1]. INFORMATION ABSENTE
    # devient :
    # Puissance nominale : 15 kW [S1].

    answer = re.sub(
        r"(\[S\d+\][.!?]?)\s+INFORMATION\s+ABSENTE[.!]?\s*$",
        r"\1",
        answer,
        flags=re.IGNORECASE,
    )

    return answer.strip()


def validate_answer(answer, sources):
    """Vérifier les citations et la cohérence structurelle de la réponse."""

    # Nettoyage de la réponse générée.
    answer = clean_answer(answer)

    # Refuser les réponses vides.
    if not answer:
        return UNKNOWN, []

    # Refuser les marqueurs contradictoires restants.
    if re.search(
        r"\bINFORMATION\s+ABSENTE\b|"
        r"\bQUESTION\s+AMBIGU[ËE]\b",
        answer,
        re.IGNORECASE,
    ):
        return UNKNOWN, []

    # Analyse des citations.
    answer, labels = parse_citations(answer)

    citations = {label[1:] for label in labels}

    allowed = {str(i) for i in range(1, len(sources) + 1)}

    # Vérification des références.
    if not citations or not citations.issubset(allowed):
        return UNKNOWN, []

    # Retourner uniquement les sources citées.
    return answer, [
        sources[int(i) - 1] | {"label": f"S{i}"} for i in sorted(citations, key=int)
    ]


# Gestion des informations absentes et des questions ambiguës.
def abstention(text):
    """Détecter les réponses exprimant une absence d'information."""

    text = clean_answer(text)

    if text in NO_EVIDENCE:
        return text

    cleaned = _GROUP.sub("", text).strip(" .!:;\n\t").casefold()

    # Détection des demandes de clarification.
    if cleaned in {
        "question ambiguë",
        "question ambigue",
    }:
        return CLARIFY

    # Détection des informations absentes.
    if re.search(
        r"^information absente\b|"
        r"\bje ne sais pas\b|"
        r"\bne (?:permettent|permet) pas de répondre\b|"
        r"\bn[’']est pas (?:précisé|indiqué|mentionné|fourni|disponible)|"
        r"\baucune information disponible\b",
        cleaned,
    ):
        return ABSENT

    return None


# Détection des questions concernant les prix.
_PRICE = re.compile(
    r"\b(?:prix|co[uû]t|co[uû]te|tarif|combien vaut)\b",
    re.IGNORECASE,
)


# Détection des montants monétaires et des devises.
_MONEY = re.compile(
    r"(?<![\d.,])\d+(?:[.,\s\u00a0\u202f]\d+)*\s*"
    r"(?:€|\$|£|(?:euros?|eur|dirhams?|mad|dh|dhs|usd|"
    r"dollars?|gbp|chf)\b)",
    re.IGNORECASE,
)


def money_values(text):
    """Extraire les montants et normaliser les devises."""

    aliases = {
        "€": "eur",
        "euro": "eur",
        "euros": "eur",
        "dirham": "mad",
        "dirhams": "mad",
        "dh": "mad",
        "dhs": "mad",
        "dollar": "$",
        "dollars": "$",
        "£": "gbp",
    }

    values = set()

    for match in _MONEY.finditer(text.casefold()):
        amount, currency = re.fullmatch(
            r"([\d.,]+)(.+)",
            re.sub(r"\s+", "", match[0]),
        ).groups()

        values.add(
            (
                amount,
                aliases.get(currency, currency),
            )
        )

    return values


def supported_price(question, answer, cited):
    """Vérifier que le prix annoncé existe dans les sources citées."""

    # Les autres catégories de questions suivent
    # le processus de validation habituel.
    if not _PRICE.search(question):
        return True

    amounts = money_values(answer)

    evidence = set()

    for source in cited:
        evidence.update(money_values(source.get("content", "")))

    # Refuser une réponse sans montant monétaire
    # ou contenant un montant absent des sources.
    return bool(amounts) and amounts <= evidence
