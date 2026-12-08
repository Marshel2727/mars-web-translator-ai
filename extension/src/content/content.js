(() => {
    globalThis.MarsTranslator = globalThis.MarsTranslator || {};

    function escapeHtml(text) {
        return String(text ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function formatInlineMarkdown(escapedLine) {
        const codeTokens = [];
        let formatted = escapedLine.replace(/`([^`\n]+)`/g, (_match, code) => {
            const token = `\u0000MARS_CODE_${codeTokens.length}\u0000`;
            codeTokens.push(`<code>${code}</code>`);
            return token;
        });

        formatted = formatted.replace(
            /\*\*([^\n*]+(?:\*(?!\*)[^\n*]*)*)\*\*/g,
            "<strong>$1</strong>",
        );

        return formatted.replace(
            /\u0000MARS_CODE_(\d+)\u0000/g,
            (_match, idx) => codeTokens[Number(idx)] || "",
        );
    }

    function formatTooltipHtml(text) {
        const raw = String(text ?? "");
        if (!raw) return "";

        const escaped = escapeHtml(raw);
        const lines = escaped.split(/\r?\n/);

        return lines
            .map((line) => {
                const formatted = formatInlineMarkdown(line);
                const headingMatch = formatted.match(/^\s*(\d+\.)\s+(.+)$/);
                if (headingMatch) {
                    const num = headingMatch[1];
                    const rest = headingMatch[2];
                    const colonIdx = rest.indexOf(":");
                    if (colonIdx > 0 && colonIdx <= 44) {
                        const titlePart = rest.slice(0, colonIdx + 1);
                        const bodyPart = rest.slice(colonIdx + 1);
                        return `<div class="mars-section-item"><span class="mars-heading">${num} ${titlePart}</span>${bodyPart}</div>`;
                    }
                    return `<div class="mars-section-heading">${num} ${rest}</div>`;
                }

                if (formatted.trim() === "") {
                    return `<div class="mars-spacer"></div>`;
                }

                return `<div class="mars-line">${formatted}</div>`;
            })
            .join("");
    }

    globalThis.MarsTranslator.escapeHtml = escapeHtml;
    globalThis.MarsTranslator.formatTooltipHtml = formatTooltipHtml;

    if (typeof module !== "undefined" && module.exports) {
        module.exports = {
            escapeHtml,
            formatTooltipHtml,
        };
    }

    const hasBrowserRuntime = (
        typeof document !== "undefined" &&
        typeof window !== "undefined" &&
        typeof location !== "undefined" &&
        Boolean(globalThis.chrome?.runtime?.onMessage) &&
        Boolean(globalThis.MarsTranslator?.createTextReplacer) &&
        Boolean(globalThis.MarsTranslator?.createViewportTranslator)
    );
    if (!hasBrowserRuntime) return;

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
    let tooltipDismissTimer = null;
    let tooltipCopyFeedbackTimer = null;
    let tooltipKeydownHandler = null;

    const TOOLTIP_ICONS = {
        planet: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="6"/><path d="M3 16c3.5 2 14.5-2 18-8"/><path d="M18.5 5.5c2 0 3.5.8 3.5 2 0 2.5-4.5 6.5-10 8.5S2 18 2 16c0-1 .8-2 2.2-2.7"/></svg>`,
        copy: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
        check: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
    };

    function clearTooltipDismissTimer() {
        if (tooltipDismissTimer) {
            clearTimeout(tooltipDismissTimer);
            tooltipDismissTimer = null;
        }
    }

    function scheduleTooltipDismiss(delayMs) {
        clearTooltipDismissTimer();
        tooltipDismissTimer = setTimeout(removeTooltip, delayMs);
    }

    async function copyTooltipText(text) {
        const value = String(text ?? "");
        if (globalThis.navigator?.clipboard?.writeText) {
            try {
                await navigator.clipboard.writeText(value);
                return true;
            } catch {
                // Fallback ke execCommand bila Clipboard API dibatasi.
            }
        }
        try {
            const textarea = document.createElement("textarea");
            textarea.value = value;
            textarea.setAttribute("readonly", "");
            textarea.style.cssText = "position:fixed;top:-9999px;left:-9999px;opacity:0;";
            (document.body || document.documentElement).appendChild(textarea);
            textarea.select();
            const ok = document.execCommand?.("copy");
            textarea.remove();
            return Boolean(ok);
        } catch {
            return false;
        }
    }

    function showTranslationTooltip(text, mode) {
        removeTooltip();

        const tooltip = document.createElement("div");
        tooltip.id = "mars-translator-tooltip";
        tooltip.setAttribute("data-mars-ui", "true");
        tooltip.style.cssText = [
            "all: initial",
            "position: fixed",
            "bottom: 20px",
            "right: 20px",
            "z-index: 2147483647",
            "display: block",
        ].join(";");

        const modeLabel = mode === "explain" ? "Penjelasan AI" : mode === "error" ? "Error" : "Terjemahan";
        const accentColor = mode === "error" ? "#f87171" : mode === "explain" ? "#34d399" : "#a78bfa";

        const shadow = tooltip.attachShadow({ mode: "open" });
        shadow.innerHTML = `
            <style>
                :host {
                    all: initial;
                    position: fixed;
                    bottom: 20px;
                    right: 20px;
                    z-index: 2147483647;
                    font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
                }
                @keyframes marsTooltipFadeIn {
                    from { opacity: 0; transform: translateY(10px); }
                    to { opacity: 1; transform: translateY(0); }
                }
                .mars-card {
                    max-width: min(440px, calc(100vw - 40px));
                    min-width: 290px;
                    background: linear-gradient(145deg, rgba(15, 11, 30, 0.97), rgba(26, 16, 53, 0.97));
                    backdrop-filter: blur(16px);
                    border: 1px solid rgba(139, 92, 246, 0.28);
                    border-radius: 14px;
                    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.55), 0 0 30px rgba(139, 92, 246, 0.12);
                    color: #e2e0ef;
                    overflow: hidden;
                    animation: marsTooltipFadeIn 0.24s ease-out;
                }
                .mars-header {
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    gap: 12px;
                    padding: 11px 14px;
                    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
                    background: rgba(255, 255, 255, 0.02);
                }
                .mars-title {
                    display: inline-flex;
                    align-items: center;
                    gap: 7px;
                    font-size: 12px;
                    font-weight: 600;
                    color: ${accentColor};
                    text-transform: uppercase;
                    letter-spacing: 0.5px;
                }
                .mars-actions {
                    display: inline-flex;
                    align-items: center;
                    gap: 6px;
                }
                .mars-btn {
                    display: inline-flex;
                    align-items: center;
                    gap: 5px;
                    border: 1px solid rgba(255, 255, 255, 0.12);
                    background: rgba(255, 255, 255, 0.05);
                    color: #d4d2e5;
                    border-radius: 7px;
                    font-family: inherit;
                    font-size: 11.5px;
                    font-weight: 500;
                    padding: 4px 9px;
                    cursor: pointer;
                    transition: background 0.15s ease, border-color 0.15s ease, color 0.15s ease;
                }
                .mars-btn:hover {
                    background: rgba(139, 92, 246, 0.2);
                    border-color: rgba(167, 139, 250, 0.45);
                    color: #ffffff;
                }
                .mars-btn.is-copied {
                    background: rgba(16, 185, 129, 0.18);
                    border-color: rgba(52, 211, 153, 0.5);
                    color: #6ee7b7;
                }
                .mars-close {
                    display: inline-flex;
                    align-items: center;
                    justify-content: center;
                    width: 26px;
                    height: 26px;
                    padding: 0;
                    border: none;
                    border-radius: 7px;
                    background: transparent;
                    color: #9b98b0;
                    cursor: pointer;
                    font-size: 18px;
                    line-height: 1;
                    transition: background 0.15s ease, color 0.15s ease;
                }
                .mars-close:hover {
                    background: rgba(255, 255, 255, 0.09);
                    color: #ffffff;
                }
                .mars-body {
                    padding: 14px 16px;
                    font-size: 13.5px;
                    line-height: 1.65;
                    color: #d0cee0;
                    max-height: 340px;
                    overflow-y: auto;
                    word-break: break-word;
                }
                .mars-body::-webkit-scrollbar {
                    width: 6px;
                }
                .mars-body::-webkit-scrollbar-thumb {
                    background: rgba(139, 92, 246, 0.35);
                    border-radius: 999px;
                }
                .mars-line {
                    margin: 0;
                }
                .mars-spacer {
                    height: 8px;
                }
                .mars-section-heading {
                    margin-top: 8px;
                    margin-bottom: 3px;
                    font-size: 13px;
                    font-weight: 700;
                    color: ${accentColor};
                }
                .mars-section-heading:first-child {
                    margin-top: 0;
                }
                .mars-section-item {
                    margin-top: 6px;
                }
                .mars-section-item:first-child {
                    margin-top: 0;
                }
                .mars-heading {
                    font-weight: 700;
                    color: #f3f2fa;
                }
                .mars-body strong {
                    color: #f5f4fc;
                    font-weight: 600;
                }
                .mars-body code {
                    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
                    font-size: 12px;
                    padding: 1px 5px;
                    border-radius: 5px;
                    background: rgba(139, 92, 246, 0.18);
                    border: 1px solid rgba(167, 139, 250, 0.22);
                    color: #ddd6fe;
                }
            </style>
            <div class="mars-card" part="card">
                <div class="mars-header">
                    <span class="mars-title">${TOOLTIP_ICONS.planet}<span>${modeLabel}</span></span>
                    <div class="mars-actions">
                        <button id="mars-tooltip-copy" class="mars-btn" type="button" title="Salin hasil" aria-label="Salin hasil">
                            ${TOOLTIP_ICONS.copy}<span>Salin</span>
                        </button>
                        <button id="mars-tooltip-close" class="mars-close" type="button" title="Tutup (Esc)" aria-label="Tutup">×</button>
                    </div>
                </div>
                <div class="mars-body" id="mars-tooltip-body">${formatTooltipHtml(text)}</div>
            </div>
        `;

        const card = shadow.querySelector(".mars-card");
        const copyBtn = shadow.getElementById("mars-tooltip-copy");
        const closeBtn = shadow.getElementById("mars-tooltip-close");

        copyBtn.addEventListener("click", async () => {
            const copied = await copyTooltipText(text);
            if (!copied) return;
            if (tooltipCopyFeedbackTimer) {
                clearTimeout(tooltipCopyFeedbackTimer);
            }
            copyBtn.classList.add("is-copied");
            copyBtn.innerHTML = `${TOOLTIP_ICONS.check}<span>Tersalin ✓</span>`;
            tooltipCopyFeedbackTimer = setTimeout(() => {
                copyBtn.classList.remove("is-copied");
                copyBtn.innerHTML = `${TOOLTIP_ICONS.copy}<span>Salin</span>`;
                tooltipCopyFeedbackTimer = null;
            }, 2000);
        });

        closeBtn.addEventListener("click", removeTooltip);
        card.addEventListener("mouseenter", clearTooltipDismissTimer);
        card.addEventListener("mouseleave", () => scheduleTooltipDismiss(8000));

        tooltipKeydownHandler = (event) => {
            if (event.key === "Escape") {
                removeTooltip();
            }
        };
        document.addEventListener("keydown", tooltipKeydownHandler);

        (document.body || document.documentElement).appendChild(tooltip);
        activeTooltip = tooltip;

        scheduleTooltipDismiss(30000);
    }

    function removeTooltip() {
        clearTooltipDismissTimer();
        if (tooltipCopyFeedbackTimer) {
            clearTimeout(tooltipCopyFeedbackTimer);
            tooltipCopyFeedbackTimer = null;
        }
        if (tooltipKeydownHandler) {
            document.removeEventListener("keydown", tooltipKeydownHandler);
            tooltipKeydownHandler = null;
        }
        if (activeTooltip) {
            activeTooltip.remove();
            activeTooltip = null;
        }
    }

    function getBadgeState() {
        if (isCurrentPageBlocked()) return "paused";
        if (state.autoTranslateEnabled) return "active";
        return "idle";
    }

    function sendBadgeUpdate(explicitState = null) {
        const badgeState = explicitState || getBadgeState();
        try {
            const maybePromise = chrome.runtime.sendMessage({
                type: "MARS_UPDATE_BADGE",
                state: badgeState,
            });
            if (maybePromise && typeof maybePromise.catch === "function") {
                maybePromise.catch(() => {});
            }
        } catch {
            // Abaikan jika context ekstensi tidak aktif.
        }
    }

    // ===== Message Listener =====
    chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
        if (message.type === messageTypes.TRANSLATE_VISIBLE_TEXT) {
            if (isAiChatBlocked()) {
                sendBadgeUpdate("paused");
                sendResponse({
                    ok: false,
                    message: "Halaman AI chat dilewati agar tidak diterjemahkan",
                });
                return false;
            }

            state.autoTranslateEnabled = true;
            sendBadgeUpdate("active");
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
            sendBadgeUpdate(isCurrentPageBlocked() ? "paused" : "idle");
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
            sendBadgeUpdate();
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
            sendBadgeUpdate("paused");
            return;
        }

        viewportTranslator.handlePageChange();
        sendBadgeUpdate();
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
            sendBadgeUpdate("paused");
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
        sendBadgeUpdate();
    });
})();
