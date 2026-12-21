"""Transparent French-first extraction and comparison of CV and offer text."""

from __future__ import annotations

import json
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from . import qualifications
from .alternatives import partition_alternatives
from .documents import prepare_text
from .open_requirements import find_open_requirements
from .scoring import calculate_coverage
from .semantics import concept_spans, spelling_index, spelling_spans


_CATALOG = {
    item["id"]: item
    for item in json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
}
_WEIGHTS = {"required": 3, "standard": 2, "preferred": 1}
_SECTION_TITLES = {
    "other": "Autres informations",
    "missions": "Missions",
    "required": "Prérequis",
    "preferred": "Compétences souhaitées",
}
_SECTION_HEADINGS = {
    "missions": (
        "missions", "vos missions", "les missions", "principales missions",
        "missions principales", "missions et responsabilités", "responsabilités", "vos responsabilités", "activités",
        "activités principales", "ce que vous ferez", "missions du poste", "vos responsabilités principales",
        "les missions du poste", "description des missions", "rôle et missions", "tâches principales",
    ),
    "required": (
        "prérequis", "pré requis", "profil recherché", "profil requis", "profil attendu",
        "votre profil", "profil souhaité", "critères de sélection", "profil et compétences",
        "profil", "exigences", "exigences du poste", "exigences obligatoires",
        "compétence requise", "compétences requises", "compétences attendues", "compétences obligatoires",
        "compétences indispensables", "qualifications requises", "critères obligatoires",
        "critères requis", "critères indispensables", "qualités requises", "obligatoire", "indispensable",
        "formation et expérience", "profil du candidat", "profil recherché pour ce poste",
        "compétences et qualités", "soft skills", "qualités personnelles", "savoir-être",
    ),
    "preferred": (
        "compétence souhaitée", "compétences souhaitées", "qualifications souhaitées", "critères souhaités",
        "compétences appréciées", "compétences facultatives", "compétences optionnelles", "qualités souhaitées",
        "souhaité", "souhaitée", "souhaités", "souhaitées", "atout", "atouts", "atouts appréciés", "atouts souhaités",
        "serait un plus", "un plus", "les plus", "bonus", "apprécié", "facultatif", "optionnel",
    ),
    "other": (
        "autres informations", "à propos", "à propos de nous", "contexte", "notre entreprise", "l'entreprise",
        "l'offre", "présentation", "présentation de l'entreprise", "avantages", "conditions",
        "conditions de travail", "candidature", "comment postuler", "compétences",
        "compétences techniques", "compétences recherchées", "environnement technique",
        "stack", "stack technique", "technologies", "outils", "logiciels", "langages",
        "entreprise", "description du poste", "poste", "offre d'emploi",
    ),
}
_ENGLISH_SECTION_HEADINGS = {
    "missions": (
        "responsibilities", "key responsibilities", "your responsibilities", "job responsibilities",
        "what you'll do", "what you will do", "what you'll be doing", "your role", "about the role",
        "duties and responsibilities",
    ),
    "required": (
        "requirements", "job requirements", "minimum requirements", "required qualifications",
        "minimum qualifications", "basic qualifications", "required skills", "essential skills",
        "must have", "must haves", "what you'll need", "what you will need",
    ),
    "preferred": (
        "preferred qualifications", "preferred skills", "desirable qualifications", "desired skills",
        "nice to have", "nice to haves", "bonus points",
    ),
    "other": (
        "qualifications", "skills", "technical skills", "what you bring", "what you'll bring",
        "what we are looking for", "what we're looking for", "what we look for",
        "your skills", "your profile", "the role",
    ),
}
_ENGLISH_INFORMATIONAL_HEADINGS = {
    "about us", "about the company", "about our company", "company overview", "who we are", "our team",
    "benefits", "our benefits", "employee benefits", "what we offer", "perks", "perks and benefits",
    "perks & benefits", "benefits and perks", "salary and benefits", "compensation and benefits",
    "compensation & benefits", "why join us", "how to apply",
    "equal opportunity", "equal opportunity statement",
}
_ENGLISH_HEADINGS = {heading: kind for kind, headings in _ENGLISH_SECTION_HEADINGS.items() for heading in headings}
_ENGLISH_HEADINGS.update(dict.fromkeys(_ENGLISH_INFORMATIONAL_HEADINGS, "other"))
_ENGLISH_WAIVER = re.compile(
    r"\bno\b[^\n;!?]{0,160}?\b(?:required|needed|necessary|mandatory|expected)\b"
    r"|\b(?:not|never)\s+(?:strictly\s+)?(?:required|needed|necessary|mandatory|essential|expected)\b"
    r"|\b(?:do(?:es)? not|do(?:es)?n['’]t)\s+(?:need|require)\b|\bno need (?:for|to)\b",
    re.IGNORECASE,
)
_ENGLISH_CLAUSE_BREAK = re.compile(r"[;\n]|[.!?](?=\s|$)|\b(?:but|however|whereas)\b", re.IGNORECASE)
_DASHES = str.maketrans("’‘‐‑‒–—−", "''------")
_NON_ASCII = re.compile(r"[^\x00-\x7f]")
_ALIAS_SPACES = re.compile(r"[\s-]+")
_BREAK = re.compile(r"\n|[.!?;](?=\s|$)|\b(?:mais|tandis que|alors que|en revanche|cependant|toutefois)\b")
_CONTINUED_ACTION = re.compile(
    r"^\s*,?\s*(?:et|ou|ni|puis)\s+(?:(?:de |d')?(?:utilis|document|trait|pilot|control|developp|"
    r"assur|configur|cre|realis|analys|collabor|travaill|ger|suiv|effectu|prepar|negoci|encadr|"
    r"administr|organis|redig|anim|optimis|planifi|coordonn|factur|verifi|archiv|class|clotur)"
    r"(?:e|er|i|re|ent|ait|aient)|"
    r"(?:de |d')?(?:construit|construire|concu|concevoir|fait|faire))\b"
    r"|^\s+(?:pour|avec|via|sur|sous|dans)\s+(?:(?:la|le|les|des|une?)\s+|l')?$"
)
_JOIN = re.compile(
    r"(?:[\s/&+•-]|(?:,|\b(?:et|ou|ni|ainsi que)\b)"
    r"(?: (?:de|du|des|avec|sur|en|a)\b)?(?: (?:la|le|les)\b| [dl]')?)+"
)
_REQUIRED = re.compile(
    r"\b(?:obligatoire|imperative?|indispensable|exigee?|necessaire|requise?)s?\b"
    r"|\bau (?:moins|minimum)\b|\bminimum requis\b"
)
_PREFERRED = re.compile(
    r"\b(?:souhaite|souhaitable|apprecie|facultatif|facultative|optionnel|optionnelle|privilegie|"
    r"bienvenu|ideal)(?:e?s?|les)?\b|\b(?:atout|un plus|bonus|si possible)\b"
)
_OPTIONAL = re.compile(
    r"\b(?:non|pas)\s+(?:obligatoire|indispensable|exigee?|requise?)s?\b"
)
_NOT_REQUESTED = re.compile(
    r"\b(?:pas besoin|sans necessite|aucune? besoin)\s+(?:de\b|d')"
    r"|\bn'est pas (?:demande|necessaire|exige|requis)e?s?\b"
    r"|\baucune?\s+(?:experience|connaissance|maitrise)\b.{0,45}\b(?:requise?|exigee?|demandee?)\b"
)
_NEGATED_BEFORE = re.compile(
    r"\b(?:pas|jamais)\s+(?:encore\s+)?(?:eu\s+l'occasion\s+d(?:e\s+|')|pu\s+)"
    r"(?:utiliser|pratiquer|configurer|administrer|installer|deployer|travailler|programmer)"
    r"(?:\s+(?:avec|sur|en))?\s*$"
    r"|\b(?:aucune?|sans|pas de|pas d')\s*"
    r"(?:(?:experience|pratique|competences?|connaissances?|maitrise|formation|usage)\s+)?"
    r"(?:(?:en|de|du|des|sur|avec|dans)\s+|d')?(?:(?:la|le|les)\s+|l')?$"
    r"|\b(?:jamais|pas(?: encore)?|sans avoir|ni)\s+"
    r"(?:utilise|pratique|appris|etudie|travaille|administre|deploye|installe|configure|manipule|gere|developpe|"
    r"assure|fait|realise|construit|concu|cree|produit|pilote|suivi|documente|controle|maitrise|traite|"
    r"elabore|entraine|mis en place|mis en oeuvre|teste|employe|exploite|applique|valide|"
    r"saisi|enregistre|effectue|verifie|archive|classe|assiste a|encadre|supervise|redige|negocie|"
    r"dessine|modelise|prepare|parametre|analyse|resolu|organise|participe (?:a|aux|au)|"
    r"participe a (?:la |l')?(?:construction|creation|conception|mise en place))\s+"
    r"(?:(?:avec|sur|en|dans|de|du|des)\s+|d')?(?:(?:la|le|les|une?|des)\s+|l')?$"
    r"|\b(?:ne |n')\s*(?:connais|connait|maitrise|pratique|utilise|possede|sais|ai|avais)\b"
    r".{0,22}\b(?:pas|jamais)\s+(?:encore\s+)?(?:(?:la|le|les|une?|des)\s+|l')?$"
    r"|\b(?:sans|jamais|pas)\s+avoir\s+$"
    r"|\bni\s+(?:(?:sur|en|avec|dans|a|pour|de|du|des)\s+|d')?(?:(?:la|le|les)\s+|l')?$"
)
_NEGATED_AFTER = re.compile(
    r"^\W*(?:sans\s+(?:que\s+(?:je|j'y)\s+sois\s+intervenue?\b|(?:y\s+)?(?:participer|intervenir)\b)|"
    r"(?:non|pas)\s+(?:encore\s+)?(?:maitris|pratiqu|utilis|connu|acquis)|"
    r"jamais\s+(?:pratiqu|utilis)|inconnu|(?:que\s+je\s+)?n[' ](?:ai|est)\s+"
    r"(?:jamais|pas(?:\s+encore)?)\s+(?:utilis|pratiqu|connu|maitris|appris|"
    r"administr|deploy|install|configur|manipul|ger|developp|assur|fait|construit|realise|documente))"
)
_GROUP_NEGATED_AFTER = re.compile(
    r"^\W*(?:(?:non|pas|jamais)\s+(?:encore\s+)?(?:maitrises|pratiques|utilises|connus|acquis)|inconnus)\b"
)
_LEARNING_BEFORE = re.compile(
    r"\b(?:initiation|notions?|bases?\s+(?!de\s+donnees)|en cours d'apprentissage|en formation|formation en cours|"
    r"decouverte|je debute|j'apprends|a apprendre|souhaite apprendre|interet pour|"
    r"objectif(?: d'apprentissage)?|futur projet|a l'etude|formation prevue|connaissances? theoriques?)\b.{0,45}$"
)
_LEARNING_AFTER = re.compile(
    r"^\W*(?:(?:niveau\s+)?[abc][ -]?[12]\b\W*)?"
    r"(?:en cours\b|en preparation\b|a apprendre\b|a developper\b|debutant\b|notions?\b|"
    r"bases\b|initiation\b|a venir\b|formation prevue\b|prevue?\b|debut des cours\b)"
)
_CV_INTENTION = re.compile(
    r"\b(?:je\s+)?(?:recherche|cherche|vise|souhaite(?:\s+(?:trouver|decrocher))?)\s+(?:actuellement\s+)?"
    r"(?:(?:d'|de\s+|un\s+|une\s+|du\s+))?(?:stage|alternance|emploi|poste|mission)\b.{0,60}$"
    r"|\b(?:prerequis|exigences?|competences? (?:attendues?|requises?)) (?:du poste|de l'offre)\b.{0,45}$"
)
_CV_REQUIREMENT_AFTER = re.compile(
    r"^\W*(?:(?:figur(?:e|ent|ait|aient)|apparai(?:t|ssent)) dans (?:les )?(?:prerequis|exigences|criteres)|"
    r"(?:(?:est|sont|etait|etaient) )?(?:requis|exige|demande|attendu)e?s? (?:pour|par) (?:le poste|l'offre))\b"
)
_PLANNED_ACTIVITY = re.compile(
    r"\b(?:je\s+|j')(?:prevois|projette|envisage|compte|souhaite|souhaiterais|voudrais|aimerais|vais)\s+"
    r"(?:de\s+|d')?(?:apprendre|etudier|me former|m'initier|suivre|prendre|"
    r"creer|developper|realiser|utiliser|travailler|collaborer|assurer|faire|pratiquer|construire|"
    r"analyser|piloter|maitriser|documenter|concevoir|participer|traiter|transformer|detecter|"
    r"reperer|corriger|identifier|rechercher|controler|progresser|me perfectionner|approfondir|"
    r"decouvrir|ameliorer|acquerir|renforcer|gerer|effectuer|organiser|negocier|animer|optimiser|"
    r"encadrer|planifier|coordonner|facturer|verifier|archiver|classer|cloturer|rediger)\b.{0,70}$"
)
_TRAINING_CONTINUATION = re.compile(
    r"^\s*(?:d'|de\s+)(?:apprendre|me former|m'initier|suivre (?:des cours|une formation))\b.{0,55}$"
)
# Même sujet tiers dans « mon tuteur effectuait … » et « … réalisés par mon tuteur ».
_OTHER_ACTOR = (
    r"(?:l'(?:equipe|agence|entreprise|expert-comptable)|le siege|"
    r"(?:mes|nos|les|des|leurs|les autres)\s+(?:collegues|equipes|prestataires|partenaires)|"
    r"(?:mon|ma|notre|leur|le|la|une?(?: autre)?)\s+"
    r"(?:agence|cabinet|equipe|tuteur|tutrice|formateur|formatrice|prestataire|binome|collegue|"
    r"manager|responsable|chef(?:fe)?|dpo|partenaire|service|superviseur|sous-traitant))"
)
_EXTERNAL_PRACTICE = re.compile(
    rf"\b{_OTHER_ACTOR}"
    r"(?:\s+(?:(?:de\s+|du\s+|d')[a-z]+|it|rh|marketing|commerciale?|financiere?|comptable|logistique))?"
    r"(?:,?\s+qui)?(?:\s+(?:a|ont|avait|avaient))?\s+"
    r"(?:(?:utilis|pratiqu|travaill|collabor|maitris|developp|assur|realis|pilot|document|control|ger|deploy|"
    r"effectu|prepar|negoci|encadr|organis|redig|anim|optimis|supervis|execut|lanc|"
    r"planifi|coordonn|factur|verifi|archiv|class|clotur|cre|concev|concoi|"
    r"mainten|administr|configur|trait|transform|detect|reper|corrig|identifi|recherch|analys)(?:e|ent|ait|aient|ant)|"
    r"suiv(?:i|ait|aient|ent|ant)|suit|fait|font|faisai(?:t|ent)|concu|concoit|construi(?:t|sent|sait|saient)|"
    r"(?:prend|prennent|prenait|prenaient|pris)\s+en\s+charge|"
    r"s'occup(?:e|ent|ait|aient|ant)\s+(?:de|du|des))\b(?:(?!\b(?:je\b|j'|nous\b)).){0,35}$"
)
_EXTERNAL_AFTER = re.compile(
    r"^\W*(?:(?:est|sont|etait|etaient|a ete|ont ete|avait ete|avaient ete)\s+)?"
    r"(?:(?:(?:utilise|maintenu|gere|deploye|administre|configure|installe|assure|realise|construit|"
    r"suivi|effectue|traite|organise|redige|pilote|prepare|developpe)e?s?|prise?s? en charge)\s+par|"
    r"(?:confie|delegue|reserve)e?s?\s+a)\s+"
    rf"{_OTHER_ACTOR}\b"
)
_OBSERVATION = re.compile(
    r"\b(?:observe|observation de|assiste a|regarde|suivi une demonstration|entendu parler|pris connaissance)\b.{0,60}$"
    r"|\b(?:consulte|lu|recu|visionne|vu)\s+(?:(?:un|une|le|la|les|des)\s+|l')?"
    r"(?:(?:rapports?|documents?|documentation|articles?|bilans?|presentations?|demonstrations?|videos?|exemples?)\b.{0,45})?$"
    r"|\b(?:a la |aux |a une )(?:presentations?|demonstrations?)\s+(?:de |du |des |d')(?:la |le |l')?$"
    r"|\b(?:particip(?:e|ais)|assiste)\s+(?:aux|a (?:la|une))\s+(?:reunions?|presentations?|demonstrations?)\s*$"
)
_COMMUNICATION_PROTOCOL = re.compile(r"\b(?:protocoles?|bus|ports?|liaisons?)\s+de\s+$")
_PERSONAL_RECIPIENT = re.compile(
    r"\b(?:beneficie|victime|subi|consulte|convoque|suivi par|pris rendez-vous|rendu chez)"
    r"\b.{0,35}$"
)
_SYSTEM_COMMUNICATION = re.compile(
    r"^\s+(?:entre\s+(?:(?:les|des|deux)\s+)?(?:serveurs?|machines?|applications?|systemes?|processus)|"
    r"inter[- ]?(?:processus|machines?|serveurs?)|client[- ]serveur|serie|tcp|udp)\b"
)
_CREDENTIAL_PENDING_BEFORE = re.compile(r"\b(?:preparation|prepare|prepare actuellement|objectif)\b.{0,55}$")
_CREDENTIAL_PENDING_AFTER = re.compile(r"^\W*(?:expiree?s?|perimee?s?|non renouvelee?s?|visee?s?)\b")
_LANGUAGE_PROOF = re.compile(r"\b(?:certifi(?:e|ee|cation|cat)|attestation|justificatif|test officiel)\b")
_TABLEAU_NON_TOOL = re.compile(r"\s+(?:de|des|du|recapitulatif|comparatif|croise|mensuel|statistique|general)\b")
_AB_INITIO_NON_TOOL = re.compile(r"\b(?:calculs?|methodes?|simulations?|modelisations?)\s+$")
_CV_HEADINGS = re.compile(
    r"^(?:competences(?: techniques| transversales)?|experiences?(?: professionnelles?)?|"
    r"formations?|langues?|certifications?|(?:projets?|realisations?)(?: personnels?)?|"
    r"interets|profil|resume|qualites|outils|informatique|diplomes?)$"
)
_CV_LEARNING_HEADINGS = re.compile(
    r"^(?:apprentissages?(?: en cours)?|formations? en cours|en cours d'apprentissage|"
    r"competences? (?:a developper|a acquerir|souhaitees?)|a apprendre|"
    r"(?:objectifs?|souhaits?)(?: d'apprentissage| professionnels?| de formation)?|"
    r"prerequis du poste|poste (?:recherche|vise|souhaite)|technologies? visees?|"
    r"technologies? a apprendre|notions?)$"
)
_JOB_TITLE = re.compile(
    r"^(?:intitule du poste|poste(?: de)?|offre(?: de)?|stage|alternance|emploi|"
    r"developpeur(?:se)?|ingenieure?|technicien(?:ne)?|analyste|data analyst|"
    r"consultante?|gestionnaire|comptable|responsable|assistant(?:e)?|"
    r"chargee? de|chef(?:fe)? de projet)\b"
)
_INFORMATIONAL_HEADINGS = {
    "intitule du poste", "a propos", "a propos de nous", "notre entreprise", "l'entreprise", "entreprise",
    "presentation", "presentation de l'entreprise", "avantages", "candidature", "comment postuler",
    "pour postuler", "pour candidater", "modalites de candidature", "comment candidater",
    "informations sur le poste", "informations complementaires", "details de l'offre",
    "resume de l'offre", "emploi par mots cles", "questions de preselection", "question(s) de preselection",
}
# Les plateformes intercalent des champs administratifs et des titres de rubrique
# directement devant le texte. Un champ isolé ne doit pas masquer le profil qui suit.
_LISTING_FIELD = re.compile(
    r"^(?:domaine|fonction|entreprise|societe|contrat|type de contrat|lieu(?: du poste)?|ville|"
    r"pays|localisation|salaire|remuneration|secteur(?: d'activite)?|reference|date(?: limite(?: de candidature)?)?|"
    r"date de (?:publication|debut)|adresse|nombre de postes|horaires?|modalites du contrat|"
    r"(?:organisation )?organisation cible|temps de travail)$"
)
_INLINE_SECTION = re.compile(
    r"^(À PROPOS|A PROPOS|VOS MISSIONS|MISSIONS PRINCIPALES|VOTRE PROFIL|PROFIL RECHERCHÉ|"
    r"PROFIL RECHERCHE|POUR CANDIDATER|POUR POSTULER|AVANTAGES)\s+(.+)$"
)
_TECH_LIST_HEADINGS = {"competences", "competences techniques", "competences recherchees", "stack", "stack technique",
                       "technologies", "outils", "logiciels", "langages"}
_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
_LEVEL = re.compile(r"\b([abc])[ -]?([12])\b")
_DESCRIPTOR = re.compile(
    r"\b(?:bilingue|courant|professionnel(?:le)?|(?:langue\s+)?maternell?e?|"
    r"intermediaire|elementaire|debutant|avance)e?\b"
)
_NUMBERS = {
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
    "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14,
    "quinze": 15, "seize": 16, "vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60,
}
_UNITS = r"(?:une?|deux|trois|quatre|cinq|six|sept|huit|neuf)"
_UNDER_TWENTY = rf"(?:dix(?:[ -]+(?:sept|huit|neuf))?|onze|douze|treize|quatorze|quinze|seize|{_UNITS})"
_WRITTEN_QUANTITY = (
    rf"(?:quatre[ -]+vingt(?:s|[ -]+{_UNDER_TWENTY})?|soixante(?:[ -]+(?:et[ -]+)?{_UNDER_TWENTY})?|"
    rf"(?:vingt|trente|quarante|cinquante)(?:[ -]+(?:et[ -]+)?{_UNITS})?|{_UNDER_TWENTY})"
)
_DIGIT_QUANTITY = r"\d{1,2}(?:[.,]\d+)?"
_QUANTITY = rf"(?:{_DIGIT_QUANTITY}|{_WRITTEN_QUANTITY})"
_DURATION = re.compile(
    rf"\b(?:(?P<lower>{_QUANTITY})(?:\s*a\s*|\s+-\s+)|(?P<lower_digits>{_DIGIT_QUANTITY})\s*-\s*)?"
    rf"(?P<amount>{_QUANTITY})"
    rf"\s*\+?\s*(?P<unit>ans?|annees?|mois)\b"
    rf"(?:\s+et\s+(?:(?P<extra>{_QUANTITY})\s+mois|(?P<half>demie?))\b)?"
)
_DURATION_BEFORE = re.compile(
    r"\s*(?:(?:minimum|au moins)\s*)?"
    r"(?:(?:d'|d |de |en )?(?:experience(?:\s+(?:professionnelle|pratique))?|pratique|utilisation)\s*)?"
    r"(?:(?:avec|en|sur|de|du)\s*|d')?[:(\-]?\s*"
)
_DURATION_AFTER = re.compile(
    r"\W*(?:(?:depuis|pendant|durant|sur|au moins|plus de|minimum|experience|utilisation|pratique|de)\s*){0,4}"
)
_DURATION_ACTION_LEAD = re.compile(r"\s*(?:[-*•]\s*)?(?:pendant|durant|depuis)\s+")
_DURATION_ACTION_TAIL = re.compile(
    r"\s*,?\s*(?:j'ai|nous avons)\s+"
    r"(?:mis a jour|travaille|utilise|concu|dessine|modelise|cree|produit|realise|developpe|"
    r"configure|automatise|administre|maintenu|programme|analyse|teste|deploie)\b"
    r"(?:(?:(?!\b(?:qui|que|par|puis|ou|sans)\b)[^,;.!?]){0,60}\b(?:avec|dans|sous|sur|en))?\s*"
)
_DURATION_STRICT = re.compile(r"(?:\bplus de|(?<![=>])>)\s*$")
_ITEM_BREAK = re.compile(
    rf"(?<!\d),|,(?!\d)|;|\b(?:et(?!\s+(?:demie?|{_QUANTITY}\s+(?:mois|ans?|annees?))\b)|ou|ainsi que)\b"
)
_PROFICIENCY = re.compile(r"\b(?:niveau\s+(?:intermediaire|avance[e]?|confirme[e]?|expert[e]?)|expertise)\b")
_PROFICIENCY_RANK = {"intermediaire": 1, "confirme": 2, "avance": 2, "expert": 3, "expertise": 3}
_CHOICE_COMPOUND = re.compile(r"\b(?:et|ainsi que|ni|puis)\b|[;/]|(?<!\d),|,(?!\d)")
_CHOICE_UNNAMED = re.compile(r"^(?:equivalents?|similaires?|analogues?|autres?|outils? similaires?|technologies? similaires?)\b")
_CHOICE_TAIL_WORDS = re.compile(
    r"\b(?:est|sont|sera|seront|serait|seraient|doit|doivent|etre|au|a|un|de|d|du|des|"
    r"niveau|minimum|min|max|maximum|version|attendu[e]?s?|anglais|langue)\b"
)


def _fold_with_offsets(text: str) -> tuple[str, Sequence[int]]:
    if text.isascii():
        return text.lower(), range(len(text))

    chunks = []
    offsets = []
    start = 0
    for match in _NON_ASCII.finditer(text):
        position = match.start()
        if position > start:
            chunks.append(text[start:position].lower())
            offsets.extend(range(start, position))
        folded = _fold(match[0])
        chunks.append(folded)
        offsets.extend([position] * len(folded))
        start = position + 1
    chunks.append(text[start:].lower())
    offsets.extend(range(start, len(text)))
    return "".join(chunks), offsets


def _fold(text: str) -> str:
    if text.isascii():
        return text.lower()
    normalized = unicodedata.normalize("NFKD", text.translate(_DASHES).casefold())
    return "".join(char for char in normalized if char.isascii() or unicodedata.category(char)[0] != "M")


def _build_aliases() -> tuple[re.Pattern, dict[str, tuple[str, set[str] | None]]]:
    aliases = {}
    for identifier, item in _CATALOG.items():
        regular = item.get("aliases", [])
        restricted = item.get("case_sensitive_aliases", [])
        if item.get("case_sensitive_name"):
            restricted = [*restricted, item["name"]]
        else:
            regular = [*regular, item["name"]]
        for alias in restricted:
            key = _ALIAS_SPACES.sub(" ", _fold(alias))
            owner, spellings = aliases.setdefault(key, (identifier, set()))
            if owner != identifier:
                raise ValueError(f"Alias ambigu dans le catalogue : {alias}")
            if spellings is not None:
                spellings.add(alias)
        for alias in regular:
            key = _ALIAS_SPACES.sub(" ", _fold(alias))
            if key in aliases and aliases[key][0] != identifier:
                raise ValueError(f"Alias ambigu dans le catalogue : {alias}")
            aliases[key] = (identifier, None)
    patterns = [
        r"[\s-]+".join(map(re.escape, alias.split()))
        for alias in sorted(aliases, key=len, reverse=True)
    ]
    matcher = re.compile(r"(?<![\w+#])(?:" + "|".join(patterns) + r")(?![\w+#])")
    return matcher, aliases


_MATCHER, _ALIASES = _build_aliases()
_SPELLING = spelling_index(_ALIASES, _CATALOG)
_HEADINGS = {
    _fold(title): kind for kind, titles in _SECTION_HEADINGS.items() for title in titles
}
_HEADINGS.update(_ENGLISH_HEADINGS)
_HEADINGS.update(dict.fromkeys(_INFORMATIONAL_HEADINGS, "other"))


@dataclass(frozen=True)
class _Mention:
    identifier: str
    term: str
    excerpt: str
    before: str
    after: str
    group_before: str
    group_after: str
    scope_before: str
    scope_after: str
    last_in_group: bool
    learning_section: str | None
    method: str
    inherited_issue: str | None = None

    @property
    def evidence(self) -> dict[str, str]:
        return {"term": self.term, "excerpt": self.excerpt, "method": self.method}


class _Hit(NamedTuple):
    start: int
    end: int
    identifier: str
    term: str
    method: str


class _Experience(NamedTuple):
    months: float
    strictly_more: bool


def _label_and_body(line: str) -> tuple[str, str]:
    line = re.sub(r"^\s*(?:(?:[-*•#>]+|\d{1,2}[.)])\s*)", "", line).strip()
    parts = re.split(r"[:：]|\s+[–—-]\s+", line, maxsplit=1)
    return parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""


def _offer_sections(text: str) -> list[dict[str, str]]:
    sections = []
    kind = "other"
    title = _SECTION_TITLES[kind]
    lines = []
    offer_lines = text.splitlines()
    structured_lines = []
    pending_field = False
    for line in offer_lines:
        if not line.strip():
            continue
        label, remainder = _label_and_body(line)
        if inline := _INLINE_SECTION.match(line):
            label, remainder = inline.groups()
        key = _fold(label).replace("-", " ")
        heading = _HEADINGS.get(key)
        if _LISTING_FIELD.fullmatch(key) and (remainder or not heading):
            pending_field = not remainder
            continue
        if pending_field:
            pending_field = False
            if not heading and not remainder and len(line.split()) <= 6 and not line.endswith(('.', ';')):
                continue
        structured_lines.append((line, label, remainder, heading))
    if structured_lines:
        first_line, _, _, first_heading = structured_lines[0]
        first_text = _fold(first_line)
        if (first_heading is None and len(first_line) <= 100 and _JOB_TITLE.search(first_text)
                and not (_REQUIRED.search(first_text) or _PREFERRED.search(first_text))
                and not re.search(r"[.!?;]$", first_line)
                and any(heading in {"missions", "required", "preferred"} for *_, heading in structured_lines[1:])):
            sections.append({"kind": "other", "title": "Intitulé du poste", "text": first_line})
            structured_lines = structured_lines[1:]
    for line, label, remainder, heading in structured_lines:
        if heading:
            if any(value.strip() for value in lines):
                sections.append({"kind": kind, "title": title, "text": "\n".join(lines).strip()})
            kind, title = heading, label
            lines = [remainder] if remainder else []
        else:
            lines.append(line)
    if any(value.strip() for value in lines):
        sections.append({"kind": kind, "title": title, "text": "\n".join(lines).strip()})
    return sections


def _cv_blocks(text: str) -> list[tuple[str, str | None]]:
    blocks = []
    lines = []
    learning = None
    for line in text.splitlines():
        label, remainder = _label_and_body(line)
        normalized = _fold(label)
        is_learning = bool(_CV_LEARNING_HEADINGS.fullmatch(normalized))
        if is_learning or _CV_HEADINGS.fullmatch(normalized):
            if lines:
                blocks.append(("\n".join(lines), learning))
            learning = label if is_learning else None
            if remainder and is_learning:
                blocks.append((remainder, learning))
                learning = None
                lines = []
            else:
                lines = [remainder] if remainder else []
        else:
            lines.append(line)
    if lines:
        blocks.append(("\n".join(lines), learning))
    return blocks


def _source_excerpt(text: str, offsets: Sequence[int], start: int, end: int, left: int, right: int) -> str:
    excerpt_start = offsets[left] if left < len(offsets) else len(text)
    excerpt_end = offsets[right - 1] + 1 if right else 0
    if excerpt_end - excerpt_start > 240:
        excerpt_start = max(excerpt_start, offsets[start] - 95)
        excerpt_end = min(excerpt_end, offsets[end - 1] + 115)
    return " ".join(text[excerpt_start:excerpt_end].split())


def _find_matches(text: str, folded: str, offsets: Sequence[int]) -> list[_Hit]:
    matches = []
    for match in _MATCHER.finditer(folded):
        start, end = match.span()
        term = text[offsets[start]:offsets[end - 1] + 1]
        key = _ALIAS_SPACES.sub(" ", match[0])
        identifier, spellings = _ALIASES[key]
        if spellings is not None and " ".join(term.split()) not in spellings:
            continue
        following = folded[end:end + 35]
        if identifier == "tableau" and key == "tableau" and _TABLEAU_NON_TOOL.match(following):
            continue
        if identifier == "ab_initio" and _AB_INITIO_NON_TOOL.search(folded[max(0, start - 24):start]):
            continue
        if term == "C" and re.match(r"['-]\w", following):
            continue
        if term == "R" and re.match(r"\s*&\s*d\b", following):
            continue
        if identifier == "machine_learning" and term == "ML" and re.search(r"\d\s*$", folded[max(0, start - 24):start]):
            continue
        matches.append(_Hit(start, end, identifier, term, "literal"))
    for method, spans in (
        ("paraphrase", concept_spans(folded)),
        ("spelling", spelling_spans(folded, _SPELLING, _ALIASES)),
    ):
        ends = [hit.end for hit in matches]
        extra = []
        for start, end, identifier in sorted(spans):
            next_hit = bisect_right(ends, start)
            if (next_hit < len(matches) and matches[next_hit].start < end) or (extra and extra[-1].end > start):
                continue
            term = text[offsets[start]:offsets[end - 1] + 1]
            extra.append(_Hit(start, end, identifier, term, method))
        matches = sorted([*matches, *extra], key=lambda hit: hit.start)
    return matches


def _mention_groups(clause: str, matches: list[_Hit]) -> list[list[_Hit]]:
    groups = []
    for match in matches:
        if groups and _JOIN.fullmatch(clause[groups[-1][-1].end:match.start]):
            groups[-1].append(match)
        else:
            groups.append([match])
    return groups


def _extract(text: str, learning: str | None = None, *, for_cv: bool = False) -> list[_Mention]:
    folded, offsets = _fold_with_offsets(text)
    mentions = []
    matches = _find_matches(text, folded, offsets)
    breaks = iter(_BREAK.finditer(folded))
    boundary = next(breaks, None)
    left = 0
    index = 0
    while index < len(matches):
        first_start, first_end = matches[index].start, matches[index].end
        while boundary and boundary.start() < first_end:
            if boundary.end() <= first_start:
                left = boundary.end()
            boundary = next(breaks, None)
        right = boundary.start() if boundary else len(folded)
        last_index = index + 1
        while last_index < len(matches) and matches[last_index].end <= right:
            last_index += 1
        groups = _mention_groups(folded, matches[index:last_index])
        for group_index, group in enumerate(groups):
            previous_end = groups[group_index - 1][-1].end if group_index else left
            next_start = groups[group_index + 1][0].start if group_index + 1 < len(groups) else right
            scope_before = folded[previous_end:group[0].start]
            scope_after = folded[group[-1].end:next_start]
            group_before = _ITEM_BREAK.split(scope_before)[-1]
            group_after = _ITEM_BREAK.split(scope_after)[0]
            # Deux actions qui partagent un sujet partagent aussi son intention ou sa négation.
            # Un nouveau sujet (« et j’ai … ») ou une nouvelle phrase arrête la propagation.
            inherited_issue = None
            if for_cv and group_index:
                previous = mentions[-1]
                if _CONTINUED_ACTION.match(scope_before):
                    inherited_issue = _action_issue(previous)
                elif (_CATALOG[previous.identifier]["category"] == "Diplôme"
                      and re.fullmatch(r"\s+(?:en|de|specialite|option)\s+", scope_before)
                      and _cv_state(previous)):
                    inherited_issue = "Le domaine est cité dans une formation dont la validation reste à confirmer."
            for position, (start, end, identifier, term, method) in enumerate(group):
                # Le verbe de tête (« l'agence gérait les réseaux sociaux et … »)
                # peut être inclus dans la première compétence du groupe.
                if for_cv and position == 1 and group[0].method == "paraphrase":
                    inherited_issue = _action_issue(mentions[-1])
                last_in_group = position == len(group) - 1
                before = group_before if position == 0 else ""
                after = group_after if last_in_group else ""
                mentions.append(_Mention(
                    identifier, " ".join(term.split()),
                    _source_excerpt(text, offsets, start, end, left, right),
                    before[-100:], after[:100], group_before[-100:], group_after[:100],
                    scope_before[-100:], scope_after[:100], last_in_group,
                    learning, method, inherited_issue,
                ))
        index = last_index
    return mentions


def _action_issue(mention: _Mention) -> str | None:
    if mention.inherited_issue:
        return mention.inherited_issue
    if _NEGATED_BEFORE.search(mention.group_before):
        return "Le passage du CV indique une absence ou un manque de pratique."
    # Une paraphrase comme « travailler en équipe » inclut le verbe de la proposition.
    verb = _fold(mention.term.split()[0]) if mention.method == "paraphrase" else ""
    if _PLANNED_ACTIVITY.search(mention.group_before + verb) or _TRAINING_CONTINUATION.match(mention.group_before):
        return "Le passage décrit une activité prévue. Sa réalisation reste à préciser."
    if _CV_INTENTION.search(mention.group_before) or _CV_REQUIREMENT_AFTER.search(mention.scope_after):
        return "Le passage décrit une recherche de poste. La pratique de cette compétence reste à préciser."
    if _EXTERNAL_PRACTICE.search(mention.scope_before + verb):
        return "Le passage attribue l’usage à une équipe ou à un tiers. Votre pratique personnelle reste à préciser."
    if _OBSERVATION.search(mention.group_before):
        return "Le passage décrit une observation. La mise en pratique personnelle reste à préciser."
    return None


def _cv_state(mention: _Mention) -> str | None:
    if issue := _action_issue(mention):
        return issue
    if (_GROUP_NEGATED_AFTER.search(mention.scope_after)
            or (mention.last_in_group and _NEGATED_AFTER.search(mention.scope_after))):
        return "Le passage du CV indique une absence ou un manque de pratique."
    if mention.learning_section:
        return f"La mention apparaît dans la rubrique « {mention.learning_section} » du CV."
    category = _CATALOG[mention.identifier]["category"]
    if category in {"Diplôme", "Certification"} and qualifications.diploma_pending(
        mention.group_before, mention.group_after, _fold(mention.term), _fold(mention.excerpt)
    ):
        return "Le passage ne confirme pas l’obtention personnelle du titre."
    if category in {"Diplôme", "Certification", "Langue"} and (
        _CREDENTIAL_PENDING_BEFORE.search(mention.group_before) or _CREDENTIAL_PENDING_AFTER.search(mention.after)
    ):
        return "Le passage indique un justificatif en préparation, visé ou arrivé à expiration."
    if _LEARNING_BEFORE.search(mention.group_before) or _LEARNING_AFTER.search(mention.group_after):
        return "Le passage du CV indique des notions ou un apprentissage en cours."
    if _EXTERNAL_AFTER.search(mention.scope_after):
        return "Le passage attribue l’usage à une équipe ou à un tiers. Votre pratique personnelle reste à préciser."
    if mention.identifier in {"accidents_travail", "medecine_travail"} and _PERSONAL_RECIPIENT.search(mention.before):
        return "La gestion administrative de ces dossiers reste à confirmer."
    if (mention.identifier == "gestion_formations" and _fold(mention.term).startswith("suivi ")
            and re.search(r"\b(?:j'ai|j'avais|nous avons|avoir)\s+$", mention.before)):
        return "Le passage indique une participation à une formation. Son organisation reste à confirmer."
    if mention.identifier == "communication" and (
        _COMMUNICATION_PROTOCOL.search(mention.before) or _SYSTEM_COMMUNICATION.match(mention.after)
    ):
        return "Le passage évoque une communication technique. Les échanges avec des personnes restent à préciser."
    if mention.method == "spelling":
        return "La graphie du CV est proche du terme de référence. Vérifiez qu’il s’agit de la même compétence."
    return None


def _priority(mention: _Mention, kind: str) -> str | None:
    # Ne pas attribuer de poids à une mention déclarée non demandée.
    context = f"{mention.group_before} compétence {mention.group_after}"
    if _NOT_REQUESTED.search(context):
        return None
    if _OPTIONAL.search(context):
        return "preferred"
    if _REQUIRED.search(context):
        return "required"
    if _PREFERRED.search(context):
        return "preferred"
    if re.search(r"\bminimum\b", context) and _experience(mention):
        return "required"
    return kind if kind in {"required", "preferred"} else "standard"


def _language_level(mention: _Mention) -> str | None:
    near = f"{mention.before[-22:]} {mention.after[:32]}"
    # « français et anglais professionnels » qualifie les deux langues.
    if plural := re.match(r"^\s+(professionnels|courants|bilingues|avances|intermediaires)\b", mention.group_after):
        return plural[1][:-1]
    if level := _LEVEL.search(near):
        return f"{level[1].upper()}{level[2]}"
    if re.match(r"^\s*:?\s*(?:niveau\s+)?technique\b", mention.after):
        return "technique"
    if descriptor := _DESCRIPTOR.search(near):
        value = descriptor[0].replace("langue ", "")
        return {"courante": "courant", "professionnelle": "professionnel",
                "avancee": "avance", "maternelle": "maternel"}.get(value, value)
    return None


def _experience(mention: _Mention, allow_action_scope: bool = False) -> _Experience | None:
    before = mention.group_before[-80:]
    after = mention.after[:65]
    duration = next((value for value in _DURATION.finditer(before)
                     if _DURATION_BEFORE.fullmatch(before[value.end():])
                     or qualifications.DOMAIN_LINK.fullmatch(before[value.end():])), None)
    context = before
    if duration is None:
        duration = next((value for value in _DURATION.finditer(after)
                         if _DURATION_AFTER.fullmatch(after[:value.start()])), None)
        context = after
    if duration is None and allow_action_scope:
        # Le marqueur de durée, l'action personnelle et l'outil doivent former une même proposition.
        context = mention.scope_before
        if lead := _DURATION_ACTION_LEAD.match(context):
            possible = _DURATION.match(context, lead.end())
            if possible and _DURATION_ACTION_TAIL.fullmatch(context[possible.end():]):
                duration = possible
    if duration is None or (allow_action_scope and qualifications.OTHER_EXPERIENCE.search(context[:duration.start()])):
        return None
    return _duration_value(duration, context)


def _duration_value(duration: re.Match, context: str) -> _Experience:
    lower = duration["lower"] or duration["lower_digits"]
    scale = 1 if duration["unit"] == "mois" else 12
    amount = _quantity(lower or duration["amount"]) * scale
    if lower is None:
        if duration["extra"]:
            amount += _quantity(duration["extra"])
        elif duration["half"]:
            amount += scale / 2
    return _Experience(amount, bool(_DURATION_STRICT.search(context[:duration.start()])))


def _quantity(raw: str) -> float:
    if raw[0].isdecimal():
        return float(raw.replace(",", "."))
    words = re.split(r"[ -]+", raw)
    if len(words) > 1 and words[0] == "quatre" and words[1] in {"vingt", "vingts"}:
        return 80.0 + sum(_NUMBERS[word] for word in words[2:])
    return float(sum(_NUMBERS[word] for word in words if word != "et"))


def _readable_duration(duration: _Experience) -> str:
    months = duration.months
    prefix = "plus de " if duration.strictly_more else ""
    if months >= 12 and months % 12 == 0:
        years = int(months // 12)
        return f"{prefix}{years} {'an' if years == 1 else 'ans'}"
    return f"{prefix}{months:g} mois".replace(".", ",")


def _general_experience(sections, selected, cv_mentions, study_fields):
    """Une durée isolée nécessite une activité documentée en rapport avec cette offre."""
    thresholds = []
    for section in sections:
        for line in section["text"].splitlines():
            folded = _fold(line)
            if "experience" not in folded or not (duration := _DURATION.search(folded)):
                continue
            if (qualifications.EXPERIENCE_PREFIX.fullmatch(folded[:duration.start()])
                    and qualifications.EXPERIENCE_SUFFIX.fullmatch(folded[duration.end():])):
                priority = "preferred" if section["kind"] == "preferred" else "required"
                thresholds.append((_WEIGHTS[priority], _duration_value(duration, folded), line, priority))
    if not thresholds:
        return None
    weight, target, line, priority = max(thresholds)
    evidence = None
    best = None
    # Un domaine de formation admis peut situer une expérience, même lorsque
    # l'offre laisse le choix entre plusieurs disciplines.
    domains = {m.identifier for field in study_fields for m in _extract(field)}
    for identifier in dict.fromkeys([*selected, *sorted(domains)]):
        if _CATALOG[identifier]["category"] not in {"Métier", "Technique", "Langage", "Méthode"}:
            continue
        for mention in cv_mentions.get(identifier, []):
            duration = _experience(mention, allow_action_scope=True)
            if duration and not _cv_state(mention) and (not best or duration > best):
                best, evidence = duration, mention.evidence
    expected = _readable_duration(target)
    if best is None:
        status, reason = "missing", "Précisez la durée d’une activité en rapport avec cette offre."
    elif best < target:
        status, reason = "uncertain", f"Le CV indique {_readable_duration(best)}. L’offre demande {expected}."
    else:
        status, reason = "matched", "Le CV documente la durée demandée pour une activité de l’offre."
    return {
        "id": "experience_professionnelle", "category": "Expérience",
        "name": f"Expérience professionnelle ({expected})", "status": status, "reason": reason,
        "priority": priority, "weight": weight, "cv_evidence": evidence,
        "offer_evidence": {"term": line, "excerpt": line, "method": "literal"},
    }


def _similar_experience(sections, introduction, cv):
    for section in sections:
        for line in section["text"].splitlines():
            folded = _fold(line)
            phrase = qualifications.SIMILAR_ROLE.search(folded)
            if not phrase or _DURATION.search(folded) or _NOT_REQUESTED.search(folded):
                continue
            priority = _choice_priority(line, section["kind"])
            if not priority:
                continue
            confirmed = bool(re.search(r"\b(?:confirmee|averee|significative)\b", phrase[0]))
            matched, evidence = qualifications.held_role(cv, introduction, confirmed, _fold)
            return {
                "id": "experience_similaire", "category": "Expérience",
                "name": "Expérience confirmée à un poste similaire" if confirmed else "Expérience à un poste similaire",
                "status": "matched" if matched else "uncertain" if evidence else "missing",
                "reason": ("Le CV indique que vous avez exercé le poste cité dans l’offre." if matched else
                           "Vérifiez l’intitulé, les responsabilités et le niveau d’expérience demandé."),
                "priority": priority, "weight": _WEIGHTS[priority], "cv_evidence": evidence,
                "offer_evidence": {"term": line[phrase.start():phrase.end()], "excerpt": line, "method": "literal"},
            }
    return None


def _check_mention(cv: _Mention, offer: _Mention, category: str) -> str | None:
    if state := _cv_state(cv):
        return state
    if category == "Langue":
        expected = _language_level(offer)
        found = _language_level(cv)
        proof = _LANGUAGE_PROOF.search(f"{offer.group_before} {offer.group_after}")
        if proof and not _LANGUAGE_PROOF.search(f"{cv.group_before} {cv.group_after}"):
            return "L’offre demande une preuve du niveau. Le justificatif reste à préciser dans le CV."
        if expected and not found:
            return f"Le CV cite la langue. Le niveau demandé ({expected}) reste à préciser."
        if expected in _LEVELS and found in _LEVELS and _LEVELS.index(found) >= _LEVELS.index(expected):
            return None
        if found == "maternel" and expected in _LEVELS[:4] and not proof:
            return None
        if expected and found != expected:
            return f"Le CV indique le niveau {found}. L’offre demande {expected}."
    elif expected := _proficiency(offer):
        found = _proficiency(cv)
        if found is None or _PROFICIENCY_RANK[found] < _PROFICIENCY_RANK[expected]:
            level = {"avance": "avancé", "confirme": "confirmé"}.get(expected, expected)
            detail = "une expertise" if level == "expertise" else f"un niveau {level}"
            return f"L’offre demande {detail}. Le niveau indiqué dans le CV reste à vérifier."
    expected_experience = _experience(offer)
    if expected_experience is not None:
        found_experience = _experience(cv, allow_action_scope=True)
        expected = _readable_duration(expected_experience)
        if found_experience is None:
            return f"L’offre demande {expected} de pratique. La durée reste à préciser dans le CV."
        if found_experience < expected_experience:
            return f"Le CV indique {_readable_duration(found_experience)} de pratique. L’offre en demande {expected}."
    if offer.method == "spelling":
        return "La graphie dans l’offre est proche du terme de référence. Vérifiez la compétence demandée."
    return None


def _proficiency(mention: _Mention) -> str | None:
    for context in (mention.group_before[-45:], mention.after[:40]):
        if match := _PROFICIENCY.search(context):
            level = match[0].removeprefix("niveau ")
            return level if level in _PROFICIENCY_RANK else level.removesuffix("e")
    return None


def _detail_rank(mention: _Mention, category: str) -> tuple:
    if category == "Langue":
        level = _language_level(mention)
        level_rank = _LEVELS.index(level) + 2 if level in _LEVELS else int(bool(level))
    else:
        level_rank = _PROFICIENCY_RANK.get(_proficiency(mention), 0)
    return level_rank, _experience(mention) or _Experience(0, False), mention.method != "spelling"


def _compare_known(mention: _Mention, priority: str, cv_mentions: dict[str, list[_Mention]]) -> dict:
    identifier = mention.identifier
    item = _CATALOG[identifier]
    candidate = None
    status = "missing"
    reason = "Aucune mention équivalente n’a été repérée dans le CV."
    mentions = cv_mentions.get(identifier, [])
    if identifier == "formation_superieure":
        mentions = [*mentions, *(m for key, values in cv_mentions.items()
                                  if key.startswith('diplome_') for m in values)]
    elif item["category"] == "Diplôme":
        levels = qualifications.higher_bac_levels(identifier, mention.before, mention.scope_after)
        mentions = [*mentions, *(m for level in levels for m in cv_mentions.get(f"diplome_bac{level}", []))]
    for possible in sorted(mentions, key=lambda value: value.method != "literal"):
        issue = _check_mention(possible, mention, item["category"])
        if not issue:
            candidate, status = possible, "matched"
            reason = (
                "L’activité décrite correspond à la compétence demandée."
                if "paraphrase" in (possible.method, mention.method)
                else "La mention du CV correspond à l’exigence détectée."
            )
            break
        if candidate is None or (_cv_state(candidate) and not _cv_state(possible)):
            candidate, status, reason = possible, "uncertain", issue

    return {
        "id": identifier, "name": item["name"], "category": item["category"],
        "priority": priority, "weight": _WEIGHTS[priority], "status": status,
        "offer_evidence": mention.evidence, "cv_evidence": candidate.evidence if candidate else None,
        "reason": reason,
    }


def _known_choice_tail(tail: str) -> bool:
    # Un qualificatif autorisé ne transforme pas « Docker Compose » en « Docker ».
    for pattern in (_DURATION, _LEVEL, _PROFICIENCY, _LANGUAGE_PROOF, _DESCRIPTOR,
                    _OPTIONAL, _REQUIRED, _PREFERRED, _CHOICE_TAIL_WORDS):
        tail = pattern.sub(" ", tail)
    return not any(char.isalpha() for char in tail)


def _choice_priority(clause: str, kind: str) -> str | None:
    folded = _fold(clause)
    if _NOT_REQUESTED.search(folded):
        return None
    if _OPTIONAL.search(folded):
        return "preferred"
    required = _REQUIRED.search(folded)
    preferred = _PREFERRED.search(folded)
    if required and preferred:
        return None
    if required:
        return "required"
    if preferred:
        return "preferred"
    return kind if kind in {"required", "preferred"} else "standard"


def _resolve_choices(clause: str, branches: list[str], kind: str, cv: str,
                     cv_mentions: dict[str, list[_Mention]]) -> list[dict] | None:
    priority = _choice_priority(clause, kind)
    if priority is None:
        return None
    # Une partie peut emprunter un nom à l'autre (« modèles descriptifs ou
    # prédictifs »). Relire ensemble ces deux options sans inventer d'extrait.
    if len(branches) == 2 and re.search(r"\b(?:descriptifs?|predictifs?|analyse|traitement) ou ", _fold(clause)):
        pair = _extract(clause)
        if (len(pair) == 2 and any(item.method == "paraphrase" for item in pair)
                and all(item.term in branch for item, branch in zip(pair, branches))
                and not _CHOICE_COMPOUND.search(pair[0].scope_before) and _known_choice_tail(pair[1].scope_after)):
            return [_compare_known(item, priority, cv_mentions) for item in pair]
    options = []
    for branch in branches:
        mentions = _extract(branch)
        if len(mentions) > 1:
            return None
        if mentions:
            mention = mentions[0]
            if _CHOICE_COMPOUND.search(mention.scope_before) or _CHOICE_COMPOUND.search(mention.scope_after):
                return None
            if _known_choice_tail(mention.scope_after):
                options.append(_compare_known(mention, priority, cv_mentions))
                continue

        if _CHOICE_COMPOUND.search(branch) or _CHOICE_UNNAMED.search(_fold(branch)):
            return None
        # Le découpage a déjà établi un contexte d'exigence explicite pour chaque option nommée.
        candidates = find_open_requirements([{"kind": "required", "title": "Choix", "text": branch}], cv, [])
        if len(candidates) != 1 or _CHOICE_UNNAMED.search(_fold(candidates[0]["name"])):
            return None
        options.append({**candidates[0], "priority": priority, "weight": _WEIGHTS[priority]})
    return options


def _recommendation(requirement: dict) -> dict:
    item = _CATALOG.get(requirement["id"], {})
    name = requirement["name"]
    status = requirement["status"]
    category = requirement["category"]
    practice = item.get("practice", "Cherchez une activité ou un justificatif qui répond précisément au libellé de l’offre.")
    if requirement.get("alternatives"):
        if status == "matched":
            title = "Présenter l’option confirmée"
            text = "Mettez en valeur l’option que vous avez vérifiée et associez-la à une réalisation ou à un justificatif réel."
        elif status == "uncertain":
            title = "Confirmer une des options"
            text = "Vérifiez le niveau ou l’expérience d’une option, puis indiquez la preuve qui correspond à son libellé."
        else:
            title = "Choisir une option à travailler"
            text = "Comparez les options de l’offre. Choisissez celle que vous pouvez démontrer par un exemple ou travailler en priorité."
        return {"id": requirement["id"], "title": title, "text": text,
                "priority": requirement["priority"], "status": status}
    if status == "matched":
        title = f"Mettre en valeur {name}"
        if category in {"Diplôme", "Certification"}:
            text = "Précisez l’intitulé exact, l’organisme et l’année d’obtention si ces informations sont vérifiables."
        elif category == "Langue":
            text = "Précisez votre niveau réel et, si possible, le contexte dans lequel vous utilisez cette langue."
        else:
            text = "Reliez cette compétence à une réalisation réelle. Décrivez votre rôle, le livrable et le résultat observable."
    elif status == "uncertain":
        title = f"Préciser {name}"
        text = (
            f"{requirement['reason']} Si vous pouvez confirmer l’exigence, indiquez un élément vérifiable. "
            f"Sinon, utilisez cette piste. {practice}"
        )
    else:
        title = f"Vérifier {name}"
        text = (
            "Si vous répondez déjà à cette exigence, indiquez un exemple ou un justificatif réel dans votre CV. "
            f"Si vous souhaitez progresser, commencez ici. {practice}"
        )
    return {"id": requirement["id"], "title": title, "text": text, "priority": requirement["priority"], "status": status}


def build_recommendations(requirements: list[dict]) -> list[dict]:
    """Prépare les conseils à partir des décisions de couverture actuelles."""
    ordered = sorted(requirements, key=lambda item: (-item["weight"], item["status"] == "matched"))
    return [_recommendation(item) for item in ordered]


def _extract_cv(cv: str) -> tuple[dict[str, list[_Mention]], list[dict]]:
    cv_mentions: dict[str, list[_Mention]] = {}
    for block, learning in _cv_blocks(cv):
        for mention in _extract(block, learning, for_cv=True):
            cv_mentions.setdefault(mention.identifier, []).append(mention)

    cv_skills = []
    for identifier, mentions in cv_mentions.items():
        item = _CATALOG[identifier]
        evidence = min(mentions, key=lambda mention: (bool(_cv_state(mention)), mention.method != "literal"))
        cv_skills.append({
            "id": identifier, "name": item["name"], "category": item["category"],
            "evidence": evidence.evidence,
            "status": "uncertain" if _cv_state(evidence) else "mentioned",
        })
    return cv_mentions, cv_skills


def _analyze_offer(cv: str, cv_mentions: dict[str, list[_Mention]], cv_skills: list[dict],
                   offer: str, excluded: list[str] | None = None) -> dict:
    offer = prepare_text(offer)
    sections = _offer_sections(offer)
    selected: dict[str, tuple[str, _Mention]] = {}
    known_terms = set()
    study_fields = set()
    grouped: dict[str, dict] = {}
    ordinary_sections = []
    for section in sections:
        heading = _fold(section["title"]).replace("-", " ")
        if heading in _INFORMATIONAL_HEADINGS or heading in _ENGLISH_INFORMATIONAL_HEADINGS:
            continue
        kind = section["kind"]
        if heading in _TECH_LIST_HEADINGS:
            kind = "technical"
        english = heading in _ENGLISH_HEADINGS
        ordinary_text = section["text"]
        choices = []
        if english:
            # La grammaire des termes libres est française. Une phrase anglaise ne doit pas devenir une compétence.
            if _ENGLISH_WAIVER.search(ordinary_text):
                clauses = _ENGLISH_CLAUSE_BREAK.split(ordinary_text)
                ordinary_text = "\n".join(clause for clause in clauses if not _ENGLISH_WAIVER.search(clause))
        else:
            def resolve(clause, branches):
                return _resolve_choices(clause, branches, kind, cv, cv_mentions)

            ordinary_text, degrees = qualifications.partition_degrees(ordinary_text, resolve, study_fields)
            ordinary_text, choices = partition_alternatives(ordinary_text, resolve)
            choices.extend(degrees)
            ordinary_sections.append({**section, "kind": kind, "text": ordinary_text})
        for choice in choices:
            prior = grouped.get(choice["id"])
            if prior is None or choice["weight"] > prior["weight"]:
                grouped[choice["id"]] = choice
        mentions = _extract(ordinary_text)
        for index, mention in enumerate(mentions):
            if english and mention.method != "literal":
                continue
            # Dans une mission « produire des tableaux de bord avec [outil] »,
            # garder l'outil avec son extrait sans pondérer deux fois la même tâche.
            if (mention.identifier == "tableaux_bord" and mention.method == "paraphrase"
                    and re.fullmatch(r"\s+(?:avec|sous|via|sur)\s+", mention.scope_after)
                    and index + 1 < len(mentions)
                    and _CATALOG[mentions[index + 1].identifier]["category"] == "Outil"):
                continue
            # Conserver aussi les autres graphies rencontrées dans l'offre. Seule la
            # mention la plus contraignante sera affichée, mais aucune variante ne
            # doit revenir comme deuxième exigence hors catalogue.
            known_terms.update((mention.term, _CATALOG[mention.identifier]["name"]))
            priority = _priority(mention, kind)
            if priority is None:
                continue
            previous = selected.get(mention.identifier)
            category = _CATALOG[mention.identifier]["category"]
            rank = (_WEIGHTS[priority], _detail_rank(mention, category))
            if previous is None or rank > (_WEIGHTS[previous[0]], _detail_rank(previous[1], category)):
                selected[mention.identifier] = (priority, mention)

    known_requirements = [_compare_known(mention, priority, cv_mentions) for priority, mention in selected.values()]
    open_requirements = find_open_requirements(ordinary_sections, cv, known_terms)
    cv_identifiers = set(cv_mentions)
    cv_skills = [{**skill, 'evidence': skill['evidence'].copy()} for skill in cv_skills]
    options = [item for choice in grouped.values() for item in choice["alternatives"]]
    for item in (*open_requirements, *options):
        if item["cv_evidence"] is not None and item["id"] not in cv_identifiers:
            cv_identifiers.add(item["id"])
            cv_skills.append({
                "id": item["id"], "name": item["name"], "category": item["category"],
                "evidence": item["cv_evidence"], "status": "mentioned" if item["status"] == "matched" else "uncertain",
            })

    if duration := _general_experience(ordinary_sections, selected, cv_mentions, study_fields):
        known_requirements.append(duration)
    elif similar := _similar_experience(ordinary_sections, offer[:800], cv):
        known_requirements.append(similar)
    requirements = []
    excluded_requirements = []
    excluded_ids = set(excluded or ())
    ordered = sorted((*known_requirements, *open_requirements, *grouped.values()), key=lambda item: -item['weight'])
    for item in ordered:
        destination = excluded_requirements if item["id"] in excluded_ids else requirements
        destination.append(item)

    return {
        **calculate_coverage(requirements), "requirements": requirements,
        "excluded_requirements": excluded_requirements, "cv_skills": cv_skills,
        "recommendations": build_recommendations(requirements),
        "sections": sections,
    }


def analyze(cv: str, offer: str, excluded: list[str] | None = None) -> dict:
    """Compare des exigences vérifiables à des passages du CV."""
    cv = prepare_text(cv)
    return _analyze_offer(cv, *_extract_cv(cv), offer, excluded)


def analyze_many(cv: str, offers: list[str]) -> list[dict]:
    """Extrait les mentions du CV une fois pour comparer toutes les offres."""
    cv = prepare_text(cv)
    mentions, skills = _extract_cv(cv)
    return [_analyze_offer(cv, mentions, skills, offer) for offer in offers]
