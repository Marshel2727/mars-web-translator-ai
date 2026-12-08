const SETTINGS_KEY = "marsTranslatorSettings";
const TOKEN_KEY = "marsApiToken";
const CACHE_KEY = "marsTranslationCacheV2";
const LEGACY_CACHE_KEY = "marsTranslationCacheV1";

// ---- Preset definitions ----
const PRESETS = {
  subtitle: {
    numCtx: 2048,
    numPredict: 512,
    temperature: 0.0,
    topP: 0.8,
    keepAlive: "30m",
    label: "Subtitle Video",
  },
  balanced: {
    numCtx: 4096,
    numPredict: 1024,
    temperature: 0.1,
    topP: 0.9,
    keepAlive: "30m",
    label: "Seimbang",
  },
  quality: {
    numCtx: 4096,
    numPredict: 2048,
    temperature: 0.1,
    topP: 0.9,
    keepAlive: "1h",
    label: "Kualitas Tinggi",
  },
};

const DEFAULTS = {
  apiBaseUrl: "http://127.0.0.1:8000",
  maxBatchSize: 20,
  autoTranslate: true,
  disabledHosts: [],
  selectedModel: "",
  // Ollama inference params
  numCtx: 4096,
  numPredict: 1024,
  temperature: 0.1,
  topP: 0.9,
  keepAlive: "30m",
};

function parseDisabledHosts(raw) {
  const entries = Array.isArray(raw) ? raw : String(raw || "").split(/[\r\n,]+/);
  const normalized = [];
  const seen = new Set();

  for (const entry of entries) {
    let candidate = String(entry || "").trim().toLowerCase();
    if (!candidate) continue;

    if (candidate.includes("://")) {
      try {
        candidate = new URL(candidate).hostname.toLowerCase();
      } catch {
        continue;
      }
    } else {
      candidate = candidate.split("/")[0].split(":")[0].trim();
    }

    candidate = candidate.replace(/^\.+|\.+$/g, "");
    if (!candidate || seen.has(candidate)) continue;
    seen.add(candidate);
    normalized.push(candidate);
  }

  return normalized;
}

/**
 * Return the preset key matching the provided Ollama settings, or null if customized.
 */
function detectMatchingPreset(settings) {
  if (!settings || typeof settings !== "object") return null;

  const numCtx = Number(settings.numCtx);
  const numPredict = Number(settings.numPredict);
  const temperature = Number(settings.temperature);
  const topP = Number(settings.topP);
  const keepAlive = String(settings.keepAlive ?? "");

  if (
    !Number.isFinite(numCtx) ||
    !Number.isFinite(numPredict) ||
    !Number.isFinite(temperature) ||
    !Number.isFinite(topP)
  ) {
    return null;
  }

  for (const [key, preset] of Object.entries(PRESETS)) {
    if (
      numCtx === preset.numCtx &&
      numPredict === preset.numPredict &&
      Math.abs(temperature - preset.temperature) < 1e-6 &&
      Math.abs(topP - preset.topP) < 1e-6 &&
      keepAlive === preset.keepAlive
    ) {
      return key;
    }
  }

  return null;
}

if (typeof document !== "undefined") {
  // ---- DOM refs ----
  const apiBaseUrlInput = document.getElementById("apiBaseUrl");
  const maxBatchSizeInput = document.getElementById("maxBatchSize");
  const autoTranslateInput = document.getElementById("autoTranslate");
  const disabledHostsInput = document.getElementById("disabledHosts");
  const disabledHostsChips = document.getElementById("disabledHostsChips");
  const addHostInput = document.getElementById("addHostInput");
  const addHostBtn = document.getElementById("addHostBtn");
  const modelSelectInput = document.getElementById("modelSelect");
  const apiTokenInput = document.getElementById("apiToken");
  const toggleTokenVisibilityBtn = document.getElementById("toggleTokenVisibilityBtn");
  const testConnectionBtn = document.getElementById("testConnectionBtn");
  const connectionStatusEl = document.getElementById("connectionStatus");

  // Ollama parameter controls
  const numCtxSelect = document.getElementById("numCtx");
  const numCtxBadge = document.getElementById("numCtxBadge");
  const numPredictRange = document.getElementById("numPredict");
  const numPredictValue = document.getElementById("numPredictValue");
  const temperatureRange = document.getElementById("temperature");
  const temperatureValue = document.getElementById("temperatureValue");
  const topPRange = document.getElementById("topP");
  const topPValue = document.getElementById("topPValue");
  const keepAliveSelect = document.getElementById("keepAlive");

  // Action bars & buttons
  const actionsBar = document.getElementById("actionsBar");
  const unsavedBadge = document.getElementById("unsavedBadge");
  const saveBtn = document.getElementById("saveBtn");
  const resetBtn = document.getElementById("resetBtn");
  const clearBrowserCacheBtn = document.getElementById("clearBrowserCacheBtn");
  const clearServerCacheBtn = document.getElementById("clearServerCacheBtn");
  const clearTokenBtn = document.getElementById("clearTokenBtn");
  const toast = document.getElementById("toast");

  // Preset buttons
  const presetSubtitle = document.getElementById("presetSubtitle");
  const presetBalanced = document.getElementById("presetBalanced");
  const presetQuality = document.getElementById("presetQuality");
  const presetButtons = [presetSubtitle, presetBalanced, presetQuality];

  const api = globalThis.MarsTranslator?.api;
  let loadedBackendActiveModel = "";
  let toastTimer = null;

  function showToast(message, ok = true) {
    toast.textContent = message;
    toast.style.background = ok
      ? "rgba(139, 92, 246, 0.94)"
      : "rgba(220, 38, 38, 0.88)";
    toast.classList.add("visible");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("visible"), 2800);
  }

  function setUnsavedChanges(dirty) {
    const isDirty = Boolean(dirty);
    unsavedBadge.hidden = !isDirty;
    actionsBar.classList.toggle("has-unsaved", isDirty);
  }

  function updateNumPredictDisplay() {
    numPredictValue.textContent = numPredictRange.value;
  }
  function updateTemperatureDisplay() {
    temperatureValue.textContent = parseFloat(temperatureRange.value).toFixed(2);
  }
  function updateTopPDisplay() {
    topPValue.textContent = parseFloat(topPRange.value).toFixed(2);
  }
  function updateNumCtxBadge() {
    numCtxBadge.textContent = `${numCtxSelect.value} token`;
  }

  function readCurrentInferenceParams() {
    return {
      numCtx: parseInt(numCtxSelect.value, 10),
      numPredict: parseInt(numPredictRange.value, 10),
      temperature: parseFloat(temperatureRange.value),
      topP: parseFloat(topPRange.value),
      keepAlive: keepAliveSelect.value,
    };
  }

  function syncActivePreset() {
    const matchedPreset = detectMatchingPreset(readCurrentInferenceParams());
    presetButtons.forEach((btn) =>
      btn.classList.toggle("active", Boolean(matchedPreset) && btn.dataset.preset === matchedPreset)
    );
  }

  function syncTokenVisibilityUi(isVisible) {
    apiTokenInput.type = isVisible ? "text" : "password";
    toggleTokenVisibilityBtn.setAttribute("aria-pressed", String(isVisible));
    const label = isVisible ? "Sembunyikan token" : "Tampilkan token";
    toggleTokenVisibilityBtn.setAttribute("aria-label", label);
    toggleTokenVisibilityBtn.title = label;

    const eyeIcon = toggleTokenVisibilityBtn.querySelector(".icon-eye");
    const eyeOffIcon = toggleTokenVisibilityBtn.querySelector(".icon-eye-off");
    if (eyeIcon) eyeIcon.hidden = isVisible;
    if (eyeOffIcon) eyeOffIcon.hidden = !isVisible;
  }

  toggleTokenVisibilityBtn.addEventListener("click", () => {
    const currentlyVisible = apiTokenInput.type === "text";
    syncTokenVisibilityUi(!currentlyVisible);
  });

  function renderDisabledHostsChips(hosts) {
    const normalized = parseDisabledHosts(hosts);
    disabledHostsInput.value = normalized.join("\n");
    disabledHostsChips.innerHTML = "";

    if (normalized.length === 0) {
      const emptyEl = document.createElement("span");
      emptyEl.className = "chips-empty";
      emptyEl.textContent = "Belum ada situs yang dikecualikan";
      disabledHostsChips.appendChild(emptyEl);
      return;
    }

    for (const host of normalized) {
      const chip = document.createElement("span");
      chip.className = "host-chip";

      const textEl = document.createElement("span");
      textEl.className = "host-chip-text";
      textEl.textContent = host;

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "host-chip-remove";
      removeBtn.dataset.host = host;
      removeBtn.setAttribute("aria-label", `Hapus ${host}`);
      removeBtn.title = `Hapus ${host}`;
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", () => {
        const nextHosts = parseDisabledHosts(disabledHostsInput.value).filter((item) => item !== host);
        renderDisabledHostsChips(nextHosts);
        setUnsavedChanges(true);
      });

      chip.appendChild(textEl);
      chip.appendChild(removeBtn);
      disabledHostsChips.appendChild(chip);
    }
  }

  function addHostsFromInput() {
    const entries = parseDisabledHosts(addHostInput.value);
    if (entries.length === 0) {
      addHostInput.focus();
      return;
    }
    const existing = parseDisabledHosts(disabledHostsInput.value);
    const merged = parseDisabledHosts([...existing, ...entries]);
    const changed = merged.length !== existing.length;
    renderDisabledHostsChips(merged);
    addHostInput.value = "";
    if (changed) {
      setUnsavedChanges(true);
    }
  }

  addHostBtn.addEventListener("click", addHostsFromInput);
  addHostInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      addHostsFromInput();
    }
  });

  numPredictRange.addEventListener("input", () => {
    updateNumPredictDisplay();
    syncActivePreset();
    setUnsavedChanges(true);
  });
  temperatureRange.addEventListener("input", () => {
    updateTemperatureDisplay();
    syncActivePreset();
    setUnsavedChanges(true);
  });
  topPRange.addEventListener("input", () => {
    updateTopPDisplay();
    syncActivePreset();
    setUnsavedChanges(true);
  });
  numCtxSelect.addEventListener("change", () => {
    updateNumCtxBadge();
    syncActivePreset();
    setUnsavedChanges(true);
  });
  keepAliveSelect.addEventListener("change", () => {
    syncActivePreset();
    setUnsavedChanges(true);
  });

  [
    [apiBaseUrlInput, "input"],
    [apiTokenInput, "input"],
    [maxBatchSizeInput, "input"],
    [modelSelectInput, "change"],
    [autoTranslateInput, "change"],
  ].forEach(([el, eventName]) => {
    el.addEventListener(eventName, () => setUnsavedChanges(true));
  });

  function applyPreset(key) {
    const p = PRESETS[key];
    if (!p) return;
    numCtxSelect.value = String(p.numCtx);
    numPredictRange.value = p.numPredict;
    temperatureRange.value = p.temperature;
    topPRange.value = p.topP;
    keepAliveSelect.value = p.keepAlive;
    updateNumCtxBadge();
    updateNumPredictDisplay();
    updateTemperatureDisplay();
    updateTopPDisplay();
    syncActivePreset();
    setUnsavedChanges(true);
    showToast(`✓ Preset "${p.label}" diterapkan`);
  }

  presetSubtitle.addEventListener("click", () => applyPreset("subtitle"));
  presetBalanced.addEventListener("click", () => applyPreset("balanced"));
  presetQuality.addEventListener("click", () => applyPreset("quality"));

  function describeApiError(error) {
    const messages = {
      AUTH_MISSING: "Token API belum diisi",
      AUTH_INVALID: "Token API tidak valid",
      ORIGIN_FORBIDDEN: "Origin ekstensi ditolak backend",
      NETWORK_ERROR: "Backend lokal tidak dapat dihubungi",
      REQUEST_TIMEOUT: "Backend melewati batas waktu",
      HTTP_503: "Backend aktif, tetapi Ollama/model GPU belum siap",
      GPU_REQUIRED: "Model tidak berjalan di GPU",
      MODEL_NOT_FOUND: "Model tidak ditemukan di Ollama",
    };
    return messages[error?.code] || error?.message || "Request backend gagal";
  }

  function showConnectionStatus(message, variant) {
    connectionStatusEl.hidden = false;
    connectionStatusEl.className = `connection-status is-${variant}`;
    connectionStatusEl.textContent = message;
  }

  function formatHealthSummary(health) {
    const activeModel = health?.active_model || {};
    const modelName = activeModel.name || "Tidak diketahui";
    const details = [`Model aktif: ${modelName}`];

    if (typeof activeModel.vram_bytes === "number" && activeModel.vram_bytes > 0) {
      const vramGb = (activeModel.vram_bytes / (1024 ** 3)).toFixed(1);
      details.push(`${vramGb} GB VRAM`);
    }
    if (typeof activeModel.gpu_percent === "number") {
      details.push(`${activeModel.gpu_percent}% GPU`);
    }

    if (health?.status === "ok") {
      const partialGpu = typeof activeModel.gpu_percent === "number" && activeModel.gpu_percent < 100;
      return {
        variant: partialGpu ? "warning" : "success",
        text: `Terhubung — ${details.join(" • ")}`,
      };
    }

    const issue =
      health?.ollama?.detail ||
      health?.message ||
      "Backend aktif, tetapi Ollama atau model GPU belum siap";
    return {
      variant: "warning",
      text: `${issue} (${details.join(" • ")})`,
    };
  }

  testConnectionBtn.addEventListener("click", async () => {
    testConnectionBtn.disabled = true;
    showConnectionStatus("Menguji koneksi ke server backend...", "loading");

    try {
      const health = await api.getHealth();
      const summary = formatHealthSummary(health);
      showConnectionStatus(summary.text, summary.variant);
    } catch (error) {
      showConnectionStatus(`Gagal terhubung: ${describeApiError(error)}`, "error");
    } finally {
      testConnectionBtn.disabled = false;
    }
  });

  async function loadModels() {
    try {
      const data = await api.getModels();
      loadedBackendActiveModel = data.active_model || "";
      modelSelectInput.innerHTML = "";
      data.models.forEach((m) => {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        if (m === data.active_model) opt.selected = true;
        modelSelectInput.appendChild(opt);
      });
    } catch (error) {
      loadedBackendActiveModel = "";
      modelSelectInput.innerHTML = `<option value="">${describeApiError(error)}</option>`;
    }
  }

  async function loadSettings() {
    const [data, localData] = await Promise.all([
      chrome.storage.sync.get(SETTINGS_KEY),
      chrome.storage.local.get(TOKEN_KEY),
    ]);
    const settings = { ...DEFAULTS, ...(data[SETTINGS_KEY] || {}) };

    apiBaseUrlInput.value = settings.apiBaseUrl;
    maxBatchSizeInput.value = settings.maxBatchSize;
    autoTranslateInput.checked = settings.autoTranslate;
    renderDisabledHostsChips(settings.disabledHosts);
    apiTokenInput.value = "";
    syncTokenVisibilityUi(false);
    apiTokenInput.placeholder = localData[TOKEN_KEY]
      ? "Token tersimpan — isi untuk mengganti"
      : "Masukkan MARS_API_TOKEN";

    // Clamp legacy lower numPredict values into the supported slider range when displayed
    const loadedNumPredict = Math.max(
      Number(numPredictRange.min || 128),
      Math.min(Number(numPredictRange.max || 2048), Number(settings.numPredict ?? DEFAULTS.numPredict)),
    );

    numCtxSelect.value = String(settings.numCtx ?? DEFAULTS.numCtx);
    numPredictRange.value = String(loadedNumPredict);
    temperatureRange.value = settings.temperature ?? DEFAULTS.temperature;
    topPRange.value = settings.topP ?? DEFAULTS.topP;
    keepAliveSelect.value = settings.keepAlive ?? DEFAULTS.keepAlive;

    updateNumCtxBadge();
    updateNumPredictDisplay();
    updateTemperatureDisplay();
    updateTopPDisplay();
    syncActivePreset();
    setUnsavedChanges(false);

    await loadModels();
  }

  saveBtn.addEventListener("click", async () => {
    const baseUrl = apiBaseUrlInput.value.trim() || DEFAULTS.apiBaseUrl;
    const selectedModel = modelSelectInput.value;
    const requestedBatchSize = parseInt(maxBatchSizeInput.value, 10);
    const existingData = await chrome.storage.sync.get(SETTINGS_KEY);
    const previousSelectedModel = existingData[SETTINGS_KEY]?.selectedModel || "";
    const enteredToken = apiTokenInput.value.trim();

    if (enteredToken && enteredToken.length < 32) {
      showToast("Token API minimal 32 karakter", false);
      return;
    }

    try {
      const parsedUrl = new URL(baseUrl);
      if (parsedUrl.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(parsedUrl.hostname)) {
        throw new Error();
      }
    } catch {
      showToast("Server URL harus HTTP localhost/127.0.0.1", false);
      return;
    }

    const disabledHosts = parseDisabledHosts(disabledHostsInput.value);
    const settings = {
      apiBaseUrl: baseUrl,
      maxBatchSize: Number.isFinite(requestedBatchSize)
        ? Math.max(1, Math.min(requestedBatchSize, 20))
        : DEFAULTS.maxBatchSize,
      autoTranslate: autoTranslateInput.checked,
      disabledHosts,
      selectedModel,
      numCtx: parseInt(numCtxSelect.value, 10) || DEFAULTS.numCtx,
      numPredict: parseInt(numPredictRange.value, 10) || DEFAULTS.numPredict,
      temperature: Number.isFinite(parseFloat(temperatureRange.value))
        ? parseFloat(temperatureRange.value)
        : DEFAULTS.temperature,
      topP: Number.isFinite(parseFloat(topPRange.value))
        ? parseFloat(topPRange.value)
        : DEFAULTS.topP,
      keepAlive: keepAliveSelect.value || DEFAULTS.keepAlive,
    };

    saveBtn.disabled = true;
    try {
      if (enteredToken) {
        await chrome.storage.local.set({ [TOKEN_KEY]: enteredToken });
        apiTokenInput.value = "";
        syncTokenVisibilityUi(false);
        apiTokenInput.placeholder = "Token tersimpan — isi untuk mengganti";
      }

      await chrome.storage.sync.set({ [SETTINGS_KEY]: settings });

      let activationError = null;
      if (selectedModel && selectedModel !== loadedBackendActiveModel) {
        showToast("Memuat model ke GPU...");
        try {
          const activated = await api.setActiveModel(selectedModel);
          settings.selectedModel = activated.active_model;
          loadedBackendActiveModel = activated.active_model;
        } catch (error) {
          settings.selectedModel = previousSelectedModel;
          activationError = error;
        }
        await chrome.storage.sync.set({ [SETTINGS_KEY]: settings });
      }

      maxBatchSizeInput.value = settings.maxBatchSize;
      renderDisabledHostsChips(disabledHosts);
      syncActivePreset();
      setUnsavedChanges(false);

      if (activationError) {
        showToast(`Pengaturan disimpan; ${describeApiError(activationError)}`, false);
      } else {
        showToast("✓ Pengaturan disimpan");
      }
    } finally {
      saveBtn.disabled = false;
    }
  });

  resetBtn.addEventListener("click", async () => {
    await chrome.storage.sync.set({ [SETTINGS_KEY]: DEFAULTS });

    apiBaseUrlInput.value = DEFAULTS.apiBaseUrl;
    maxBatchSizeInput.value = DEFAULTS.maxBatchSize;
    autoTranslateInput.checked = DEFAULTS.autoTranslate;
    renderDisabledHostsChips(DEFAULTS.disabledHosts);

    numCtxSelect.value = String(DEFAULTS.numCtx);
    numPredictRange.value = DEFAULTS.numPredict;
    temperatureRange.value = DEFAULTS.temperature;
    topPRange.value = DEFAULTS.topP;
    keepAliveSelect.value = DEFAULTS.keepAlive;

    updateNumCtxBadge();
    updateNumPredictDisplay();
    updateTemperatureDisplay();
    updateTopPDisplay();
    syncActivePreset();
    setUnsavedChanges(false);

    await loadModels();
    showToast("↺ Pengaturan di-reset ke default");
  });

  clearBrowserCacheBtn.addEventListener("click", async () => {
    await chrome.storage.local.remove([CACHE_KEY, LEGACY_CACHE_KEY]);
    showToast("✓ Cache browser dihapus");
  });

  clearServerCacheBtn.addEventListener("click", async () => {
    try {
      await api.clearServerCache();
      showToast("✓ Cache server dihapus");
    } catch (error) {
      showToast(describeApiError(error), false);
    }
  });

  clearTokenBtn.addEventListener("click", async () => {
    await chrome.storage.local.remove(TOKEN_KEY);
    apiTokenInput.value = "";
    syncTokenVisibilityUi(false);
    apiTokenInput.placeholder = "Masukkan MARS_API_TOKEN";
    showToast("Token API dihapus dari perangkat ini");
  });

  loadSettings();
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    DEFAULTS,
    PRESETS,
    parseDisabledHosts,
    detectMatchingPreset,
  };
}
