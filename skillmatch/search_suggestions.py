"""Mots-clés de recherche déduits localement des déclarations du CV."""

import re

from .documents import prepare_text
from .engine import _CATALOG, _extract_cv, _fold


_CATEGORIES = {'Langage', 'Outil', 'Technique', 'Métier', 'Méthode'}
_SKILL_TERMS = {
    _fold(term)
    for item in _CATALOG.values() if item['category'] in _CATEGORIES
    for term in (item['name'], *item.get('aliases', ()), *item.get('case_sensitive_aliases', ()))
}
_ROLES = (
    ('Analyste de données', r'data analyst|analyste (?:data|de donnees|de la donnee)'),
    ('Ingénieur data', r'data engineer|ingenieure? (?:data|de donnees)'),
    ('Data scientist', r'data scientist|scientifique des donnees'),
    ('Développeur web', r'web developer|developpeu(?:r|se) web'),
    ('Développeur full stack', r'full[ -]?stack developer|developpeu(?:r|se) full[ -]?stack'),
    ('Développeur front-end', r'front[ -]?end developer|developpeu(?:r|se) front[ -]?end'),
    ('Développeur back-end', r'back[ -]?end developer|developpeu(?:r|se) back[ -]?end'),
    ('Ingénieur logiciel', r'software engineer|ingenieure? (?:logiciel|en genie logiciel)'),
    ('Développeur', r'developpeu(?:r|se)|(?:software )?developer'),
    ('Ingénieur DevOps', r'devops engineer|ingenieure? devops'),
    ('Technicien support', r'technicien(?:ne)? (?:de )?support(?: informatique)?|it support technician'),
    ('Administrateur systèmes', r'administrat(?:eur|rice) systemes?|systems? administrator'),
    ('Chef de projet', r'chef(?:fe)? de projet|project manager'),
    ('Comptable', r'comptable|accountant'),
    ('Contrôleur de gestion', r'control(?:eur|euse) de gestion|management controller'),
    ('Analyste financier', r'analyste financie(?:r|re)|financial analyst'),
    ('Assistant administratif', r'assistant(?:e)? administrati(?:f|ve)|administrative assistant'),
    ('Responsable logistique', r'responsable logistique|logistics manager'),
    ('Acheteur', r'acheteu(?:r|se)|procurement specialist|buyer'),
    ('Chargé de recrutement', r'chargee? de recrutement|recruiter'),
    ('Chargé de communication', r'chargee? de communication|communications? officer'),
    ('Responsable marketing', r'responsable marketing|marketing manager'),
    ('Community manager', r'community manager'),
    ('Chargé de clientèle', r'chargee? de clientele|customer service representative'),
    ('Graphiste', r'graphiste|graphic designer'),
)
_ROLE_LABELS = [(label, re.compile(rf'\b(?:{pattern})\b')) for label, pattern in _ROLES]
_ROLE_QUERIES = {_fold(label): pattern for label, pattern in _ROLE_LABELS}
_ROLE_PREFIX = re.compile(r'^(?:je suis |poste occupe\s*:\s*|intitule du poste\s*:\s*)')
_SENIORITY = re.compile(r'\b(?:senior|junior|confirmee?|stagiaire)\b')
_EMPLOYER = re.compile(r'\s+(?:chez|au sein de|at)\s+', re.I)
_TITLE_END = re.compile(r'\s+[–—@-]\s+|\s*\|\s*')
_LIST = re.compile(r'[,;/|•·\n]|\s+(?:et|and)\s+', re.I)
_ACTIVE = re.compile(
    r"^(?:j'ai\s+(?:utilise|configure|installe|concu|developpe|analyse|deploie|deploye|"
    r"administre|gere|realise|automatise|programme|travaille|cree|migre|redige)|"
    r"j'(?:utilise|administre|automatise|analyse)|je\s+(?:maitrise|developpe|gere|travaille|configure)|"
    r"projet\b.{0,40}\b(?:realise|developpe|concu|mene)\b|"
    r"(?:developpement|automatisation|deploiement|administration|realisation|analyse|gestion)"
    r"\b.{0,70}\b(?:avec|en|dans|sous|sur))\b"
)
_CAUTION = re.compile(
    r"\b(?:sans|aucune?|jamais|pas|ni|notions?|debutant|apprendre|souhaite|aspirant|futur|"
    r"en cours|prevue?|prevois|envisage|observe|observation|formation|prestataire|collegues?|"
    r"mon equipe|notre equipe|l'equipe|mon tuteur|je vais|prochainement|a venir)\b"
)
_IGNORE_SECTION = re.compile(
    r"(?:objectifs?|ambitions?|souhaits?|projet professionnel|poste (?:recherche|vise|souhaite)|"
    r"technologies? visees?|a apprendre|apprentissages?|formations? en cours|competences? a "
    r"(?:developper|acquerir)|references?|contacts?|recommandations?|career objective|learning goals)\b.*"
)
_SECTION = re.compile(
    r"(?:experiences?(?: professionnelles?)?|formations?|projets?(?: personnels?)?|realisations?|"
    r"profil|resume|work experience|projects)"
)
_SKILLS_HEADING = re.compile(
    r"competences(?: techniques| professionnelles)?|stack(?: technique)?|"
    r"technologies|outils|langages|logiciels|(?:technical )?skills"
)


def job_title_pattern(query: str) -> re.Pattern | None:
    """Pour un intitulé suggéré, reconnaît ses variantes dans les titres FR et EN normalisés."""
    return _ROLE_QUERIES.get(_fold(' '.join(query.split())))


def _role(line: str) -> str | None:
    title = _SENIORITY.sub('', _ROLE_PREFIX.sub('', _fold(line))).strip(' -.()')
    for label, pattern in _ROLE_LABELS:
        if pattern.fullmatch(title):
            return label
    # Conserve l'intitulé métier lorsque la spécialité déclarée est un outil connu.
    developer = re.fullmatch(r'developpeu(?:r|se)\s+(.+)', title)
    if developer and developer[1] in _SKILL_TERMS:
        return 'Développeur'
    return None


def suggest_search_terms(cv_text: str) -> list[str]:
    """Renvoie au plus cinq libellés prédéfinis, métier puis compétences attestées."""
    roles = []
    statements = []
    ignored = False
    in_skills = False
    for raw_line in prepare_text(cv_text).splitlines():
        line = raw_line.strip(' \t-*•')
        heading, _, body = line.partition(':')
        folded = _fold(heading.strip())
        if _IGNORE_SECTION.fullmatch(folded):
            if not body.strip():
                ignored = True
            continue
        skills_heading = _SKILLS_HEADING.fullmatch(folded)
        if skills_heading or _SECTION.fullmatch(folded):
            in_skills = bool(skills_heading)
            ignored = False
            line = body.strip()
        if ignored or not line:
            continue
        title = _TITLE_END.split(_EMPLOYER.split(line, maxsplit=1)[0], maxsplit=1)[0]
        if role := _role(title):
            roles.append(role)
            statements.append(title)
            continue
        for clause in re.split(r'[.!?](?=\s|$)', line):
            clause = _EMPLOYER.split(clause.strip(), maxsplit=1)[0]
            normalized = _fold(clause)
            if _CAUTION.search(normalized):
                continue
            if _ACTIVE.match(normalized):
                statements.append(clause)
            else:
                # Un nom d'outil après une virgule dans une phrase tierce ne suffit pas.
                terms = [term.strip() for term in _LIST.split(clause) if term.strip()]
                if terms and (_fold(terms[0]) in _SKILL_TERMS or (in_skills and len(terms[0].split()) <= 2)):
                    statements.extend(term for term in terms if _fold(term) in _SKILL_TERMS)

    _, skills = _extract_cv('\n'.join(statements))
    labels = [skill['name'] for skill in skills
              if skill['status'] == 'mentioned' and skill['category'] in _CATEGORIES]
    return list(dict.fromkeys(term for term in [*roles, *labels] if len(term) >= 2))[:5]
