"""Repérage local de formulations métier et de variantes orthographiques."""

from __future__ import annotations

import re
from collections import defaultdict


_LINK = r"\s+(?:(?:de|du|des|la|le|les|un|une|nos|vos|aux|avec|pour|sur|en)\s+|[dl]'){0,4}"


def _action_object(action: str, target: str) -> str:
    return rf"\b(?:{action}){_LINK}(?:{target})\b"


_CONCEPTS = {
    "communication": (
        r"\b(?:bon|excellent) relationnel\b",
    ),
    "gestion_formations": (
        _action_object(r"(?:organis|planifi|ger)(?:er|e|ais|ons|ent)", r"formations?(?: du personnel| des salaries)?"),
    ),
    "contrats_travail": (
        _action_object(r"(?:prepar|redig|ger)(?:er|e|ais|ons|ent)|suivi|suivre", r"contrats? de travail"),
    ),
    "gestion_incidents": (
        _action_object(r"(?:trait|ger|diagnostiqu)(?:er|e|ais|ons|ent)|resoudre|resolu", r"incidents?"),
    ),
    "documentation_interventions": (
        _action_object(r"document(?:er|e|ais|ons|ent)", r"(?:interventions?|procedures?)"),
    ),
    "reporting": (
        r"\b(?:rendre compte|rendu compte) de l'activite\b",
    ),
    "resolution_problemes": (
        _action_object(r"resoudre|resolu|resolv(?:ais|ons|ent)", r"problemes?"),
    ),
    "documentation_technique": (
        r"\bdocuments? techniques?\b",
    ),
    "analyse_ecarts": (
        _action_object(r"analys(?:er|e|ais|ons|ent)|expliqu(?:er|e|ais|ons|ent)", r"ecarts?"),
        r"\banalys(?:er|e|ons) (?:les resultats, )?les couts et les ecarts\b",
    ),
    "suivi_productivite": (
        _action_object(r"suivre|suivi|mesurer|mesure|analyser|analyse", r"productivite"),
    ),
    "objectifs_commerciaux": (
        _action_object(r"suivre|suivi|pilot(?:er|e)", r"objectifs commerciaux"),
        r"\bobjectifs commerciaux(?= (?:atteints|suivis|mesures)\b)",
    ),
    "rentabilite": (
        _action_object(r"suivre|suivi|analys(?:er|e)|evalu(?:er|e)", r"rentabilite"),
    ),
    "previsions_financieres": (
        r"\bprevisions(?= et (?:les |des )?plans? a moyen terme\b)",
        r"\bprevisions(?= (?:de tresorerie|de chiffre d'affaires|de depenses)\b)",
    ),
    "parametrage_erp": (
        r"\bparametrage (?:des? |d')[^.;!?\n]{1,65} (?:sur|dans|via) (?:un |l')?erp\b",
    ),
    "tableaux_bord": (
        _action_object(r"(?:elabor|produis|cre|concev|prepar)(?:er|e|ais|ons|ent)|produire|produit|concu|concevoir|mettre en place|mis en place",
                       r"tableaux? de bord"),
    ),
    "organisation": (
        r"\borganisation(?=(?:,| et) (?:rigueur|discretion|autonomie|polyvalence|reactivite)\b)",
    ),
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
    "facturation": (
        _action_object(r"(?:ger|trait|control|verifi|edit|enregistr)(?:er|e|es|ait|ais|ons|ent)|"
                       r"etablir|etabli|emettre|emis|saisi|saisir", r"factures?"),
        r"\bfactures? (?:clients?|fournisseurs?)(?: et (?:clients?|fournisseurs?))?\b",
    ),
    "suivi_reglements": (
        _action_object(r"suivi|suivre|suiv(?:ais|ait|ons|aient)|control(?:er|e|ais|ait)|pointer|pointe",
                       r"(?:encaissements?|paiements?|reglements?)(?! (?:interieurs?|internes?|sportifs?|de securite))"),
    ),
    "cloture_comptable": (
        r"\bclotures? (?:mensuelles?|annuelles?|trimestrielles?)\b",
        _action_object(r"clotur(?:er|e|ais|ait|ons)", r"(?:comptes|exercice comptable)"),
    ),
    "archivage_comptable": (
        _action_object(r"(?:archiv|class)(?:er|e|ais|ait|ons|ent)", r"(?:pieces|documents|justificatifs) comptables"),
    ),
    "controle_justificatifs": (
        _action_object(r"(?:verifi|control)(?:er|e|ais|ait|ons|ent)", r"(?:pieces )?justificati(?:fs?|ves?)"),
    ),
    "service_client": (
        r"\brelations?\s+(?:avec\s+(?:la\s+|les\s+)?)?(?:clientele|clients?)\b",
        _action_object(r"traitement|trait(?:er|ees?|es?|ent|ais|ons)|reponses?|repond(?:re|u|s|ent|ais|ons)|resolution|prise\s+en\s+charge",
                       r"(?:demandes?|reclamations?|requetes?)\s+(?:des\s+|de\s+la\s+)?(?:clients?|clientele)"),
    ),
    "gestion_stocks": (
        _action_object(r"control(?:er|ees?|es?|ent)|controle|inventori(?:er|ees?|es?|ent)|inventaires?|suivi|suivre|"
                       r"ger(?:er|e|ais|ait|ons|ent)",
                       r"(?:niveaux?\s+de\s+)?stocks?"),
    ),
    "operations_entrepot": (
        r"\breception(?: des? (?:marchandises|colis))?,? (?:le )?stockage,? "
        r"(?:(?:la )?preparation (?:de commandes )?)?et (?:l')?expedition\b",
        r"\breception (?:des? marchandises |des? colis )?(?:et |a l')expedition\b",
        _action_object(r"(?:pilot|ger|supervis|coordonn)(?:er|e|ais|ait|ons|ent)", r"entrepots?"),
    ),
    "gestion_transport": (
        _action_object(r"(?:organis|planifi|ger|coordonn)(?:er|e|ais|ait|ons|ent)", r"transports?\b(?! (?:en commun|scolaire))"),
    ),
    "negociation": (
        _action_object(r"negoci(?:er|e|ais|ait|ons|ent)", r"(?:transporteurs?|fournisseurs?|prestataires?|tarifs?|contrats?)"),
    ),
    "leadership": (
        _action_object(r"(?:encadr|dirig|supervis|manag)(?:er|e|ais|ait|ons|ent)", r"equipes?"),
    ),
    "gestion_projet": (
        r"\bsuivi des projets (?:informatiques|techniques|industriels)\b",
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
        r"\bprojet(?: universitaire| professionnel)? en binome\b",
        r"\b(?:travaill(?:er|ees?|es?|ent)|collabor(?:er|ees?|es?|ent)|collaboration)\s+"
        r"(?:en\s+(?:equipe|binome)|avec\s+(?:une|des|les)\s+equipes?)\b",
    ),
    "tests_unitaires": (
        r"\b(?:test(?:er|ees?|es?|ent)|verifi(?:er|ees?|es?|ent))\s+unitairement\b",
        r"\btest(?:e|er|ais|ons)\s+(?:chaque|les)\s+(?:fonctions?|methodes?|composants?)\s+"
        r"(?:isolement|en isolation)\b",
    ),
    "community_management": (
        _action_object(r"(?:anim|ger)(?:er|e|ais|ait|ons|ent|aient)", r"reseaux sociaux"),
        r"\b(?:maitrise|gestion et (?:le )?developpement) des (?:differents )?reseaux sociaux\b",
    ),
    "publicite_en_ligne": (
        r"\bcampagnes?(?= (?:google|meta|facebook) ads\b)",
    ),
    "creation_visuels": (
        _action_object(r"cre(?:er|e|ais|ait|ons|ent)|concu|concevoir|concev(?:ais|ait|ons)|"
                       r"realis(?:er|e|ais|ait|ons)", r"visuels"),
    ),
    "redaction_publicitaire": (
        _action_object(r"redig(?:er|e|eais|eait|eons)|ecrit|ecrire", r"(?:textes?|annonces?|messages?) publicitaires?"),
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
_TEST_PAIR = re.compile(r"\btests? unitaires? et (d'integration)\b")
_FOLLOWED_OBJECTIVES = re.compile(
    r"\b(?:suivre|suivi|pilot(?:er|e)) [^.;!?\n]{1,55} et (?:les |des )?(objectifs commerciaux)\b"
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
    for match in _TEST_PAIR.finditer(folded):
        yield match.start(1), match.end(1), "tests_integration"
    for match in _FOLLOWED_OBJECTIVES.finditer(folded):
        yield match.start(1), match.end(1), "objectifs_commerciaux"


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
