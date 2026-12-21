"""Indices de diplôme et d'expérience explicites dans les annonces et les CV."""

import re

from .alternatives import partition_alternatives


_DEGREES = re.compile(
    r"\b(?:formation sup[ée]rieure|bac *\+? *[2-5]\b(?: *(?:ou|/|à) *(?:bac *)?\+? *[2-5]\b){0,3})\b", re.I
)
_SUBJECT = (
    r"(?:comptabilit[ée]|gestion(?: des op[ée]rations)?|finance|logistique|supply chain|transport|"
    r"management des op[ée]rations|ing[ée]nierie(?: industrielle)?|marketing(?: digital)?|contr[ôo]le de gestion|"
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
_PENDING_SUBJECT = re.compile(
    r"\s+(?:en|de|option|specialite)(?:\s+(?!(?:et|ou|puis)\b)[a-z'-]+){1,5}"
    r"[\s,(-]+(?:en cours|en preparation|non obtenu)\b"
)


def diploma_pending(before: str, after: str, term: str = "", excerpt: str = "") -> bool:
    if _DIPLOMA_BEFORE.search(before) or _DIPLOMA_AFTER.match(after) or _PENDING_SUBJECT.match(after):
        return True
    # Une spécialité du catalogue, comme « comptabilité », peut couper le contexte immédiat.
    if not term or not after.strip():
        return False
    return any(_PENDING_SUBJECT.match(excerpt, match.end())
               for match in re.finditer(r"\b" + re.escape(term) + r"\b", excerpt)
               if excerpt.startswith(after, match.end()))


def higher_bac_levels(identifier: str, before: str, after: str) -> range:
    """Seul un minimum explicite autorise un niveau supérieur au diplôme demandé."""
    level = re.fullmatch(r"diplome_bac([2-5])", identifier)
    if level and (re.search(r"\b(?:au moins|minimum)(?: de)?\s*:?\s*$", before)
                  or re.match(r"^\s+(?:minimum|au minimum|au moins|ou plus)\b", after)):
        return range(int(level[1]) + 1, 6)
    return range(0)


def partition_degrees(text: str, resolve, study_fields: set[str]) -> tuple[str, list[dict]]:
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
                study_fields.add(subjects[0])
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

# Seule une expérience effectivement exercée au poste cité peut valider
# automatiquement « poste similaire ». Les équivalences restent à examiner.
SIMILAR_ROLE = re.compile(
    r"\bexperience(?: professionnelle)?(?: confirmee| averee| significative)? "
    r"(?:dans|sur|a) (?:une? )?(?:poste|fonction|perimetre|role) (?:similaire|equivalent|comparable)e?\b"
)
_ROLE_HELD = re.compile(
    r"\bj'ai (?:travaille|exerce|ete|occupe le poste)"
    r"(?: (?:(?:pendant|durant) )?[\w-]+ (?:ans?|annees?|mois))?"
    r" (?:comme|en tant que|au poste de|de) (?P<title>[a-z][\w'-]*(?: +[\w'-]+){0,6})"
)
_TITLE_END = re.compile(r" +(?:chez|pour|dans|pendant|durant|depuis|au sein|avec|et|a) +")


def held_role(cv: str, introduction: str, confirmed: bool, fold):
    """Renvoyer la preuve du poste et le résultat de la comparaison littérale."""
    reference = fold(introduction).replace('(e)', '').replace('ressources humaines', 'rh')
    fallback = None
    for clause in re.split(r"[.;!?\n]", cv):
        folded = fold(clause)
        role = _ROLE_HELD.search(folded)
        if not role or OTHER_EXPERIENCE.search(folded):
            continue
        title = _TITLE_END.split(role["title"], maxsplit=1)[0]
        if len(title) < 4 or title in {"assistant", "technicien", "stagiaire", "responsable", "charge"}:
            continue
        term = clause[role.start("title"):role.start("title") + len(title)]
        start = max(0, role.start("title") - 100)
        evidence = {"term": term, "excerpt": clause[start:start + 240].strip(), "method": "literal"}
        fallback = (False, evidence)
        title = title.replace('ressources humaines', 'rh')
        if confirmed and not re.search(r"\b(?:senior|confirmee?|experimentee?|[\w-]+ (?:ans|annees))\b", folded):
            continue
        if re.search(r"\b" + re.escape(title) + r"\b", reference):
            return True, evidence
    return fallback or (False, None)
