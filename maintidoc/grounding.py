"""Validation structurelle des citations, indépendante du LLM."""

import re

UNKNOWN = "Les documents retrouvés ne permettent pas de répondre avec des références vérifiables."


def validate_answer(answer, sources):
    citations = set(re.findall(r"\[S(\d+)\]", answer))
    allowed = {str(i) for i in range(1, len(sources) + 1)}
    body = re.sub(r"\[S\d+\]", "", answer).strip()
    if not citations or not citations.issubset(allowed) or not re.search(r"\w", body):
        return UNKNOWN, []
    return answer, [
        sources[int(i) - 1] | {"label": f"S{i}"} for i in sorted(citations, key=int)
    ]
