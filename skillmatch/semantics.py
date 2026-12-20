"""Repérage local de formulations métier et de variantes orthographiques."""

from __future__ import annotations

import re
from collections import defaultdict


_LINK = r"\s+(?:(?:de|du|des|la|le|les|un|une|nos|vos|aux|avec|pour|sur|en)\s+|[dl]'){0,4}"


def _action_object(action: str, target: str) -> str:
    return rf"\b(?:{action}){_LINK}(?:{target})\b"


_CONCEPTS = {
    "gestion_budget": (
        _action_object(r"preparation|prepar(?:er|ees?|es?|ent|ons|ais|ait)|elaboration|elabor(?:er|ees?|es?|ent|ons|ais|ait)|"
                       r"suivi|suivre|suiv(?:i|is|ait|aient|ons)|control(?:er|ees?|es?|ent)|"
                       r"ger(?:er|ees?|es?|ent|ait|ais|aient|ons)|construction",
                       r"budgets?(?:\s+previsionnels?)?"),
        r"\b(?:prepar|elabor|suiv|ger)(?:ais|ait|ions|ons|e|er)\s+chaque\s+"
        r"(?:mois|trimestre|annee)\s+(?:le|les|un|des)\s+budgets?\b",
    ),
    "rapprochement_bancaire": (
        _action_object(r"rapproch(?:er|e|ais|ons|ions)", r"ecritures?\s+(?:avec|des)\s+(?:les\s+)?releves?\s+bancaires?"),
    ),
    "service_client": (
        r"\brelations?\s+(?:avec\s+(?:la\s+|les\s+)?)?(?:clientele|clients?)\b",
        _action_object(r"traitement|trait(?:er|ees?|es?|ent|ais|ons)|reponses?|repond(?:re|u|s|ent|ais|ons)|resolution|prise\s+en\s+charge",
                       r"(?:demandes?|reclamations?|requetes?)\s+(?:des\s+|de\s+la\s+)?(?:clients?|clientele)"),
    ),
    "gestion_stocks": (
        _action_object(r"control(?:er|ees?|es?|ent)|controle|inventori(?:er|ees?|es?|ent)|inventaire|suivi|suivre",
                       r"(?:niveaux?\s+de\s+)?stocks?"),
    ),
    "gestion_projet": (
        _action_object(r"(?:coordin|pilot|planifi|organis)(?:er|ees?|es?|ent|ais|ons)|planification",
                       r"(?:jalons?\s+(?:de|du|des)\s+(?:nos\s+|[dl]')?)?projets?"),
    ),
    "analyse_donnees": (
        _action_object(r"analys(?:er|ees?|es?|ent)|exploration|explor(?:er|ees?|es?|ent)",
                       r"(?:jeu[x]?\s+de\s+)?donnees"),
        r"\banalyse(?= (?:et|ou) traitement des? donnees\b)",
    ),
    "data_processing": (
        _action_object(r"trait(?:er|ees?|es?|ent|ais|ons)|transform(?:er|ees?|es?|ent|ais|ons)",
                       r"(?:jeux? de )?donnees"),
        r"\btraitement(?= (?:et|ou) analyse des? donnees\b)",
    ),
    "data_quality": (
        _action_object(r"detect(?:er|e|ent|ons)|reper(?:er|e|ent|ons)|corrig(?:er|e|ent|eons)|"
                       r"identifi(?:er|e|ent|ons)|recherch(?:er|e|ent|ons)|controle|detection",
                       r"valeurs? (?:manquantes?|aberrantes?|nulles?)"),
    ),
    "visualisation_donnees": (
        _action_object(r"visualis(?:er|ees?|es?|ent)|represent(?:er|ees?|es?|ent)\s+graphiquement|"
                       r"representations?\s+graphiques?", r"(?:jeu[x]?\s+de\s+)?donnees"),
    ),
    "analyse_financiere": (
        _action_object(r"analyse|analys(?:er|ees?|es?|ent)|examen|examin(?:er|ees?|es?|ent)",
                       r"(?:resultats?\s+financiers?|comptes?\s+annuels?|etats?\s+financiers?)"),
    ),
    "comptabilite": (
        _action_object(r"saisie|sais(?:ir|ies?|it|issent)|passage|pass(?:er|ees?|es?|ent)|enregistr(?:er|ees?|es?|ent)",
                       r"ecritures?\s+comptables?"),
    ),
    "travail_equipe": (
        r"\b(?:travaill(?:er|ees?|es?|ent)|collabor(?:er|ees?|es?|ent)|collaboration)\s+"
        r"(?:en\s+(?:equipe|binome)|avec\s+(?:une|des|les)\s+equipes?)\b",
    ),
    "tests_unitaires": (
        r"\b(?:test(?:er|ees?|es?|ent)|verifi(?:er|ees?|es?|ent))\s+unitairement\b",
        r"\btest(?:e|er|ais|ons)\s+(?:chaque|les)\s+(?:fonctions?|methodes?|composants?)\s+"
        r"(?:isolement|en isolation)\b",
    ),
    "community_management": (
        _action_object(r"anim(?:er|e|ais|ons)|ger(?:er|e|ais|ons)", r"reseaux sociaux"),
    ),
    "redaction_web": (
        _action_object(r"redig(?:er|e|eais|eons)|ecriv(?:ais|ons)|ecrire|ecrit", r"(?:contenus?|articles?)\s+"
                       r"(?:web|en ligne|(?:pour |sur )?(?:le web|(?:le |un |du )site))"),
    ),
    "cybersecurite": (
        _action_object(r"securisation|securis(?:er|ees?|es?|ent)|protection|proteg(?:er|ees?|es?|ent)",
                       r"systemes?\s+d'information(?:s)?"),
    ),
}
_CONCEPT_PATTERNS = tuple(
    (identifier, re.compile("|".join(patterns))) for identifier, patterns in _CONCEPTS.items()
)
_TECH_WORD = re.compile(r"(?<![\w+#])[a-z]{5,25}(?![\w+#])")
_MODEL_PAIR = re.compile(
    r"\bmodeles? (?:descriptifs? (?:et|ou) (?P<predictif>predictifs?)|"
    r"predictifs? (?:et|ou) (?P<descriptif>descriptifs?))\b"
)


def concept_spans(folded: str):
    """Les deux éléments du concept doivent apparaître dans un même passage."""
    for identifier, pattern in _CONCEPT_PATTERNS:
        for match in pattern.finditer(folded):
            yield match.start(), match.end(), identifier
    # Le premier modèle est déjà une entrée du catalogue. Garder le second adjectif
    # à sa position d'origine pour conserver l'extrait, la négation et la priorité du groupe.
    for match in _MODEL_PAIR.finditer(folded):
        adjective = match.lastgroup
        yield match.start(adjective), match.end(adjective), f"modeles_{adjective}s"


def _deletions(word: str):
    yield word
    for index in range(len(word)):
        yield word[:index] + word[index + 1:]


def spelling_index(aliases: dict, catalog: dict) -> dict[str, set[tuple[str, str]]]:
    """Index des suppressions pour les noms techniques distinctifs du catalogue."""
    index = defaultdict(set)
    for alias, (identifier, spellings) in aliases.items():
        category = catalog[identifier]["category"]
        if spellings is not None or category not in {"Langage", "Outil"}:
            continue
        if not re.fullmatch(r"[a-z]{6,24}", alias):
            continue
        for signature in _deletions(alias):
            index[signature].add((alias, identifier))
    return dict(index)


def _one_edit(word: str, label: str) -> bool:
    """Une insertion, une suppression, une substitution ou une transposition adjacente."""
    if len(word) == len(label):
        different = [i for i, (first, second) in enumerate(zip(word, label)) if first != second]
        if len(different) == 1:
            return True
        if len(different) == 2:
            left, right = different
            return right == left + 1 and word[left] == label[right] and word[right] == label[left]
        return False
    if len(word) > len(label):
        word, label = label, word
    if len(label) != len(word) + 1:
        return False
    first_difference = next((i for i, (a, b) in enumerate(zip(word, label)) if a != b), len(word))
    return word[first_difference:] == label[first_difference + 1:]


def spelling_spans(folded: str, index: dict, aliases: dict):
    for match in _TECH_WORD.finditer(folded):
        word = match[0]
        if word in aliases:
            continue
        candidates = {
            identifier
            for signature in _deletions(word)
            for label, identifier in index.get(signature, ())
            if _one_edit(word, label)
        }
        if len(candidates) == 1:
            yield match.start(), match.end(), next(iter(candidates))
