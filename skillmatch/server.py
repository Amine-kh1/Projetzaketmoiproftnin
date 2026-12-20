"""Serveur local pour l'interface et l'analyse, sans stockage de session."""

import base64
import binascii
import json
import logging
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .analysis_context import AnalysisContextExpired
from .documents import (
    MAX_CV_CHARS, MAX_FILE_BYTES, MAX_OFFER_CHARS, DocumentError, extract_cv_file, has_text, prepare_text,
)
from .engine import analyze, analyze_many, build_recommendations
from .job_provider import JobProviderError
from .jobs import JobSearch, JobSelectionExpired, public_job
from .review import apply_review, read_review
from .scoring import calculate_coverage
from .search_suggestions import suggest_search_terms

WEB = Path(__file__).with_name('web').resolve()
MAX_BASE64 = 4 * ((MAX_FILE_BYTES + 2) // 3)
MAX_BODY = MAX_BASE64 + 1024 * 1024
DOCUMENT_ROUTES = frozenset({'/api/analyze', '/api/compare', '/api/read-cv',
                             '/api/jobs/suggestions', '/api/jobs/search', '/api/jobs/match'})
MIN_COMPARE_OFFERS = 2
MAX_COMPARE_OFFERS = 5
MAX_OFFER_TITLE = 100
ASSET_PATH = re.compile(r'/assets/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\Z')
ASSET_TYPES = {'.js', '.css', '.woff', '.woff2', '.png', '.jpg', '.webp', '.svg', '.ico'}
DEMO = {
    'cv_text': (
        'CV DE DÉMONSTRATION — PROFIL FICTIF\n'
        'Étudiante en informatique, recherche un stage en analyse de données.\n\n'
        'Projets universitaires\n'
        'Nettoyage et exploration de données de mobilité avec Python 3 et pandas.\n'
        'Requêtes SQL pour contrôler les doublons et agréger les mesures par quartier.\n'
        'Suivi des versions et revue du code en équipe avec Git.\n\n'
        'Langues\nAnglais B1.'
    ),
    'offer_text': (
        'Stage — Data analyst junior\n\n'
        'Missions\nExplorer les données de mobilité et présenter les résultats.\n\n'
        'Prérequis\nPython et SQL obligatoires.\n'
        'Anglais B2 exigé pour les échanges avec l’équipe.\n\n'
        'Atouts\nGit et Power BI sont appréciés.'
    ),
}
REVIEW_DEMO = {
    'cv_text': (
        'CV DE DÉMONSTRATION — PROFIL FICTIF\n'
        'Scripts de contrôle réalisés avec Python 3.\n'
        'Je suivais les dépenses et préparais les prévisions de coûts avec le responsable financier.'
    ),
    'offer_text': (
        'Stage — Analyse et suivi financier\n\n'
        'Prérequis\nPython ou R requis.\nGestion budgétaire exigée.\n\n'
        'Atouts\nPower BI souhaité.'
    ),
}


def _input_text(value: object, label: str, max_chars: int) -> str:
    if not isinstance(value, str):
        raise DocumentError(f'Le champ « {label} » doit contenir du texte.')
    if len(value) > max_chars:
        formatted = f'{max_chars:,}'.replace(',', ' ')
        raise DocumentError(f'Le champ « {label} » dépasse la limite de {formatted} caractères.')
    result = prepare_text(value)
    if not has_text(result):
        raise DocumentError(f'Renseignez le champ « {label} » avec un texte exploitable.')
    return result


def _read_cv(payload: dict) -> tuple[str, list[str]]:
    document = payload.get('file')
    cv_text = payload.get('cv_text', '')
    if document is None:
        return _input_text(cv_text, 'CV', MAX_CV_CHARS), []

    if not isinstance(cv_text, str) or cv_text.strip():
        raise DocumentError('Choisissez une seule source pour le CV : le fichier ou le texte collé.')
    if not isinstance(document, dict):
        raise DocumentError('Le format de transfert du fichier est invalide.')
    name = document.get('name')
    encoded = document.get('content_base64')
    if not isinstance(name, str) or not 1 <= len(name) <= 255 or not isinstance(encoded, str):
        raise DocumentError('Le fichier transmis est invalide.')
    if len(encoded) > MAX_BASE64:
        raise DocumentError('Le fichier dépasse la limite de 8 Mio.')
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DocumentError('Le fichier n’a pas été transmis correctement. Sélectionnez-le de nouveau.') from exc
    return extract_cv_file(name, data)


def _comparison_payload(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.keys() - {'cv_text', 'file', 'offers'}:
        raise DocumentError('La comparaison attend un CV et une liste d’offres.')
    offers = payload.get('offers')
    if not isinstance(offers, list) or not MIN_COMPARE_OFFERS <= len(offers) <= MAX_COMPARE_OFFERS:
        raise DocumentError('Ajoutez de deux à cinq offres à comparer.')
    if isinstance(payload.get('file'), dict) and payload['file'].keys() - {'name', 'content_base64'}:
        raise DocumentError('Le format de transfert du fichier est invalide.')
    titles = []
    texts = []
    for index, offer in enumerate(offers, start=1):
        if not isinstance(offer, dict) or offer.keys() != {'title', 'text'}:
            raise DocumentError(f'L’offre {index} doit avoir un intitulé et un texte.')
        title = _input_text(offer['title'], f'Intitulé de l’offre {index}', MAX_OFFER_TITLE)
        titles.append(' '.join(title.split()))
        texts.append(_input_text(offer['text'], f'Offre {index}', MAX_OFFER_CHARS))
    cv, warnings = _read_cv(payload)
    return {'results': [{'title': title, 'analysis': result} for title, result in zip(titles, analyze_many(cv, texts))],
            'warnings': warnings}


def _cv_preview_payload(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.keys() != {'file'} or not isinstance(payload['file'], dict):
        raise DocumentError('Sélectionnez un CV PDF ou DOCX à vérifier.')
    if payload['file'].keys() != {'name', 'content_base64'}:
        raise DocumentError('Le format de transfert du fichier est invalide.')
    text, warnings = _read_cv(payload)
    return {'text': text, 'warnings': warnings}


def _job_suggestions_payload(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.keys() - {'file', 'cv_text'}:
        raise DocumentError('Les suggestions attendent uniquement un CV.')
    if isinstance(payload.get('file'), dict) and payload['file'].keys() != {'name', 'content_base64'}:
        raise DocumentError('Le format de transfert du fichier est invalide.')
    cv, warnings = _read_cv(payload)
    return {'suggestions': suggest_search_terms(cv), 'warnings': warnings}


def _job_match_payload(payload: object, jobs: JobSearch, semantic_search=None) -> dict:
    if not isinstance(payload, dict) or payload.keys() - {'cv_text', 'file', 'job_tokens'}:
        raise DocumentError('L’analyse attend un CV et une sélection d’annonces trouvées.')
    if isinstance(payload.get('file'), dict) and payload['file'].keys() - {'name', 'content_base64'}:
        raise DocumentError('Le format de transfert du fichier est invalide.')
    selected = jobs.selected_jobs(payload.get('job_tokens'))
    cv, warnings = _read_cv(payload)
    analyses = analyze_many(cv, [job['description'] for job in selected])
    if semantic_search is not None and len(analyses) == 1:
        semantic_search.enrich(cv, analyses[0])
    return {'results': [{'title': job['title'], 'analysis': analysis, 'job': public_job(job)}
                        for job, analysis in zip(selected, analyses)], 'warnings': warnings}


def _adjust_cached_analysis(analysis: dict, cv: str, excluded: list[str], review: dict) -> None:
    excluded_ids = set(excluded)
    if excluded_ids:
        all_requirements = analysis['requirements']
        analysis['requirements'] = [item for item in all_requirements if item['id'] not in excluded_ids]
        analysis['excluded_requirements'] = [item for item in all_requirements if item['id'] in excluded_ids]
        analysis.update(calculate_coverage(analysis['requirements']))
    apply_review(analysis, cv, review)
    if excluded_ids and 'review' not in analysis:
        analysis['recommendations'] = build_recommendations(analysis['requirements'])
    if 'semantic' in analysis:
        for item in (*analysis['requirements'], *analysis['excluded_requirements']):
            if 'review' in item or item['id'] in excluded_ids:
                item.pop('semantic_hint', None)
        analysis['semantic']['hints'] = sum('semantic_hint' in item for item in analysis['requirements'])


def _analysis_payload(payload: object, semantic_search=None, context_codec=None) -> dict:
    if not isinstance(payload, dict):
        raise DocumentError('L’analyse attend un objet JSON.')

    excluded = payload.get('excluded', [])
    if not isinstance(excluded, list) or len(excluded) > 500 or not all(
        isinstance(item, str) and 0 < len(item) <= 100 for item in excluded
    ):
        raise DocumentError('La liste des exigences retirées est invalide.')
    review = read_review(payload.get('review', []))

    document = payload.get('file')
    cv_text = payload.get('cv_text', '')
    offer_text = payload.get('offer_text', '')
    reuse = payload.get('reuse_analysis', False)
    if not isinstance(reuse, bool):
        raise DocumentError('La demande de réutilisation du bilan est invalide.')
    if (token := payload.get('context_token')) is not None:
        if context_codec is None:
            raise AnalysisContextExpired('Le contexte a expiré. Relancez l’analyse des documents.')
        if document is not None or cv_text or offer_text:
            raise DocumentError('Utilisez le contexte d’analyse ou fournissez de nouveaux documents.')
        cv, analysis, warnings = context_codec.decode(token)
        _adjust_cached_analysis(analysis, cv, excluded, review)
        return {'analysis': analysis, 'warnings': warnings}

    offer = _input_text(offer_text, 'Offre', MAX_OFFER_CHARS)
    cv, warnings = _read_cv(payload)

    if reuse and context_codec is not None:
        analysis = analyze(cv, offer)
        if semantic_search is not None:
            semantic_search.enrich(cv, analysis)
        semantic = analysis.get('semantic', {})
        if semantic.get('state') != 'loading':
            token = context_codec.encode(cv, analysis, warnings)
        _adjust_cached_analysis(analysis, cv, excluded, review)
        response = {'analysis': analysis, 'warnings': warnings}
        if token is not None:
            response['context_token'] = token
        return response

    analysis = analyze(cv, offer, excluded)
    apply_review(analysis, cv, review)
    if semantic_search is not None:
        semantic_search.enrich(cv, analysis)
    return {'analysis': analysis, 'warnings': warnings}


class SkillMatchServer(ThreadingHTTPServer):
    """Point d'entrée HTTP limité à l'interface de boucle locale."""

    def __init__(self, port: int = 8765, semantic_search=None, job_search=None):
        self.semantic_search = semantic_search
        self.job_search = job_search if job_search is not None else JobSearch()
        super().__init__(('127.0.0.1', port), SkillMatchHandler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(15)
        return connection, address


class SkillMatchHandler(BaseHTTPRequestHandler):
    server_version = 'SkillMatch'
    sys_version = ''

    def log_message(self, format, *args):
        # Aucune URL, donnée d’entrée ou erreur contenant le contenu n’est journalisée.
        pass

    def _allowed(self) -> bool:
        port = self.server.server_port
        host = self.headers.get('Host', '')
        origin = self.headers.get('Origin')
        if host not in (f'127.0.0.1:{port}', f'localhost:{port}') or (
            origin is not None and origin != f'http://{host}'
        ):
            self._json(HTTPStatus.FORBIDDEN, {'error': 'Accès réservé à l’interface locale.'})
            return False
        return True

    def _send(self, status: HTTPStatus, body: bytes, content_type: str, *, head_only=False):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header(
            'Content-Security-Policy',
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(body)
            except (ConnectionError, TimeoutError):
                pass

    def _json(self, status: HTTPStatus, payload: dict):
        body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self._send(status, body, 'application/json; charset=utf-8', head_only=self.command == 'HEAD')

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._allowed():
            return
        path, _, query = self.path.partition('?')
        if path == '/api/demo':
            self._json(HTTPStatus.OK, REVIEW_DEMO if query == 'scenario=verification' else DEMO)
            return
        if path == '/api/jobs/status':
            self._json(HTTPStatus.OK, self.server.job_search.status())
            return

        asset = None
        if path == '/':
            asset = WEB / 'index.html'
        elif ASSET_PATH.fullmatch(path):
            candidate = (WEB / path.removeprefix('/assets/')).resolve()
            if candidate.is_relative_to(WEB) and candidate.suffix in ASSET_TYPES:
                asset = candidate
        if asset is None or not asset.is_file():
            self._json(HTTPStatus.NOT_FOUND, {'error': 'Page introuvable.'})
            return

        content_type = mimetypes.guess_type(asset)[0] or 'application/octet-stream'
        if asset.suffix in {'.html', '.css', '.js'}:
            content_type += '; charset=utf-8'
        self._send(HTTPStatus.OK, asset.read_bytes(), content_type, head_only=self.command == 'HEAD')

    def do_POST(self):
        if not self._allowed():
            return
        if self.path not in DOCUMENT_ROUTES:
            self._json(HTTPStatus.NOT_FOUND, {'error': 'Page introuvable.'})
            return
        if self.headers.get_content_type() != 'application/json' or self.headers.get('Transfer-Encoding'):
            self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {'error': 'Cette action attend une requête JSON.'})
            return
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,12}', lengths[0]):
            self._json(HTTPStatus.LENGTH_REQUIRED, {'error': 'La taille de la requête est invalide.'})
            return
        length = int(lengths[0])
        if length > MAX_BODY:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {'error': 'La requête est trop volumineuse.'})
            return

        try:
            body = self.rfile.read(length)
            if len(body) != length:
                raise DocumentError('La requête est incomplète.')
            payload = json.loads(body.decode('utf-8'))
            if self.path == '/api/read-cv':
                result = _cv_preview_payload(payload)
            elif self.path == '/api/jobs/suggestions':
                result = _job_suggestions_payload(payload)
            elif self.path == '/api/jobs/search':
                result = self.server.job_search.search(payload)
            elif self.path == '/api/jobs/match':
                result = _job_match_payload(payload, self.server.job_search, self.server.semantic_search)
            elif self.path == '/api/compare':
                result = _comparison_payload(payload)
            else:
                result = _analysis_payload(payload, self.server.semantic_search)
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            self._json(HTTPStatus.BAD_REQUEST, {'error': 'La requête JSON est illisible.'})
        except TimeoutError:
            self._json(HTTPStatus.REQUEST_TIMEOUT, {'error': 'Le délai de transmission est dépassé.'})
        except JobProviderError as exc:
            self._json(HTTPStatus(exc.status), {'error': str(exc)})
        except (AnalysisContextExpired, JobSelectionExpired) as exc:
            self._json(HTTPStatus.GONE, {'error': str(exc)})
        except DocumentError as exc:
            self._json(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
        except Exception:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'L’analyse a échoué. Relancez-la après avoir vérifié les textes.'})
        else:
            self._json(HTTPStatus.OK, result)


def silence_pdf_diagnostics():
    """Évite la sortie de fragments provenant d'un PDF invalide."""
    logger = logging.getLogger('pypdf')
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    logger.propagate = False
