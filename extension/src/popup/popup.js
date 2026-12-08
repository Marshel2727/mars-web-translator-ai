const resultSection = document.getElementById("resultSection");
const resultEl = document.getElementById("result");
const statusDot = document.getElementById("statusDot");
const statusText = document.getElementById("statusText");
const gpuPill = document.getElementById("gpuPill");
const autoTranslateToggle = document.getElementById("autoTranslateToggle");
const cacheCountEl = document.getElementById("cacheCount");
const serverCacheCountEl = document.getElementById("serverCacheCount");
const translateBtn = document.getElementById("translateVisibleBtn");
const checkSubtitleBtn = document.getElementById("checkSubtitleBtn");
const restoreBtn = document.getElementById("restoreBtn");
const toggleSiteBtn = document.getElementById("toggleSiteBtn");
const toggleSiteIcon = document.getElementById("toggleSiteIcon");
const toggleSiteLabel = document.getElementById("toggleSiteLabel");
const restoreSubtitleBtn = document.getElementById("restoreSubtitleBtn");
const testApiBtn = document.getElementById("testApiBtn");
const openOptionsLink = document.getElementById("openOptionsLink");
const videoInfoSection = document.getElementById("videoInfoSection");
const modelSelect = document.getElementById("modelSelect");

const viPlatform = document.getElementById("viPlatform");
const viVideoCount = document.getElementById("viVideoCount");
const viSubtitleDetected = document.getElementById("viSubtitleDetected");
const viFormat = document.getElementById("viFormat");
const viLoadMethod = document.getElementById("viLoadMethod");
const viStatus = document.getElementById("viStatus");
const viTracksRow = document.getElementById("viTracksRow");
const viTracks = document.getElementById("viTracks");

const SETTINGS_KEY = "marsTranslatorSettings";
const CACHE_KEY = "marsTranslationCacheV2";
const api = globalThis.MarsTranslator.api;

const PAUSE_SVG = `
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <rect x="6" y="4" width="4" height="16" rx="1" />
    <rect x="14" y="4" width="4" height="16" rx="1" />
  </svg>
`;

const PLAY_SVG = `
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <polygon points="6 3 20 12 6 21 6 3" />
  </svg>
`;

function showResult(message, tone = "info") {
  resultSection.style.display = "block";
  resultEl.textContent = message;
  resultEl.className = "result-box";
  if (tone === "success") {
    resultEl.classList.add("result-success");
  } else if (tone === "error") {
    resultEl.classList.add("result-error");
  }
}

function formatVram(vramBytes) {
  if (typeof vramBytes !== "number" || !Number.isFinite(vramBytes) || vramBytes <= 0) {
    return null;
  }
  const gb = vramBytes / (1024 ** 3);
  if (gb >= 1) {
    return `${gb.toFixed(1).replace(".", ",")} GB`;
  }
  return `${Math.round(vramBytes / (1024 ** 2))} MB`;
}

function describeApiError(error) {
  const messages = {
    AUTH_MISSING: "Token API belum diisi — buka Pengaturan",
    AUTH_INVALID: "Token API tidak valid",
    ORIGIN_FORBIDDEN: "Origin ekstensi ditolak backend",
    NETWORK_ERROR: "Backend lokal tidak terhubung",
    REQUEST_TIMEOUT: "Backend melewati batas waktu",
    HTTP_503: "Backend aktif, tetapi Ollama/model GPU belum siap",
    MODEL_NOT_FOUND: "Model tidak ditemukan di Ollama",
    MODEL_NOT_ACTIVE: "Model request bukan model aktif",
    GPU_REQUIRED: "Model tidak menggunakan GPU",
  };
  return messages[error?.code] || error?.message || "Request backend gagal";
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab || null;
}

// ===== Auto-Translate Toggle =====
async function loadAutoTranslateToggle() {
  try {
    const data = await chrome.storage.sync.get(SETTINGS_KEY);
    const settings = data[SETTINGS_KEY] || {};
    autoTranslateToggle.checked = settings.autoTranslate !== false;
  } catch {
    autoTranslateToggle.checked = true;
  }
}

autoTranslateToggle.addEventListener("change", async () => {
  const enabled = autoTranslateToggle.checked;
  autoTranslateToggle.disabled = true;
  try {
    const data = await chrome.storage.sync.get(SETTINGS_KEY);
    const currentSettings = data[SETTINGS_KEY] || {};
    currentSettings.autoTranslate = enabled;
    await chrome.storage.sync.set({ [SETTINGS_KEY]: currentSettings });
    showResult(
      enabled ? "Terjemahan otomatis diaktifkan." : "Terjemahan otomatis dimatikan.",
      "success",
    );
  } catch (error) {
    autoTranslateToggle.checked = !enabled;
    showResult(`Gagal menyimpan pengaturan otomatis: ${error.message}`, "error");
  } finally {
    autoTranslateToggle.disabled = false;
  }
});

// ===== Health Check =====
async function checkServerHealth() {
  try {
    const health = await api.getHealth();
    const gpuPercent = health.active_model?.gpu_percent;
    const vramText = formatVram(health.active_model?.vram_bytes);

    if (health.status === "ok") {
      const hasGpuPercent = typeof gpuPercent === "number" && Number.isFinite(gpuPercent);
      const isPartialGpu = hasGpuPercent && gpuPercent < 100;

      statusDot.className = isPartialGpu ? "status-dot warning" : "status-dot online";
      statusText.textContent = isPartialGpu
        ? gpuPercent > 0
          ? "Server aktif (sebagian CPU)"
          : "Server aktif (tanpa GPU)"
        : "Server & GPU siap";

      const pillParts = [];
      if (vramText) pillParts.push(vramText);
      if (hasGpuPercent) pillParts.push(`${gpuPercent}% GPU`);

      if (pillParts.length > 0) {
        gpuPill.textContent = pillParts.join(" · ");
        gpuPill.className = `gpu-pill ${isPartialGpu ? "gpu-pill--warning" : "gpu-pill--online"}`;
        gpuPill.style.display = "inline-flex";
      } else {
        gpuPill.style.display = "none";
      }
    } else {
      setOffline("Server terdegradasi");
    }
  } catch (error) {
    setOffline(describeApiError(error));
  }
}

function setOffline(message = "Server tidak terhubung") {
  statusDot.className = "status-dot offline";
  statusText.textContent = message;
  gpuPill.style.display = "none";
}

// ===== Stats =====
async function loadStats() {
  try {
    const data = await chrome.storage.local.get(CACHE_KEY);
    const cache = data[CACHE_KEY];
    cacheCountEl.textContent = cache ? Object.keys(cache).length : "0";
  } catch {
    cacheCountEl.textContent = "—";
  }

  try {
    const stats = await api.getServerCacheStats();
    serverCacheCountEl.textContent = stats.total_entries ?? "—";
  } catch {
    serverCacheCountEl.textContent = "—";
  }
}

function syncSecondaryGridSpan() {
  const siteVisible = toggleSiteBtn.style.display !== "none";
  const restoreSubVisible = restoreSubtitleBtn.style.display !== "none";
  toggleSiteBtn.classList.toggle("btn-card--span2", siteVisible && !restoreSubVisible);
}

function displayVideoInfo(response) {
  videoInfoSection.style.display = "block";
  viPlatform.textContent = response.platform || "—";
  viVideoCount.textContent = response.videoCount != null ? `${response.videoCount} video` : "—";

  if (response.detected) {
    viSubtitleDetected.textContent = "Terdeteksi";
    viSubtitleDetected.className = "info-value subtitle-yes";
  } else {
    viSubtitleDetected.textContent = "Tidak ada";
    viSubtitleDetected.className = "info-value subtitle-no";
  }

  viFormat.textContent = response.subtitleFormat || (response.subtitleDetected ? response.type : "—");
  viLoadMethod.textContent = response.subtitleLoadMethod || "—";

  const statusMap = {
    idle: "Siap",
    translating: "Menerjemahkan...",
    done: "Selesai",
    error: "Gagal",
  };
  viStatus.textContent = statusMap[response.subtitleStatus] || response.subtitleStatus || "—";

  if (response.tracks && response.tracks.length > 0) {
    viTracksRow.style.display = "flex";
    viTracks.textContent = response.tracks.map((t) => `${t.lang || "?"} (${t.kind || "?"})`).join(", ");
  } else {
    viTracksRow.style.display = "none";
  }

  restoreSubtitleBtn.style.display = response.detected ? "flex" : "none";
  syncSecondaryGridSpan();
}

// ===== Translate Visible =====
translateBtn.addEventListener("click", async () => {
  translateBtn.classList.add("loading");
  showResult("Menerjemahkan teks yang terlihat...");

  try {
    const tab = await getActiveTab();
    if (!tab) {
      showResult("Tidak ada tab aktif.", "error");
      return;
    }
    const response = await chrome.tabs.sendMessage(tab.id, { type: "TRANSLATE_VISIBLE_TEXT" });
    if (response?.error) {
      showResult(response.error, "error");
    } else {
      showResult(response?.message || "Halaman berhasil diterjemahkan.", "success");
    }
  } catch (error) {
    showResult(`Gagal: ${error.message}\nMuat ulang halaman web lalu coba lagi.`, "error");
  } finally {
    translateBtn.classList.remove("loading");
    loadStats();
  }
});

// ===== Check Subtitle =====
checkSubtitleBtn.addEventListener("click", async () => {
  checkSubtitleBtn.classList.add("loading");
  showResult("Memeriksa subtitle video...");

  try {
    const tab = await getActiveTab();
    if (!tab) {
      showResult("Tidak ada tab aktif.", "error");
      return;
    }
    const response = await chrome.tabs.sendMessage(tab.id, { type: "CHECK_SUBTITLE_STATUS" });
    displayVideoInfo(response || {});

    if (response && response.detected) {
      showResult(`Subtitle ditemukan (${response.subtitleFormat || response.type}).`, "success");
    } else {
      showResult("Tidak ada subtitle terdeteksi di halaman ini.");
    }
  } catch (error) {
    showResult(`Gagal: ${error.message}\nMuat ulang halaman web lalu coba lagi.`, "error");
  } finally {
    checkSubtitleBtn.classList.remove("loading");
  }
});

// ===== Restore =====
restoreBtn.addEventListener("click", async () => {
  restoreBtn.classList.add("loading");
  showResult("Mengembalikan teks asli...");

  try {
    const tab = await getActiveTab();
    if (!tab) {
      showResult("Tidak ada tab aktif.", "error");
      return;
    }
    const response = await chrome.tabs.sendMessage(tab.id, { type: "RESTORE_ORIGINAL_TEXT" });
    if (response?.error) {
      showResult(response.error, "error");
    } else {
      showResult(response?.message || "Teks asli halaman dipulihkan.", "success");
    }
  } catch (error) {
    showResult(`Gagal: ${error.message}\nMuat ulang halaman web lalu coba lagi.`, "error");
  } finally {
    restoreBtn.classList.remove("loading");
  }
});

// ===== Restore Subtitle =====
restoreSubtitleBtn.addEventListener("click", async () => {
  restoreSubtitleBtn.classList.add("loading");
  showResult("Mengembalikan subtitle asli...");

  try {
    const tab = await getActiveTab();
    if (!tab) {
      showResult("Tidak ada tab aktif.", "error");
      return;
    }
    const response = await chrome.tabs.sendMessage(tab.id, { type: "RESTORE_SUBTITLE" });
    if (response && response.ok) {
      showResult("Subtitle asli dipulihkan. Muat ulang halaman jika masih tampak terjemahan.", "success");
    } else {
      showResult(`Gagal memulihkan subtitle: ${response?.error || "tidak diketahui"}`, "error");
    }
    restoreSubtitleBtn.style.display = "none";
    videoInfoSection.style.display = "none";
    syncSecondaryGridSpan();
  } catch (error) {
    showResult(`Gagal: ${error.message}\nMuat ulang halaman web lalu coba lagi.`, "error");
  } finally {
    restoreSubtitleBtn.classList.remove("loading");
  }
});

// ===== Test API =====
testApiBtn.addEventListener("click", async () => {
  testApiBtn.classList.add("loading");
  showResult("Menguji koneksi ke FastAPI & Ollama...");
  const startedAt = Date.now();

  try {
    const data = await api.translateBatch([
      { id: "1", text: "FastAPI is a modern web framework for building APIs with Python." },
    ]);
    const elapsedMs = Date.now() - startedAt;
    const translated = data?.results?.[0]?.translated_text;
    if (translated) {
      showResult(`Tes API berhasil (${elapsedMs} ms)\n"${translated}"`, "success");
    } else {
      showResult(`Tes API selesai (${elapsedMs} ms), namun hasil kosong.`, "info");
    }
  } catch (error) {
    showResult(`Tes API gagal: ${describeApiError(error)}`, "error");
  } finally {
    testApiBtn.classList.remove("loading");
    loadStats();
  }
});

// ===== Models =====
async function loadModels() {
  try {
    const data = await api.getModels();

    modelSelect.innerHTML = "";
    data.models.forEach((model) => {
      const opt = document.createElement("option");
      opt.value = model;
      opt.textContent = model;
      if (model === data.active_model) {
        opt.selected = true;
      }
      modelSelect.appendChild(opt);
    });
    modelSelect.disabled = data.models.length === 0;
  } catch (error) {
    modelSelect.innerHTML = `<option value="">${describeApiError(error)}</option>`;
    modelSelect.disabled = true;
  }
}

modelSelect.addEventListener("change", async () => {
  const selectedModel = modelSelect.value;
  if (!selectedModel) return;

  modelSelect.disabled = true;
  showResult(`Mengubah model aktif ke "${selectedModel}"...`);

  try {
    const data = await api.setActiveModel(selectedModel);
    showResult(`Model aktif diubah ke ${data.active_model}.`, "success");

    const settingsData = await chrome.storage.sync.get(SETTINGS_KEY);
    const currentSettings = settingsData[SETTINGS_KEY] || {};
    currentSettings.selectedModel = data.active_model;
    await chrome.storage.sync.set({ [SETTINGS_KEY]: currentSettings });

    try {
      const tab = await getActiveTab();
      if (tab?.id) {
        await chrome.tabs.sendMessage(tab.id, {
          type: "MODEL_CHANGED",
          model: data.active_model,
        });
      }
    } catch {
      // Tab aktif mungkin halaman internal browser tanpa content script.
    }

    checkServerHealth();
  } catch (error) {
    showResult(`Gagal mengubah model: ${describeApiError(error)}`, "error");
  } finally {
    modelSelect.disabled = false;
  }
});

// ===== Per-Site Pause Toggle =====
let activeTabHost = null;
let isSitePaused = false;

function isHostMatched(hostname, disabledHosts = []) {
  const host = String(hostname || "").trim().toLowerCase();
  if (!host) return false;
  return disabledHosts.some((entry) => {
    const rule = String(entry || "").trim().toLowerCase();
    return rule && (host === rule || host.endsWith(`.${rule}`));
  });
}

function renderSiteToggle() {
  if (!activeTabHost) {
    toggleSiteBtn.style.display = "none";
    syncSecondaryGridSpan();
    return;
  }
  toggleSiteBtn.style.display = "flex";
  toggleSiteBtn.classList.toggle("is-paused", isSitePaused);
  if (isSitePaused) {
    toggleSiteIcon.innerHTML = PLAY_SVG;
    toggleSiteLabel.textContent = "Aktifkan Situs";
    toggleSiteBtn.title = `Aktifkan kembali di ${activeTabHost}`;
  } else {
    toggleSiteIcon.innerHTML = PAUSE_SVG;
    toggleSiteLabel.textContent = "Jeda Situs";
    toggleSiteBtn.title = `Jeda terjemahan di ${activeTabHost}`;
  }
  syncSecondaryGridSpan();
}

async function initSiteToggle() {
  try {
    const tab = await getActiveTab();
    if (!tab?.url) return;
    const parsed = new URL(tab.url);
    if (!["http:", "https:"].includes(parsed.protocol)) return;

    activeTabHost = parsed.hostname.toLowerCase();
    const settingsData = await chrome.storage.sync.get(SETTINGS_KEY);
    const disabledHosts = settingsData[SETTINGS_KEY]?.disabledHosts || [];
    isSitePaused = isHostMatched(activeTabHost, disabledHosts);
    renderSiteToggle();
  } catch {
    activeTabHost = null;
  }
}

toggleSiteBtn.addEventListener("click", async () => {
  if (!activeTabHost) return;
  toggleSiteBtn.disabled = true;

  try {
    const settingsData = await chrome.storage.sync.get(SETTINGS_KEY);
    const currentSettings = settingsData[SETTINGS_KEY] || {};
    const currentList = Array.isArray(currentSettings.disabledHosts)
      ? currentSettings.disabledHosts.map((h) => String(h).trim().toLowerCase()).filter(Boolean)
      : [];

    let updatedList;
    if (isSitePaused) {
      updatedList = currentList.filter(
        (rule) => !(activeTabHost === rule || activeTabHost.endsWith(`.${rule}`))
      );
      isSitePaused = false;
      showResult(`Terjemahan otomatis diaktifkan kembali untuk ${activeTabHost}.`, "success");
    } else {
      updatedList = currentList.includes(activeTabHost) ? currentList : [...currentList, activeTabHost];
      isSitePaused = true;
      showResult(`Terjemahan otomatis dijeda untuk ${activeTabHost}.`, "info");
    }

    currentSettings.disabledHosts = updatedList;
    await chrome.storage.sync.set({ [SETTINGS_KEY]: currentSettings });
    renderSiteToggle();

    const tab = await getActiveTab();
    if (tab?.id && isSitePaused) {
      try {
        await chrome.tabs.sendMessage(tab.id, { type: "RESTORE_ORIGINAL_TEXT" });
      } catch {
        // Content script tidak tersedia di tab ini.
      }
    }
  } finally {
    toggleSiteBtn.disabled = false;
  }
});

// ===== Options Link =====
openOptionsLink.addEventListener("click", (e) => {
  e.preventDefault();
  chrome.runtime.openOptionsPage();
});

// ===== Init =====
(async () => {
  loadAutoTranslateToggle();
  checkServerHealth();
  loadStats();
  loadModels();
  initSiteToggle();
})();
