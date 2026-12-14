/**
 * FinTrack AI Single Page Application Controller
 */

const state = {
  token: localStorage.getItem("fintrack_token") || "",
  user: null,
  currency: localStorage.getItem("fintrack_currency") || "USD",
  activeView: "dashboard",
  categoriesCatalog: {},
  mediaRecorder: null,
  recordedChunks: [],
  speechRecognition: null,
  speechFinalText: "",
  speechInterimText: "",
  waveAnimId: null,
  audioCtx: null,
};

function $(id) {
  return document.getElementById(id);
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

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(path, { ...options, headers });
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
  localStorage.setItem("fintrack_token", state.token);
  await enterApp();
}

function logout() {
  state.token = "";
  state.user = null;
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
}

async function enterApp() {
  $("auth-view").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
  $("user-name-label").textContent = state.user?.name || "User";
  $("user-email-label").textContent = state.user?.email || "";
  $("dashboard-month").value = currentMonthStr();
  $("manual-date").value = todayIsoStr();
  syncCurrencyUI();

  await Promise.all([loadHealth(), loadCategories(), loadDashboard(), loadConfirmationsCount()]);
}

// --- Navigation ---
function setupNav() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
}

async function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `view-${viewName}`);
  });

  if (viewName === "dashboard") await loadDashboard();
  if (viewName === "ingest") await loadEngines();
  if (viewName === "confirmations") await loadConfirmations();
  if (viewName === "transactions") await loadTransactions();
  if (viewName === "categories") await loadCategories();
  if (viewName === "settings") syncCurrencyUI();
}

// --- Health & Categories ---
async function loadHealth() {
  try {
    const h = await apiFetch("/api/health");
    const badge = $("db-mode-badge");
    badge.textContent = h.db_mode === "mock" ? "In-Memory DB" : "MongoDB";
  } catch {
    // ignore
  }
}

async function loadEngines() {
  try {
    const res = await apiFetch("/api/ingest/engines");
    const ocrLabel = res.ocr?.native_ocria_ready ? "OCRia-nano 1.5 Ready" : "OCR Fallback Active";
    const voiceLabel = res.voice?.audio_decode_ready ? "Whisper Ready" : "Transcript Fallback";
    $("engine-pills").innerHTML = `
      <span class="badge ${res.ocr?.native_ocria_ready ? "badge-healthy" : "badge-warning"}">${ocrLabel}</span>
      <span class="badge ${res.voice?.audio_decode_ready ? "badge-healthy" : "badge-warning"}">${voiceLabel}</span>
    `;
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
  $("ingest-preview").classList.remove("hidden");
  $("ingest-preview-json").textContent = JSON.stringify(data, null, 2);
}

function setupIngest() {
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
        require_confirmation: $("manual-confirm-flag").checked,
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

  $("ocr-file-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = $("ocr-file-input").files[0];
    if (!file) return;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/ingest/ocr", { method: "POST", body: fd });
      showIngestPreview(res);
      showToast("Receipt parsed and queued for confirmation.");
      await loadConfirmationsCount();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("ocr-text-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch("/api/ingest/ocr-text", {
        method: "POST",
        body: JSON.stringify({ text: $("ocr-text-input").value }),
      });
      showIngestPreview(res);
      showToast("OCR text parsed and queued for confirmation.");
      await loadConfirmationsCount();
    } catch (err) {
      showToast(err.message);
    }
  });

  const savedVoiceLang = localStorage.getItem("fintrack_voice_lang");
  $("voice-language-select").value = savedVoiceLang === "ta" || savedVoiceLang === "en" ? savedVoiceLang : "ta";
  $("voice-language-select").addEventListener("change", (e) => {
    localStorage.setItem("fintrack_voice_lang", e.target.value);
  });

  $("voice-file-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = $("voice-file-input").files[0];
    if (!file) return;
    try {
      const fd = new FormData();
      const lang = $("voice-language-select").value || "ta";
      fd.append("file", file);
      fd.append("language", lang);
      if (lang === "ta") fd.append("task", "translate");
      const res = await apiFetch("/api/ingest/voice", { method: "POST", body: fd });
      showIngestPreview(res);
      showToast("Audio transcribed and queued for confirmation.");
      await loadConfirmationsCount();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("voice-text-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch("/api/ingest/voice-text", {
        method: "POST",
        body: JSON.stringify({
          text: $("voice-text-input").value,
          language: $("voice-language-select").value || "ta",
        }),
      });
      showIngestPreview(res);
      showToast("Voice transcript parsed and queued for confirmation.");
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

    if (stream && (window.AudioContext || window.webkitAudioContext)) {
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

  // Microphone recording: Google Speech-to-Text (Web Speech API ta-IN) for Tamil -> English, Whisper for English
  $("mic-record-btn").addEventListener("click", async () => {
    if (!window.isSecureContext) {
      const msg = "Microphone requires http://localhost:8000, http://127.0.0.1:8000, or HTTPS.";
      $("mic-status").textContent = msg;
      showToast(msg);
      return;
    }

    const lang = $("voice-language-select").value || "ta";
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

    // Use Google Speech-to-Text (Web Speech API ta-IN) when Tamil is selected
    if (lang === "ta" && SpeechRec) {
      try {
        const rec = new SpeechRec();
        rec.lang = "ta-IN";
        rec.continuous = true;
        rec.interimResults = true;
        state.speechRecognition = rec;
        state.speechFinalText = "";
        state.speechInterimText = "";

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
          $("mic-status").textContent = preview
            ? `Google Speech (ta-IN): "${preview}"`
            : "Listening in Tamil (ta-IN)...";
        };

        rec.onerror = (ev) => {
          stopMicWave();
          $("mic-stop-btn").classList.add("hidden");
          $("mic-record-btn").classList.remove("hidden");
          state.speechRecognition = null;
          const msg = `Google Speech error (${ev.error}). Check mic permission/internet or use Upload Audio / Transcript Fallback.`;
          $("mic-status").textContent = msg;
          showToast(msg);
        };

        rec.onend = async () => {
          stopMicWave();
          $("mic-stop-btn").classList.add("hidden");
          $("mic-record-btn").classList.remove("hidden");
          state.speechRecognition = null;
          const tamilTranscript = (state.speechFinalText || state.speechInterimText || "").trim();
          if (!tamilTranscript) {
            $("mic-status").textContent = "No Tamil speech captured. Try again or use Transcript Fallback.";
            return;
          }
          $("mic-status").textContent = `Converting Tamil to English: "${tamilTranscript}"...`;
          try {
            const res = await apiFetch("/api/ingest/voice-text", {
              method: "POST",
              body: JSON.stringify({
                text: tamilTranscript,
                language: "ta",
                voice_engine: "google-web-speech:ta-IN",
              }),
            });
            showIngestPreview(res);
            showToast("Tamil speech converted to English and queued.");
            $("mic-status").textContent = `Tamil: "${res.original_transcript || tamilTranscript}" -> English: "${res.transcript}"`;
            await loadConfirmationsCount();
          } catch (err) {
            $("mic-status").textContent = err.message;
            showToast(err.message);
          }
        };

        rec.start();
        startMicWave("Listening (Tamil)...");
        $("mic-record-btn").classList.add("hidden");
        $("mic-stop-btn").classList.remove("hidden");
        $("mic-status").textContent = "Listening in Tamil via Google Speech (ta-IN)... Speak now.";
        return;
      } catch (err) {
        state.speechRecognition = null;
        showToast("Google Speech init failed, falling back to audio recording: " + err.message);
      }
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      const msg = "Microphone API unavailable in this browser. Open http://127.0.0.1:8000 in Chrome/Edge or use Transcript Fallback below.";
      $("mic-status").textContent = msg;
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
        const actualType = recorder.mimeType || mimeType || "audio/webm";
        const ext = actualType.includes("mp4") ? "m4a" : actualType.includes("ogg") ? "ogg" : "webm";
        const blob = new Blob(state.recordedChunks, { type: actualType });
        const fd = new FormData();
        const curLang = $("voice-language-select").value || "ta";
        fd.append("file", blob, `mic-recording.${ext}`);
        fd.append("language", curLang);
        if (curLang === "ta") fd.append("task", "translate");
        $("mic-status").textContent =
          curLang === "ta" ? "Converting Tamil audio to English..." : "Transcribing with Whisper...";
        try {
          const res = await apiFetch("/api/ingest/voice", { method: "POST", body: fd });
          showIngestPreview(res);
          showToast("Voice recording queued for confirmation.");
          $("mic-status").textContent = `Transcribed: "${res.transcript}"`;
          await loadConfirmationsCount();
        } catch (err) {
          $("mic-status").textContent = err.message;
          showToast(err.message);
        }
      };
      recorder.start();
      startMicWave("Recording...", stream);
      $("mic-record-btn").classList.add("hidden");
      $("mic-stop-btn").classList.remove("hidden");
      $("mic-status").textContent = "Recording... Speak merchant, item, amount, and date.";
    } catch (err) {
      const name = err?.name || "";
      let hint = `Microphone permission denied (${err.message}).`;
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        hint =
          "Microphone blocked: allow mic access in your browser's address-bar site settings, check Windows Settings > Privacy & security > Microphone, or open http://127.0.0.1:8000 in Chrome/Edge (IDE embedded browsers block mic). You can also use Upload Audio or Transcript Fallback below.";
      } else if (name === "NotFoundError") {
        hint = "No microphone device detected. Plug in/enable a mic or use Upload Audio / Transcript Fallback below.";
      }
      $("mic-status").textContent = hint;
      showToast(hint);
    }
  });

  $("mic-stop-btn").addEventListener("click", () => {
    stopMicWave();
    if (state.speechRecognition) {
      state.speechRecognition.stop();
    }
    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
      state.mediaRecorder.stop();
    }
    $("mic-stop-btn").classList.add("hidden");
    $("mic-record-btn").classList.remove("hidden");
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

function openEditModal(tx) {
  $("edit-tx-id").value = tx.id;
  $("edit-tx-type").value = tx.type;
  $("edit-tx-amount").value = Number(tx.amount).toFixed(2);
  $("edit-tx-merchant").value = tx.merchant || "";
  $("edit-tx-item").value = tx.item || "";
  $("edit-tx-date").value = tx.date || "";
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
    try {
      await apiFetch(`/api/transactions/${id}`, {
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
      showToast("Transaction updated.");
      await loadTransactions();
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
      $("user-name-label").textContent = updated.name || "User";
      syncCurrencyUI();
      if (state.activeView === "dashboard") await loadDashboard();
      if (state.activeView === "transactions") await loadTransactions();
      if (state.activeView === "confirmations") await loadConfirmations();
      showToast(toastMessage);
    } catch (err) {
      showToast(payload.currency ? `${toastMessage} (restart server to persist in DB)` : err.message);
    }
  }

  $("settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    await saveUserSettings(
      {
        name: $("settings-name").value.trim(),
        currency: $("settings-currency").value,
      },
      "Settings saved."
    );
  });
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
