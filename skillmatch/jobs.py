"""Recherche publique et sélection temporaire d'annonces authentifiées par ce serveur."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone

from .documents import DocumentError, MAX_OFFER_CHARS
from .job_boards import DIRECT_PROVIDER_NAME, DirectListings, DirectSearchError, search_direct
from .job_provider import PROVIDER_NAME, JobProvider, JobProviderError


MAX_JOB_QUERY = 120
MAX_JOB_LOCATION = 100
MAX_JOB_TOKEN = 180_000
MAX_JOB_MATCHES = 5
JOB_TOKEN_TTL = 30 * 60


class JobSelectionExpired(DocumentError):
    """L'utilisateur doit actualiser la liste des annonces."""


def _search_value(value, label, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise DocumentError(f'Le champ « {label} » est limité à {limit} caractères.')
    value = ' '.join(value.split())
    if len(value) < 2 or not any(char.isalnum() for char in value):
        raise DocumentError(f'Renseignez le champ « {label} ».')
    return value


def public_job(job: dict) -> dict:
    return {
        'id': job['id'], 'title': job['title'], 'company': job['company'] or None,
        'location': job['location'] or None, 'source': job['source'] or None,
        'posted': job['posted'] or None, 'apply_url': job['apply_url'],
        'description_available': bool(job['description']),
    }


class JobSearch:
    def __init__(self, provider=None):
        self.provider = provider if provider is not None else JobProvider()
        self._secret = secrets.token_bytes(32)

    def status(self) -> dict:
        return {'configured': True, 'provider': PROVIDER_NAME if self.provider.configured else DIRECT_PROVIDER_NAME}

    def search(self, payload: dict) -> dict:
        if not isinstance(payload, dict) or payload.keys() != {'query', 'location'}:
            raise DocumentError('Indiquez uniquement un poste et une localisation.')
        query = _search_value(payload['query'], 'Poste recherché', MAX_JOB_QUERY)
        location = _search_value(payload['location'], 'Ville ou pays', MAX_JOB_LOCATION)
        if self.provider.configured:
            jobs = self.provider.search(query, location)
        else:
            try:
                jobs = search_direct(query, location)
            except DirectSearchError:
                raise JobProviderError(503, 'Les sites carrières sont momentanément inaccessibles depuis ce serveur. Vérifiez la connexion Internet et réessayez.') from None

        now = datetime.now(timezone.utc)
        results = []
        for item in jobs:
            job = {**item, 'description': item['description'][:MAX_OFFER_CHARS].strip()}
            token = self._encode(job, int(now.timestamp()) + JOB_TOKEN_TTL) if job['description'] else None
            if token is not None and len(token) > MAX_JOB_TOKEN:
                job['description'] = ''
                token = None
            results.append({**public_job(job), 'token': token})
        response = {**self.status(), 'jobs': results, 'retrieved_at': now.isoformat(timespec='seconds')}
        if isinstance(jobs, DirectListings):
            response['source_coverage'] = {'responded': jobs.responded, 'total': jobs.total}
        return response

    def _encode(self, job, expires_at):
        data = json.dumps([expires_at, job], ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        body = base64.urlsafe_b64encode(data)
        signature = hmac.digest(self._secret, body, hashlib.sha256).hex().encode('ascii')
        return b'.'.join((body, signature)).decode('ascii')

    def selected_jobs(self, tokens: object) -> list[dict]:
        if not isinstance(tokens, list) or not 1 <= len(tokens) <= MAX_JOB_MATCHES:
            raise DocumentError('Sélectionnez de une à cinq annonces à comparer.')
        selected = []
        seen = set()
        for token in tokens:
            if not isinstance(token, str) or not 1 <= len(token) <= MAX_JOB_TOKEN:
                raise JobSelectionExpired('Cette sélection est invalide. Relancez la recherche d’annonces.')
            try:
                body, signature = token.encode('ascii').split(b'.', maxsplit=1)
                expected = hmac.digest(self._secret, body, hashlib.sha256).hex().encode('ascii')
                if not hmac.compare_digest(signature, expected):
                    raise ValueError
                expires_at, job = json.loads(base64.b64decode(body, altchars=b'-_', validate=True))
                if expires_at <= time.time() or not job['description']:
                    raise ValueError
            except (ValueError, binascii.Error):
                raise JobSelectionExpired('Cette sélection a expiré ou a changé. Relancez la recherche d’annonces.') from None
            if job['id'] in seen:
                raise DocumentError('Chaque annonce ne peut être sélectionnée qu’une seule fois.')
            seen.add(job['id'])
            selected.append(job)
        return selected
