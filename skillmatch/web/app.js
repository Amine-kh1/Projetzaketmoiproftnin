"use strict";

const MAX_FILE_SIZE = 8 * 1024 * 1024;
const MAX_CV_LENGTH = 40000;
const MAX_SELECTED_JOBS = 5;
const numberFormat = new Intl.NumberFormat("fr-FR");

const STATUSES = {
  matched: "Retrouvées",
  uncertain: "À confirmer",
  missing: "Non retrouvées",
};
const REQUIREMENT_STATUSES = {
  matched: "Retrouvée",
  uncertain: "À confirmer",
  missing: "Non retrouvée",
};
const PRIORITIES = {
  required: "Obligatoire",
  standard: "Standard",
  preferred: "Souhaitée",
};
const SECTION_NAMES = {
  missions: "Missions",
  required: "Prérequis",
  preferred: "Compétences souhaitées",
  other: "Autres informations",
};
const CATEGORY_NAMES = {
  technical: "Technique",
  tool: "Outil",
  tools: "Outils",
  language: "Langue",
  soft: "Compétence transversale",
  method: "Méthode",
  degree: "Diplôme",
  certification: "Certification",
  experience: "Expérience",
};


const byId = (id) => document.getElementById(id);
const ui = Object.fromEntries([
  "reset-button", "documents-step", "results-step", "documents-panel", "results-panel",
  "analyze-button", "analyze-label", "mode-file", "mode-text", "file-mode", "text-mode",
  "cv-file", "dropzone", "drop-title", "drop-text", "file-help", "file-actions",
  "clear-file", "preview-cv", "cv-preview", "preview-status", "preview-error", "preview-warnings",
  "preview-label", "preview-text", "edit-extracted-cv", "cv-text", "cv-count", "form-error",
  "result-error", "results-title", "analysis-context", "result-job-link", "edits-notice",
  "result-content", "result-warnings", "export-button", "batch-actions", "back-comparison",
  "comparison-overview", "live-status", "jobs-form", "jobs-query", "jobs-location", "jobs-search",
  "jobs-search-label", "jobs-provider", "jobs-error", "jobs-panel", "jobs-title", "jobs-summary",
  "jobs-selected", "jobs-guidance", "jobs-list",
  "suggest-jobs", "suggestion-status", "suggestion-list", "suggestion-error", "suggestion-warnings",
].map((id) => [id.replace(/-([a-z])/g, (_, char) => char.toUpperCase()), byId(id)]));

const state = {
  mode: "file",
  file: null,
  pending: null,
  previewRequest: null,
  suggestionRequest: null,
  providerRequest: null,
  providerStatus: "loading",
  provider: "",
  search: null,
  selectedJobs: new Set(),
  batch: null,
  selectedResult: null,
  filter: "all",
  edits: false,
};

const characters = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

function html(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => characters[character]);
}

function announce(message) {
  ui.liveStatus.textContent = message;
}

function showMessage(element, message = "") {
  element.hidden = !message;
  element.textContent = message;
}

function showFormError(message = "", field = null) {
  for (const input of [ui.cvText, ui.dropzone]) {
    input.removeAttribute("aria-invalid");
    input.removeAttribute("aria-errormessage");
  }
  showMessage(ui.formError, message);
  if (field) {
    field.setAttribute("aria-invalid", "true");
    field.setAttribute("aria-errormessage", "form-error");
    field.focus();
  }
}

function inputChanged() {
  state.edits = Boolean(state.batch);
  showFormError();
  ui.cvCount.textContent = `${numberFormat.format(ui.cvText.value.length)} / 40 000 caractères`;
  updateControls();
}

function updateControls() {
  const busy = Boolean(state.pending);
  const matching = state.pending?.kind === "match";
  const searching = state.pending?.kind === "search";
  const suggesting = Boolean(state.suggestionRequest);
  const selection = state.selectedJobs.size;
  for (const element of [
    ui.modeFile, ui.modeText, ui.dropzone, ui.clearFile, ui.previewCv, ui.editExtractedCv, ui.cvText,
    ui.jobsQuery, ui.jobsLocation, ui.documentsStep, ui.exportButton, ui.backComparison,
    ...ui.comparisonOverview.querySelectorAll("button"),
    ...ui.suggestionList.querySelectorAll("button"),
  ]) {
    element.disabled = busy;
  }
  ui.jobsForm.setAttribute("aria-busy", String(searching));
  ui.suggestJobs.disabled = busy || suggesting || !(state.mode === "file" ? state.file : ui.cvText.value.trim());
  ui.suggestJobs.setAttribute("aria-busy", String(suggesting));
  ui.documentsPanel.setAttribute("aria-busy", String(matching));
  ui.resetButton.disabled = !(busy || state.file || ui.cvText.value || ui.jobsQuery.value.trim() ||
    ui.jobsLocation.value !== ui.jobsLocation.defaultValue || state.search || state.batch);
  ui.resultsStep.disabled = busy || !state.batch;
  ui.jobsSearch.disabled = busy || state.providerStatus === "loading" || state.providerStatus === "unconfigured";
  ui.jobsSearchLabel.textContent = searching ? "Recherche en cours…" : "Rechercher les offres";
  ui.analyzeButton.disabled = busy || !selection;
  ui.analyzeLabel.textContent = matching ? "Analyse en cours…" : selection === 1 ? "Analyser l’offre sélectionnée"
    : selection > 1 ? `Analyser les ${selection} offres sélectionnées` : "Analyser les offres sélectionnées";
  ui.editsNotice.hidden = !state.edits;
  ui.jobsSelected.textContent = selection === 1 ? "1 / 5 sélectionnée" : `${selection} / 5 sélectionnées`;
  for (const checkbox of ui.jobsList.querySelectorAll("[data-job-index]")) {
    checkbox.disabled = busy || (!checkbox.checked && selection >= MAX_SELECTED_JOBS);
  }
}

function setMode(mode) {
  if (mode !== state.mode) {
    clearSuggestions();
  }
  if (mode !== "file") {
    hidePreview();
  }
  state.mode = mode;
  ui.fileMode.hidden = mode !== "file";
  ui.textMode.hidden = mode !== "text";
  ui.modeFile.setAttribute("aria-pressed", String(mode === "file"));
  ui.modeText.setAttribute("aria-pressed", String(mode === "text"));
}

function showView(view, moveFocus = false) {
  ui.documentsPanel.hidden = view !== "documents";
  ui.resultsPanel.hidden = view !== "results";
  for (const [target, button] of [["documents", ui.documentsStep], ["results", ui.resultsStep]]) {
    const active = target === view;
    button.classList.toggle("active", active);
    if (active) {
      button.setAttribute("aria-current", "step");
    } else {
      button.removeAttribute("aria-current");
    }
  }
  if (moveFocus) {
    const focusTarget = view === "results" ? ui.resultsTitle : ui.documentsStep;
    focusTarget.focus();
  }
}

function displayFile(file) {
  clearSuggestions();
  clearPreview();
  state.file = file;
  if (!file) {
    ui.cvFile.value = "";
  }
  ui.dropzone.classList.remove("dragging");
  ui.dropzone.classList.toggle("has-file", Boolean(file));
  ui.dropTitle.textContent = file ? file.name : "Glissez votre CV ici";
  if (file) {
    ui.dropText.textContent = "Choisir un autre fichier";
    ui.fileHelp.textContent = `${numberFormat.format(Math.max(1, Math.ceil(file.size / 1024)))} Ko`;
  } else {
    const link = document.createElement("span");
    link.className = "drop-link";
    link.textContent = "choisissez un fichier";
    ui.dropText.replaceChildren("ou ", link);
    ui.fileHelp.textContent = "PDF ou DOCX · 8 Mio maximum";
  }
  ui.fileActions.hidden = !file;
}

function chooseFile(files) {
  if (!files.length || state.pending) {
    return;
  }
  const [file] = files;
  let error = "";
  if (files.length > 1) {
    error = "Importez un seul CV à la fois.";
  } else if (!/\.(pdf|docx)$/i.test(file.name)) {
    error = "Choisissez un fichier PDF ou DOCX.";
  } else if (file.size > MAX_FILE_SIZE) {
    error = "Le fichier dépasse 8 Mio. Choisissez un fichier plus léger ou collez le texte.";
  } else if (!file.size) {
    error = "Le fichier est vide. Choisissez un autre fichier ou collez le texte.";
  }
  displayFile(error ? null : file);
  inputChanged();
  if (error) {
    showFormError(error, ui.dropzone);
  } else {
    announce(`Fichier sélectionné. ${file.name}.`);
  }
}

function beginRequest(kind) {
  const request = { kind, controller: new AbortController() };
  state.pending = request;
  updateControls();
  return request;
}

function finishRequest(request) {
  if (state.pending === request) {
    state.pending = null;
    updateControls();
  }
}

async function fetchJSON(path, signal, body) {
  const options = { signal, cache: "no-store", headers: { Accept: "application/json" } };
  if (body) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  let data;
  try {
    data = await response.json();
  } catch (error) {
    if (error.name === "AbortError") {
      throw error;
    }
    throw new Error("Le serveur a renvoyé une réponse illisible. Réessayez.");
  }
  if (!response.ok) {
    const error = new Error(data?.error || "Le serveur n’a pas pu traiter la demande. Réessayez.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function readFile(file, signal) {
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    const abort = () => reader.abort();
    signal.addEventListener("abort", abort, { once: true });
    reader.addEventListener("loadend", () => signal.removeEventListener("abort", abort), { once: true });
    reader.addEventListener("error", () => reject(new Error("Le fichier sélectionné est illisible.")), { once: true });
    reader.addEventListener("abort", () => reject(new DOMException("Lecture interrompue", "AbortError")), { once: true });
    reader.addEventListener("load", () => resolve({
      name: file.name,
      content_base64: reader.result.slice(reader.result.indexOf(",") + 1),
    }), { once: true });
    reader.readAsDataURL(file);
  });
}

function errorMessage(error) {
  return error instanceof TypeError ? "Le serveur local est inaccessible. Vérifiez qu’il est lancé, puis réessayez." : error.message;
}

function setPreviewOpen(open) {
  ui.cvPreview.hidden = !open;
  ui.previewCv.setAttribute("aria-expanded", String(open));
  ui.previewCv.textContent = open ? "Masquer le texte extrait" : "Vérifier le texte extrait";
}

function hidePreview() {
  state.previewRequest?.abort();
  state.previewRequest = null;
  setPreviewOpen(false);
  ui.cvPreview.removeAttribute("aria-busy");
  ui.previewStatus.textContent = "";
}

function clearPreview() {
  hidePreview();
  showMessage(ui.previewError);
  ui.previewWarnings.replaceChildren();
  ui.previewText.value = "";
  ui.previewText.hidden = true;
  ui.previewLabel.hidden = true;
  ui.editExtractedCv.hidden = true;
}

async function togglePreview() {
  if (!ui.cvPreview.hidden) {
    hidePreview();
    return;
  }
  if (!state.file || state.pending) {
    return;
  }
  setPreviewOpen(true);
  if (ui.previewText.value) {
    return;
  }
  showMessage(ui.previewError);
  ui.editExtractedCv.hidden = true;
  const selectedFile = state.file;
  const controller = new AbortController();
  state.previewRequest = controller;
  ui.cvPreview.setAttribute("aria-busy", "true");
  ui.previewStatus.textContent = "Lecture du CV en cours…";
  try {
    const file = await readFile(selectedFile, controller.signal);
    const preview = await fetchJSON("/api/read-cv", controller.signal, { file });
    if (state.previewRequest !== controller || state.file !== selectedFile || state.mode !== "file") {
      return;
    }
    if (typeof preview?.text !== "string" || !preview.text.trim() || !Array.isArray(preview.warnings)) {
      throw new Error("Le texte extrait est indisponible. Vous pouvez coller le texte du CV.");
    }
    ui.previewText.value = preview.text;
    ui.previewLabel.hidden = false;
    ui.previewText.hidden = false;
    ui.previewWarnings.innerHTML = warningMarkup(preview.warnings);
    ui.editExtractedCv.textContent = "Modifier ce texte";
    ui.editExtractedCv.hidden = false;
    ui.previewStatus.textContent = "Texte extrait disponible.";
  } catch (error) {
    if (state.previewRequest === controller) {
      showMessage(ui.previewError, error.status === 404
        ? "La prévisualisation est indisponible sur ce serveur. Vous pouvez coller le texte du CV."
        : errorMessage(error));
      ui.editExtractedCv.textContent = "Coller le texte du CV";
      ui.editExtractedCv.hidden = false;
      ui.previewStatus.textContent = "";
    }
  } finally {
    if (state.previewRequest === controller) {
      state.previewRequest = null;
      ui.cvPreview.removeAttribute("aria-busy");
    }
  }
}

function editExtractedCv() {
  if (ui.previewText.value) {
    ui.cvText.value = ui.previewText.value;
  }
  setMode("text");
  inputChanged();
  ui.cvText.focus();
}

function cvInput() {
  if (state.mode === "file" && !state.file) {
    showFormError("Importez un CV ou utilisez l’onglet « Coller le texte ».", ui.dropzone);
    return null;
  }
  const cv = state.mode === "text" ? ui.cvText.value.trim() : "";
  if (state.mode === "text" && (!cv || cv.length > MAX_CV_LENGTH)) {
    showFormError("Collez le texte du CV, dans la limite de 40 000 caractères.", ui.cvText);
    return null;
  }
  return { cv_text: cv };
}

function clearSuggestions() {
  state.suggestionRequest?.abort();
  state.suggestionRequest = null;
  ui.suggestionList.replaceChildren();
  ui.suggestionWarnings.replaceChildren();
  ui.suggestionStatus.textContent = "";
  showMessage(ui.suggestionError);
}

async function suggestJobs() {
  if (ui.suggestJobs.disabled) {
    return;
  }
  showFormError();
  const input = cvInput();
  if (!input) {
    return;
  }
  clearSuggestions();
  const controller = new AbortController();
  state.suggestionRequest = controller;
  ui.suggestionStatus.textContent = "Lecture du CV sur cet ordinateur…";
  updateControls();
  try {
    const body = state.mode === "file" ? { file: await readFile(state.file, controller.signal) } : input;
    const data = await fetchJSON("/api/jobs/suggestions", controller.signal, body);
    if (state.suggestionRequest !== controller) {
      return;
    }
    if (!Array.isArray(data?.suggestions) || !data.suggestions.every((term) => typeof term === "string" && term.trim()) ||
        !Array.isArray(data.warnings)) {
      throw new Error("Les suggestions sont indisponibles. Vous pouvez saisir un poste ou un mot-clé.");
    }
    for (const term of data.suggestions) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = term;
      button.addEventListener("click", () => {
        ui.jobsQuery.value = term;
        showMessage(ui.jobsError);
        ui.jobsQuery.focus();
        updateControls();
      });
      ui.suggestionList.append(button);
    }
    ui.suggestionStatus.textContent = data.suggestions.length
      ? "Choisissez un mot-clé. Vous pourrez le modifier avant la recherche."
      : "Aucun mot-clé proposé pour ce CV. Saisissez le poste ou la compétence que vous recherchez.";
    ui.suggestionWarnings.innerHTML = warningMarkup(data.warnings);
  } catch (error) {
    if (state.suggestionRequest === controller) {
      ui.suggestionStatus.textContent = "";
      showMessage(ui.suggestionError, errorMessage(error));
    }
  } finally {
    if (state.suggestionRequest === controller) {
      state.suggestionRequest = null;
      updateControls();
    }
  }
}

async function loadProvider() {
  state.providerRequest?.abort();
  const controller = new AbortController();
  state.providerRequest = controller;
  state.providerStatus = "loading";
  ui.jobsProvider.textContent = "Vérification des sources d’offres…";
  updateControls();
  try {
    const data = await fetchJSON("/api/jobs/status", controller.signal);
    if (state.providerRequest !== controller) {
      return;
    }
    if (typeof data?.configured !== "boolean" || typeof data.provider !== "string") {
      throw new Error("Statut de la source indisponible.");
    }
    state.provider = data.provider;
    state.providerStatus = data.configured ? "ready" : "unconfigured";
    renderProvider();
  } catch (error) {
    if (state.providerRequest !== controller) {
      return;
    }
    state.providerStatus = "error";
    ui.jobsProvider.textContent = "Impossible de vérifier la source pour le moment. Vous pouvez réessayer la recherche.";
  } finally {
    if (state.providerRequest === controller) {
      state.providerRequest = null;
      updateControls();
    }
  }
}

function renderProvider() {
  if (state.providerStatus === "unconfigured") {
    ui.jobsProvider.textContent = "Aucune source d’offres n’est active. Configurez la connexion du serveur, puis rechargez cette page.";
    return;
  }
  const scope = /greenhouse|lever/i.test(state.provider) ? " · sélection de sites carrières" : "";
  ui.jobsProvider.textContent = `Source de recherche · ${state.provider}${scope}`;
}

function safeJobUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : "";
  } catch {
    return "";
  }
}

function jobLink(job, text = "Ouvrir l’annonce") {
  const url = safeJobUrl(job?.apply_url);
  return url ? `<a class="job-link" href="${html(url)}" target="_blank" rel="noopener noreferrer">${text}<span aria-hidden="true"> ↗</span></a>` : "";
}

function jobMetadata(job) {
  return [job.company, job.location, job.source, job.posted].filter(Boolean).join(" · ");
}

function sourceSnapshot(search) {
  const date = new Date(search.retrievedAt);
  const time = search.retrievedAt && Number.isFinite(date.valueOf())
    ? new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(date) : "";
  const coverage = search.coverage;
  const parts = [
    search.provider,
    coverage && `${coverage.responded} site${coverage.responded === 1 ? "" : "s"} sur ${coverage.total} ${coverage.responded === 1 ? "a" : "ont"} répondu`,
    time && `Recherche du ${time}`,
  ].filter(Boolean);
  return parts.join(" · ");
}

function renderJobs() {
  const { search } = state;
  ui.jobsPanel.hidden = !search;
  ui.jobsList.replaceChildren();
  if (!search) {
    ui.jobsSummary.textContent = "";
    return;
  }
  const { jobs } = search;
  const partial = search.coverage && search.coverage.responded < search.coverage.total;
  const count = `${jobs.length} offre${jobs.length > 1 ? "s" : ""}`;
  ui.jobsTitle.textContent = partial ? "Résultats partiels" : "Résultats de recherche";
  ui.jobsSummary.textContent = `${count} pour « ${search.query} » · ${search.location} · ${sourceSnapshot(search)}`;
  ui.jobsSelected.hidden = !jobs.some((job) => job.description_available && job.token);
  ui.jobsGuidance.hidden = ui.jobsSelected.hidden;
  ui.jobsList.innerHTML = jobs.map((job, index) => {
    const analyzable = job.description_available && job.token;
    return `<article class="job-card">
      <div>
        <h3>${html(job.title)}</h3>
        <p class="job-metadata">${html(jobMetadata(job))}</p>
      </div>
      <div class="job-actions">
        ${analyzable ? `<label class="job-select"><input type="checkbox" data-job-index="${index}"
          aria-label="Sélectionner ${html(job.title)}${job.company ? ` chez ${html(job.company)}` : ""}"> Sélectionner</label>`
          : `<span class="job-unavailable">${job.description_available ? "Sélection expirée" : "Description indisponible pour l’analyse"}</span>`}
        ${jobLink(job)}
      </div>
    </article>`;
  }).join("");
  if (!jobs.length) {
    const empty = document.createElement("p");
    empty.className = "jobs-empty";
    empty.textContent = partial
      ? "Aucune annonce correspondante parmi les sites qui ont répondu. Relancez la recherche pour interroger à nouveau tous les sites."
      : "Aucune annonce correspondante dans les sources consultées. Essayez un autre mot-clé ou une autre ville.";
    ui.jobsList.append(empty);
  }
}

async function searchJobs(event) {
  event.preventDefault();
  if (state.pending || ui.jobsSearch.disabled) {
    return;
  }
  const query = ui.jobsQuery.value.trim();
  const location = ui.jobsLocation.value.trim();
  if (!query || !location) {
    showMessage(ui.jobsError, "Indiquez un poste ou un mot-clé et un lieu.");
    (query ? ui.jobsLocation : ui.jobsQuery).focus();
    return;
  }
  if (state.previewRequest) {
    hidePreview();
  }
  showMessage(ui.jobsError);
  showFormError();
  const pending = beginRequest("search");
  announce("Recherche d’offres en cours.");
  try {
    const data = await fetchJSON("/api/jobs/search", pending.controller.signal, { query, location });
    if (state.pending !== pending) {
      return;
    }
    if (!Array.isArray(data?.jobs) || typeof data.provider !== "string") {
      throw new Error("Résultat de recherche illisible. Réessayez.");
    }
    state.provider = data.provider;
    state.providerStatus = "ready";
    renderProvider();
    const coverage = data.source_coverage;
    state.search = {
      query, location, jobs: data.jobs, retrievedAt: data.retrieved_at, provider: data.provider,
      coverage: coverage && Number.isInteger(coverage.responded) && Number.isInteger(coverage.total) &&
        coverage.total > 0 && coverage.responded >= 0 && coverage.responded <= coverage.total ? coverage : null,
    };
    state.selectedJobs.clear();
    state.edits = Boolean(state.batch);
    renderJobs();
    finishRequest(pending);
    ui.jobsTitle.focus();
    announce(ui.jobsList.querySelector(".jobs-empty")?.textContent || ui.jobsSummary.textContent);
  } catch (error) {
    if (state.pending === pending) {
      const previous = state.search ? " Les résultats affichés proviennent de la recherche précédente." : "";
      showMessage(ui.jobsError, errorMessage(error) + previous);
    }
  } finally {
    finishRequest(pending);
  }
}

async function analyzeJobs() {
  if (state.pending || !state.selectedJobs.size) {
    return;
  }
  showFormError();
  const request = cvInput();
  if (!request) {
    return;
  }
  request.job_tokens = Array.from(state.selectedJobs, (index) => state.search.jobs[index].token);
  if (state.previewRequest) {
    hidePreview();
  }
  const pending = beginRequest("match");
  announce("Analyse des offres en cours.");
  try {
    if (state.mode === "file") {
      request.file = await readFile(state.file, pending.controller.signal);
    }
    const data = await fetchJSON("/api/jobs/match", pending.controller.signal, request);
    if (state.pending !== pending) {
      return;
    }
    if (!Array.isArray(data?.results) || data.results.length !== request.job_tokens.length ||
        data.results.some((entry) => !entry.job || !Array.isArray(entry.analysis?.requirements))) {
      throw new Error("Résultat d’analyse incomplet. Réessayez.");
    }
    state.batch = {
      entries: data.results,
      warnings: data.warnings || [],
      provider: state.search.provider,
      coverage: state.search.coverage,
      retrievedAt: state.search.retrievedAt,
    };
    state.edits = false;
    finishRequest(pending);
    if (state.batch.entries.length === 1) {
      showBatchDetail(0);
    } else {
      showBatchOverview();
    }
    announce("Analyse terminée.");
  } catch (error) {
    if (state.pending !== pending) {
      return;
    }
    if (error.status === 410) {
      // Toutes les offres de cette recherche partagent la même échéance.
      state.selectedJobs.clear();
      for (const job of state.search.jobs) {
        job.token = null;
      }
      renderJobs();
      finishRequest(pending);
      showMessage(ui.jobsError, "La sélection a expiré. Relancez la recherche et sélectionnez les offres à analyser.");
      ui.jobsSearch.focus();
    } else {
      showFormError(errorMessage(error));
    }
  } finally {
    finishRequest(pending);
  }
}

function reset() {
  const pending = state.pending;
  state.pending = null;
  pending?.controller.abort();
  displayFile(null);
  ui.cvText.value = "";
  ui.jobsForm.reset();
  showMessage(ui.jobsError);
  state.search = null;
  state.selectedJobs.clear();
  state.batch = null;
  state.selectedResult = null;
  renderJobs();
  ui.resultsTitle.textContent = "Bilan de correspondance";
  showMessage(ui.analysisContext);
  ui.resultContent.replaceChildren();
  ui.resultWarnings.replaceChildren();
  ui.comparisonOverview.replaceChildren();
  ui.resultJobLink.replaceChildren();
  showMessage(ui.resultError);
  setMode("file");
  inputChanged();
  showView("documents");
  ui.jobsQuery.focus();
  announce("CV, recherche et résultats effacés.");
}

function priorityPill(priority, weight = null) {
  const label = PRIORITIES[priority];
  if (!label) {
    return "";
  }
  return `<span class="pill pill-${priority}">${label}${weight === null ? "" : ` · ${html(weight)} pt${weight > 1 ? "s" : ""}`}</span>`;
}

function categoryLabel(category) {
  return html(CATEGORY_NAMES[category] || category);
}

function evidenceBlock(label, evidence) {
  const excerpt = evidence?.excerpt ? `<blockquote>« ${html(evidence.excerpt)} »</blockquote>` : "Aucun extrait disponible.";
  const method = { paraphrase: "Reformulation repérée", spelling: "Graphie proche" }[evidence?.method] || "Terme repéré";
  const term = evidence?.term ? `<div class="term">${method} · ${html(evidence.term)}</div>` : "";
  return `<div class="evidence"><strong>${label}</strong>${excerpt}${term}</div>`;
}

function semanticEvidence(hint) {
  return hint?.excerpt ? `<div class="evidence semantic-hint">
      <strong>Passage proche à vérifier</strong>
      <blockquote>« ${html(hint.excerpt)} »</blockquote>
      <p class="term">Repéré par MiniLM. Vérifiez ce passage dans le contexte de votre candidature.</p>
    </div>` : "";
}

function statusPill(status) {
  const label = REQUIREMENT_STATUSES[status];
  return label ? `<span class="pill status-${status}">${label}</span>` : "";
}

function automaticEvidence(requirement, group = false) {
  return `<p class="reason">${html(requirement.reason)}</p>
    <div class="${group ? "" : "evidence-grid"}">
      ${evidenceBlock("Dans l’offre", requirement.offer_evidence)}
      ${group ? "" : evidenceBlock("Dans le CV", requirement.cv_evidence)}
    </div>${semanticEvidence(requirement.semantic_hint)}`;
}

function alternativesEvidence(requirement, forExport) {
  if (!requirement.alternatives?.length) {
    return "";
  }
  const options = requirement.alternatives.map((option) => {
    const title = `<strong>${html(option.name)}</strong>${statusPill(option.status)}`;
    if (forExport) {
      return `<section class="alternative-option"><h4 class="alternative-heading">${title}</h4>
        ${automaticEvidence(option)}</section>`;
    }
    return `<details class="alternative-option" data-option="${html(option.id)}">
      <summary class="alternative-heading">${title}</summary>
      <div class="alternative-body">${automaticEvidence(option)}</div>
    </details>`;
  }).join("");
  return `<div class="alternative-list">
    <p>Une option suffit pour couvrir cette exigence. Le groupe compte une fois dans le calcul.</p>
    ${options}
  </div>`;
}

function evidenceForRequirement(requirement, forExport = false) {
  return automaticEvidence(requirement, Boolean(requirement.alternatives?.length)) + alternativesEvidence(requirement, forExport);
}

function requirementCard(requirement) {
  return `<details class="requirement">
    <summary>
      <span class="requirement-name">
        <strong>${html(requirement.name)}</strong>
        <span class="category">${categoryLabel(requirement.category)}</span>
        ${requirement.semantic_hint?.excerpt ? '<span class="hint-label">Passage MiniLM à vérifier</span>' : ""}
      </span>
      ${priorityPill(requirement.priority, requirement.weight)}
    </summary>
    <div class="evidence-body">${evidenceForRequirement(requirement)}</div>
  </details>`;
}

function recommendationCard(recommendation, heading = "h4") {
  return `<article class="recommendation">
    <div class="recommendation-heading">
      <${heading}>${html(recommendation.title)}</${heading}>
      ${priorityPill(recommendation.priority)}
    </div>
    <p>${html(recommendation.text)}</p>
  </article>`;
}

function sectionTitle(section) {
  return html(section.title || SECTION_NAMES[section.kind] || "Section de l’offre");
}

function groupedRequirements(analysis) {
  return Object.fromEntries(Object.keys(STATUSES).map((status) => [
    status, analysis.requirements.filter((item) => item.status === status),
  ]));
}

const BATCH_METHOD = "Offres triées par couverture des exigences repérées. Le taux est calculé séparément pour chaque annonce. La recherche de passages avec MiniLM s’applique aux analyses d’une seule offre.";
const SCORE_METHOD = "Une exigence obligatoire vaut 3 points, une exigence standard 2 points et un atout 1 point. Seules les exigences retrouvées rapportent des points. Le score correspond au pourcentage arrondi des points obtenus sur le total possible. Un groupe d’options compte une fois.";

function batchRows(batch, interactive) {
  const entries = batch.entries.map((entry, index) => ({ entry, index }));
  entries.sort((left, right) => (right.entry.analysis.score ?? -1) - (left.entry.analysis.score ?? -1));
  return entries.map(({ entry, index }) => {
    const { analysis, job } = entry;
    const groups = groupedRequirements(analysis);
    const coverage = Number.isFinite(analysis.score)
      ? `${analysis.score} % <small>(${html(analysis.earned_weight)}/${html(analysis.total_weight)})</small>` : "Indisponible";
    const stats = Object.entries(STATUSES).map(([status, title]) =>
      `<div><dt>${title}</dt><dd class="metric-${status}">${groups[status].length}</dd></div>`).join("");
    return `<article class="batch-row">
      <div class="batch-row-heading">
        <div><h3>${html(entry.title)}</h3><p>${html(jobMetadata(job))}</p><p>${jobLink(job)}</p></div>
        <span class="batch-score">${coverage}</span>
      </div>
      <dl class="batch-metrics">${stats}</dl>
      ${interactive ? `<button type="button" class="button button-secondary" data-offer-index="${index}" aria-label="Voir le bilan · ${html(entry.title)}">Voir le bilan</button>` : ""}
    </article>`;
  }).join("");
}

function setResultHeading(title, context, entry = null) {
  ui.resultsTitle.textContent = title;
  showMessage(ui.analysisContext, context);
  const link = entry ? jobLink(entry.job) : "";
  ui.resultJobLink.innerHTML = link;
  ui.resultJobLink.hidden = !link;
  ui.exportButton.lastElementChild.textContent = entry ? "Exporter le bilan HTML" : "Exporter la comparaison HTML";
  showMessage(ui.resultError);
}

function showBatchOverview() {
  state.selectedResult = null;
  const { batch } = state;
  setResultHeading("Comparaison des offres", sourceSnapshot(batch));
  ui.batchActions.hidden = true;
  ui.resultContent.replaceChildren();
  ui.comparisonOverview.innerHTML = `<p class="batch-method">${BATCH_METHOD}</p>
    <div class="batch-rows">${batchRows(batch, true)}</div>`;
  ui.comparisonOverview.hidden = false;
  renderWarnings(batch.warnings);
  showView("results", true);
}

function showBatchDetail(index) {
  const { batch } = state;
  const entry = batch.entries[index];
  if (!entry) {
    return;
  }
  state.selectedResult = index;
  state.filter = "all";
  setResultHeading(entry.title, [jobMetadata(entry.job), sourceSnapshot(batch)].filter(Boolean).join(" · "), entry);
  ui.batchActions.hidden = batch.entries.length <= 1;
  ui.comparisonOverview.hidden = true;
  renderWarnings(batch.warnings);
  renderResults(entry.analysis);
  showView("results", true);
}

function renderWarnings(warnings) {
  ui.resultWarnings.innerHTML = warningMarkup(warnings);
}

function warningMarkup(warnings) {
  return warnings.map((warning) => `<p class="notice notice-warning">${html(warning)}</p>`).join("");
}

function coverageExplanation(analysis) {
  if (!Number.isFinite(analysis.score)) {
    return "Aucune exigence détectée dans l’offre. Un taux de couverture ne peut pas être calculé.";
  }
  const points = `${analysis.earned_weight} point${analysis.earned_weight > 1 ? "s" : ""} sur ${analysis.total_weight}.`;
  if (analysis.earned_weight > 0) {
    return `${points} Ce taux mesure la couverture des exigences repérées dans l’offre.`;
  }
  if (!analysis.cv_skills.length) {
    return `${points} Aucune compétence repérée dans le CV. Vérifiez le texte du document.`;
  }
  const examples = analysis.cv_skills.slice(0, 3).map((skill) => skill.name);
  const names = new Intl.ListFormat("fr-FR").format(examples);
  return `${points} Le CV mentionne ${analysis.cv_skills.length > 3 ? "notamment " : ""}${names}. Aucune exigence de l’offre n’a pu être confirmée.`;
}

function semanticNote(semantic) {
  if (semantic?.state === "ready") {
    const count = semantic.hints;
    return count === 0 ? "MiniLM est actif. Aucun passage à signaler."
      : `MiniLM a repéré ${count} passage${count === 1 ? "" : "s"} à vérifier dans les exigences non retrouvées. Ces suggestions ne rapportent aucun point.`;
  }
  if (semantic?.state === "loading") {
    return "Le modèle local se charge. Relancez l’analyse dans quelques instants pour rechercher des passages proches.";
  }
  if (semantic?.state === "unavailable") {
    return "La recherche sémantique est indisponible. L’analyse utilise le catalogue et les règles de comparaison.";
  }
  return "";
}

function renderScore(analysis, groups) {
  const available = Number.isFinite(analysis.score);
  const weightedSummary = coverageExplanation(analysis);
  const progress = available ? `<progress max="100" value="${html(analysis.score)}" aria-label="Couverture pondérée"></progress>` : "";
  const semantic = analysis.requirements.length ? semanticNote(analysis.semantic) : "";
  const metrics = Object.entries(STATUSES).map(([status, label]) => `<li>
    <span class="metric-number metric-${status}">${groups[status].length}</span>
    <span class="metric-label">${label}</span>
  </li>`).join("");
  return `<article class="score-card">
    <div class="score-main">
      <div class="score-number">${available ? `${html(analysis.score)} %` : "—"}</div>
      <div>
        <h3>Couverture pondérée</h3>
        <p>${html(weightedSummary)}</p>
        ${progress}
        ${semantic ? `<p class="semantic-status">${html(semantic)}</p>` : ""}
      </div>
    </div>
    <ul class="metrics" aria-label="Exigences analysées">${metrics}</ul>
    <details class="method">
      <summary>Comprendre le calcul</summary>
      <p>${SCORE_METHOD}</p>
    </details>
  </article>`;
}

function renderComparison(analysis, groups) {
  if (!analysis.requirements.length) {
    return `<section class="result-section">
      <h3>Aucune exigence détectée</h3>
      <p>Vérifiez la description de l’annonce sur sa source ou sélectionnez une autre offre. Les compétences détectées dans votre CV figurent ci-dessous.</p>
      <button type="button" class="button button-secondary pick-other-job" data-pick-other-job>Revenir aux offres trouvées</button>
    </section>`;
  }
  const filters = Object.entries({ all: "Toutes", ...STATUSES }).map(([key, label]) =>
    `<button type="button" data-filter="${key}" aria-pressed="${state.filter === key}">${label}</button>`).join("");
  const sections = Object.entries(STATUSES).map(([status, label]) => `<section class="result-group" data-group="${status}">
    <h4 class="metric-${status}">${label} · ${groups[status].length}</h4>
    ${groups[status].map((item) => requirementCard(item)).join("") || '<p class="compact-note">Aucune exigence dans ce groupe.</p>'}
  </section>`).join("");
  return `<section class="result-section">
    <div class="section-title"><h3>Exigences de l’offre</h3><p>Ouvrez une ligne pour consulter les extraits.</p></div>
    <div class="segmented filter-group" role="group" aria-label="Filtrer les exigences">${filters}</div>
    ${sections}
  </section>`;
}

function renderCvSkills(analysis) {
  const skills = analysis.cv_skills.map((skill) => `<details class="section-detail">
    <summary><strong>${html(skill.name)}</strong> <span class="category">${categoryLabel(skill.category)}</span></summary>
    ${evidenceBlock("Dans le CV", skill.evidence)}
  </details>`).join("");
  return `<section class="result-section"><h3>Compétences extraites du CV</h3>${skills || "<p>Aucune compétence reconnue dans le CV.</p>"}</section>`;
}

function renderOfferSections(analysis) {
  const sections = analysis.sections.map((section) => `<details class="section-detail">
    <summary>${sectionTitle(section)}</summary>
    <p class="section-text">${html(section.text)}</p>
  </details>`).join("");
  return `<section class="result-section"><h3>Structure de l’offre</h3>${sections || "<p>Aucune section identifiée.</p>"}</section>`;
}

function renderResults(analysis) {
  const groups = groupedRequirements(analysis);
  ui.resultContent.innerHTML = `${renderScore(analysis, groups)}${renderComparison(analysis, groups)}
    <div class="result-grid">
      <section class="result-section">
        <h3>Actions recommandées</h3>
        ${analysis.recommendations.map((item) => recommendationCard(item)).join("") || "<p>Aucune action proposée pour cette analyse.</p>"}
      </section>
      ${renderCvSkills(analysis)}
    </div>
    ${renderOfferSections(analysis)}`;
}

function setFilter(filter) {
  state.filter = filter;
  for (const button of ui.resultContent.querySelectorAll("[data-filter]")) {
    button.setAttribute("aria-pressed", String(button.dataset.filter === filter));
  }
  for (const section of ui.resultContent.querySelectorAll("[data-group]")) {
    section.hidden = filter !== "all" && section.dataset.group !== filter;
  }
}

function buildReport(entry) {
  const { analysis } = entry;
  const groups = groupedRequirements(analysis);
  const reportRequirement = (item) => `<article><h3>${html(item.name)} · ${categoryLabel(item.category)} ${priorityPill(item.priority, item.weight)}</h3>${evidenceForRequirement(item, true)}</article>`;
  const statusSections = Object.entries(STATUSES).map(([key, label]) => `<h2>${label} · ${groups[key].length}</h2>
    ${groups[key].map(reportRequirement).join("") || "<p>Aucune exigence dans ce groupe.</p>"}`).join("");
  const score = Number.isFinite(analysis.score) ? `${html(analysis.score)} %` : "Indisponible";
  return `<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bilan SkillMatch IA</title>
<style>
  * { box-sizing: border-box }
  body { max-width: 900px; margin: 0 auto; padding: 24px; color: #19223b; font: 15px/1.5 system-ui, sans-serif; overflow-wrap: anywhere }
  h1 { margin: 0 0 4px; color: #3046cc }
  h2 { margin: 28px 0 8px; border-bottom: 1px solid #dfe4ee; padding-bottom: 5px }
  h3 { font-size: 1rem; margin: 0 0 8px }
  h4, p { margin: 5px 0 }
  article, .evidence { background: #f7f8fc; border: 1px solid #dfe4ee; padding: 12px; border-radius: 8px; margin-bottom: 9px }
  .evidence { background: #fff; margin: 0 }
  .evidence strong { display: block; margin-bottom: 4px }
  .evidence-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px }
  .semantic-hint { margin-top: 8px; background: #f2f5fd }
  blockquote { margin: 0 }
  .term, .pill { font-size: .82em; color: #46536f }
  .pill { display: inline-block; margin-left: 4px; border: 1px solid #dfe4ee; padding: 2px 7px; border-radius: 20px }
  .alternative-list { margin-top: 10px }
  .alternative-option { border: 1px solid #dfe4ee; margin-top: 8px; padding: 9px; border-radius: 7px; break-inside: avoid }
  .alternative-heading { display: flex; align-items: baseline; flex-wrap: wrap; gap: 5px 8px; margin: 0 }
  .status-matched { color: #186347; background: #e8f6ee }
  .status-uncertain { color: #77500b; background: #fff2d7 }
  .status-missing { color: #913c45; background: #fbecee }
  .section-text { white-space: pre-wrap }
  @media (max-width: 500px) { .evidence-grid { grid-template-columns: 1fr } }
  @media print { body { max-width: none; padding: 0; font-size: 10pt } article { break-inside: avoid } h2 { break-after: avoid } }
</style>
</head>
<body>
<header><h1>Bilan SkillMatch IA</h1><p><strong>${html(entry.title)}</strong></p><p>${html(jobMetadata(entry.job))}</p>
<p>${html(sourceSnapshot(state.batch))}</p><p>${jobLink(entry.job)}</p></header>
<h2>Couverture pondérée</h2>
<p><strong>${score}</strong></p>
<p>${html(coverageExplanation(analysis))}</p>
<p>${SCORE_METHOD}</p>
${analysis.requirements.length && analysis.semantic ? `<p>${html(semanticNote(analysis.semantic))}</p>` : ""}
${state.batch.warnings.length ? `<h2>Avertissements</h2><ul>${state.batch.warnings.map((warning) => `<li>${html(warning)}</li>`).join("")}</ul>` : ""}
${statusSections}
<h2>Actions recommandées</h2>
${analysis.recommendations.map((item) => recommendationCard(item, "h3")).join("") || "<p>Aucune action proposée pour cette analyse.</p>"}
<h2>Compétences extraites du CV</h2>
${analysis.cv_skills.map((skill) => `<article><h3>${html(skill.name)} · ${categoryLabel(skill.category)}</h3>${evidenceBlock("Dans le CV", skill.evidence)}</article>`).join("") || "<p>Aucune compétence reconnue dans le CV.</p>"}
<h2>Structure de l’offre</h2>
${analysis.sections.map((section) => `<article><h3>${sectionTitle(section)}</h3><p class="section-text">${html(section.text)}</p></article>`).join("") || "<p>Aucune section identifiée.</p>"}
</body>
</html>`;
}

function buildBatchReport(batch) {
  const warnings = batch.warnings.length
    ? `<h2>Avertissements</h2><ul>${batch.warnings.map((warning) => `<li>${html(warning)}</li>`).join("")}</ul>` : "";
  return `<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Comparaison des offres · SkillMatch IA</title><style>
* { box-sizing: border-box }
body { max-width: 900px; margin: 0 auto; padding: 24px; color: #19223b; font: 15px/1.5 system-ui, sans-serif; overflow-wrap: anywhere }
h1 { color: #3046cc }
.batch-row { padding: 14px; border: 1px solid #dfe4ee; border-radius: 9px; margin-block: 10px; break-inside: avoid }
.batch-row-heading { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 9px; align-items: center }
.batch-row h3, .batch-row p, .batch-row dd { margin: 0 }
.batch-score { color: #3046cc; font-weight: 750; font-size: 1.2em }
.batch-metrics { display: flex; flex-wrap: wrap; gap: 8px 22px; margin-bottom: 0 }
.batch-metrics dd { font-weight: 700 }
</style></head><body>
<h1>Comparaison des offres · SkillMatch IA</h1>
<p>${batch.entries.length} offres · même CV</p><p>${html(sourceSnapshot(batch))}</p><p>${BATCH_METHOD}</p>
${warnings}${batchRows(batch, false)}
</body></html>`;
}

function exportReport() {
  const batch = state.selectedResult === null;
  if (!state.batch || state.pending) {
    return;
  }
  const report = batch ? buildBatchReport(state.batch) : buildReport(state.batch.entries[state.selectedResult]);
  const file = new Blob([report], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = batch ? "comparaison-skillmatch.html" : "bilan-skillmatch.html";
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  announce("Téléchargement du bilan HTML demandé.");
}

ui.documentsStep.addEventListener("click", () => showView("documents"));
ui.resultsStep.addEventListener("click", () => showView("results", true));
ui.resetButton.addEventListener("click", reset);
ui.jobsForm.addEventListener("submit", searchJobs);
ui.suggestJobs.addEventListener("click", suggestJobs);
for (const field of [ui.jobsQuery, ui.jobsLocation]) {
  field.addEventListener("input", () => {
    showMessage(ui.jobsError);
    updateControls();
  });
}
ui.jobsList.addEventListener("change", (event) => {
  const checkbox = event.target.closest("[data-job-index]");
  if (!checkbox) {
    return;
  }
  const index = Number(checkbox.dataset.jobIndex);
  if (checkbox.checked && state.selectedJobs.size < MAX_SELECTED_JOBS) {
    state.selectedJobs.add(index);
  } else {
    checkbox.checked = false;
    state.selectedJobs.delete(index);
  }
  inputChanged();
});
ui.analyzeButton.addEventListener("click", analyzeJobs);
ui.exportButton.addEventListener("click", exportReport);
ui.backComparison.addEventListener("click", () => {
  const current = state.selectedResult;
  showBatchOverview();
  ui.comparisonOverview.querySelector(`[data-offer-index="${current}"]`)?.focus();
});
ui.comparisonOverview.addEventListener("click", (event) => {
  const button = event.target.closest("[data-offer-index]");
  if (button && !state.pending) {
    showBatchDetail(Number(button.dataset.offerIndex));
  }
});
ui.resultContent.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button?.dataset.filter) {
    setFilter(button.dataset.filter);
  }
  if (button?.hasAttribute("data-pick-other-job")) {
    showView("documents");
    ui.jobsTitle.focus();
  }
});
ui.cvText.addEventListener("input", () => {
  clearSuggestions();
  inputChanged();
});
ui.dropzone.addEventListener("click", () => ui.cvFile.click());
ui.cvFile.addEventListener("change", () => chooseFile(ui.cvFile.files));
ui.previewCv.addEventListener("click", togglePreview);
ui.editExtractedCv.addEventListener("click", editExtractedCv);
ui.clearFile.addEventListener("click", () => {
  displayFile(null);
  inputChanged();
  ui.dropzone.focus();
  announce("Fichier retiré.");
});
for (const [mode, button] of [["file", ui.modeFile], ["text", ui.modeText]]) {
  button.addEventListener("click", () => {
    if (state.mode !== mode) {
      setMode(mode);
      inputChanged();
    }
  });
}
for (const type of ["dragenter", "dragover"]) {
  ui.dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = state.pending ? "none" : "copy";
    ui.dropzone.classList.toggle("dragging", !state.pending);
  });
}
ui.dropzone.addEventListener("dragleave", (event) => {
  if (!ui.dropzone.contains(event.relatedTarget)) {
    ui.dropzone.classList.remove("dragging");
  }
});
ui.dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  ui.dropzone.classList.remove("dragging");
  chooseFile(event.dataTransfer.files);
});

inputChanged();
loadProvider();
