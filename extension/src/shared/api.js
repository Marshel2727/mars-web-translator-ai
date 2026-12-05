(() => {
    globalThis.MarsTranslator = globalThis.MarsTranslator || {};

    const SETTINGS_KEY = "marsTranslatorSettings";
    const REQUEST_MESSAGE = "MARS_BACKEND_REQUEST";

    let cachedSyncRef = null;
    let cachedOnChangedRef = null;
    let cachedOptions = null;
    let cacheEpoch = 0;

    function invalidateOptionsCache() {
        cachedOptions = null;
        cacheEpoch += 1;
    }

    function ensureStorageListener(storage) {
        const onChanged = storage?.onChanged;
        if (typeof onChanged?.addListener !== "function") {
            cachedOnChangedRef = null;
            return false;
        }

        if (cachedOnChangedRef !== onChanged) {
            cachedOnChangedRef = onChanged;
            invalidateOptionsCache();
            onChanged.addListener((changes, areaName) => {
                if (areaName !== "sync") return;
                if (changes && !Object.prototype.hasOwnProperty.call(changes, SETTINGS_KEY)) return;
                invalidateOptionsCache();
            });
        }

        return true;
    }

    function extractOllamaOptions(settings = {}) {
        const options = {};
        if (settings.numCtx != null) options.num_ctx = settings.numCtx;
        if (settings.numPredict != null) options.num_predict = settings.numPredict;
        if (settings.temperature != null) options.temperature = settings.temperature;
        if (settings.topP != null) options.top_p = settings.topP;
        if (settings.keepAlive != null) options.keep_alive = settings.keepAlive;
        return options;
    }

    class MarsExtensionApiError extends Error {
        constructor(error = {}) {
            super(error.message || "Request backend gagal.");
            this.name = "MarsExtensionApiError";
            this.code = error.code || "INTERNAL_ERROR";
            this.status = Number(error.status || 0);
            this.data = error.data || null;
        }
    }

    async function workerRequest(operation, payload) {
        const response = await chrome.runtime.sendMessage({
            type: REQUEST_MESSAGE,
            operation,
            payload,
        });
        if (!response?.ok) throw new MarsExtensionApiError(response?.error);
        return response.data;
    }

    async function getOllamaOptions() {
        const storage = globalThis.chrome?.storage;
        const syncStorage = storage?.sync;
        if (!syncStorage || typeof syncStorage.get !== "function") {
            return {};
        }

        const canCache = ensureStorageListener(storage);
        if (!canCache || cachedSyncRef !== syncStorage) {
            cachedSyncRef = canCache ? syncStorage : null;
            invalidateOptionsCache();
        }

        if (canCache && cachedOptions !== null) {
            return { ...cachedOptions };
        }

        const readEpoch = cacheEpoch;
        const data = await syncStorage.get(SETTINGS_KEY);
        const options = extractOllamaOptions(data?.[SETTINGS_KEY] || {});

        if (
            canCache &&
            globalThis.chrome?.storage?.sync === syncStorage &&
            readEpoch === cacheEpoch
        ) {
            cachedOptions = options;
        }

        return { ...options };
    }

    async function translateBatch(items, mode = "translate") {
        const options = await getOllamaOptions();
        const body = { mode, items };
        if (Object.keys(options).length) body.options = options;
        return workerRequest("translate", body);
    }

    globalThis.MarsTranslator.api = {
        MarsExtensionApiError,
        clearServerCache: () => workerRequest("clearServerCache"),
        getHealth: () => workerRequest("health"),
        getModels: () => workerRequest("models"),
        getServerCacheStats: () => workerRequest("cacheStats"),
        setActiveModel: (model) => workerRequest("activateModel", { model }),
        translateBatch,
        workerRequest,
    };
})();
