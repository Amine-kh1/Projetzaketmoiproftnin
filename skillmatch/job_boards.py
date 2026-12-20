"""Recherche à la demande sur une sélection de sites carrières publics."""

from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from gzip import GzipFile
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPException
from io import BytesIO
import json
import re
from time import monotonic
import unicodedata
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zlib import error as DeflateError

from .job_provider import public_job_link
from .search_suggestions import job_title_pattern


DIRECT_PROVIDER_NAME = 'Sites carrières · Greenhouse et Lever'
_GREENHOUSE = 'https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true'
_LEVER = 'https://api.lever.co/v0/postings/{board}?mode=json'
_BOARDS = (
    ('Greenhouse', 'nuitee', 'Nuitée', _GREENHOUSE),
    ('Greenhouse', 'Artefact', 'Artefact', _GREENHOUSE),
    ('Greenhouse', 'minio', 'MinIO', _GREENHOUSE),
    ('Greenhouse', 'kensingtontours', 'Kensington', _GREENHOUSE),
    ('Lever', 'theodo', 'Theodo', _LEVER),
    ('Lever', 'Yassir', 'Yassir', _LEVER),
    ('Lever', 'aleph', 'Aleph', _LEVER),
    ('Lever', 'rws', 'RWS TrainAI', _LEVER),
)
_TIMEOUT = 5
_SEARCH_TIMEOUT = 9
_MAX_FEED_BYTES = 4 * 1024 * 1024
_MAX_DESCRIPTION = 25_000
_MAX_RESULTS = 20
_WORDS = re.compile(r"[a-z0-9]+(?:\+\+|#)?")
_LOCATION_WORDS = re.compile(r"\b[a-z0-9]+\b")
_COUNTRY_NAMES = {'maroc', 'morocco'}
_MOROCCAN_CITIES = (
    'agadir', 'beni mellal', 'berkane', 'casablanca', 'dakhla', 'el jadida', 'essaouira', 'fes',
    'kenitra', 'khouribga', 'meknes', 'marrakech', 'mohammedia', 'nador', 'ouarzazate', 'oujda',
    'rabat', 'safi', 'sale', 'settat', 'tanger', 'tangier', 'temara', 'tetouan',
)
_STOP_WORDS = {'a', 'au', 'aux', 'dans', 'de', 'des', 'du', 'en', 'et', 'in', 'la', 'le', 'les', 'pour', 'un', 'une'}
_QUERY_EQUIVALENTS = {
    'stage': ('stage', 'stagiaire', 'intern', 'internship', 'pfe'),
    'stagiaire': ('stage', 'stagiaire', 'intern', 'internship', 'pfe'),
    'internship': ('stage', 'stagiaire', 'intern', 'internship', 'pfe'),
    'developpeur': ('developpeur', 'developpeuse', 'developer'),
    'developpeuse': ('developpeur', 'developpeuse', 'developer'),
    'analyse': ('analyse', 'analytics', 'analyst', 'analyste', 'analysis'),
    'analyste': ('analyste', 'analyst'),
    'donnees': ('donnees', 'data'),
    'ingenieur': ('ingenieur', 'ingenieure', 'engineer'),
    'ingenieure': ('ingenieur', 'ingenieure', 'engineer'),
    'cdi': ('cdi', 'permanent'),
}
for _translations in (
    ('francais', 'francaise', 'francaises', 'french'),
    ('arabe', 'arabes', 'arabic'),
    ('anglais', 'anglaise', 'anglaises', 'english'),
    ('commercial', 'commerciale', 'commerciaux', 'commerciales', 'sales'),
):
    _QUERY_EQUIVALENTS.update(dict.fromkeys(_translations, _translations))
_CONTRACT_TERMS = {'stage', 'stagiaire', 'intern', 'internship', 'pfe', 'cdi', 'cdd', 'alternance', 'freelance'}


class DirectSearchError(RuntimeError):
    """Aucun des sites carrières n'a renvoyé de liste lisible."""


class DirectListings(list[dict]):
    """Annonces et nombre de sites ayant renvoyé un flux exploitable à temps."""

    def __init__(self, *, responded: int, total: int):
        super().__init__()
        self.responded = responded
        self.total = total


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _DescriptionParser(HTMLParser):
    """Garde les rubriques et listes des descriptifs ATS sous forme de texte."""

    _BLOCKS = {'br', 'div', 'p', 'li', 'ul', 'ol', 'section', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.ignored = None

    def handle_starttag(self, tag, attrs):
        if self.ignored:
            return
        if tag in {'script', 'style'}:
            self.ignored = tag
        elif tag in self._BLOCKS:
            self.parts.append('\n')
        if tag == 'li':
            self.parts.append('• ')

    def handle_endtag(self, tag):
        if self.ignored == tag:
            self.ignored = None
        elif not self.ignored and tag in self._BLOCKS:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def _label(value, limit=180):
    return ' '.join(value.split())[:limit] if isinstance(value, str) else ''


def _text(value, *, html=False):
    if not isinstance(value, str):
        return ''
    if html:
        value = unescape(value[:4 * _MAX_DESCRIPTION])
        if '&lt;' in value:
            value = unescape(value)
        parser = _DescriptionParser()
        parser.feed(value)
        parser.close()
        value = ''.join(parser.parts)
    lines = (' '.join(line.split()) for line in value[:_MAX_DESCRIPTION].splitlines())
    return '\n'.join(line for line in lines if line)


def _published(value):
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).date().isoformat()
        except ValueError:
            return None
    return None


def _fold(value):
    return ''.join(char for char in unicodedata.normalize('NFKD', value.casefold()) if not unicodedata.combining(char))


def _matched_location(locations, location):
    requested = _fold(location)
    primary = _LOCATION_WORDS.findall(requested.partition(',')[0])
    place = ' '.join(word for word in primary if word not in _COUNTRY_NAMES)
    wants_morocco = bool(_COUNTRY_NAMES.intersection(_LOCATION_WORDS.findall(requested)))
    places = {*_MOROCCAN_CITIES, *_COUNTRY_NAMES}
    for original in locations:
        value = ' ' + ' '.join(_LOCATION_WORDS.findall(_fold(original))) + ' '
        if place and f' {place} ' not in value:
            continue
        if wants_morocco and not any(f' {city} ' in value for city in places):
            continue
        if place or wants_morocco:
            return original
    return None


def _posting(source, board, company, item):
    identifier = item.get('id')
    if type(identifier) not in (str, int) or not (identifier := _label(str(identifier), 100)):
        return None
    if source == 'Greenhouse':
        title = _label(item.get('title'))
        location = item.get('location')
        location = _label(location.get('name')) if isinstance(location, dict) else ''
        locations = [location]
        description = _text(item.get('content'), html=True)
        url = public_job_link(item.get('absolute_url'))
        commitment = ''
    else:
        title = _label(item.get('text'))
        categories = item.get('categories')
        categories = categories if isinstance(categories, dict) else {}
        location = _label(categories.get('location'))
        additional_locations = categories.get('allLocations')
        locations = [location, *(_label(value) for value in additional_locations)] if isinstance(additional_locations, list) else [location]
        if not location:
            location = next((value for value in locations if value), '')
        if item.get('country') == 'MA':
            locations.append('Maroc')
        description = _text(item.get('descriptionPlain')) or _text(item.get('description'), html=True)
        lists = item.get('lists')
        if isinstance(lists, list):
            for section in lists:
                if isinstance(section, dict) and (content := _text(section.get('content'), html=True)):
                    description += '\n' + _label(section.get('text')) + '\n' + content
                    if len(description) >= _MAX_DESCRIPTION:
                        break
        url = public_job_link(item.get('applyUrl')) or public_job_link(item.get('hostedUrl'))
        commitment = _label(categories.get('commitment'))
    if not title or not location:
        return None
    return ({'id': f'{source.lower()}:{board.lower()}:{identifier}', 'title': title, 'company': company,
             'location': location, 'source': source, 'posted': _published(item.get('first_published', item.get('publishedAt'))),
             'description': description.strip()[:_MAX_DESCRIPTION], 'apply_url': url}, locations, commitment)


def _fetch_board(board):
    source, slug, company, endpoint = board
    request = Request(endpoint.format(board=slug), headers={
        'Accept': 'application/json', 'Accept-Encoding': 'gzip', 'Cache-Control': 'no-cache',
        'User-Agent': 'SkillMatch/1.0',
    })
    deadline = monotonic() + _SEARCH_TIMEOUT
    payload = bytearray()
    with build_opener(_NoRedirect()).open(request, timeout=_TIMEOUT) as response:
        encoding = response.headers.get('Content-Encoding', 'identity').strip().lower()
        while len(payload) <= _MAX_FEED_BYTES:
            if monotonic() >= deadline:
                raise TimeoutError('Le délai de lecture du flux est dépassé.')
            chunk = response.read1(min(65_536, _MAX_FEED_BYTES + 1 - len(payload)))
            if not chunk:
                break
            payload.extend(chunk)
    if len(payload) > _MAX_FEED_BYTES:
        raise ValueError('Le flux dépasse la taille autorisée.')
    if encoding == 'gzip':
        try:
            with GzipFile(fileobj=BytesIO(payload)) as compressed:
                payload = compressed.read(_MAX_FEED_BYTES + 1)
        except (EOFError, OSError, DeflateError) as exc:
            raise ValueError('Le flux compressé est incomplet ou illisible.') from exc
        if len(payload) > _MAX_FEED_BYTES:
            raise ValueError('Le flux décompressé dépasse la taille autorisée.')
    elif encoding not in ('', 'identity'):
        raise ValueError('Le format de compression du flux est inconnu.')
    decoded = json.loads(payload)
    if source == 'Greenhouse' and isinstance(decoded, dict):
        decoded = decoded.get('jobs')
    if not isinstance(decoded, list):
        raise ValueError('Le flux ne contient pas de liste d’offres.')
    return [_posting(source, slug, company, item) for item in decoded if isinstance(item, dict)]


def _score(query_words, job, commitment, title_pattern=None):
    if title_pattern and title_pattern.search(_fold(job['title'])):
        return 3 * len(query_words)
    title_terms = set(_WORDS.findall(_fold(job['title'] + ' ' + commitment)))
    description_terms = set(_WORDS.findall(_fold(job['description'])))
    score = 0
    for word in query_words:
        variants = _QUERY_EQUIVALENTS.get(word, (word,))
        if any(variant in title_terms for variant in variants):
            score += 3
        elif word not in _CONTRACT_TERMS and any(variant in description_terms for variant in variants):
            score += 1
        else:
            return 0
    return score


def search_direct(query: str, location: str) -> DirectListings:
    """Recherche dans les publications des employeurs, sans transmettre le CV."""
    query_words = set(_WORDS.findall(_fold(query))) - _STOP_WORDS
    title_pattern = job_title_pattern(query)
    candidates = []
    succeeded = 0
    executor = ThreadPoolExecutor(max_workers=len(_BOARDS))
    try:
        requests = [executor.submit(_fetch_board, board) for board in _BOARDS]
        completed, _ = wait(requests, timeout=_SEARCH_TIMEOUT)
        for result in requests:
            if result not in completed:
                continue
            try:
                postings = result.result()
            except (HTTPException, URLError, OSError, ValueError):
                continue
            succeeded += 1
            for posting in postings:
                if not posting:
                    continue
                job, locations, commitment = posting
                matching_location = _matched_location(locations, location)
                if matching_location and (score := _score(query_words, job, commitment, title_pattern)):
                    candidates.append((score, {**job, 'location': matching_location}))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    if not succeeded:
        raise DirectSearchError('Les sites carrières sont temporairement indisponibles. Vérifiez la connexion Internet, puis relancez la recherche.')

    ordered = sorted(candidates, key=lambda candidate: (candidate[0], candidate[1]['posted'] or ''), reverse=True)
    seen_ids = set()
    seen_urls = set()
    seen_postings = set()
    jobs = DirectListings(responded=succeeded, total=len(requests))
    for _, job in ordered:
        if job['id'] in seen_ids or job['apply_url'] in seen_urls:
            continue
        posting = (job['company'], job['location'], job['title'], job['description'])
        if job['description'] and posting in seen_postings:
            continue
        jobs.append(job)
        seen_ids.add(job['id'])
        if job['apply_url']:
            seen_urls.add(job['apply_url'])
        seen_postings.add(posting)
        if len(jobs) == _MAX_RESULTS:
            break
    return jobs
