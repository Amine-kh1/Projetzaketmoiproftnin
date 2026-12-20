"""Regroupe les choix explicites d'une offre sans multiplier leurs poids."""

from __future__ import annotations

from collections.abc import Callable
from hashlib import blake2b
import re


_BREAK = re.compile(r"\n|[.!?;](?=\s|$)|\b(?:mais|tandis que|alors que|en revanche|cependant|toutefois)\b", re.I)
_OR = re.compile(r"\bou(?:\s+bien)?\b", re.I)
_EITHER = re.compile(r"\bsoit\s+", re.I)
_BULLET = re.compile(r"^\s*(?:[-–—*•]\s*|\d{1,2}[.)]\s+)?")
_PARENTHESIS = re.compile(r"\([^()\n]{3,240}\)")
_END_AND = re.compile(r"\bet\s*$", re.I)
_START_AND = re.compile(r"^\s*et\b", re.I)
_STATUS_RANK = {"missing": 0, "uncertain": 1, "matched": 2}


def _branches(clause: str) -> list[str]:
    # Les traits obliques seuls, « et/ou » et les énumérations ambiguës restent hors de ce parseur.
    either = list(_EITHER.finditer(clause))
    if len(either) > 1 and not _OR.search(clause):
        prefix = clause[:either[0].start()]
        parts = [
            clause[marker.end():either[index + 1].start() if index + 1 < len(either) else len(clause)].strip(" ,")
            for index, marker in enumerate(either)
        ]
        parts[0] = prefix + parts[0]
    else:
        parts = _OR.split(clause)
        if parts:
            parts[0] = _EITHER.sub("", parts[0], count=1)
    return [part.strip() for part in parts] if 2 <= len(parts) <= 8 and all(part.strip() for part in parts) else []


def _group(clause: str, resolve: Callable[[str, list[str]], list[dict] | None]) -> dict | None:
    if len(clause) > 240 or not (branches := _branches(clause)):
        return None
    options = resolve(clause, branches)
    if not options or len({item["id"] for item in options}) != len(options):
        return None

    key = "\0".join(sorted(item["id"] for item in options))
    identifier = "alternative_" + blake2b(key.encode("utf-8"), digest_size=10).hexdigest()
    strongest = max(options, key=lambda item: item["weight"])
    best = max(options, key=lambda item: _STATUS_RANK[item["status"]])
    status = best["status"]
    if status == "matched":
        reason = f"Une seule option suffit. Le CV confirme « {best['name']} »."
    elif status == "uncertain":
        reason = f"Une seule option suffit. La mention de « {best['name']} » reste à confirmer."
    else:
        reason = "Une seule option suffit. Aucune des options demandées n’a été repérée dans le CV."
    return {
        "id": identifier,
        "name": " ou ".join(item["name"] for item in options),
        "category": "Alternative",
        "priority": strongest["priority"],
        "weight": strongest["weight"],
        "status": status,
        "reason": reason,
        "offer_evidence": {"term": clause, "excerpt": clause, "method": "literal"},
        "cv_evidence": best["cv_evidence"],
        "alternatives": options,
    }


def _find_groups(clause: str, resolve: Callable[[str, list[str]], list[dict] | None]):
    lead = _BULLET.match(clause).end()
    body = clause[lead:].rstrip()
    if body.startswith("(") and body.endswith(")") and _PARENTHESIS.fullmatch(body):
        inner = body[1:-1].strip()
        if group := _group(inner, resolve):
            yield lead, lead + len(body), group
        return
    if group := _group(body, resolve):
        yield lead, lead + len(body), group
        return

    # Les parenthèses peuvent délimiter clairement un choix au sein d'une exigence cumulative.
    for match in _PARENTHESIS.finditer(body):
        if not (_END_AND.search(body[:match.start()]) or _START_AND.match(body[match.end():])):
            continue
        inner = match[0][1:-1].strip()
        if group := _group(inner, resolve):
            yield lead + match.start(), lead + match.end(), group


def partition_alternatives(text: str, resolve: Callable[[str, list[str]], list[dict] | None]) -> tuple[str, list[dict]]:
    """Retire du texte d'analyse ordinaire les groupes qui ont pu être résolus en entier."""
    if not (_OR.search(text) or _EITHER.search(text)):
        return text, []
    groups = []
    remnants = []
    clause_start = 0
    keep_from = 0
    for boundary in (*_BREAK.finditer(text), None):
        clause_end = boundary.start() if boundary else len(text)
        for left, right, group in _find_groups(text[clause_start:clause_end], resolve):
            remnants.extend((text[keep_from:clause_start + left], "\n"))
            groups.append(group)
            keep_from = clause_start + right
        if boundary:
            clause_start = boundary.end()
    if not groups:
        return text, []
    remnants.append(text[keep_from:])
    return "".join(remnants), groups
