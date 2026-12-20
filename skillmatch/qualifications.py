"""Indices de diplôme et d'expérience explicites dans les annonces et les CV."""

import re

from .alternatives import partition_alternatives


_DEGREES = re.compile(
    r"\b(?:formation sup[ée]rieure|bac *\+? *[2-5]\b(?: *(?:ou|/|à) *(?:bac *)?\+? *[2-5]\b){0,3})\b", re.I
)
_SUBJECT = (
    r"(?:comptabilit[ée]|gestion(?: des op[ée]rations)?|finance|logistique|supply chain|transport|"
    r"management des op[ée]rations|ing[ée]nierie(?: industrielle)?|marketing(?: digital)?|"
    r"communication|digital|informatique|(?:domaine )?[ée]quivalent)"
)
_SUBJECT_LIST = re.compile(
    rf" +en +{_SUBJECT}(?: *, *{_SUBJECT}){{0,6}} +ou +{_SUBJECT}\b", re.I
)
_DIPLOMA_BEFORE = re.compile(
    r"\b(?:(?:je |j')(?:vise|souhaite|compte|envisage|prevois|espere|voudrais)|"
    r"(?:pas|jamais|sans)(?: (?:encore|avoir))? (?:obtenu|valide|termine|decroche)|"
    r"(?:mon|ma|un|une|mes|les) (?:collegues?|tuteur|responsable|manager)|"
    r"(?:projet|objectif|candidat|candidature|inscription|preparation) (?:de|a|au|en|pour))\b"
    r"(?:(?!\bje\b|\bj').){0,50}$"
)
_DIPLOMA_AFTER = re.compile(
    r"^\s*(?:(?:que je )?n'ai (?:pas|jamais) |(?:non|pas|jamais) (?:encore )?)"
    r"(?:obtenu|valide|termine|decroche)\b|^\s*(?:abandonne|en projet|a obtenir)\b"
)


def diploma_pending(before: str, after: str) -> bool:
    return bool(_DIPLOMA_BEFORE.search(before) or _DIPLOMA_AFTER.match(after))


def partition_degrees(text: str, resolve) -> tuple[str, list[dict]]:
    """Traiter les niveaux coordonnés comme une seule alternative, en gardant la citation d’origine."""
    choices = []
    lines = []
    for line in text.splitlines():
        offset = 0
        pieces = []
        for match in _DEGREES.finditer(line):
            levels = [int(n) for n in re.findall(r"[2-5]", match[0])]
            if len(levels) == 2 and "à" in match[0].lower():
                levels = range(min(levels), max(levels) + 1)
            pieces.append(line[offset:match.start()])
            offset = match.end()
            # Les spécialités alternatives du diplôme ne sont pas des compétences cumulatives.
            if subjects := _SUBJECT_LIST.match(line, offset):
                offset = subjects.end()
            if len(levels) <= 1:
                pieces.append(match[0])
                continue
            pair = " ou ".join(f"Bac+{level}" for level in levels)
            context = line[max(0, match.start() - 70):min(len(line), offset + 60)]
            _, groups = partition_alternatives(pair, lambda _, branches: resolve(context, branches))
            if not groups:
                pieces.append(match[0])
                continue
            group, = groups
            for item in (group, *group["alternatives"]):
                item["offer_evidence"] = {"term": match[0], "excerpt": context, "method": "literal"}
            choices.append(group)
            pieces.append("\n")
        lines.append("".join(pieces) + line[offset:])
    return "\n".join(lines), choices


DOMAIN_LINK = re.compile(
    r"\s*(?:(?:minimum|au moins)\s+)?(?:d'experience(?: professionnelle)?\s+)?"
    r"(?:(?:en|de|dans le|dans la|dans l')\s*(?:developpement|programmation|administration|gestion)"
    r"(?: (?:en|avec|sur|de|des|du))?|dans (?:le|la)|dans l')\s*"
)
EXPERIENCE_PREFIX = re.compile(
    r"^\W*(?:(?:une |avec une )?experience(?: professionnelle| confirmee| similaire)?\s*"
    r"(?::\s*)?(?:de |d')?)?(?:minimum |au moins |plus de )?$"
)
EXPERIENCE_SUFFIX = re.compile(
    r"^\s*(?:d'experience(?: professionnelle)?\s*)?(?:(?:minimum|au minimum|au moins|exigee?s?|requise?s?)\s*)?"
    r"(?:dans (?:une? (?:fonction|poste) similaire|un poste equivalent))?\W*$"
)
OTHER_EXPERIENCE = re.compile(
    r"\b(?:collegues?|prestataires?|manager|mon equipe|mon responsable|je (?:re)?cherche|"
    r"je souhaite|objectif|souhaite|vise|jamais|aucune?|pas|sans|moins de|en formation)\b"
)
