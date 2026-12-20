"""Interface HTTP FastAPI locale, construite autour du moteur d’analyse partagé."""

import json
import mimetypes
import re
from html import escape
from ipaddress import ip_address
from time import monotonic
from typing import Annotated, Literal

from anyio import fail_after
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__
from .analysis_context import MAX_CONTEXT_TOKEN, AnalysisContextCodec, AnalysisContextExpired
from .documents import MAX_CV_CHARS, MAX_OFFER_CHARS, DocumentError
from .job_provider import JobProviderError
from .jobs import MAX_JOB_LOCATION, MAX_JOB_MATCHES, MAX_JOB_QUERY, MAX_JOB_TOKEN, JobSearch, JobSelectionExpired
from .review import MAX_EXCERPT_CHARS, MAX_REVIEW_ITEMS
from .server import (
    ASSET_PATH,
    ASSET_TYPES,
    DEMO,
    DOCUMENT_ROUTES,
    MAX_BASE64,
    MAX_BODY,
    MAX_COMPARE_OFFERS,
    MAX_OFFER_TITLE,
    MIN_COMPARE_OFFERS,
    REVIEW_DEMO,
    WEB,
    _analysis_payload,
    _comparison_payload,
    _cv_preview_payload,
    _job_match_payload,
    _job_suggestions_payload,
    silence_pdf_diagnostics,
)


_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": _CSP,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
_MESSAGES = {
    400: "La requête JSON est illisible.",
    403: "Accès réservé à l’interface locale.",
    404: "Page introuvable.",
    405: "Méthode HTTP non autorisée.",
    408: "Le délai de transmission est dépassé.",
    410: "Le contexte d’analyse a expiré. Relancez l’analyse des documents.",
    411: "La taille de la requête est invalide.",
    413: "La requête est trop volumineuse.",
    415: "Cette action attend une requête JSON.",
    500: "L’analyse a échoué. Relancez-la après avoir vérifié les textes.",
}
_LENGTH = re.compile(r"[0-9]{1,12}\Z")
_BODY_TIMEOUT = 15
_BODY_MISMATCH = "La taille du corps reçu ne correspond pas à la taille déclarée."

Status = Literal["matched", "uncertain", "missing"]
Priority = Literal["required", "standard", "preferred"]
Identifier = Annotated[str, Field(min_length=1, max_length=100)]
Percentage = Annotated[int, Field(ge=0, le=100)]
Nonnegative = Annotated[int, Field(ge=0)]
ContextToken = Annotated[str, Field(max_length=MAX_CONTEXT_TOKEN)]


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True)


class CvFile(_StrictModel):
    name: Annotated[str, Field(min_length=1, max_length=255, description="Nom du fichier PDF ou DOCX.")]
    content_base64: Annotated[str, Field(max_length=MAX_BASE64, json_schema_extra={"contentEncoding": "base64"})]


class ReviewInput(_StrictModel):
    id: Identifier
    status: Status
    excerpt: Annotated[str, Field(max_length=MAX_EXCERPT_CHARS)] | None = Field(
        default=None, description="Extrait exact du CV requis si le statut est matched."
    )


class AnalyzeRequest(_StrictModel):
    offer_text: Annotated[str, Field(
        max_length=MAX_OFFER_CHARS, description="Texte de l’offre en français, requis pour l’analyse initiale.",
    )] = ""
    cv_text: Annotated[str, Field(max_length=MAX_CV_CHARS, description="Texte du CV, en l’absence de fichier.")] = ""
    file: CvFile | None = None
    excluded: list[Identifier] = Field(default_factory=list, max_length=500)
    review: list[ReviewInput] = Field(default_factory=list, max_length=MAX_REVIEW_ITEMS)
    reuse_analysis: bool = Field(default=False, description="Demande un contexte chiffré pour les recalculs.")
    context_token: ContextToken | None = Field(
        default=None, description="Contexte chiffré reçu lors d’une analyse précédente.",
    )


class ComparisonOffer(_StrictModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    title: Annotated[str, Field(min_length=1, max_length=MAX_OFFER_TITLE)]
    text: Annotated[str, Field(min_length=1, max_length=MAX_OFFER_CHARS)]


class ComparisonFile(CvFile):
    model_config = ConfigDict(strict=True, extra="forbid")


class CvPreviewRequest(_StrictModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    file: ComparisonFile


class CompareRequest(_StrictModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    cv_text: Annotated[str, Field(max_length=MAX_CV_CHARS)] = ""
    file: ComparisonFile | None = None
    offers: Annotated[list[ComparisonOffer], Field(min_length=MIN_COMPARE_OFFERS, max_length=MAX_COMPARE_OFFERS)]


class JobSearchRequest(_StrictModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    query: Annotated[str, Field(min_length=2, max_length=MAX_JOB_QUERY)]
    location: Annotated[str, Field(min_length=2, max_length=MAX_JOB_LOCATION)]


class JobSuggestionsRequest(_StrictModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    cv_text: Annotated[str, Field(max_length=MAX_CV_CHARS)] = ""
    file: ComparisonFile | None = None


class JobSuggestionsResponse(_StrictModel):
    suggestions: Annotated[list[str], Field(max_length=5)]
    warnings: list[str]


class JobMatchRequest(JobSuggestionsRequest):
    job_tokens: Annotated[list[Annotated[str, Field(max_length=MAX_JOB_TOKEN)]],
                          Field(min_length=1, max_length=MAX_JOB_MATCHES)]


class DemoResponse(_StrictModel):
    cv_text: str
    offer_text: str


class ApiError(_StrictModel):
    error: str


class Evidence(_StrictModel):
    term: str
    excerpt: str
    method: Literal["literal", "paraphrase", "spelling"]


class SemanticHint(_StrictModel):
    excerpt: str
    method: Literal["minilm"]


class AppliedReview(_StrictModel):
    status: Status
    excerpt: str | None
    automatic_status: Status


class Requirement(_StrictModel):
    id: str
    name: str
    category: str
    priority: Priority
    weight: Literal[1, 2, 3]
    status: Status
    offer_evidence: Evidence
    cv_evidence: Evidence | None
    reason: str
    alternatives: list["Requirement"] | None = None
    review: AppliedReview | None = None
    semantic_hint: SemanticHint | None = None


class CvSkill(_StrictModel):
    id: str
    name: str
    category: str
    evidence: Evidence
    status: Literal["mentioned", "uncertain"]


class OfferSection(_StrictModel):
    kind: Literal["missions", "required", "preferred", "other"]
    title: str
    text: str


class Recommendation(_StrictModel):
    id: str
    title: str
    text: str
    priority: Priority
    status: Status


class ReviewSummary(_StrictModel):
    applied_count: Nonnegative
    automatic_score: Percentage | None


class SemanticSummary(_StrictModel):
    state: Literal["loading", "ready", "unavailable"]
    hints: Nonnegative


class AnalysisResult(_StrictModel):
    score: Percentage | None
    earned_weight: Nonnegative
    total_weight: Nonnegative
    requirements: list[Requirement]
    excluded_requirements: list[Requirement]
    cv_skills: list[CvSkill]
    recommendations: list[Recommendation]
    sections: list[OfferSection]
    review: ReviewSummary | None = None
    semantic: SemanticSummary | None = None


class AnalyzeResponse(_StrictModel):
    analysis: AnalysisResult
    warnings: list[str]
    context_token: ContextToken | None = None


class CvPreviewResponse(_StrictModel):
    text: str
    warnings: list[str]


class ComparedOffer(_StrictModel):
    title: str
    analysis: AnalysisResult


class CompareResponse(_StrictModel):
    results: list[ComparedOffer]
    warnings: list[str]


class JobSourceStatus(_StrictModel):
    configured: bool
    provider: str


class JobItem(_StrictModel):
    id: str
    title: str
    company: str | None
    location: str | None
    source: str | None
    posted: str | None
    apply_url: str | None
    description_available: bool


class JobSearchItem(JobItem):
    token: str | None


class JobSourceCoverage(_StrictModel):
    responded: Nonnegative
    total: Annotated[int, Field(ge=1)]


class JobSearchResponse(JobSourceStatus):
    jobs: list[JobSearchItem]
    retrieved_at: str
    source_coverage: JobSourceCoverage | None = None


class MatchedJob(ComparedOffer):
    job: JobItem


class JobMatchResponse(_StrictModel):
    results: list[MatchedJob]
    warnings: list[str]


_ANALYZE_RESPONSE_ADAPTER = TypeAdapter(AnalyzeResponse)
_COMPARE_RESPONSE_ADAPTER = TypeAdapter(CompareResponse)


def _error(status: int, message: str | None = None, headers=None) -> JSONResponse:
    return JSONResponse(
        {"error": message or _MESSAGES.get(status, "La requête a échoué.")},
        status_code=status,
        headers=headers,
    )


def _from_loopback(scope: Scope, headers: Headers) -> bool:
    client = scope.get("client")
    if not client:
        return False
    try:
        if not ip_address(client[0]).is_loopback:
            return False
    except ValueError:
        return False
    server = scope.get("server")
    port = (server[1] if server else None) or 80
    hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
    if port == 80:
        hosts.extend(("127.0.0.1", "localhost"))
    host = headers.getlist("host")
    origin = headers.getlist("origin")
    return len(host) == 1 and host[0] in hosts and (not origin or origin == [f"http://{host[0]}"])


class _LocalHttpPolicy:
    """Contrôle l’accès et la taille avant la lecture du corps par FastAPI."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def secure_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                for key, value in _HEADERS.items():
                    response_headers[key] = value
            await send(message)

        headers = Headers(scope=scope)
        if not _from_loopback(scope, headers):
            await _error(403)(scope, receive, secure_send)
            return
        path = scope["path"]
        root_path = scope.get("root_path", "")
        if root_path and path.startswith(f"{root_path}/"):
            path = path[len(root_path):]
        if scope["method"] != "POST" or path not in DOCUMENT_ROUTES:
            await self.app(scope, receive, secure_send)
            return

        content_type = headers.getlist("content-type")
        if (
            len(content_type) != 1
            or content_type[0].partition(";")[0].strip().lower() != "application/json"
            or "transfer-encoding" in headers
        ):
            await _error(415)(scope, receive, secure_send)
            return
        lengths = headers.getlist("content-length")
        if len(lengths) != 1 or not _LENGTH.fullmatch(lengths[0]):
            await _error(411)(scope, receive, secure_send)
            return
        length = int(lengths[0])
        if length > MAX_BODY:
            await _error(413)(scope, receive, secure_send)
            return

        deadline = monotonic() + _BODY_TIMEOUT
        received = 0

        async def bounded_receive() -> Message:
            nonlocal received
            try:
                with fail_after(max(0.0, deadline - monotonic())):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(408) from None
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_BODY:
                    raise HTTPException(413)
                if received > length or (not message.get("more_body") and received != length):
                    raise HTTPException(400, _BODY_MISMATCH)
            return message

        await self.app(scope, bounded_receive, secure_send)


def _asset(filename: str) -> FileResponse | JSONResponse:
    if not ASSET_PATH.fullmatch(f"/assets/{filename}"):
        return _error(404)
    candidate = (WEB / filename).resolve()
    if not candidate.is_relative_to(WEB) or candidate.suffix not in ASSET_TYPES or not candidate.is_file():
        return _error(404)
    content_type = {".css": "text/css", ".js": "text/javascript"}.get(candidate.suffix)
    return FileResponse(candidate, media_type=content_type or mimetypes.guess_type(candidate.name)[0])


_DOCS_SCRIPT = """
"use strict";
const form = document.getElementById("api-example");
const submit = document.getElementById("api-submit");
const output = document.getElementById("api-output");
const status = document.getElementById("api-status");
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  let body;
  try {
    body = JSON.stringify(JSON.parse(document.getElementById("api-request").value));
  } catch {
    status.textContent = "Vérifiez la syntaxe JSON de la requête.";
    output.textContent = "";
    return;
  }
  submit.disabled = true;
  status.textContent = "Analyse en cours…";
  output.textContent = "";
  try {
    const response = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      cache: "no-store",
    });
    const result = await response.json();
    status.textContent = "Réponse HTTP " + response.status;
    output.textContent = JSON.stringify(result, null, 2);
  } catch {
    status.textContent = "Le serveur local n’a pas fourni de réponse exploitable.";
  } finally {
    submit.disabled = false;
  }
});
"""


def _docs() -> str:
    example = escape(json.dumps(DEMO, ensure_ascii=False, indent=2))
    return f"""<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Documentation de l’API · SkillMatch IA</title>
  <link rel="stylesheet" href="/assets/styles.css">
  <script src="/api/docs.js" defer></script>
</head>
<body>
<main class="shell" id="main">
  <header>
    <p><a href="/">Retour à SkillMatch IA</a></p>
    <h1>API SkillMatch IA</h1>
    <p>API locale de comparaison de CV et d’offres. Les requêtes et les réponses utilisent JSON.</p>
  </header>
  <section class="result-section" aria-labelledby="routes-title">
    <h2 id="routes-title">Routes</h2>
    <ul>
      <li><a href="/api/openapi.json"><code>GET /api/openapi.json</code></a> — schéma OpenAPI et types de données.</li>
      <li><code>GET /api/jobs/status</code> — fournisseur d’annonces configuré.</li>
      <li><code>POST /api/jobs/suggestions</code> — mots-clés proposés localement à partir du CV.</li>
      <li><code>POST /api/jobs/search</code> — recherche en ligne par mots-clés et localisation.</li>
      <li><code>POST /api/jobs/match</code> — comparaison locale du CV avec les annonces sélectionnées.</li>
      <li><a href="/api/demo"><code>GET /api/demo</code></a> — exemple fictif de candidature.</li>
      <li><a href="/api/demo?scenario=verification"><code>GET /api/demo?scenario=verification</code></a> — exemple avec une exigence alternative.</li>
      <li><code>POST /api/analyze</code> — analyse du CV et de l’offre.</li>
      <li><code>POST /api/compare</code> — comparaison du même CV avec deux à cinq offres.</li>
      <li><code>POST /api/read-cv</code> — aperçu du texte extrait d’un CV PDF ou DOCX.</li>
    </ul>
    <p>Pour analyser un document, transmettez un seul CV, dans <code>cv_text</code> ou dans <code>file</code>.
    Un fichier PDF ou DOCX est transmis en Base64 et limité à 8 Mio avant encodage.
    Les champs <code>excluded</code> et <code>review</code> sont facultatifs.</p>
    <p>Demandez <code>reuse_analysis: true</code> pour recevoir un contexte chiffré, valable 30 minutes sur l’instance active.
    Pour un recalcul, renvoyez le <code>context_token</code> reçu avec vos exclusions ou corrections.</p>
  </section>
  <section class="result-section" aria-labelledby="try-title">
    <h2 id="try-title">Essayer une analyse</h2>
    <form id="api-example" autocomplete="off">
      <label for="api-request">Requête JSON</label>
      <textarea id="api-request" rows="12" spellcheck="false">{example}</textarea>
      <p><button id="api-submit" class="button button-primary" type="submit">Analyser l’exemple</button></p>
    </form>
    <p id="api-status" role="status"></p>
    <div class="evidence section-text" id="api-output" aria-label="Réponse JSON"></div>
  </section>
</main>
</body>
</html>"""


def create_app(semantic_search=None, job_search=None) -> FastAPI:
    """Crée une application ASGI sans stockage ni journalisation des documents."""
    silence_pdf_diagnostics()
    context_codec = AnalysisContextCodec()
    jobs = job_search if job_search is not None else JobSearch()
    app = FastAPI(
        title="SkillMatch IA",
        version=__version__,
        description="Analyse locale et explicable de la couverture des exigences d’une offre par un CV.",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        redirect_slashes=False,
    )
    app.add_middleware(_LocalHttpPolicy)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
        issue = exc.errors()[0]
        if issue["type"] == "json_invalid":
            return _error(400)
        loc = issue["loc"]
        field = loc[1] if len(loc) > 1 else None
        if issue["type"] == "string_too_long":
            if field == "context_token":
                return _error(410)
            if field == "file" and loc[-1] == "content_base64":
                return _error(400, "Le fichier dépasse la limite de 8 Mio.")
            limit = {"cv_text": ("CV", MAX_CV_CHARS), "offer_text": ("Offre", MAX_OFFER_CHARS)}.get(field)
            if limit:
                label, maximum = limit
                count = f"{maximum:,}".replace(",", " ")
                return _error(400, f"Le champ « {label} » dépasse la limite de {count} caractères.")
        message = {
            "cv_text": "Le champ « CV » doit contenir du texte.",
            "offer_text": "Renseignez le champ « Offre » avec un texte exploitable.",
            "file": "Le fichier transmis est invalide.",
            "excluded": "La liste des exigences retirées est invalide.",
            "review": "Une correction est invalide.",
            "reuse_analysis": "La demande de réutilisation doit être un booléen.",
            "context_token": "Le format du contexte d’analyse est invalide.",
            "offers": "Ajoutez de deux à cinq offres, chacune avec un intitulé de 100 caractères maximum et un texte de 30 000 caractères maximum.",
            "query": "Indiquez un poste recherché de 2 à 120 caractères.",
            "location": "Indiquez une localisation de 2 à 100 caractères.",
            "job_tokens": "Sélectionnez de une à cinq annonces à comparer.",
        }.get(field, "L’analyse attend un objet JSON.")
        return _error(400, message)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Les messages de routage et d’analyse restent indépendants des contenus reçus.
        detail = exc.detail if exc.detail == _BODY_MISMATCH else None
        return _error(exc.status_code, detail, exc.headers)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB / "index.html", media_type="text/html")

    @app.api_route("/assets/{filename:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def static_file(filename: str):
        return _asset(filename)

    @app.get("/api/docs", include_in_schema=False, response_class=HTMLResponse)
    def documentation() -> str:
        return _docs()

    @app.get("/api/docs.js", include_in_schema=False)
    def documentation_script() -> Response:
        return Response(_DOCS_SCRIPT, media_type="text/javascript")

    @app.head("/api/demo", include_in_schema=False)
    @app.get(
        "/api/demo", response_model=DemoResponse, summary="Charger une candidature de démonstration",
        responses={403: {"model": ApiError, "description": _MESSAGES[403]}},
    )
    def demo(scenario: Annotated[str | None, Query(description="Utilisez « verification » pour tester la correction.")] = None):
        return REVIEW_DEMO if scenario == "verification" else DEMO

    @app.post(
        "/api/analyze",
        response_model=AnalyzeResponse,
        summary="Comparer un CV et une offre",
        responses={
            **{code: {"model": ApiError, "description": _MESSAGES[code]} for code in (400, 403, 408, 410, 411, 413, 415, 500)},
            "4XX": {"model": ApiError, "description": "Requête refusée."},
        },
    )
    def analyze_request(payload: AnalyzeRequest) -> Response:
        # L’analyse, la validation et l’encodage partagent le même thread du pool FastAPI.
        try:
            result = _analysis_payload(payload.model_dump(exclude_unset=True), semantic_search, context_codec)
            if result.get("context_token") is None:
                result.pop("context_token", None)
            validated = AnalyzeResponse.model_validate(result)
            body = _ANALYZE_RESPONSE_ADAPTER.dump_json(validated, exclude_unset=True)
            return Response(body, media_type="application/json")
        except AnalysisContextExpired as exc:
            return _error(410, str(exc))
        except DocumentError as exc:
            return _error(400, str(exc))
        except Exception:
            return _error(500)

    @app.post(
        "/api/compare",
        response_model=CompareResponse,
        summary="Comparer deux à cinq offres avec un même CV",
        responses={code: {"model": ApiError, "description": _MESSAGES[code]}
                   for code in (400, 403, 408, 411, 413, 415, 500)},
    )
    def compare_request(payload: CompareRequest) -> Response:
        try:
            result = _comparison_payload(payload.model_dump(exclude_unset=True))
            validated = CompareResponse.model_validate(result)
            body = _COMPARE_RESPONSE_ADAPTER.dump_json(validated, exclude_unset=True)
            return Response(body, media_type="application/json")
        except DocumentError as exc:
            return _error(400, str(exc))
        except Exception:
            return _error(500)

    @app.post(
        "/api/read-cv",
        response_model=CvPreviewResponse,
        summary="Vérifier le texte extrait du CV",
        responses={code: {"model": ApiError, "description": _MESSAGES[code]}
                   for code in (400, 403, 408, 411, 413, 415, 500)},
    )
    def preview_cv(payload: CvPreviewRequest):
        try:
            return _cv_preview_payload(payload.model_dump())
        except DocumentError as exc:
            return _error(400, str(exc))
        except Exception:
            return _error(500)

    @app.get('/api/jobs/status', response_model=JobSourceStatus, summary='Source des annonces en ligne')
    def job_source_status():
        return jobs.status()

    @app.post('/api/jobs/suggestions', response_model=JobSuggestionsResponse, summary='Proposer des mots-clés depuis le CV',
              responses={code: {'model': ApiError} for code in (400, 403, 408, 411, 413, 415, 500)})
    def suggest_jobs(payload: JobSuggestionsRequest):
        try:
            return _job_suggestions_payload(payload.model_dump(exclude_unset=True))
        except DocumentError as exc:
            return _error(400, str(exc))
        except Exception:
            return _error(500)

    @app.post('/api/jobs/search', response_model=JobSearchResponse, response_model_exclude_unset=True,
              summary='Rechercher des annonces publiées',
              responses={code: {'model': ApiError} for code in (400, 429, 502, 503, 504)})
    def search_jobs(payload: JobSearchRequest):
        try:
            return jobs.search(payload.model_dump())
        except JobProviderError as exc:
            return _error(exc.status, str(exc))
        except DocumentError as exc:
            return _error(400, str(exc))
        except Exception:
            return _error(500)

    @app.post('/api/jobs/match', response_model=JobMatchResponse, response_model_exclude_unset=True,
              summary='Comparer le CV aux annonces sélectionnées',
              responses={code: {'model': ApiError} for code in (400, 410, 413, 500)})
    def match_jobs(payload: JobMatchRequest):
        try:
            return _job_match_payload(payload.model_dump(exclude_unset=True), jobs, semantic_search)
        except JobSelectionExpired as exc:
            return _error(410, str(exc))
        except DocumentError as exc:
            return _error(400, str(exc))
        except Exception:
            return _error(500)

    return app
