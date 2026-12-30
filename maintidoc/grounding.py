"""Validation structurelle des citations, indépendante du LLM."""

import re

UNKNOWN = "Les documents retrouvés ne permettent pas de répondre avec des références vérifiables."


_GROUP = re.compile(r"\[\s*(S[0-9]+(?:\s*,\s*S[0-9]+)*)\s*\]")


def parse_citations(answer):
    """Uniformise les groupes et refuse toute référence numérique mal formée."""
    body = _GROUP.sub(" ", answer)
    if re.search(r"\[\s*S\s*[0-9]", body) or not re.search(r"\w", body):
        return answer, set()
    labels = set()

    def expand(match):
        items = [item.strip() for item in match[1].split(",")]
        labels.update(items)
        return " ".join(f"[{item}]" for item in items)

    return _GROUP.sub(expand, answer), labels


def validate_answer(answer, sources):
    answer, labels = parse_citations(answer)
    citations = {label[1:] for label in labels}
    allowed = {str(i) for i in range(1, len(sources) + 1)}
    if not citations or not citations.issubset(allowed):
        return UNKNOWN, []
    return answer, [
        sources[int(i) - 1] | {"label": f"S{i}"} for i in sorted(citations, key=int)
    ]
