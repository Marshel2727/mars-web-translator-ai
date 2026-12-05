(() => {
    console.log("Mars Translator content script aktif");

    const {
        api,
        constants,
        createTextReplacer,
        createViewportTranslator,
        domScanner,
        messageTypes,
    } = globalThis.MarsTranslator;

    function isHostMatched(hostname, hostList = []) {
        const host = String(hostname || "").trim().toLowerCase();
        if (!host) return false;
        return hostList.some((entry) => {
            const rule = String(entry || "").trim().toLowerCase();
            return rule && (host === rule || host.endsWith(`.${rule}`));
        });
    }

    function isAiChatBlocked() {
        const isBlockedByHost = isHostMatched(location.hostname, constants.BLOCKED_HOSTS);
        const isBlockedByPath = (constants.BLOCKED_PATHS || []).some((rule) => {
            const hostMatches =
                location.hostname === rule.host || location.hostname.endsWith(`.${rule.host}`);
            return hostMatches && location.pathname.startsWith(rule.pathPrefix);
        });

        return isBlockedByHost || isBlockedByPath;
    }

    function isCurrentPageBlocked() {
        return isAiChatBlocked() || isHostMatched(location.hostname, state.disabledHosts);
    }

    function isMarsUiNode(node) {
        if (!node) return false;
        const element = node.nodeType === 1 ? node : node.parentElement;
        return Boolean(element?.closest?.('[data-mars-ui="true"], #mars-translator-tooltip'));
    }

    const state = {
        originalTextMap: new Map(),
        translationCache: new Map(),
        priorityQueue: [],
        backgroundQueue: [],
        queuedNodeSet: new Set(),
        priorityNodeSet: new Set(),
        backgroundNodeSet: new Set(),
        autoTranslatePreference: true,
        autoTranslateEnabled: false,
        disabledHosts: [],
        maxBatchSize: constants.MAX_BATCH_SIZE,
        activeModel: null,
        translationProfile: null,
        optionsFingerprint: "",
        cacheContext: null,
        apiBaseUrl: constants.API_BASE_URL,
        priorityTimer: null,
        backgroundTimer: null,
        navigationRetryTimers: [],
        isProcessingQueue: false,
        isApplyingTranslations: false,
        activePageToken: 0,
    };

    const textReplacer = createTextReplacer({
        originalTextMap: state.originalTextMap,
        translationCache: state.translationCache,
        isTranslatableNode: (node, options = {}) => domScanner.isTranslatableNode(node, options, state.originalTextMap),
        getApplyingState: () => state.isApplyingTranslations,
        setApplyingState: (value) => {
            state.isApplyingTranslations = value;
        },
        getCacheContext: () => state.cacheContext,
    });

    globalThis.MarsTranslator.prefillCache = (originalText, translatedText) => {
        textReplacer.setCachedTranslation(originalText, translatedText, state.cacheContext);
    };

    globalThis.MarsTranslator.updateTranslationProfile = (profile, model) => {
        if (!profile || !model) return;
        state.translationProfile = profile;
        state.activeModel = model;
        state.cacheContext = {
            translationProfile: profile,
            model,
            optionsFingerprint: state.optionsFingerprint,
        };
    };

    const viewportTranslator = createViewportTranslator({
        state,
        domScanner,
        textReplacer,
        api,
    });

    // ===== Tooltip for Context Menu =====
    let activeTooltip = null;

    function showTranslationTooltip(text, mode) {
        removeTooltip();

        const tooltip = document.createElement("div");
        tooltip.id = "mars-translator-tooltip";
        tooltip.setAttribute("data-mars-ui", "true");

        const modeLabel = mode === "explain" ? "Penjelasan AI" : mode === "error" ? "Error" : "Terjemahan";
        const accentColor = mode === "error" ? "#f87171" : mode === "explain" ? "#34d399" : "#a78bfa";

        tooltip.innerHTML = `
            <div style="
                position: fixed;
                bottom: 20px;
                right: 20px;
                max-width: 420px;
                min-width: 280px;
                background: linear-gradient(145deg, rgba(15, 11, 30, 0.97), rgba(26, 16, 53, 0.97));
                backdrop-filter: blur(16px);
                border: 1px solid rgba(139, 92, 246, 0.2);
                border-radius: 14px;
                padding: 0;
                box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5), 0 0 30px rgba(139, 92, 246, 0.1);
                z-index: 2147483647;
                font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
                color: #e2e0ef;
                animation: marsTooltipFadeIn 0.3s ease-out;
            ">
                <div style="
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    padding: 12px 16px;
                    border-bottom: 1px solid rgba(255, 255, 255, 0.06);
                ">
                    <span style="
                        font-size: 12px;
                        font-weight: 600;
                        color: ${accentColor};
                        text-transform: uppercase;
                        letter-spacing: 0.5px;
                    ">🪐 ${modeLabel}</span>
                    <button id="mars-tooltip-close" style="
                        background: none;
                        border: none;
                        color: #7c7a8e;
                        cursor: pointer;
                        font-size: 18px;
                        padding: 0 4px;
                        line-height: 1;
                    ">✕</button>
                </div>
                <div style="
                    padding: 14px 16px;
                    font-size: 13.5px;
                    line-height: 1.7;
                    color: #c4c3d6;
                    max-height: 300px;
                    overflow-y: auto;
                    white-space: pre-wrap;
                    word-break: break-word;
                ">${escapeHtml(text)}</div>
            </div>
        `;

        const style = document.createElement("style");
        style.textContent = `
            @keyframes marsTooltipFadeIn {
                from { opacity: 0; transform: translateY(10px); }
                to { opacity: 1; transform: translateY(0); }
            }
        `;
        tooltip.appendChild(style);

        document.body.appendChild(tooltip);
        activeTooltip = tooltip;

        tooltip.querySelector("#mars-tooltip-close").addEventListener("click", removeTooltip);

        setTimeout(removeTooltip, 30000);
    }

    function removeTooltip() {
        if (activeTooltip) {
            activeTooltip.remove();
            activeTooltip = null;
        }
    }

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text;
        return div.innerHTML;
    }

    // ===== Message Listener =====
    chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
        if (message.type === messageTypes.TRANSLATE_VISIBLE_TEXT) {
            if (isAiChatBlocked()) {
                sendResponse({
                    ok: false,
                    message: "Halaman AI chat dilewati agar tidak diterjemahkan",
                });
                return false;
            }

            state.autoTranslateEnabled = true;
            viewportTranslator.translateViewportNow()
                .then((results) => sendResponse(results))
                .catch((error) => sendResponse({
                    ok: false,
                    error: error.message,
                }));
            return true;
        }

        if (message.type === messageTypes.RESTORE_ORIGINAL_TEXT) {
            clearNavigationRetries();
            viewportTranslator.restoreOriginalText();
            sendResponse({ ok: true, message: "Teks asli telah dipulihkan" });
        }

        if (message.type === messageTypes.MODEL_CHANGED) {
            window.postMessage({ type: "MARS_CLEAR_SUBTITLE_CACHE" }, "*");
            viewportTranslator.handleModelChange(message.model);
            sendResponse({ ok: true, message: "Cache halaman disesuaikan dengan model aktif" });
        }

        if (message.type === "SHOW_TRANSLATION_TOOLTIP") {
            showTranslationTooltip(message.text, message.mode);
            sendResponse({ ok: true });
        }
    });

    // ===== Initialization =====
    Promise.all([
        textReplacer.initializePersistentCache().catch((error) => {
            console.warn("Mars Translator gagal memuat cache:", error);
        }),
        loadRuntimeSettings(),
    ])
        .finally(() => {
            if (isCurrentPageBlocked()) {
                console.log("Mars Translator melewati halaman:", location.hostname);
            }

            setupAutoTranslate();
        });

    async function loadRuntimeSettings() {
        try {
            const data = await chrome.storage.sync.get(constants.SETTINGS_STORAGE_KEY);
            applyRuntimeSettings(data[constants.SETTINGS_STORAGE_KEY] || {});
        } catch (error) {
            console.warn("Mars Translator gagal memuat pengaturan:", error);
            applyRuntimeSettings({});
        }
    }

    function applyRuntimeSettings(settings) {
        const requestedBatchSize = Number.parseInt(settings.maxBatchSize, 10);
        state.maxBatchSize = Number.isFinite(requestedBatchSize)
            ? Math.max(1, Math.min(requestedBatchSize, constants.MAX_BATCH_SIZE))
            : constants.MAX_BATCH_SIZE;
        state.disabledHosts = Array.isArray(settings.disabledHosts)
            ? settings.disabledHosts.map((host) => String(host || "").trim().toLowerCase()).filter(Boolean)
            : [];
        state.autoTranslatePreference = settings.autoTranslate !== false;
        state.autoTranslateEnabled = state.autoTranslatePreference && !isCurrentPageBlocked();
        state.activeModel = settings.selectedModel || state.activeModel;
        state.apiBaseUrl = settings.apiBaseUrl || constants.API_BASE_URL;
        const profileOptions = {};
        if (settings.numCtx != null) profileOptions.numCtx = settings.numCtx;
        if (settings.numPredict != null) profileOptions.numPredict = settings.numPredict;
        if (settings.temperature != null) profileOptions.temperature = settings.temperature;
        if (settings.topP != null) profileOptions.topP = settings.topP;
        state.optionsFingerprint = JSON.stringify(profileOptions);
    }

    function setupAutoTranslate() {
        if (!document.body) {
            window.addEventListener("DOMContentLoaded", setupAutoTranslate, { once: true });
            return;
        }

        const observer = new MutationObserver((mutations) => {
            if (isCurrentPageBlocked() || !state.autoTranslateEnabled) return;
            if (state.isApplyingTranslations) return;

            let hasRelevantMutation = false;
            for (const mutation of mutations) {
                if (isMarsUiNode(mutation.target)) continue;

                if (mutation.type === "characterData") {
                    if (state.originalTextMap.has(mutation.target)) {
                        state.originalTextMap.delete(mutation.target);
                    }
                    hasRelevantMutation = true;
                } else if (mutation.type === "childList" && mutation.addedNodes?.length) {
                    for (const added of mutation.addedNodes) {
                        if (!isMarsUiNode(added)) {
                            hasRelevantMutation = true;
                            break;
                        }
                    }
                }
            }

            if (!hasRelevantMutation) return;

            viewportTranslator.scheduleViewportTranslate();
            viewportTranslator.scheduleBackgroundTranslate();
        });

        observer.observe(document.body, {
            childList: true,
            subtree: true,
            characterData: true,
        });

        const originalPushState = history.pushState;
        const originalReplaceState = history.replaceState;

        history.pushState = function (...args) {
            const result = originalPushState.apply(this, args);
            handleNavigationChange();
            return result;
        };

        history.replaceState = function (...args) {
            const result = originalReplaceState.apply(this, args);
            handleNavigationChange();
            return result;
        };

        window.addEventListener("popstate", handleNavigationChange);
        window.addEventListener("hashchange", handleNavigationChange);
        window.addEventListener("scroll", () => {
            if (!isCurrentPageBlocked()) {
                viewportTranslator.scheduleViewportTranslate();
            }
        }, { passive: true });
        window.addEventListener("load", () => {
            if (!isCurrentPageBlocked()) {
                viewportTranslator.scheduleViewportTranslate(0);
                viewportTranslator.scheduleBackgroundTranslate();
            }
        }, { once: true });

        if (!isCurrentPageBlocked() && state.autoTranslateEnabled) {
            viewportTranslator.scheduleViewportTranslate(0);
            viewportTranslator.scheduleBackgroundTranslate();
            scheduleNavigationRetries();
        }
    }

    function clearNavigationRetries() {
        for (const timerId of state.navigationRetryTimers) {
            clearTimeout(timerId);
        }
        state.navigationRetryTimers = [];
    }

    function handleNavigationChange() {
        clearNavigationRetries();
        if (isCurrentPageBlocked()) {
            state.autoTranslateEnabled = false;
            viewportTranslator.clearTimers();
            return;
        }

        viewportTranslator.handlePageChange();
        if (state.autoTranslateEnabled) {
            scheduleNavigationRetries();
        }
    }

    function scheduleNavigationRetries() {
        clearNavigationRetries();
        const pageToken = state.activePageToken;
        for (const delay of [0, 250, 800, 1500, 3000]) {
            const timerId = setTimeout(() => {
                if (pageToken !== state.activePageToken || isCurrentPageBlocked() || !state.autoTranslatePreference) {
                    return;
                }
                state.autoTranslateEnabled = state.autoTranslatePreference;
                viewportTranslator.scheduleViewportTranslate(0);
                viewportTranslator.scheduleBackgroundTranslate(250);
            }, delay);
            state.navigationRetryTimers.push(timerId);
        }
    }

    chrome.storage.onChanged.addListener((changes, areaName) => {
        const settingsChange = changes[constants.SETTINGS_STORAGE_KEY];
        if (areaName !== "sync" || !settingsChange) return;

        const previousModel = state.activeModel;
        const previousOptions = state.optionsFingerprint;
        const previousApiBase = state.apiBaseUrl;
        applyRuntimeSettings(settingsChange.newValue || {});

        if (isCurrentPageBlocked()) {
            clearNavigationRetries();
            viewportTranslator.restoreOriginalText();
            return;
        }

        const profileInputsChanged = (
            state.activeModel !== previousModel ||
            state.optionsFingerprint !== previousOptions ||
            state.apiBaseUrl !== previousApiBase
        );
        if (profileInputsChanged) {
            state.translationProfile = null;
            state.cacheContext = null;
            window.postMessage({ type: "MARS_CLEAR_SUBTITLE_CACHE" }, "*");
            viewportTranslator.handleModelChange(state.activeModel);
        } else if (state.autoTranslateEnabled) {
            viewportTranslator.scheduleViewportTranslate(0);
            viewportTranslator.scheduleBackgroundTranslate();
        } else {
            clearNavigationRetries();
            viewportTranslator.clearTimers();
        }
    });
})();
