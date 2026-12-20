"""Recherche à la demande sur SerpApi, avec les seuls critères de recherche."""

import hashlib
import http.client
import ipaddress
import json
import os
import re
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .documents import MAX_OFFER_CHARS


PROVIDER_NAME = 'SerpApi · Google Jobs'
_ENDPOINT = 'https://serpapi.com/search.json'
_HTTP_TIMEOUT = 12
_MAX_BODY = 2 * 1024 * 1024
_MAX_JOBS = 10
_MAX_URL_LENGTH = 2048
_INVALID_URL_CHARS = re.compile(r'[\x00-\x20\x7f\\]')


class JobProviderError(Exception):
    """Erreur affichable sans divulguer la clé ni les détails du fournisseur."""

    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Une redirection ne doit jamais transférer la clé à un nouvel hôte.
        return None


def _string(value: object, limit: int, *, multiline: bool = False) -> str:
    if not isinstance(value, str):
        return ''
    value = value[:limit].replace('\r\n', '\n').replace('\r', '\n')
    value = ''.join(char for char in value if char in '\n\t' or unicodedata.category(char)[0] != 'C')
    if multiline:
        return '\n'.join(' '.join(line.split()) for line in value.split('\n')).strip()
    return ' '.join(value.split())


def public_job_link(value: object) -> str | None:
    if not isinstance(value, str) or not value or len(value) > _MAX_URL_LENGTH or _INVALID_URL_CHARS.search(value):
        return None
    try:
        url = urlsplit(value)
        host = url.hostname
        if url.scheme != 'https' or not host or url.username is not None or url.password is not None:
            return None
        port = url.port
    except ValueError:
        return None
    if port not in (None, 443):
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        host = host.rstrip('.')
        if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*', host, re.ASCII):
            return None
        if host.endswith(('.localhost', '.local', '.internal', '.home.arpa')):
            return None
    else:
        if not address.is_global:
            return None
    return value


def _normalize(raw: dict) -> dict | None:
    title = _string(raw.get('title') or raw.get('job_title'), 200)
    if not title:
        return None
    company = _string(raw.get('company_name'), 200)
    location = _string(raw.get('location'), 200)
    source = _string(raw.get('via'), 120)
    if source.lower().startswith('via '):
        source = source[4:]
    extensions = raw.get('detected_extensions')
    posted = _string(extensions.get('posted_at'), 80) if isinstance(extensions, dict) else ''

    apply_url = None
    options = raw.get('apply_options')
    if isinstance(options, list):
        for option in options:
            if isinstance(option, dict) and (apply_url := public_job_link(option.get('link'))):
                source = source or _string(option.get('title'), 120)
                break
    apply_url = apply_url or public_job_link(raw.get('source_link'))
    raw_id = _string(raw.get('job_id'), 2048)
    identity = raw_id or apply_url or '\n'.join((title, company, location, source)).casefold()
    return {
        'id': hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32],
        'title': title,
        'company': company,
        'location': location,
        'source': source,
        'posted': posted,
        'description': _string(raw.get('description'), MAX_OFFER_CHARS, multiline=True),
        'apply_url': apply_url,
    }


def _read_results(data: object) -> list[dict]:
    if not isinstance(data, dict):
        raise JobProviderError(502, 'Le fournisseur a renvoyé une réponse illisible.')
    metadata = data.get('search_metadata')
    status = metadata.get('status') if isinstance(metadata, dict) else None
    if status not in (None, 'Success') or (data.get('error') and status != 'Success'):
        raise JobProviderError(502, 'Le fournisseur n’a pas terminé la recherche. Réessayez.')
    if 'jobs_results' not in data and status == 'Success':
        return []
    jobs = data.get('jobs_results')
    if not isinstance(jobs, list):
        raise JobProviderError(502, 'Le fournisseur a renvoyé une réponse illisible.')

    results = []
    seen_ids = set()
    seen_urls = set()
    for raw in jobs:
        if not isinstance(raw, dict) or (job := _normalize(raw)) is None:
            continue
        identifier = job['id']
        url = job['apply_url']
        if identifier in seen_ids or url in seen_urls:
            continue
        seen_ids.add(identifier)
        if url:
            seen_urls.add(url)
        results.append(job)
        if len(results) >= _MAX_JOBS:
            break
    return results


class JobProvider:
    """Adaptateur SerpApi. Les recherches ciblent le marché marocain."""

    def __init__(self):
        self._key = os.environ.get('SERPAPI_API_KEY', '').strip()
        self._opener = build_opener(_NoRedirect())

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def search(self, query: str, location: str) -> list[dict]:
        if not self.configured:
            raise JobProviderError(503, 'La recherche d’offres nécessite une clé SERPAPI_API_KEY côté serveur.')
        if not isinstance(query, str) or not isinstance(location, str) or not query.strip() or not location.strip():
            raise JobProviderError(400, 'Indiquez un poste recherché et une ville.')
        params = urlencode({
            'engine': 'google_jobs',
            'q': f'{query.strip()} {location.strip()}',
            'gl': 'ma',
            'hl': 'fr',
            'no_cache': 'true',
            'api_key': self._key,
        })
        request = Request(f'{_ENDPOINT}?{params}', headers={'Accept': 'application/json', 'User-Agent': 'SkillMatch IA'})
        try:
            with self._opener.open(request, timeout=_HTTP_TIMEOUT) as response:
                raw = response.read(_MAX_BODY + 1)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            if code == 429:
                raise JobProviderError(429, 'Le quota ou le débit de recherche SerpApi est atteint.') from None
            if code in (401, 403):
                raise JobProviderError(503, 'SerpApi a refusé la clé. Vérifiez sa configuration et l’accès au service.') from None
            if code in (408, 504):
                raise JobProviderError(504, 'La recherche d’offres a dépassé le délai d’attente.') from None
            raise JobProviderError(502, 'Le service de recherche d’offres est momentanément indisponible.') from None
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise JobProviderError(504, 'La recherche d’offres a dépassé le délai d’attente.') from None
            raise JobProviderError(502, 'Impossible de joindre le service de recherche d’offres.') from None
        except TimeoutError:
            raise JobProviderError(504, 'La recherche d’offres a dépassé le délai d’attente.') from None
        except (OSError, http.client.HTTPException):
            raise JobProviderError(502, 'Impossible de joindre le service de recherche d’offres.') from None
        if len(raw) > _MAX_BODY:
            raise JobProviderError(502, 'La réponse du service de recherche dépasse la taille autorisée.')
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise JobProviderError(502, 'Le fournisseur a renvoyé une réponse illisible.') from None
        return _read_results(data)
