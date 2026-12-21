/**
 * FinTrack AI Single Page Application Controller
 */

const state = {
  token: localStorage.getItem("fintrack_token") || "",
  user: null,
  currency: localStorage.getItem("fintrack_currency") || "USD",
  aiMode: localStorage.getItem("fintrack_ai_mode") || "qwen",
  fabMode: localStorage.getItem("fintrack_fab_mode") || "voice",
  activeView: "dashboard",
  latestCapture: null,
  editTarget: { id: "", kind: "transaction" },
  cameraStream: null,
  categoriesCatalog: {},
  mediaRecorder: null,
  recordedChunks: [],
  speechRecognition: null,
  speechFinalText: "",
  speechInterimText: "",
  waveAnimId: null,
  audioCtx: null,
  isVoiceCapturing: false,
  askRec: null,
  askRecorder: null,
  askChunks: [],
  askWaveAnimId: null,
  askAudioCtx: null,
  askListening: false,
  askAbortController: null,
};

function $(id) {
  return document.getElementById(id);
}

function isMobileDevice() {
  return (
    /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "") ||
    Boolean(window.matchMedia?.("(pointer: coarse)")?.matches)
  );
}

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function currentMonthStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function todayIsoStr() {
  return new Date().toISOString().slice(0, 10);
}

function getApiBase() {
  const raw = window.FINTRACK_API_BASE || localStorage.getItem("fintrack_api_base") || "";
  return String(raw).trim().replace(/\/+$/, "");
}

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const url = path.startsWith("http") ? path : `${getApiBase()}${path}`;
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401 && path !== "/api/auth/login" && path !== "/api/auth/register") {
    logout();
    throw new Error("Session expired. Please sign in again.");
  }

  const contentType = res.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail = typeof data === "object" && data?.detail ? data.detail : String(data);
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

// --- Auth ---
function setupAuth() {
  $("tab-login").addEventListener("click", () => {
    $("tab-login").classList.add("active");
    $("tab-register").classList.remove("active");
    $("login-form").classList.remove("hidden");
    $("register-form").classList.add("hidden");
    $("auth-error").classList.add("hidden");
  });

  $("tab-register").addEventListener("click", () => {
    $("tab-register").classList.add("active");
    $("tab-login").classList.remove("active");
    $("register-form").classList.remove("hidden");
    $("login-form").classList.add("hidden");
    $("auth-error").classList.add("hidden");
  });

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("auth-error").classList.add("hidden");
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: $("login-email").value.trim(),
          password: $("login-password").value,
        }),
      });
      setSession(data);
    } catch (err) {
      $("auth-error").textContent = err.message;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("auth-error").classList.add("hidden");
    try {
      const data = await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          name: $("reg-name").value.trim(),
          email: $("reg-email").value.trim(),
          password: $("reg-password").value,
          currency: $("reg-currency").value || "USD",
        }),
      });
      setSession(data);
    } catch (err) {
      $("auth-error").textContent = err.message;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("logout-btn").addEventListener("click", logout);
}

async function setSession(authData) {
  state.token = authData.access_token;
  state.user = authData.user;
  if (authData.user?.currency) {
    state.currency = authData.user.currency;
    localStorage.setItem("fintrack_currency", state.currency);
  }
  if (authData.user?.ai_mode) {
    state.aiMode = authData.user.ai_mode;
    localStorage.setItem("fintrack_ai_mode", state.aiMode);
  }
  if (authData.user?.fab_mode) {
    state.fabMode = authData.user.fab_mode;
    localStorage.setItem("fintrack_fab_mode", state.fabMode);
  }
  localStorage.setItem("fintrack_token", state.token);
  await enterApp();
}

function logout() {
  state.token = "";
  state.user = null;
  state.isVoiceCapturing = false;
  if (state.speechRecognition) {
    try { state.speechRecognition.stop(); } catch { /* ignore */ }
    state.speechRecognition = null;
  }
  if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
    try { state.mediaRecorder.stop(); } catch { /* ignore */ }
  }
  if (state.cameraStream) {
    state.cameraStream.getTracks().forEach((t) => t.stop());
    state.cameraStream = null;
  }
  $("camera-modal")?.classList.add("hidden");
  $("floating-voice-btn")?.classList.remove("is-recording");
  $("floating-voice-pill")?.classList.add("hidden");
  localStorage.removeItem("fintrack_token");
  $("app-shell").classList.add("hidden");
  $("auth-view").classList.remove("hidden");
}

function syncCurrencyUI() {
  const cur = state.user?.currency || state.currency || localStorage.getItem("fintrack_currency") || "USD";
  state.currency = cur;
  localStorage.setItem("fintrack_currency", cur);
  if ($("settings-currency")) $("settings-currency").value = cur;
  if ($("settings-name")) $("settings-name").value = state.user?.name || "";
  const sym = getCurrencyMeta(cur).symbol;
  if ($("budget-limit")) $("budget-limit").placeholder = `Monthly limit (${sym})`;
  document.querySelectorAll(".currency-sym").forEach((el) => {
    el.textContent = sym;
  });
  const aiMode = state.user?.ai_mode || state.aiMode || localStorage.getItem("fintrack_ai_mode") || "qwen";
  state.aiMode = aiMode;
  localStorage.setItem("fintrack_ai_mode", aiMode);
  if ($("settings-ai-mode")) $("settings-ai-mode").value = aiMode;
  if ($("assistant-mode-select")) $("assistant-mode-select").value = aiMode;

  const fabMode = state.user?.fab_mode || state.fabMode || localStorage.getItem("fintrack_fab_mode") || "voice";
  state.fabMode = fabMode;
  localStorage.setItem("fintrack_fab_mode", fabMode);
  if ($("settings-fab-mode")) $("settings-fab-mode").value = fabMode;
  syncFloatingButtonUI();
}

const FAB_MIC_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg>`;
const FAB_STOP_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>`;
const FAB_CAMERA_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>`;

function syncFloatingButtonUI(recordingActive = state.isVoiceCapturing, pillText = "") {
  const wrap = $("floating-voice-wrap");
  const fab = $("floating-voice-btn");
  const pill = $("floating-voice-pill");
  const pillLabel = $("floating-voice-text");
  const mode = state.fabMode || localStorage.getItem("fintrack_fab_mode") || "voice";
  if (!wrap || !fab) return;

  if (mode === "off") {
    wrap.classList.add("hidden");
    return;
  }
  wrap.classList.remove("hidden");

  if (mode === "camera") {
    fab.classList.remove("is-recording");
    fab.classList.add("is-camera");
    fab.innerHTML = FAB_CAMERA_SVG;
    fab.title = "Quick Receipt Photo Capture";
    fab.setAttribute("aria-label", fab.title);
    if (pill) {
      if (pillText) {
        if (pillLabel) pillLabel.textContent = pillText;
        pill.classList.remove("hidden");
      } else {
        pill.classList.add("hidden");
      }
    }
    return;
  }

  fab.classList.remove("is-camera");
  fab.classList.toggle("is-recording", Boolean(recordingActive));
  fab.innerHTML = recordingActive ? FAB_STOP_SVG : FAB_MIC_SVG;
  fab.title = recordingActive ? "Stop & Save Voice Capture" : "Quick Voice Capture";
  fab.setAttribute("aria-label", fab.title);
  if (pill) {
    if (pillText) {
      if (pillLabel) pillLabel.textContent = pillText;
      pill.classList.remove("hidden");
    } else if (!recordingActive) {
      pill.classList.add("hidden");
    }
  }
}

const VALID_VIEWS = new Set([
  "dashboard",
  "ingest",
  "confirmations",
  "transactions",
  "categories",
  "assistant",
  "settings",
]);

function getSavedView() {
  const fromHash = (window.location.hash || "").replace(/^#/, "").trim();
  if (VALID_VIEWS.has(fromHash)) return fromHash;
  const fromStorage = (localStorage.getItem("fintrack_active_view") || "").trim();
  if (VALID_VIEWS.has(fromStorage)) return fromStorage;
  return "dashboard";
}

function applyActiveViewDOM(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `view-${viewName}`);
  });
}

async function loadViewData(viewName) {
  if (viewName === "dashboard") await loadDashboard();
  if (viewName === "ingest") await loadEngines();
  if (viewName === "confirmations") await loadConfirmations();
  if (viewName === "transactions") await loadTransactions();
  if (viewName === "categories") await loadCategories();
  if (viewName === "assistant") await loadAssistantStatus();
  if (viewName === "settings") {
    syncCurrencyUI();
    await Promise.all([loadHealth(), loadEngines(), loadAssistantStatus()]);
  }
}

async function enterApp() {
  const initialView = getSavedView();
  applyActiveViewDOM(initialView);
  $("auth-view").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
  $("user-name-label").textContent = state.user?.name || "User";
  $("user-email-label").textContent = state.user?.email || "";
  $("dashboard-month").value = currentMonthStr();
  $("manual-date").value = todayIsoStr();
  syncCurrencyUI();

  await Promise.all([loadHealth(), loadCategories(), loadConfirmationsCount()]);
  await switchView(initialView);
}

// --- Navigation ---
function setupNav() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  window.addEventListener("hashchange", () => {
    if (!state.token) return;
    const target = (window.location.hash || "").replace(/^#/, "").trim();
    if (VALID_VIEWS.has(target) && target !== state.activeView) {
      switchView(target);
    }
  });
}

async function switchView(viewName) {
  const target = VALID_VIEWS.has(viewName) ? viewName : "dashboard";
  localStorage.setItem("fintrack_active_view", target);
  if (window.location.hash !== `#${target}`) {
    history.replaceState(null, "", `#${target}`);
  }
  applyActiveViewDOM(target);
  await loadViewData(target);
}

// --- Health & Categories ---
async function loadHealth() {
  try {
    const h = await apiFetch("/api/health");
    const dbLive = h.db_mode !== "mock";
    setLiveStatusPill($("settings-db-status"), dbLive, dbLive ? "Live" : "In-Memory");
    if ($("settings-db-desc")) {
      $("settings-db-desc").textContent = dbLive
        ? "Cloud database connection is active"
        : "Running in local in-memory mode";
    }
  } catch {
    setLiveStatusPill($("settings-db-status"), false, "Offline");
    if ($("settings-db-desc")) {
      $("settings-db-desc").textContent = "Unable to verify database status";
    }
  }
}

function setLiveStatusPill(pillEl, isLive, labelText) {
  if (!pillEl) return;
  pillEl.className = `badge ${isLive ? "badge-healthy" : "badge-warning"} live-pill`;
  pillEl.innerHTML = `<span class="live-dot ${isLive ? "is-live" : "is-warn"}"></span><span>${escapeHtml(labelText)}</span>`;
}

async function loadEngines() {
  try {
    const res = await apiFetch("/api/ingest/engines");
    const ocrLive = Boolean(res.ocr?.native_ocria_ready || res.ocr?.tesseract_available);
    const voiceLive = Boolean(res.voice?.audio_decode_ready);

    setLiveStatusPill($("settings-ocr-status"), ocrLive, ocrLive ? "Live" : "Fallback Ready");
    if ($("settings-ocr-desc")) {
      $("settings-ocr-desc").textContent = ocrLive
        ? "Receipt image & PDF scanning is active"
        : "Built-in text & PDF extraction fallback is active";
    }

    setLiveStatusPill($("settings-voice-status"), voiceLive, voiceLive ? "Live" : "Transcript Mode");
    if ($("settings-voice-desc")) {
      $("settings-voice-desc").textContent = voiceLive
        ? "Microphone & audio file transcription is active"
        : "Live browser speech & transcript input ready";
    }
  } catch {
    // ignore
  }
}

function populateCategorySelect(selectEl, includeBlankLabel = null) {
  if (!selectEl) return;
  const cats = Object.keys(state.categoriesCatalog);
  const current = selectEl.value;
  selectEl.innerHTML = includeBlankLabel ? `<option value="">${includeBlankLabel}</option>` : "";
  cats.forEach((c) => {
    const opt = document.createElement("option");
    opt.value = c;
    opt.textContent = c;
    selectEl.appendChild(opt);
  });
  if (current && cats.includes(current)) {
    selectEl.value = current;
  }
}

async function loadCategories() {
  const data = await apiFetch("/api/categories");
  state.categoriesCatalog = data.categories || {};

  populateCategorySelect($("manual-category"), "Auto-classify");
  populateCategorySelect($("tx-filter-category"), "All Categories");
  populateCategorySelect($("budget-category"));
  populateCategorySelect($("map-category"));
  populateCategorySelect($("rule-category"));
  populateCategorySelect($("edit-tx-category"));

  // Render merchant mappings
  const mapsEl = $("merchant-mappings-list");
  mapsEl.innerHTML = "";
  (data.user_merchants || []).forEach((m) => {
    const row = document.createElement("div");
    row.className = "list-row";
    row.innerHTML = `
      <div>
        <strong>${escapeHtml(m.merchant_name)}</strong>
        <div class="muted">${escapeHtml(m.category)} &middot; ${escapeHtml(m.subcategory)}</div>
      </div>
      <button class="btn btn-danger btn-sm" data-del-map="${m.id}" type="button">Delete</button>
    `;
    mapsEl.appendChild(row);
  });
  if ((data.user_merchants || []).length === 0) {
    mapsEl.innerHTML = `<div class="muted">No custom merchant mappings yet.</div>`;
  }

  // Render rules
  const rulesEl = $("rules-list");
  rulesEl.innerHTML = "";
  (data.user_rules || []).forEach((r) => {
    const row = document.createElement("div");
    row.className = "list-row";
    row.innerHTML = `
      <div>
        <strong>${escapeHtml(r.name)}</strong> <span class="badge badge-neutral">P${r.priority}</span>
        <div class="muted">${r.is_regex ? "Regex" : "Keyword"}: <code>${escapeHtml(r.pattern)}</code> &rarr; ${escapeHtml(r.category)}</div>
      </div>
      <button class="btn btn-danger btn-sm" data-del-rule="${r.id}" type="button">Delete</button>
    `;
    rulesEl.appendChild(row);
  });
  if ((data.user_rules || []).length === 0) {
    rulesEl.innerHTML = `<div class="muted">No custom rules yet.</div>`;
  }
}

// --- Dashboard ---
async function loadDashboard() {
  const month = $("dashboard-month").value || currentMonthStr();
  const data = await apiFetch(`/api/analytics/dashboard?month=${encodeURIComponent(month)}`);
  const k = data.kpis || {};
  const cur = state.currency;
  $("kpi-income").textContent = formatMoney(k.monthly_income || 0, cur);
  $("kpi-expense").textContent = formatMoney(k.monthly_expense || 0, cur);
  $("kpi-savings").textContent = formatMoney(k.net_savings || 0, cur);
  $("kpi-savings").className = `kpi-value ${k.net_savings >= 0 ? "positive" : "negative"}`;
  $("kpi-rate").textContent = `${Number(k.savings_rate || 0).toFixed(1)}%`;

  updatePendingBadge(k.pending_confirmations || 0);
  renderCashflowChart($("cashflow-canvas"), data.cashflow || [], cur);
  renderCategoryDonut($("category-canvas"), $("category-legend"), data.category_breakdown || [], cur);

  // Budgets
  const bList = $("budgets-list");
  bList.innerHTML = "";
  (data.budgets || []).forEach((b) => {
    const pctClamped = Math.min(100, b.percentage);
    const el = document.createElement("div");
    el.className = "budget-row";
    el.innerHTML = `
      <div class="list-row" style="border:none;padding:0;background:transparent">
        <strong>${escapeHtml(b.category)}</strong>
        <div>
          <span class="badge badge-${b.status}">${b.status.toUpperCase()} (${b.percentage}%)</span>
          <button class="btn btn-ghost btn-sm" data-del-budget="${b.id}" type="button">&times;</button>
        </div>
      </div>
      <div class="muted">${formatMoney(b.spent, cur)} of ${formatMoney(b.monthly_limit, cur)}</div>
      <div class="progress-track">
        <div class="progress-fill fill-${b.status}" style="width:${pctClamped}%"></div>
      </div>
    `;
    bList.appendChild(el);
  });
  if ((data.budgets || []).length === 0) {
    bList.innerHTML = `<div class="muted">No budgets configured yet.</div>`;
  }

  // Top merchants & subcategories
  const mList = $("top-merchants-list");
  mList.innerHTML = "";
  (data.top_merchants || []).forEach((m) => {
    mList.innerHTML += `<div class="list-row"><span>${escapeHtml(m.merchant)} (${m.count})</span><strong>${formatMoney(m.total, cur)}</strong></div>`;
  });
  if ((data.top_merchants || []).length === 0) {
    mList.innerHTML = `<div class="muted">No merchant spend recorded this month.</div>`;
  }

  const sList = $("top-subcategories-list");
  sList.innerHTML = "";
  (data.top_subcategories || []).forEach((s) => {
    sList.innerHTML += `<div class="list-row"><span>${escapeHtml(s.label)}</span><strong>${formatMoney(s.total, cur)}</strong></div>`;
  });
}

function updatePendingBadge(count) {
  const badge = $("pending-badge");
  badge.textContent = String(count);
  badge.classList.toggle("hidden", count <= 0);
}

async function loadConfirmationsCount() {
  try {
    const res = await apiFetch("/api/confirmations?status=pending");
    updatePendingBadge(res.total || 0);
  } catch {
    // ignore
  }
}

// --- Ingestion ---
function showIngestPreview(data) {
  const card = $("ingest-preview");
  const badgesEl = $("ingest-preview-badges");
  const bodyEl = $("ingest-preview-body");
  if (!card || !badgesEl || !bodyEl) return;

  state.latestCapture = data;
  card.classList.remove("hidden");
  const isConfirmed = data.status === "confirmed";
  const record = data.transaction || data.confirmation || {};
  const validation = data.validation || {};
  const errors = record.errors || validation.errors || [];
  const warnings = record.warnings || validation.warnings || [];
  const duplicates = record.duplicates || validation.duplicates || [];

  const sourceMap = { voice: "Voice", ocr: "Receipt Scan", manual: "Manual" };
  const sourceLabel = sourceMap[record.source] || "Entry";
  const txType = (record.type || "expense").toLowerCase();
  const typeLabel = txType === "income" ? "Income" : "Expense";
  const amountText = formatMoney(record.amount || 0, state.currency);
  const categoryText = record.subcategory
    ? `${record.category || "Uncategorized"} · ${record.subcategory}`
    : (record.category || "Uncategorized");

  badgesEl.innerHTML = `
    <span class="badge badge-neutral">${escapeHtml(sourceLabel)}</span>
    <span class="badge ${isConfirmed ? "badge-healthy" : "badge-warning"}">
      ${isConfirmed ? "Saved to Ledger" : "Pending Confirmation"}
    </span>
    ${record.id ? `<button id="ingest-preview-edit-btn" class="btn btn-primary btn-sm" type="button">Edit</button>` : ""}
    <button id="ingest-preview-nav-btn" class="btn btn-secondary btn-sm" type="button">
      ${isConfirmed ? "View Transactions" : "Review Queue"}
    </button>
  `;
  $("ingest-preview-edit-btn")?.addEventListener("click", () => {
    openEditModal(record, isConfirmed ? "transaction" : "confirmation");
  });
  $("ingest-preview-nav-btn")?.addEventListener("click", () => {
    switchView(isConfirmed ? "transactions" : "confirmations");
  });

  const parts = [];
  parts.push(`
    <div class="preview-grid">
      <div class="preview-field">
        <span class="preview-label">Type</span>
        <span class="preview-value">${escapeHtml(typeLabel)}</span>
      </div>
      <div class="preview-field">
        <span class="preview-label">Amount</span>
        <span class="preview-value ${txType === "income" ? "positive" : "negative"}">${escapeHtml(amountText)}</span>
      </div>
      <div class="preview-field">
        <span class="preview-label">Item</span>
        <span class="preview-value">${escapeHtml(record.item || "—")}</span>
      </div>
      <div class="preview-field">
        <span class="preview-label">Merchant</span>
        <span class="preview-value">${escapeHtml(record.merchant || "—")}</span>
      </div>
      <div class="preview-field">
        <span class="preview-label">Category</span>
        <span class="preview-value">${escapeHtml(categoryText)}</span>
      </div>
      <div class="preview-field">
        <span class="preview-label">Date</span>
        <span class="preview-value">${escapeHtml(record.date || "—")}</span>
      </div>
    </div>
  `);

  if (data.original_transcript && data.transcript) {
    parts.push(
      `<div class="muted">Spoken: "${escapeHtml(data.original_transcript)}" &rarr; Parsed: "${escapeHtml(data.transcript)}"</div>`
    );
  } else if (data.transcript) {
    parts.push(`<div class="muted">Spoken: "${escapeHtml(data.transcript)}"</div>`);
  } else if (record.description && record.description.trim() !== (record.item || "").trim()) {
    const cleanDesc = record.description.trim();
    const shortDesc = cleanDesc.length > 140 ? `${cleanDesc.slice(0, 140)}...` : cleanDesc;
    parts.push(`<div class="muted">Notes: ${escapeHtml(shortDesc)}</div>`);
  }

  errors.forEach((err) => {
    parts.push(`<div class="alert alert-error">${escapeHtml(err)}</div>`);
  });
  warnings.forEach((w) => {
    parts.push(`<div class="alert alert-warn">${escapeHtml(w)}</div>`);
  });

  if (Array.isArray(duplicates) && duplicates.length > 0) {
    const rowsHtml = duplicates
      .slice(0, 5)
      .map(
        (d) => `
          <tr>
            <td>${escapeHtml(d.date || "—")}</td>
            <td>${escapeHtml(d.merchant || "—")}</td>
            <td>${escapeHtml(d.item || "—")}</td>
            <td>${escapeHtml(d.category || "—")}</td>
            <td class="right">${escapeHtml(formatMoney(d.amount || 0, state.currency))}</td>
          </tr>
        `
      )
      .join("");
    parts.push(`
      <details>
        <summary class="muted" style="cursor:pointer;">View ${duplicates.length} matching transaction(s)</summary>
        <div class="table-wrap" style="margin-top:8px;">
          <table>
            <thead><tr><th>Date</th><th>Merchant</th><th>Item</th><th>Category</th><th class="right">Amount</th></tr></thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </details>
    `);
  }

  bodyEl.innerHTML = parts.join("");
}

function setupIngest() {
  const commonConfirmEl = $("common-confirm-flag");
  if (commonConfirmEl) {
    commonConfirmEl.checked = localStorage.getItem("fintrack_require_confirmation") === "true";
    commonConfirmEl.addEventListener("change", (e) => {
      localStorage.setItem("fintrack_require_confirmation", e.target.checked ? "true" : "false");
    });
  }
  const shouldConfirm = () => Boolean($("common-confirm-flag")?.checked);

  $("manual-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const payload = {
        type: $("manual-type").value,
        amount: parseFloat($("manual-amount").value),
        merchant: $("manual-merchant").value.trim(),
        item: $("manual-item").value.trim(),
        date: $("manual-date").value || null,
        category: $("manual-category").value || null,
        description: $("manual-description").value.trim(),
        require_confirmation: shouldConfirm(),
      };
      const res = await apiFetch("/api/ingest/manual", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showIngestPreview(res);
      showToast(res.status === "confirmed" ? "Transaction added!" : "Queued for confirmation.");
      $("manual-form").reset();
      $("manual-date").value = todayIsoStr();
      await loadConfirmationsCount();
    } catch (err) {
      showToast(err.message);
    }
  });

  async function submitOcrFile(file, filename = "receipt.jpg") {
    if (!file) return;
    syncFloatingButtonUI(false, "Scanning receipt...");
    try {
      const fd = new FormData();
      fd.append("file", file, file.name || filename);
      fd.append("require_confirmation", shouldConfirm() ? "true" : "false");
      const res = await apiFetch("/api/ingest/ocr", { method: "POST", body: fd });
      showIngestPreview(res);
      showToast(res.status === "confirmed" ? "Receipt parsed and posted!" : "Receipt parsed and queued for confirmation.");
      await loadConfirmationsCount();
      if (state.activeView === "dashboard") await loadDashboard();
      else if (state.activeView === "transactions") await loadTransactions();
      else if (state.activeView === "confirmations") await loadConfirmations();
    } catch (err) {
      showToast(err.message);
    } finally {
      syncFloatingButtonUI(false, "");
    }
  }

  function closeCameraModal() {
    if (state.cameraStream) {
      state.cameraStream.getTracks().forEach((t) => t.stop());
      state.cameraStream = null;
    }
    const video = $("camera-video");
    if (video) video.srcObject = null;
    $("camera-modal")?.classList.add("hidden");
  }

  async function triggerCameraCapture() {
    const isCoarsePointer = window.matchMedia?.("(pointer: coarse)")?.matches;
    if (isCoarsePointer || !navigator.mediaDevices?.getUserMedia || !window.isSecureContext) {
      $("ocr-camera-input")?.click();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      state.cameraStream = stream;
      const video = $("camera-video");
      if (video) {
        video.srcObject = stream;
        await video.play().catch(() => {});
      }
      $("camera-modal")?.classList.remove("hidden");
    } catch {
      $("ocr-camera-input")?.click();
    }
  }

  $("ocr-file-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = $("ocr-file-input").files[0];
    await submitOcrFile(file);
  });

  $("ocr-camera-btn")?.addEventListener("click", triggerCameraCapture);
  $("ocr-camera-input")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (file) {
      await submitOcrFile(file, file.name || "receipt-photo.jpg");
      e.target.value = "";
    }
  });
  $("camera-cancel-btn")?.addEventListener("click", closeCameraModal);
  $("camera-file-fallback-btn")?.addEventListener("click", () => {
    closeCameraModal();
    $("ocr-camera-input")?.click();
  });
  $("camera-snap-btn")?.addEventListener("click", async () => {
    const video = $("camera-video");
    const canvas = $("camera-snap-canvas");
    if (!video || !canvas || !video.videoWidth) {
      showToast("Camera not ready yet.");
      return;
    }
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    closeCameraModal();
    canvas.toBlob(
      async (blob) => {
        if (!blob) {
          showToast("Failed to capture image.");
          return;
        }
        await submitOcrFile(blob, "receipt-capture.jpg");
      },
      "image/jpeg",
      0.92
    );
  });

  const savedVoiceLang = localStorage.getItem("fintrack_voice_lang");
  $("voice-language-select").value = savedVoiceLang === "ta" || savedVoiceLang === "en" ? savedVoiceLang : "ta";
  $("voice-language-select").addEventListener("change", (e) => {
    localStorage.setItem("fintrack_voice_lang", e.target.value);
  });

  function voiceOutcomeToast(res, defaultPostedMsg, defaultQueuedMsg) {
    if (res.status === "confirmed") {
      showToast(defaultPostedMsg);
      return;
    }
    if (shouldConfirm()) {
      showToast(defaultQueuedMsg);
      return;
    }
    const errs = res.validation?.errors || [];
    showToast(
      errs.length
        ? `Sent to confirmation queue: ${errs.join(" ")}`
        : "Sent to confirmation queue for review."
    );
  }

  $("voice-file-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = $("voice-file-input").files[0];
    if (!file) return;
    try {
      const fd = new FormData();
      const lang = $("voice-language-select").value || "ta";
      fd.append("file", file);
      fd.append("language", lang);
      fd.append("require_confirmation", shouldConfirm() ? "true" : "false");
      if (lang === "ta") fd.append("task", "translate");
      const res = await apiFetch("/api/ingest/voice", { method: "POST", body: fd });
      showIngestPreview(res);
      voiceOutcomeToast(res, "Audio transcribed and posted!", "Audio transcribed and queued for confirmation.");
      await loadConfirmationsCount();
    } catch (err) {
      showToast(err.message);
    }
  });

  function startMicWave(labelText, stream = null) {
    const waveBox = $("mic-wave");
    const waveLabel = $("mic-wave-label");
    const bars = Array.from(document.querySelectorAll("#mic-wave-bars .wave-bar"));
    if (!waveBox) return;

    waveLabel.textContent = labelText || "Listening...";
    waveBox.classList.remove("hidden");

    if (!isMobileDevice() && stream && (window.AudioContext || window.webkitAudioContext)) {
      waveBox.classList.remove("css-animated");
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        const ctx = new AudioCtx();
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        const src = ctx.createMediaStreamSource(stream);
        src.connect(analyser);
        state.audioCtx = ctx;
        const dataArr = new Uint8Array(analyser.frequencyBinCount);

        const tick = () => {
          analyser.getByteFrequencyData(dataArr);
          bars.forEach((bar, idx) => {
            const val = dataArr[idx % dataArr.length] || 0;
            const h = Math.max(6, Math.min(28, Math.round((val / 255) * 26) + 6));
            bar.style.height = `${h}px`;
          });
          state.waveAnimId = requestAnimationFrame(tick);
        };
        tick();
        return;
      } catch {
        // Fallback to CSS animation if AudioContext fails
      }
    }

    waveBox.classList.add("css-animated");
  }

  function stopMicWave() {
    if (state.waveAnimId) {
      cancelAnimationFrame(state.waveAnimId);
      state.waveAnimId = null;
    }
    if (state.audioCtx) {
      try {
        state.audioCtx.close();
      } catch {
        // ignore
      }
      state.audioCtx = null;
    }
    const waveBox = $("mic-wave");
    if (waveBox) {
      waveBox.classList.add("hidden");
      waveBox.classList.remove("css-animated");
    }
    document.querySelectorAll("#mic-wave-bars .wave-bar").forEach((b) => {
      b.style.height = "";
    });
  }

  function setFloatingVoiceUI(active, pillText = "") {
    syncFloatingButtonUI(active, pillText);
  }

  function setVoiceActive(active, statusText = "") {
    state.isVoiceCapturing = active;
    $("mic-record-btn")?.classList.toggle("hidden", active);
    $("mic-stop-btn")?.classList.toggle("hidden", !active);
    if (statusText && $("mic-status")) {
      $("mic-status").textContent = statusText;
    }
    setFloatingVoiceUI(active, active ? (statusText || "Listening...") : "");
  }

  async function refreshAfterVoiceCapture() {
    await loadConfirmationsCount();
    if (state.activeView === "dashboard") await loadDashboard();
    else if (state.activeView === "transactions") await loadTransactions();
    else if (state.activeView === "confirmations") await loadConfirmations();
  }

  async function startVoiceMediaRecorder() {
    if (!navigator.mediaDevices?.getUserMedia) {
      const msg = "Microphone API unavailable in this browser. Open http://127.0.0.1:8000 in Chrome/Edge or upload an audio file below.";
      if ($("mic-status")) $("mic-status").textContent = msg;
      showToast(msg);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.recordedChunks = [];
      const preferredTypes = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
      const mimeType = preferredTypes.find((t) => window.MediaRecorder?.isTypeSupported?.(t)) || "";
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      state.mediaRecorder = recorder;
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) state.recordedChunks.push(ev.data);
      };
      recorder.onstop = async () => {
        stopMicWave();
        stream.getTracks().forEach((t) => t.stop());
        state.mediaRecorder = null;
        const actualType = recorder.mimeType || mimeType || "audio/webm";
        const ext = actualType.includes("mp4") ? "m4a" : actualType.includes("ogg") ? "ogg" : "webm";
        const blob = new Blob(state.recordedChunks, { type: actualType });
        if (!blob.size) {
          setVoiceActive(false, "No audio recorded. Please speak clearly before stopping.");
          return;
        }
        const fd = new FormData();
        const curLang = $("voice-language-select")?.value || localStorage.getItem("fintrack_voice_lang") || "ta";
        fd.append("file", blob, `mic-recording.${ext}`);
        fd.append("language", curLang);
        fd.append("require_confirmation", shouldConfirm() ? "true" : "false");
        if (curLang === "ta") fd.append("task", "translate");
        const procMsg = curLang === "ta" ? "Converting Tamil audio to English..." : "Transcribing audio...";
        setVoiceActive(false, procMsg);
        setFloatingVoiceUI(false, procMsg);
        try {
          const res = await apiFetch("/api/ingest/voice", { method: "POST", body: fd });
          showIngestPreview(res);
          voiceOutcomeToast(res, "Voice recording posted!", "Voice recording queued for confirmation.");
          if ($("mic-status")) $("mic-status").textContent = `Transcribed: "${res.transcript}"`;
          setFloatingVoiceUI(false, "");
          await refreshAfterVoiceCapture();
        } catch (err) {
          if ($("mic-status")) $("mic-status").textContent = err.message;
          setFloatingVoiceUI(false, "");
          showToast(err.message);
        }
      };
      recorder.start();
      startMicWave("Recording...", stream);
      setVoiceActive(true, "Recording... Speak item, amount, and merchant.");
    } catch (err) {
      const name = err?.name || "";
      let hint = `Microphone permission denied (${err.message}).`;
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        hint =
          "Microphone blocked: allow mic access in your browser's address-bar site settings, check Windows Settings > Privacy & security > Microphone, or upload an audio file below.";
      } else if (name === "NotFoundError") {
        hint = "No microphone device detected. Plug in/enable a mic or upload an audio file below.";
      }
      setVoiceActive(false, hint);
      showToast(hint);
    }
  }

  async function startVoiceCapture() {
    if (!window.isSecureContext) {
      const msg = "Microphone requires http://localhost:8000, http://127.0.0.1:8000, or HTTPS.";
      if ($("mic-status")) $("mic-status").textContent = msg;
      showToast(msg);
      return;
    }

    const lang = $("voice-language-select")?.value || localStorage.getItem("fintrack_voice_lang") || "ta";
    const isTa = lang === "ta";
    const langLabel = isTa ? "Tamil" : "English";
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

    if (SpeechRec) {
      try {
        const rec = new SpeechRec();
        rec.lang = isTa ? "ta-IN" : "en-IN";
        rec.continuous = !isMobileDevice();
        rec.interimResults = true;
        state.speechRecognition = rec;
        state.speechFinalText = "";
        state.speechInterimText = "";
        let fellBackToRecorder = false;
        let speechErrored = false;

        rec.onresult = (ev) => {
          let finalStr = "";
          let interimStr = "";
          for (let i = 0; i < ev.results.length; i++) {
            const res = ev.results[i];
            if (res.isFinal) {
              finalStr += res[0].transcript + " ";
            } else {
              interimStr += res[0].transcript + " ";
            }
          }
          state.speechFinalText = finalStr.trim();
          state.speechInterimText = interimStr.trim();
          const preview = [state.speechFinalText, state.speechInterimText].filter(Boolean).join(" ");
          const statusMsg = preview ? `Captured (${langLabel}): "${preview}"` : `Listening in ${langLabel}...`;
          if ($("mic-status")) $("mic-status").textContent = statusMsg;
          setFloatingVoiceUI(true, preview || `Listening (${langLabel})...`);
        };

        rec.onerror = async (ev) => {
          stopMicWave();
          state.speechRecognition = null;
          if (
            ev.error === "network" ||
            ev.error === "service-not-allowed" ||
            ev.error === "language-not-supported" ||
            ev.error === "audio-capture"
          ) {
            fellBackToRecorder = true;
            setVoiceActive(false, "Switching to audio recorder...");
            await new Promise((r) => setTimeout(r, 180));
            await startVoiceMediaRecorder();
            return;
          }
          speechErrored = true;
          const msg =
            ev.error === "not-allowed" || ev.error === "permission-denied"
              ? "Microphone blocked: tap the lock/site-settings icon in your browser address bar to allow Microphone."
              : ev.error === "no-speech"
                ? `No ${langLabel} speech heard. Tap mic and speak closer to your phone.`
                : `Voice capture error (${ev.error}). Try again or upload an audio file below.`;
          setVoiceActive(false, msg);
          showToast(msg);
        };

        rec.onend = async () => {
          if (fellBackToRecorder || speechErrored) return;
          stopMicWave();
          state.speechRecognition = null;
          const spokenTranscript = (state.speechFinalText || state.speechInterimText || "").trim();
          if (!spokenTranscript) {
            setVoiceActive(false, `No ${langLabel} speech captured. Try again or upload an audio file.`);
            return;
          }
          const convMsg = isTa
            ? `Converting Tamil to English: "${spokenTranscript}"...`
            : `Parsing "${spokenTranscript}"...`;
          setVoiceActive(false, convMsg);
          setFloatingVoiceUI(false, isTa ? "Converting & saving..." : "Saving...");
          try {
            const res = await apiFetch("/api/ingest/voice-text", {
              method: "POST",
              body: JSON.stringify({
                text: spokenTranscript,
                language: isTa ? "ta" : "en",
                voice_engine: isTa ? "google-web-speech:ta-IN" : "browser-speech:en-IN",
                require_confirmation: shouldConfirm(),
              }),
            });
            showIngestPreview(res);
            voiceOutcomeToast(
              res,
              isTa ? "Tamil speech converted to English and posted!" : "Voice entry posted!",
              isTa ? "Tamil speech converted to English and queued." : "Voice entry queued for confirmation."
            );
            if ($("mic-status")) {
              $("mic-status").textContent = isTa
                ? `Tamil: "${res.original_transcript || spokenTranscript}" -> English: "${res.transcript}"`
                : `Parsed: "${res.transcript}"`;
            }
            setFloatingVoiceUI(false, "");
            await refreshAfterVoiceCapture();
          } catch (err) {
            if ($("mic-status")) $("mic-status").textContent = err.message;
            setFloatingVoiceUI(false, "");
            showToast(err.message);
          }
        };

        rec.start();
        startMicWave(`Listening (${langLabel})...`);
        setVoiceActive(true, `Listening in ${langLabel}... Speak now.`);
        return;
      } catch {
        state.speechRecognition = null;
      }
    }

    await startVoiceMediaRecorder();
  }

  function stopVoiceCapture() {
    stopMicWave();
    setVoiceActive(false);
    if (state.speechRecognition) {
      state.speechRecognition.stop();
    }
    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
      state.mediaRecorder.stop();
    }
  }

  // Microphone recording: Web Speech ta-IN for Tamil -> English (with MediaRecorder fallback), audio recording for English
  $("mic-record-btn")?.addEventListener("click", startVoiceCapture);
  $("mic-stop-btn")?.addEventListener("click", stopVoiceCapture);
  $("floating-voice-btn")?.addEventListener("click", () => {
    const mode = state.fabMode || localStorage.getItem("fintrack_fab_mode") || "voice";
    if (mode === "camera") {
      triggerCameraCapture();
      return;
    }
    if (mode === "off") return;
    if (state.isVoiceCapturing) {
      stopVoiceCapture();
    } else {
      startVoiceCapture();
    }
  });
}

// --- Confirmations ---
async function loadConfirmations() {
  const data = await apiFetch("/api/confirmations?status=pending");
  const items = data.items || [];
  updatePendingBadge(items.length);

  const container = $("confirmations-list");
  container.innerHTML = "";
  if (items.length === 0) {
    container.innerHTML = `<article class="card muted">No pending confirmations right now.</article>`;
    return;
  }

  const categories = Object.keys(state.categoriesCatalog);
  items.forEach((c) => {
    const card = document.createElement("article");
    card.className = "conf-card";
    card.dataset.confId = c.id;

    const warningsHtml = (c.warnings || [])
      .map((w) => `<div class="alert alert-warn">${escapeHtml(w)}</div>`)
      .join("");
    const errorsHtml = (c.errors || [])
      .map((e) => `<div class="alert alert-error">${escapeHtml(e)}</div>`)
      .join("");
    const catOptions = categories
      .map(
        (cat) =>
          `<option value="${escapeHtml(cat)}" ${cat === c.category ? "selected" : ""}>${escapeHtml(cat)}</option>`
      )
      .join("");

    card.innerHTML = `
      <div class="list-row" style="border:none;padding:0;background:transparent">
        <div>
          <span class="badge badge-neutral">${escapeHtml(c.source).toUpperCase()}</span>
          <span class="badge ${c.confidence >= 0.7 ? "badge-healthy" : "badge-warning"}">
            ${Math.round((c.confidence || 0) * 100)}% confidence (${escapeHtml(c.classification_source)})
          </span>
        </div>
        <span class="muted">${escapeHtml(c.created_at?.slice(0, 19).replace("T", " "))}</span>
      </div>
      ${errorsHtml}
      ${warningsHtml}
      <div class="conf-grid">
        <label><span>Type</span>
          <select class="cf-type">
            <option value="expense" ${c.type === "expense" ? "selected" : ""}>Expense</option>
            <option value="income" ${c.type === "income" ? "selected" : ""}>Income</option>
          </select>
        </label>
        <label><span>Amount (${escapeHtml(getCurrencyMeta(state.currency).symbol)})</span><input class="cf-amount" type="number" step="0.01" value="${Number(c.amount || 0).toFixed(2)}" /></label>
        <label><span>Merchant</span><input class="cf-merchant" type="text" value="${escapeHtml(c.merchant)}" /></label>
        <label><span>Item</span><input class="cf-item" type="text" value="${escapeHtml(c.item)}" /></label>
        <label><span>Date</span><input class="cf-date" type="date" value="${escapeHtml(c.date)}" /></label>
        <label><span>Category</span><select class="cf-category">${catOptions}</select></label>
        <label><span>Subcategory</span><input class="cf-subcategory" type="text" value="${escapeHtml(c.subcategory)}" /></label>
      </div>
      ${c.raw_text ? `<div class="muted">Raw: ${escapeHtml(c.raw_text.slice(0, 180))}</div>` : ""}
      <div class="list-row" style="border:none;padding:0;background:transparent">
        <label class="checkbox-row">
          <input class="cf-save-map" type="checkbox" checked />
          <span>Save merchant mapping on approve</span>
        </label>
        <div class="header-actions">
          <button class="btn btn-danger btn-sm cf-reject" type="button">Reject</button>
          <button class="btn btn-primary btn-sm cf-approve" type="button">Approve &amp; Post</button>
        </div>
      </div>
    `;

    card.querySelector(".cf-approve").addEventListener("click", async () => {
      try {
        await apiFetch(`/api/confirmations/${c.id}/approve`, {
          method: "POST",
          body: JSON.stringify({
            type: card.querySelector(".cf-type").value,
            amount: parseFloat(card.querySelector(".cf-amount").value),
            merchant: card.querySelector(".cf-merchant").value.trim(),
            item: card.querySelector(".cf-item").value.trim(),
            date: card.querySelector(".cf-date").value,
            category: card.querySelector(".cf-category").value,
            subcategory: card.querySelector(".cf-subcategory").value.trim(),
            save_merchant_mapping: card.querySelector(".cf-save-map").checked,
          }),
        });
        showToast("Transaction approved and posted.");
        await loadConfirmations();
      } catch (err) {
        showToast(err.message);
      }
    });

    card.querySelector(".cf-reject").addEventListener("click", async () => {
      try {
        await apiFetch(`/api/confirmations/${c.id}/reject`, { method: "POST" });
        showToast("Draft rejected.");
        await loadConfirmations();
      } catch (err) {
        showToast(err.message);
      }
    });

    container.appendChild(card);
  });
}

// --- Transactions History ---
function txFilterParams() {
  const params = new URLSearchParams();
  if ($("tx-search").value.trim()) params.set("q", $("tx-search").value.trim());
  if ($("tx-filter-type").value) params.set("type", $("tx-filter-type").value);
  if ($("tx-filter-category").value) params.set("category", $("tx-filter-category").value);
  if ($("tx-filter-start").value) params.set("start_date", $("tx-filter-start").value);
  if ($("tx-filter-end").value) params.set("end_date", $("tx-filter-end").value);
  return params.toString();
}

async function loadTransactions() {
  const qs = txFilterParams();
  const data = await apiFetch(`/api/transactions${qs ? "?" + qs : ""}`);
  const tbody = $("transactions-tbody");
  tbody.innerHTML = "";

  (data.items || []).forEach((tx) => {
    const tr = document.createElement("tr");
    const amtClass = tx.type === "income" ? "positive" : "negative";
    const sign = tx.type === "income" ? "+" : "-";
    tr.innerHTML = `
      <td>${escapeHtml(tx.date)}</td>
      <td>${escapeHtml(tx.merchant || "—")}</td>
      <td>${escapeHtml(tx.item)}</td>
      <td>${escapeHtml(tx.category)} <span class="muted">&middot; ${escapeHtml(tx.subcategory)}</span></td>
      <td><span class="badge badge-neutral">${escapeHtml(tx.source)}</span></td>
      <td class="right ${amtClass}"><strong>${sign}${formatMoney(tx.amount, state.currency)}</strong></td>
      <td>
        <button class="btn btn-ghost btn-sm tx-edit" type="button">Edit</button>
        <button class="btn btn-danger btn-sm tx-del" type="button">Delete</button>
      </td>
    `;
    tr.querySelector(".tx-edit").addEventListener("click", () => openEditModal(tx));
    tr.querySelector(".tx-del").addEventListener("click", async () => {
      try {
        await apiFetch(`/api/transactions/${tx.id}`, { method: "DELETE" });
        showToast("Transaction deleted.");
        await loadTransactions();
      } catch (err) {
        showToast(err.message);
      }
    });
    tbody.appendChild(tr);
  });

  if ((data.items || []).length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No matching transactions found.</td></tr>`;
  }
}

function openEditModal(tx, kind = "transaction") {
  state.editTarget = { id: tx.id, kind };
  $("edit-tx-id").value = tx.id;
  $("edit-tx-type").value = tx.type || "expense";
  $("edit-tx-amount").value = Number(tx.amount || 0).toFixed(2);
  $("edit-tx-merchant").value = tx.merchant || "";
  $("edit-tx-item").value = tx.item || "";
  $("edit-tx-date").value = tx.date || todayIsoStr();
  $("edit-tx-category").value = tx.category || "Uncategorized";
  $("edit-tx-subcategory").value = tx.subcategory || "General";
  $("edit-tx-description").value = tx.description || "";
  $("edit-modal").classList.remove("hidden");
}

function setupTransactionsAndRules() {
  $("tx-filter-btn").addEventListener("click", loadTransactions);
  $("tx-search").addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadTransactions();
  });

  $("export-csv-btn").addEventListener("click", async () => {
    try {
      const qs = txFilterParams();
      const csvText = await apiFetch(`/api/transactions/export/csv${qs ? "?" + qs : ""}`);
      const blob = new Blob([csvText], { type: "text/csv" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "fintrack_transactions.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showToast(err.message);
    }
  });

  $("edit-cancel-btn").addEventListener("click", () => $("edit-modal").classList.add("hidden"));
  $("edit-tx-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("edit-tx-id").value;
    const isConfirmation = state.editTarget?.kind === "confirmation";
    const endpoint = isConfirmation ? `/api/confirmations/${id}` : `/api/transactions/${id}`;
    try {
      const updated = await apiFetch(endpoint, {
        method: "PATCH",
        body: JSON.stringify({
          type: $("edit-tx-type").value,
          amount: parseFloat($("edit-tx-amount").value),
          merchant: $("edit-tx-merchant").value.trim(),
          item: $("edit-tx-item").value.trim(),
          date: $("edit-tx-date").value,
          category: $("edit-tx-category").value,
          subcategory: $("edit-tx-subcategory").value.trim(),
          description: $("edit-tx-description").value.trim(),
        }),
      });
      $("edit-modal").classList.add("hidden");
      showToast(isConfirmation ? "Draft updated." : "Transaction updated.");

      if (isConfirmation && state.latestCapture?.confirmation?.id === id) {
        state.latestCapture.confirmation = updated;
        state.latestCapture.validation = {
          is_valid: !(updated.errors || []).length,
          errors: updated.errors || [],
          warnings: updated.warnings || [],
          duplicates: updated.duplicates || [],
        };
        showIngestPreview(state.latestCapture);
      } else if (!isConfirmation && state.latestCapture?.transaction?.id === id) {
        state.latestCapture.transaction = updated;
        state.latestCapture.validation = null;
        showIngestPreview(state.latestCapture);
      }

      if (state.activeView === "transactions") await loadTransactions();
      if (state.activeView === "confirmations") await loadConfirmations();
      if (state.activeView === "dashboard") await loadDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Dashboard controls & budgets
  $("refresh-dashboard-btn").addEventListener("click", loadDashboard);
  $("dashboard-month").addEventListener("change", loadDashboard);

  $("budget-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/analytics/budgets", {
        method: "POST",
        body: JSON.stringify({
          category: $("budget-category").value,
          monthly_limit: parseFloat($("budget-limit").value),
        }),
      });
      $("budget-limit").value = "";
      showToast("Budget saved.");
      await loadDashboard();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("budgets-list").addEventListener("click", async (e) => {
    const id = e.target?.dataset?.delBudget;
    if (!id) return;
    await apiFetch(`/api/analytics/budgets/${id}`, { method: "DELETE" });
    showToast("Budget removed.");
    await loadDashboard();
  });

  // Confirmations actions
  $("refresh-confirmations-btn").addEventListener("click", loadConfirmations);
  $("approve-all-btn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/confirmations/approve-all", { method: "POST" });
      showToast(`Approved ${res.approved_count} item(s).`);
      await loadConfirmations();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Merchant mappings & Rules
  $("merchant-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/categories/merchants", {
        method: "POST",
        body: JSON.stringify({
          merchant: $("map-merchant").value.trim(),
          category: $("map-category").value,
          subcategory: $("map-subcategory").value.trim() || "General",
        }),
      });
      $("map-merchant").value = "";
      showToast("Merchant mapping saved.");
      await loadCategories();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("merchant-mappings-list").addEventListener("click", async (e) => {
    const id = e.target?.dataset?.delMap;
    if (!id) return;
    await apiFetch(`/api/categories/merchants/${id}`, { method: "DELETE" });
    await loadCategories();
  });

  $("rule-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/categories/rules", {
        method: "POST",
        body: JSON.stringify({
          name: $("rule-name").value.trim(),
          priority: parseInt($("rule-priority").value || "100", 10),
          pattern: $("rule-pattern").value.trim(),
          match_field: $("rule-field").value,
          category: $("rule-category").value,
          subcategory: $("rule-subcategory").value.trim() || "General",
          is_regex: $("rule-regex").checked,
        }),
      });
      $("rule-name").value = "";
      $("rule-pattern").value = "";
      showToast("Rule added.");
      await loadCategories();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("rules-list").addEventListener("click", async (e) => {
    const id = e.target?.dataset?.delRule;
    if (!id) return;
    await apiFetch(`/api/categories/rules/${id}`, { method: "DELETE" });
    await loadCategories();
  });

  $("classifier-test-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch("/api/categories/test", {
        method: "POST",
        body: JSON.stringify({
          text: $("test-text").value,
          type: $("test-type").value,
        }),
      });
      $("classifier-test-output").classList.remove("hidden");
      $("classifier-test-output").textContent = JSON.stringify(res, null, 2);
    } catch (err) {
      showToast(err.message);
    }
  });

  async function saveUserSettings(payload, toastMessage) {
    if (payload.currency) {
      state.currency = payload.currency;
      localStorage.setItem("fintrack_currency", payload.currency);
      if (state.user) state.user.currency = payload.currency;
      syncCurrencyUI();
      if (state.activeView === "dashboard") await loadDashboard();
      if (state.activeView === "transactions") await loadTransactions();
      if (state.activeView === "confirmations") await loadConfirmations();
    }
    if (payload.ai_mode) {
      state.aiMode = payload.ai_mode;
      localStorage.setItem("fintrack_ai_mode", payload.ai_mode);
      if (state.user) state.user.ai_mode = payload.ai_mode;
      syncCurrencyUI();
    }
    if (payload.fab_mode) {
      state.fabMode = payload.fab_mode;
      localStorage.setItem("fintrack_fab_mode", payload.fab_mode);
      if (state.user) state.user.fab_mode = payload.fab_mode;
      syncCurrencyUI();
    }
    try {
      const updated = await apiFetch("/api/auth/settings", {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      state.user = updated;
      if (updated.currency) {
        state.currency = updated.currency;
        localStorage.setItem("fintrack_currency", updated.currency);
      }
      if (updated.ai_mode) {
        state.aiMode = updated.ai_mode;
        localStorage.setItem("fintrack_ai_mode", updated.ai_mode);
      }
      if (updated.fab_mode) {
        state.fabMode = updated.fab_mode;
        localStorage.setItem("fintrack_fab_mode", updated.fab_mode);
      }
      $("user-name-label").textContent = updated.name || "User";
      syncCurrencyUI();
      if (state.activeView === "dashboard") await loadDashboard();
      if (state.activeView === "transactions") await loadTransactions();
      if (state.activeView === "confirmations") await loadConfirmations();
      if (state.activeView === "assistant") await loadAssistantStatus();
      showToast(toastMessage);
    } catch (err) {
      showToast(payload.currency || payload.ai_mode || payload.fab_mode ? `${toastMessage} (restart server to persist in DB)` : err.message);
    }
  }

  $("settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    await saveUserSettings(
      {
        name: $("settings-name").value.trim(),
        currency: $("settings-currency").value,
        ai_mode: $("settings-ai-mode").value,
        fab_mode: $("settings-fab-mode").value,
      },
      "Settings saved."
    );
  });

  $("refresh-settings-status-btn")?.addEventListener("click", async () => {
    await Promise.all([loadHealth(), loadEngines(), loadAssistantStatus()]);
    showToast("Service status refreshed.");
  });

  $("assistant-mode-select")?.addEventListener("change", async (e) => {
    const mode = e.target.value;
    await saveUserSettings(
      { ai_mode: mode },
      mode === "qwen" ? "Switched AI Assistant to AI Model Mode" : "Switched AI Assistant to Standard Mode"
    );
  });

  $("assistant-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state.askAbortController) {
      state.askAbortController.abort();
      return;
    }
    const q = $("assistant-input").value.trim();
    if (!q) return;
    $("assistant-input").value = "";
    await askAssistantQuestion(q);
  });

  $("assistant-send-btn")?.addEventListener("click", (e) => {
    if (state.askAbortController) {
      e.preventDefault();
      state.askAbortController.abort();
    }
  });

  function startAssistantWave(labelText, stream = null) {
    const waveBox = $("assistant-mic-wave");
    const waveLabel = $("assistant-wave-label");
    const bars = Array.from(document.querySelectorAll("#assistant-wave-bars .wave-bar"));
    if (!waveBox) return;
    waveLabel.textContent = labelText || "Listening...";
    waveBox.classList.remove("hidden");

    if (!isMobileDevice() && stream && (window.AudioContext || window.webkitAudioContext)) {
      waveBox.classList.remove("css-animated");
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        const ctx = new AudioCtx();
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        const src = ctx.createMediaStreamSource(stream);
        src.connect(analyser);
        state.askAudioCtx = ctx;
        const dataArr = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          analyser.getByteFrequencyData(dataArr);
          bars.forEach((bar, idx) => {
            const val = dataArr[idx % dataArr.length] || 0;
            const h = Math.max(6, Math.min(28, Math.round((val / 255) * 26) + 6));
            bar.style.height = `${h}px`;
          });
          state.askWaveAnimId = requestAnimationFrame(tick);
        };
        tick();
        return;
      } catch {
        // fallback to CSS wave
      }
    }
    waveBox.classList.add("css-animated");
  }

  function stopAssistantWave() {
    if (state.askWaveAnimId) {
      cancelAnimationFrame(state.askWaveAnimId);
      state.askWaveAnimId = null;
    }
    if (state.askAudioCtx) {
      try {
        state.askAudioCtx.close();
      } catch {
        // ignore
      }
      state.askAudioCtx = null;
    }
    const waveBox = $("assistant-mic-wave");
    if (waveBox) {
      waveBox.classList.add("hidden");
      waveBox.classList.remove("css-animated");
    }
    document.querySelectorAll("#assistant-wave-bars .wave-bar").forEach((b) => {
      b.style.height = "";
    });
  }

  function resetAssistantVoiceUI() {
    state.askListening = false;
    stopAssistantWave();
    const btn = $("assistant-voice-btn");
    if (btn) {
      btn.textContent = "Mic Ask";
      btn.classList.remove("btn-danger");
      btn.classList.add("btn-secondary");
    }
  }

  async function startAssistantMediaRecorder(lang) {
    if (!navigator.mediaDevices?.getUserMedia) {
      resetAssistantVoiceUI();
      showToast("Microphone API unavailable in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.askChunks = [];
      const preferredTypes = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
      const mimeType = preferredTypes.find((t) => window.MediaRecorder?.isTypeSupported?.(t)) || "";
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      state.askRecorder = recorder;
      state.askListening = true;

      const btn = $("assistant-voice-btn");
      btn.textContent = "Stop & Ask";
      btn.classList.remove("btn-secondary");
      btn.classList.add("btn-danger");
      startAssistantWave(`Recording (${lang === "ta" ? "Tamil" : "English"})... Speak now`, stream);

      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) state.askChunks.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        state.askRecorder = null;
        resetAssistantVoiceUI();
        const actualType = recorder.mimeType || mimeType || "audio/webm";
        const ext = actualType.includes("mp4") ? "m4a" : actualType.includes("ogg") ? "ogg" : "webm";
        const blob = new Blob(state.askChunks, { type: actualType });
        if (!blob.size) return;

        const fd = new FormData();
        fd.append("file", blob, `ask.${ext}`);
        fd.append("language", lang);
        const inp = $("assistant-input");
        const prevPlaceholder = inp.placeholder;
        inp.placeholder = "Transcribing voice query...";
        try {
          const res = await apiFetch("/api/assistant/voice-transcribe", { method: "POST", body: fd });
          inp.placeholder = prevPlaceholder;
          if (res.transcript) {
            inp.value = "";
            await askAssistantQuestion(res.transcript);
          }
        } catch (err) {
          inp.placeholder = prevPlaceholder;
          showToast(err.message);
        }
      };
      recorder.start();
    } catch (err) {
      resetAssistantVoiceUI();
      showToast(`Microphone error (${err.name || "Error"}): ${err.message}`);
    }
  }

  $("assistant-voice-btn")?.addEventListener("click", async () => {
    if (!window.isSecureContext) {
      showToast("Microphone requires http://127.0.0.1:8000, http://localhost:8000, or HTTPS.");
      return;
    }

    // Stop active recording / speech recognition if already listening
    if (state.askListening) {
      if (state.askRec) {
        state.askRec.stop();
        return;
      }
      if (state.askRecorder && state.askRecorder.state !== "inactive") {
        state.askRecorder.stop();
        return;
      }
      resetAssistantVoiceUI();
      return;
    }

    const lang = $("assistant-voice-lang")?.value || "en";
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

    // For Tamil use Google Web Speech (with MediaRecorder fallback if Brave/network blocks Web Speech);
    // for English, try Web Speech or MediaRecorder cleanly.
    if (SpeechRec) {
      try {
        const rec = new SpeechRec();
        rec.lang = lang === "ta" ? "ta-IN" : "en-IN";
        rec.continuous = !isMobileDevice();
        rec.interimResults = true;
        state.askRec = rec;
        state.askListening = true;

        let finalText = "";
        let interimText = "";
        let fellBackToRecorder = false;
        let speechErrored = false;

        const btn = $("assistant-voice-btn");
        btn.textContent = "Stop & Ask";
        btn.classList.remove("btn-secondary");
        btn.classList.add("btn-danger");
        startAssistantWave(`Listening (${lang === "ta" ? "Tamil" : "English"})... Speak now`);

        rec.onresult = (ev) => {
          let f = "";
          let it = "";
          for (let i = 0; i < ev.results.length; i++) {
            const r = ev.results[i];
            if (r.isFinal) f += r[0].transcript + " ";
            else it += r[0].transcript + " ";
          }
          finalText = f.trim();
          interimText = it.trim();
          const live = [finalText, interimText].filter(Boolean).join(" ");
          if (live) $("assistant-input").value = live;
        };

        rec.onerror = async (ev) => {
          state.askRec = null;
          if (
            ev.error === "network" ||
            ev.error === "service-not-allowed" ||
            ev.error === "language-not-supported" ||
            ev.error === "audio-capture"
          ) {
            fellBackToRecorder = true;
            resetAssistantVoiceUI();
            await new Promise((r) => setTimeout(r, 180));
            await startAssistantMediaRecorder(lang);
            return;
          }
          speechErrored = true;
          resetAssistantVoiceUI();
          const errHint =
            ev.error === "not-allowed" || ev.error === "permission-denied"
              ? "Microphone permission denied. Allow mic in browser site settings."
              : `Voice capture error: ${ev.error}`;
          showToast(errHint);
        };

        rec.onend = async () => {
          state.askRec = null;
          if (fellBackToRecorder || speechErrored) return;
          resetAssistantVoiceUI();
          const captured = ($("assistant-input").value || finalText || interimText).trim();
          if (captured) {
            $("assistant-input").value = "";
            await askAssistantQuestion(captured);
          }
        };

        rec.start();
        return;
      } catch {
        state.askRec = null;
        resetAssistantVoiceUI();
      }
    }

    await startAssistantMediaRecorder(lang);
  });
}

async function loadAssistantStatus() {
  try {
    const [status, sugg] = await Promise.all([
      apiFetch("/api/assistant/status"),
      apiFetch("/api/assistant/suggestions"),
    ]);
    const badge = $("assistant-ollama-badge");
    const aiLive = Boolean(status.ollama_running && status.qwen_ready);
    if (badge) {
      if (aiLive) {
        badge.className = "badge badge-healthy";
        badge.textContent = "AI Model Live";
      } else if (status.ollama_running) {
        badge.className = "badge badge-warning";
        badge.textContent = "AI Service Standby";
      } else {
        badge.className = "badge badge-warning";
        badge.textContent = "AI Offline (Standard Mode Active)";
      }
    }

    setLiveStatusPill(
      $("settings-ai-status"),
      aiLive,
      aiLive ? "Live" : status.ollama_running ? "Standby" : "Offline"
    );
    if ($("settings-ai-desc")) {
      $("settings-ai-desc").textContent = aiLive
        ? "AI conversational assistant is online"
        : status.ollama_running
          ? "AI host reachable; standard mode active"
          : "AI model offline; fast standard mode active";
    }

    const chips = $("assistant-chips");
    if (chips && chips.childElementCount === 0) {
      (sugg.suggestions || []).forEach((q) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "prompt-chip";
        btn.textContent = q;
        btn.addEventListener("click", () => askAssistantQuestion(q));
        chips.appendChild(btn);
      });
    }
  } catch {
    // ignore
  }
}

function appendChatMessage(role, htmlOrText, extra = null) {
  const log = $("assistant-messages");
  const wrap = document.createElement("div");
  wrap.className = `chat-msg ${role}`;

  const bubble = document.createElement("div");
  bubble.className = "chat-bubble";
  bubble.textContent = htmlOrText;
  wrap.appendChild(bubble);

  if (extra) {
    if (Array.isArray(extra.transactions) && extra.transactions.length) {
      const details = document.createElement("details");
      details.style.width = "100%";
      details.innerHTML = `<summary class="muted" style="cursor:pointer;">View ${extra.transactions.length} matching transaction(s)</summary>`;
      const tbl = document.createElement("table");
      tbl.style.marginTop = "8px";
      tbl.innerHTML = `<thead><tr><th>Date</th><th>Merchant</th><th>Item</th><th>Category</th><th class="right">Amount</th></tr></thead>`;
      const tb = document.createElement("tbody");
      extra.transactions.forEach((tx) => {
        const tr = document.createElement("tr");
        const sign = tx.type === "income" ? "+" : "-";
        tr.innerHTML = `
          <td>${escapeHtml(tx.date)}</td>
          <td>${escapeHtml(tx.merchant || "—")}</td>
          <td>${escapeHtml(tx.item)}</td>
          <td>${escapeHtml(tx.category)}</td>
          <td class="right">${sign}${formatMoney(tx.amount, extra.currency || state.currency)}</td>
        `;
        tb.appendChild(tr);
      });
      tbl.appendChild(tb);
      details.appendChild(tbl);
      wrap.appendChild(details);
    }
  }

  log.appendChild(wrap);
  log.scrollTop = log.scrollHeight;
  return wrap;
}

function createAssistantLoader(mode) {
  const log = $("assistant-messages");
  const wrap = document.createElement("div");
  wrap.className = "chat-msg assistant";

  const bubble = document.createElement("div");
  bubble.className = "chat-loading-bubble";
  bubble.innerHTML = `
    <span class="spinner" aria-hidden="true"></span>
    <span class="loader-stage-text">Fetching data from database...</span>
    <span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>
  `;
  wrap.appendChild(bubble);
  log.appendChild(wrap);
  log.scrollTop = log.scrollHeight;

  const labelEl = bubble.querySelector(".loader-stage-text");
  const timers = [
    setTimeout(() => {
      if (labelEl) labelEl.textContent = "Processing & calculating totals...";
    }, 650),
    setTimeout(() => {
      if (labelEl) {
        labelEl.textContent =
          mode === "qwen" ? "Generating AI answer..." : "Formatting response...";
      }
    }, 1350),
  ];

  return {
    remove() {
      timers.forEach((t) => clearTimeout(t));
      wrap.remove();
    },
  };
}

async function askAssistantQuestion(question) {
  if (state.askAbortController) {
    state.askAbortController.abort();
  }
  appendChatMessage("user", question);
  const mode = $("assistant-mode-select")?.value || state.aiMode || "qwen";
  const sendBtn = $("assistant-send-btn");
  const voiceBtn = $("assistant-voice-btn");
  const controller = new AbortController();
  state.askAbortController = controller;

  if (sendBtn) {
    sendBtn.type = "button";
    sendBtn.disabled = false;
    sendBtn.textContent = "Stop";
    sendBtn.classList.remove("btn-primary");
    sendBtn.classList.add("btn-danger");
  }
  if (voiceBtn) voiceBtn.disabled = true;

  const loader = createAssistantLoader(mode);
  try {
    const res = await apiFetch("/api/assistant/ask", {
      method: "POST",
      signal: controller.signal,
      body: JSON.stringify({
        question,
        month: $("dashboard-month")?.value || null,
        mode,
      }),
    });
    loader.remove();
    appendChatMessage("assistant", res.reply, res);
  } catch (err) {
    loader.remove();
    if (err?.name === "AbortError") {
      appendChatMessage("assistant", "Request stopped.");
    } else {
      appendChatMessage("assistant", `Error: ${err.message}`);
    }
  } finally {
    if (state.askAbortController === controller) {
      state.askAbortController = null;
    }
    if (sendBtn) {
      sendBtn.type = "submit";
      sendBtn.disabled = false;
      sendBtn.textContent = "Ask";
      sendBtn.classList.remove("btn-danger");
      sendBtn.classList.add("btn-primary");
    }
    if (voiceBtn) voiceBtn.disabled = false;
  }
}

// --- Bootstrap ---
(async function init() {
  setupAuth();
  setupNav();
  setupIngest();
  setupTransactionsAndRules();

  if (state.token) {
    try {
      state.user = await apiFetch("/api/auth/me");
      await enterApp();
    } catch {
      logout();
    }
  }
})();
