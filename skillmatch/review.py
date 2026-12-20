"""Vérification manuelle et traçable des exigences sur le CV de la requête."""

import re
import unicodedata

from .documents import DocumentError
from .engine import build_recommendations
from .scoring import calculate_coverage


MAX_REVIEW_ITEMS = 200
MAX_EXCERPT_CHARS = 360
_STATUSES = ('matched', 'uncertain', 'missing')


def _normalized_excerpt(value: str) -> str:
    return ' '.join(unicodedata.normalize('NFC', value).split())


def _contains_excerpt(cv_text: str, excerpt: str) -> bool:
    before = r'(?<!\w)' if excerpt[0].isalnum() or excerpt[0] == '_' else ''
    after = r'(?!\w)' if excerpt[-1].isalnum() or excerpt[-1] == '_' else ''
    return re.search(before + re.escape(excerpt) + after, cv_text) is not None


def read_review(value: object) -> dict[str, dict]:
    """Valide les décisions transmises avec le formulaire d’analyse."""
    if not isinstance(value, list) or len(value) > MAX_REVIEW_ITEMS:
        raise DocumentError('La liste des corrections est invalide.')

    decisions = {}
    for entry in value:
        if not isinstance(entry, dict):
            raise DocumentError('Une correction est invalide.')
        identifier = entry.get('id')
        status = entry.get('status')
        if not isinstance(identifier, str) or not 0 < len(identifier) <= 100 or status not in _STATUSES:
            raise DocumentError('Choisissez une exigence et un statut de vérification valides.')
        if identifier in decisions:
            raise DocumentError('Une seule correction peut être appliquée à chaque exigence.')
        excerpt = entry.get('excerpt')
        if excerpt is not None:
            if not isinstance(excerpt, str) or len(excerpt) > MAX_EXCERPT_CHARS:
                raise DocumentError(f'Un extrait doit contenir au plus {MAX_EXCERPT_CHARS} caractères.')
            excerpt = _normalized_excerpt(excerpt) or None
        if status == 'matched' and excerpt is None:
            raise DocumentError('Pour confirmer une exigence, copiez un extrait exact du CV.')
        if excerpt is not None and not any(char.isalnum() for char in excerpt):
            raise DocumentError('Choisissez un extrait de CV exploitable.')
        decisions[identifier] = {'status': status, 'excerpt': excerpt}
    return decisions


def apply_review(analysis: dict, cv: str, decisions: dict[str, dict]) -> None:
    """Applique les décisions et recalcule la couverture avec les mêmes poids."""
    if not decisions:
        return
    included = analysis['requirements']
    excluded = analysis['excluded_requirements']
    requirements = {item['id']: item for item in (*included, *excluded)}
    if decisions.keys() - requirements.keys():
        raise DocumentError('Une exigence corrigée a changé. Relancez l’analyse avec les documents actuels.')

    cv_text = _normalized_excerpt(cv)
    for decision in decisions.values():
        excerpt = decision['excerpt']
        if excerpt is not None and not _contains_excerpt(cv_text, excerpt):
            raise DocumentError('Cet extrait ne figure pas dans le CV comme passage complet. Recopiez les mots exacts du document.')

    automatic_score = analysis['score']
    for identifier, decision in decisions.items():
        item = requirements[identifier]
        item['review'] = {**decision, 'automatic_status': item['status']}
        item['status'] = decision['status']

    count = sum('review' in item for item in included)
    if count:
        analysis['review'] = {'applied_count': count, 'automatic_score': automatic_score}
        analysis.update(calculate_coverage(included))
        for_advice = [
            {**item, 'reason': 'Votre vérification laisse cette exigence à confirmer.'}
            if 'review' in item and item['status'] == 'uncertain' else item
            for item in included
        ]
        analysis['recommendations'] = build_recommendations(for_advice)
