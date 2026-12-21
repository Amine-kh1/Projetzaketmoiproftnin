"""Détection prudente des exigences explicites absentes du catalogue."""

import re
import unicodedata


_WEIGHTS = {'required': 3, 'standard': 2, 'preferred': 1}
_REQUIRED = re.compile(r'\b(?:exige|requis|obligatoire|indispensable|imperatif|necessaire)e?s?\b')
_PREFERRED = re.compile(r'\b(?:apprecie|souhaite|facultatif|optionnel|un plus|un atout|bonus)e?s?\b')
_WAIVED = re.compile(r"\b(?:aucun|aucune|aucuns|aucunes|sans obligation|pas besoin|non (?:requis|exige|obligatoire)|n'est pas|n’est pas)\b")
_QUALIFIER = re.compile(
    r'\b(?:[abc][12]|(?:\d+(?:[,.]\d+)?\s*(?:a|[-–])\s*)?\d+(?:[,.]\d+)?\s*(?:ans?|annees?|mois)'
    r'|(?:niveau|version)\s+[\w.]+)\b'
)
_QUALIFIER_PREFIX = re.compile(r"^(?:au moins\s+)?\d+(?:[,.]\d+)?\s*(?:ans?|annees?|mois)\s+(?:d'|de\s+)?")
_SEPARATORS = re.compile(r'\s*(?:(?<!\d),|,(?!\d)|[;•·▪◦|]|\bet\b|\bou\b|\bainsi que\b|\s/\s)\s*', re.IGNORECASE)
_CLAUSES = re.compile(r'[!?;]|\.(?=\s|$)|\b(?:tandis que|alors que)\b', re.IGNORECASE)
_LEAD = re.compile(r'^\s*(?:[-–—*•▪◦]+\s*|\d{1,2}[.)]\s+)?')
_SKILL_INTRO = re.compile(
    r"^(?:(?:vous\s+(?:maitrisez|connaissez|pratiquez|savez utiliser|avez (?:de )?l'habitude d'utiliser|"
    r"(?:(?:disposez|justifiez)\s+(?:d'|de\s+)|avez\s+)"
    r"(?=(?:(?:une?|la|de|des)\s+)?(?:(?:bonne|solide|premiere)\s+)?"
    r"(?:experience|connaissances?|maitrise|expertise|pratique|certification|diplome|\d))))|"
    r"(?:nous\s+)?(?:recherchons|cherchons)\s+(?:un\s+profil\s+)?(?:qui\s+)?"
    r"(?:maitrise|connaissant|sachant utiliser)\s+)"
)
_EXPLICIT_NOUN = re.compile(
    r"^(?:(?:une?|la|le|des)\s+)?(?:(?:bonne|bonnes|solide|solides|premiere|premieres|excellente|excellentes)\s+)?"
    r"(?:maitrise|pratique|connaissances?|experience|expertise|utilisation|programmation|construction)\s*"
    r"(?:(?:de|du|des|en|sur|avec|dans)\s+|d')"
)
_EXPERIENCE_PREFIX = (
    r"^(?:(?:une|la)\s+)?(?:(?:premiere|solide|bonne)\s+)?experience\s+"
    r"(?:(?:confirmee|professionnelle|averee|significative)\s+)?"
)
_ROLE_PREFIX = re.compile(_EXPERIENCE_PREFIX + r"(?:en tant que|au poste de)\s+")
_SECTOR_PREFIX = re.compile(_EXPERIENCE_PREFIX + r"(?:dans le|du|en)\s+(?=secteur\s+\w)")
_ESTABLISHED = re.compile(r"\b(?:confirmee|solide|averee|significative)\b")
_TECH_LIST_INTRO = re.compile(r'^(?:stack(?: technique)?|technologies|outils|logiciels|langages)\s*:\s*')
_FOLLOWING_PROSE = re.compile(
    r"\b(?:vous\s+(?:avez|maitrisez|connaissez|serez|pourrez|utiliserez|devrez|souhaitez)|"
    r"nous\s+(?:proposons|cherchons|recherchons)|une?\s+(?:bonne|solide|premiere)\s+(?:maitrise|experience|connaissance))\b"
)
_CONTEXTUAL_PROSE = re.compile(r"\b(?:on\s+utilise|nous\s+utilisons|notre\s+(?:client|equipe|societe)|disponible\s+a)\b")
_PREFIX = re.compile(
    r"^(?:(?:une? |la |le )?(?:bonne |solide |premiere )?"
    r"(?:maitrise|pratique|connaissances?|experience|competences?|utilisation|programmation|"
    r"expertise|certification|habilitation|certificat|attestation|diplome)"
    r"(?:\s+(?:de|du|des|en|sur|avec|dans))?\s+|(?:savoir|connaitre|maitriser)\s+|"
    r"titulaire\s+(?:d'un |du |de la |de )|(?:de |du |d'|l'))"
)
_SUFFIX = re.compile(
    r"\s+(?:(?:est|sont|serait|seraient|reste|restent)\s+(?:egalement\s+)?)?"
    r"(?:(?:requis|exige|obligatoire|apprecie|souhaite|indispensable|imperatif|necessaire|facultatif|optionnel)e?s?"
    r"|un plus|un atout)\W*$"
)
_EVIDENCE_LIMIT = re.compile(r'\b(?:afin de|pour|dans le cadre|au sein|serait|est attendu|sont attendus)\b')
_NOT_A_SKILL = re.compile(
    r"^(?:un|une|le|la|les|ce|cette|des|de|du|notre|vous|vos|nous|profil|candidature|disponibilite|"
    r"poste|stage|alternance|emploi|experience|connaissances?|competences?|formation|conditions?|"
    r"equipe|cdi|cdd|interim|contrat|salaire|remuneration|localisation|mobilite|teletravail|"
    r"horaires?|avantages?|entreprise|prise|minimum|requis|exige|souhaite|sens|notamment|"
    r"freelance|ville|pays|societe|reference|secteur d'activite|date|non definie?|"
    r"professionnelle?(?: de)?$|confirmee?(?: de)?$|bon(?:ne)?s?$|obligatoires?$)\b"
)
_UNCONFIRMED = re.compile(
    r"\b(?:sans|aucun|aucune|jamais|pas de|pas d'|ne (?:connais|maitrise|pratique) pas|n'ai pas|"
    r"a apprendre|a developper|a venir|decouverte|debutant|initiation|notions?|en cours|"
    r"j'apprends|je prepare|je vise|je souhaite|je prevois|je compte|j'envisage|objectif|formation prevue|"
    r"je (?:re)?cherche|a la recherche|je voudrais|j'aimerais|interet pour|environnement de l'equipe|"
    r"je veux|je vais|je souhaiterais|j'espere|sans avoir|a acquerir|a approfondir|a maitriser|"
    r"(?:prerequis|exigences) (?:du poste|de l'offre))\b"
)
_OTHER_ACTOR = re.compile(
    r"\b(?:un(?:e)? autre (?:equipe|personne|service)|(?:mes|nos|des|les) (?:collegues|clients|prestataires|formateurs|fournisseurs|partenaires)|"
    r"son experience|(?:il|elle) (?:a|avait|possede|justifie)|"
    r"(?:le|un|notre) (?:prestataire|fournisseur|client|partenaire|sous-traitant)|"
    r"(?:mon|ma|le|la|notre) (?:responsable|manager|tuteur|tutrice|collegue|dpo)|"
    r"(?:la|l')\s*(?:equipe|entreprise)\s+(?:a|utilisait|emploie|gere)|"
    r"(?:utilise|gere|assure|realise|maintenu|administre)e?s? par|"
    r"par\s+(?:l'|la |le |une |un |les |des |mon |mes )?(?:equipe|service|prestataire|collegue|manager)s?)\b"
)
_PERSONAL_ACTION = re.compile(r"\b(?:je\s+(?!n['e])|j'ai|moi)\b")
_WORK_HISTORY = (
    r"\b(?:(?:j'ai (?:exerce|travaille)|j'exerce|je travaille)"
    r"(?: (?:(?:pendant|durant|depuis) )?[\w-]+ (?:ans?|annees?|mois|semaines?|jours?))?"
    r"|experience(?: professionnelle| confirmee| averee| significative)?) "
)
_ROLE_PRACTICE = re.compile(
    _WORK_HISTORY + r"(?:en tant que|au poste de) $"
    r"|\bj'ai (?:occupe le poste de |ete )$"
)
_SECTOR_PRACTICE = re.compile(_WORK_HISTORY + r"(?:dans le|du|en) $")
# Le niveau doit être étayé par une indication d'ancienneté ou de qualification.
# Les offres qualitatives ne fixent pas un nombre minimal d'années.
_SENIORITY_EVIDENCE = re.compile(
    r"\b(?:confirmee?|solide|averee|significative|experimentee?|senior|pluriannuelle|"
    r"[\w-]+ (?:ans?|annees?|mois))\b"
)
_LIMITED_EXPERIENCE = re.compile(
    r"\b(?:junior|stagiaire|stage|premiere experience|courte (?:mission|experience)|"
    r"(?:une?|1|quelques) (?:mois|semaines?|jours?))\b"
)
_DELIVERY = re.compile(
    r"\b(?:j'ai|et|puis) (?:produit|elabore|redige|construit|pilote|suivi)"
    r" (?:(?:une?|des|les?|la|du|de) |l'|d')?$"
)
_DELIVERABLE = re.compile(r"\b(?:construction|production|redaction|elaboration|pilotage) (?:de |du |des |d')$")
_INCIDENTAL = re.compile(
    r"\b(?:mention|reference a|demonstration|observation|assiste a|"
    r"j'ai (?:observe|consulte|recu|lu|relu|regarde))\b"
)
_OTHER_SYNTHESIS = re.compile(r"^\s+(?:vocale|sonore|chimique|musicale|d'images?)\b")
_CLAIMED_PRACTICE = re.compile(
    r"\b(?:utilisation|programmation|developpement|conception|creation|migration|maintenance|administration|"
    r"mise en (?:place|service)|integration|realisation|configuration|certifie|experimentation|pratique|"
    r"j'ai (?:utilise|programme|developpe|concu|cree|migre|administre|integre|configure|deploye|travaille|automatise|importe|joint)|"
    r"j'(?:utilise|administre|integre|exploite)|je (?:maitrise|connais|pratique)|"
    r"(?:maitrise|connaissances?)\s+(?:(?:de|du|des|en|sur)\s+|d')|"
    r"je (?:developpe|programme|configure|maintiens|developpais|programmais|utilisais|configurais|administrais|"
    r"travaillais|creais|preparais|traitais))\b"
)
_SKILLS_HEADING = re.compile(r'^(?:competences(?: techniques)?|outils|technologies|langages|certifications?)\b\s*:?\s*$')
_INLINE_CV_SKILLS = re.compile(r'^(?:competences(?: techniques)?|outils|logiciels|technologies|langages|certifications?)\s*:\s*\S')
_SCOPE_BREAK = re.compile(
    r"[;!?]|\.(?=\s|$)|,\s+(?=(?:mais|je|j'ai|le|la|les|un|une|mon|ma|mes|notre|nos)\b)"
    r"|\b(?:mais|tandis que|alors que)\b"
)
_LEARNING_HEADING = re.compile(
    r"^(?:a apprendre|objectifs?(?: d'apprentissage| professionnels?)?|souhaits?|competences? a (?:developper|acquerir)|"
    r"apprentissages?|formations? en cours|poste (?:recherche|vise))\s*(?::|$)"
)
_CV_HEADING = re.compile(r'^(?:experiences?|projets?|competences?|langues?|formations?|certifications?)(?: [a-z]+){0,2}\s*:')
_CREDENTIAL = re.compile(r'\b(?:certification|certifie|certificat|habilitation|attestation|diplome|obtenu|titulaire)e?s?\b')
_TECHNICAL = re.compile(r'[a-z][A-Z]|[A-Z]{2,}|\d|[+#./-](?=\w)|\b\w*\d')
_STOP_WORDS = {'avec', 'dans', 'pour', 'sur', 'des', 'une', 'est', 'sont', 'savoir', 'autres'}
_NON_REQUIREMENT = re.compile(
    r"^(?:du|des|une?)?\s*(?:dynamisme|motivation|rigueur|serieux|disponibilite|ponctualite|"
    r"permis de travail|transport|voyages?|deplacements?|eligibilite|autorisation de travail)\b"
)
_RATE_REQUEST = re.compile(
    r"^(?:(?:(?:merci|priere) (?:de\s+|d')|veuillez\s+)?(?:nous\s+)?"
    r"(?:preciser|precisez|indiquer|indiquez|communiquer|communiquez|mentionner|mentionnez|"
    r"renseigner|renseignez)\s+)?"
    r"(?:(?:votre|le|un)\s+)?(?:tjm|(?:tarif|taux) journalier(?: moyen)?)\b"
)


def _fold(value):
    return ''.join(
        char.lower() for char in unicodedata.normalize('NFD', value.replace('’', "'"))
        if not unicodedata.combining(char)
    )


def _identifier(value):
    return '_'.join(re.findall(r'[a-z0-9]+', _fold(value)))


def _literal(value):
    parts = re.findall(r'[a-z0-9]+', _fold(value))
    return re.compile(r'(?<!\w)' + r"[ \t._'-]+".join(map(re.escape, parts)) + r'(?!\w)')


def _find_cv(term, cv, credential, qualifier, experience):
    pattern = _literal(term)
    fallback = None
    learning = False
    certified = False
    skills_list = False
    for line in cv.splitlines():
        folded = _fold(line)
        inline = _INLINE_CV_SKILLS.match(folded)
        goal = _LEARNING_HEADING.match(folded)
        if goal:
            learning, certified, skills_list = True, False, False
        elif _SKILLS_HEADING.fullmatch(folded) or inline:
            learning, skills_list = False, True
            certified = folded.startswith('certification')
        elif _CV_HEADING.search(folded) or folded.rstrip(':') in (
            'experience', 'experiences', 'projets', 'competences', 'langues', 'certifications', 'formations',
        ):
            learning, skills_list = False, False
            certified = folded.startswith('certification')
        for match in pattern.finditer(folded):
            start, end = match.span()
            evidence = {
                'term': line[start:end],
                'excerpt': ' '.join(line[max(0, start - 110):end + 115].split()),
                'method': 'literal',
            }
            before = _SCOPE_BREAK.split(folded[max(0, start - 100):start])[-1]
            after = _SCOPE_BREAK.split(folded[end:end + 80], maxsplit=1)[0]
            context = f'{before}{match.group()}{after}'
            reason = None
            if learning or _UNCONFIRMED.search(context):
                reason = 'La mention du CV indique une pratique non établie ou un apprentissage.'
            elif (other_actor := _OTHER_ACTOR.search(before)) and not _PERSONAL_ACTION.search(before[other_actor.end():]):
                reason = 'Le passage semble attribuer la pratique à une autre personne ou équipe.'
            elif _OTHER_ACTOR.search(after) and re.search(r'\bpar\b', after[:45]):
                reason = 'Le passage semble attribuer la pratique à une autre personne ou équipe.'
            elif credential and not (certified or _CREDENTIAL.search(context)):
                reason = 'Le CV mentionne ce domaine, mais le justificatif demandé reste à vérifier.'
            elif qualifier and not re.search(rf'(?<!\w){re.escape(qualifier)}(?!\w)', context):
                reason = 'Le CV mentionne ce terme. La condition de niveau, de version ou de durée reste à vérifier.'
            elif _INCIDENTAL.search(before):
                reason = 'Le passage décrit une observation ou une consultation. La pratique personnelle reste à vérifier.'
            elif experience == 'sector':
                if not _SECTOR_PRACTICE.search(before):
                    reason = 'Le secteur est cité. Vérifiez que le passage décrit une expérience personnelle dans ce secteur.'
            elif experience:
                if not _ROLE_PRACTICE.search(before):
                    reason = 'L’intitulé figure dans le CV. Vérifiez que le passage décrit une expérience à ce poste.'
                elif experience == 'established' and (
                    _LIMITED_EXPERIENCE.search(context) or not _SENIORITY_EVIDENCE.search(context)
                ):
                    reason = 'Le poste est attesté. Le niveau d’expérience demandé reste à vérifier.'
            elif _fold(term) == 'synthese' and _OTHER_SYNTHESIS.match(after):
                reason = 'Le mot « synthèse » désigne ici une technique. La capacité de synthèse reste à vérifier.'
            elif not (
                _CLAIMED_PRACTICE.search(before) or _CREDENTIAL.search(context) or _DELIVERABLE.search(before)
                or (_PERSONAL_ACTION.search(before) and _DELIVERY.search(before))
                or (skills_list and len(folded.split()) <= 12 and not _OTHER_ACTOR.search(context))
                or _identifier(folded) == _identifier(term)
            ):
                reason = 'Le CV cite ce terme. Un exemple de pratique personnelle permettrait de confirmer l’exigence.'
            if reason is None:
                return 'matched', evidence, 'Le terme de l’offre apparaît explicitement dans le CV.'
            fallback = ('uncertain', evidence, reason)
        if goal and folded[goal.end():].strip():
            learning = False
        if inline:
            # Une liste introduite et renseignée sur la même ligne ne couvre pas le récit suivant.
            skills_list = certified = False
    return fallback or ('missing', None, 'Le terme explicite de l’offre n’a pas été repéré dans le CV.')


def _candidate(part):
    # Une parenthèse ouverte par un exemple ou une liste d'outils ne peut
    # constituer, avec son seul premier élément, une compétence autonome.
    if part.count('(') > part.count(')'):
        return None
    raw = part.strip(' \t:-–—()')
    folded = _fold(raw)
    qualifier = _QUALIFIER.search(folded)
    start = 0
    explicit = False
    for pattern in (_TECH_LIST_INTRO, _SKILL_INTRO, _QUALIFIER_PREFIX):
        if prefix := pattern.match(folded[start:]):
            start += prefix.end()
            explicit = True
    experience = None
    if role := _ROLE_PREFIX.match(folded[start:]):
        experience = 'established' if _ESTABLISHED.search(role.group()) else 'role'
        prefix = role
    elif sector := _SECTOR_PREFIX.match(folded[start:]):
        experience = 'sector'
        prefix = sector
    else:
        prefix = _EXPLICIT_NOUN.match(folded[start:]) or _PREFIX.match(folded[start:])
    if prefix:
        start += prefix.end()
        explicit = True
    if punctuation := re.match(r"(?:\s*[:–—-]\s*|\s+)", folded[start:]):
        start += punctuation.end()
    folded = folded[start:]
    end = _SUFFIX.search(folded)
    limit = _EVIDENCE_LIMIT.search(folded)
    suffix_qualifier = _QUALIFIER.search(folded)
    stop = min(match.start() if match else len(folded) for match in (end, limit, suffix_qualifier))
    length = len(folded[:stop].strip(' \t:.?!-–—()'))
    term = raw[start:start + length]
    folded_term = _fold(term)
    words = _identifier(term).split('_')
    if (not 2 <= len(term) <= 72 or not 1 <= len(words) <= 8 or not any(c.isalpha() for c in term)
            or not re.fullmatch(r"[\w][\w .+/#'’\-()]*", term)
            or _NOT_A_SKILL.search(folded_term) or _NON_REQUIREMENT.search(folded_term)
            or _RATE_REQUEST.search(folded_term)
            or _STOP_WORDS.intersection(words) or _FOLLOWING_PROSE.search(folded_term)):
        return None
    return term, explicit, qualifier.group() if qualifier else None, experience


def _technical_name(term):
    return bool(re.search(r'[a-z][A-Z]|\b[A-Z]{2,}\b|\b[A-Za-z]*\d+[A-Za-z0-9]*\b|[#/+]', term))


def _short_label(term):
    return len(term) <= 42 and len(term.split()) <= 3 and (
        _technical_name(term) or term[0].isupper()
    )


def _unstructured_exigence(folded, parts, known):
    if _CONTEXTUAL_PROSE.search(folded):
        return False
    if any(pattern.match(folded) for pattern in (_SKILL_INTRO, _ROLE_PREFIX, _SECTOR_PREFIX, _EXPLICIT_NOUN, _TECH_LIST_INTRO)):
        return True
    if len(parts) < 2 or any(candidate is None or not _short_label(candidate[0]) for candidate in parts):
        return False
    # Une liste autonome doit contenir une technologie identifiable. Le score ne repose pas sur des majuscules seules.
    return any(_technical_name(candidate[0]) or _identifier(candidate[0]) in known for candidate in parts)


def find_open_requirements(sections, cv, known_terms):
    """Ajoute les termes libres assez explicites pour être vérifiables dans l'offre."""
    known = {_identifier(term) for term in known_terms} - {''}
    detected = {}
    for section in sections:
        kind = section['kind']
        if section['title'] in {'Intitulé du poste', 'À propos', 'Avantages', 'Conditions', 'Candidature'}:
            continue
        for line in section['text'].splitlines():
            bullet = _LEAD.match(line)
            for raw_clause in _CLAUSES.split(line[bullet.end():]):
                clause = raw_clause.strip()
                folded = _fold(clause)
                if not clause or len(clause) > 200 or _WAIVED.search(folded):
                    continue
                group_required = bool(_REQUIRED.search(folded))
                group_preferred = bool(_PREFERRED.search(folded))
                if re.search(r'\bou\b|\s/\s', folded):
                    # Une alternative appelle un regroupement. Les termes ouverts ne deviennent pas des prérequis cumulés.
                    continue
                parts = _SEPARATORS.split(clause)
                candidates = [_candidate(part) for part in parts]
                unstructured = kind not in {'required', 'preferred'} and not (group_required or group_preferred)
                technical_list = kind == 'technical' and all(
                    candidate is not None and _short_label(candidate[0]) for candidate in candidates
                )
                if unstructured and not (technical_list or _unstructured_exigence(folded, candidates, known)):
                    continue
                for part, candidate in zip(parts, candidates):
                    if not candidate:
                        continue
                    term, prefixed, qualifier, experience = candidate
                    identifier = _identifier(term)
                    # Une forme déjà reconnue garde son identifiant canonique et son contexte.
                    padded = f'_{identifier}_'
                    if any(f'_{name}_' in padded or padded in f'_{name}_' for name in known):
                        continue
                    named_item = len(clause) < 65 and term[0].isupper() and identifier.count('_') < 2
                    inherited_list = technical_list or (unstructured and len(parts) > 1 and len(term.split()) <= 3)
                    if not (prefixed or group_required or group_preferred or _TECHNICAL.search(term) or named_item or inherited_list):
                        continue
                    part_folded = _fold(part)
                    if _PREFERRED.search(part_folded) or (group_preferred and not group_required):
                        priority = 'preferred'
                    elif _REQUIRED.search(part_folded) or (group_required and not group_preferred):
                        priority = 'required'
                    else:
                        priority = kind if kind in {'required', 'preferred'} else 'standard'
                    previous = detected.get(identifier)
                    if previous and previous['weight'] >= _WEIGHTS[priority]:
                        continue
                    credential = bool(_CREDENTIAL.search(part_folded))
                    status, cv_evidence, reason = _find_cv(term, cv, credential, qualifier, experience)
                    detected[identifier] = {
                        'id': identifier, 'name': term, 'category': 'Hors catalogue',
                        'priority': priority, 'weight': _WEIGHTS[priority], 'status': status,
                        'offer_evidence': {'term': term, 'excerpt': ' '.join(clause.split()), 'method': 'literal'},
                        'cv_evidence': cv_evidence, 'reason': reason,
                    }
                    if len(detected) >= 50:
                        return list(detected.values())
    return list(detected.values())
