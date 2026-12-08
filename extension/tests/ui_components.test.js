const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const EXTENSION_DIR = path.resolve(__dirname, "..");

function withGlobals(overrides, fn) {
    const prevDescriptors = {};
    for (const key of Object.keys(overrides)) {
        prevDescriptors[key] = Object.getOwnPropertyDescriptor(global, key);
        if (overrides[key] === undefined) {
            delete global[key];
        } else {
            Object.defineProperty(global, key, {
                value: overrides[key],
                writable: true,
                enumerable: true,
                configurable: true,
            });
        }
    }

    const restore = () => {
        for (const [key, desc] of Object.entries(prevDescriptors)) {
            if (desc === undefined) {
                delete global[key];
            } else {
                Object.defineProperty(global, key, desc);
            }
        }
    };

    try {
        const result = fn();
        if (result && typeof result.then === "function") {
            return result.finally(restore);
        }
        restore();
        return result;
    } catch (error) {
        restore();
        throw error;
    }
}

test("manifest.json defines icons and action.default_icon pointing to valid PNG files", () => {
    const manifestPath = path.join(EXTENSION_DIR, "manifest.json");
    const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));

    const expectedSizes = ["16", "32", "48", "128"];
    assert.ok(manifest.icons && typeof manifest.icons === "object", "manifest.icons must be defined");
    assert.ok(
        manifest.action?.default_icon && typeof manifest.action.default_icon === "object",
        "manifest.action.default_icon must be defined",
    );

    const pngMagic = Buffer.from([0x89, 0x50, 0x4e, 0x47]);

    for (const size of expectedSizes) {
        const iconRel = manifest.icons[size];
        const defaultIconRel = manifest.action.default_icon[size];
        assert.ok(iconRel, `manifest.icons["${size}"] must exist`);
        assert.equal(defaultIconRel, iconRel, `action.default_icon["${size}"] should match icons["${size}"]`);

        const iconPath = path.join(EXTENSION_DIR, iconRel);
        assert.equal(fs.existsSync(iconPath), true, `Icon file missing: ${iconRel}`);
        const bytes = fs.readFileSync(iconPath);
        assert.ok(bytes.length > 8, `Icon file is unexpectedly small: ${iconRel}`);
        assert.deepEqual(bytes.subarray(0, 4), pngMagic, `Icon file is not a valid PNG: ${iconRel}`);
    }
});

test("options.js detectMatchingPreset and parseDisabledHosts handle presets, custom values, and hosts", () => {
    delete require.cache[require.resolve("../src/options/options.js")];
    const { PRESETS, detectMatchingPreset, parseDisabledHosts } = require("../src/options/options.js");

    assert.equal(typeof detectMatchingPreset, "function");
    assert.equal(detectMatchingPreset({ ...PRESETS.subtitle }), "subtitle");
    assert.equal(detectMatchingPreset({ ...PRESETS.balanced }), "balanced");
    assert.equal(detectMatchingPreset({ ...PRESETS.quality }), "quality");

    // Stringified select/slider values should match or numeric values should match
    assert.equal(
        detectMatchingPreset({
            ...PRESETS.balanced,
            numPredict: 768,
        }),
        null,
    );
    assert.equal(
        detectMatchingPreset({
            ...PRESETS.quality,
            temperature: 0.7,
        }),
        null,
    );

    assert.deepEqual(
        parseDisabledHosts("https://Example.COM/docs\nlocalhost:8080, example.com\n.sub.test.org/path"),
        ["example.com", "localhost", "sub.test.org"],
    );
});

test("service_worker.js updateTabBadge handles active, paused, idle, and missing action API safely", async () => {
    const calls = {
        text: [],
        bgColor: [],
        textColor: [],
    };

    await withGlobals(
        {
            chrome: {
                action: {
                    setBadgeText(details) {
                        calls.text.push(details);
                        return Promise.resolve();
                    },
                    setBadgeBackgroundColor(details) {
                        calls.bgColor.push(details);
                        return Promise.resolve();
                    },
                    setBadgeTextColor(details) {
                        calls.textColor.push(details);
                        return Promise.resolve();
                    },
                },
            },
        },
        () => {
            delete require.cache[require.resolve("../src/background/service_worker.js")];
            const worker = require("../src/background/service_worker.js");
            assert.equal(typeof worker.updateTabBadge, "function");

            worker.updateTabBadge(42, "active");
            worker.updateTabBadge(42, "paused");
            worker.updateTabBadge(42, "idle");

            // Should no-op safely when tabId is null/undefined
            worker.updateTabBadge(null, "active");
            worker.updateTabBadge(undefined, "paused");
        },
    );

    assert.deepEqual(calls.text, [
        { tabId: 42, text: "ON" },
        { tabId: 42, text: "OFF" },
        { tabId: 42, text: "" },
    ]);
    assert.equal(calls.bgColor[0].tabId, 42);
    assert.equal(calls.bgColor[0].color.toLowerCase(), "#10b981");
    assert.equal(calls.bgColor[1].tabId, 42);
    assert.equal(calls.bgColor[1].color.toLowerCase(), "#64748b");

    // Also verify no throw when chrome.action is missing
    await withGlobals({ chrome: {} }, () => {
        delete require.cache[require.resolve("../src/background/service_worker.js")];
        const worker = require("../src/background/service_worker.js");
        assert.doesNotThrow(() => worker.updateTabBadge(1, "active"));
    });
});

test("content.js formatTooltipHtml escapes XSS payloads and formats bold, inline code, and numbered headings", () => {
    delete require.cache[require.resolve("../src/content/content.js")];
    const { formatTooltipHtml, escapeHtml } = require("../src/content/content.js");

    assert.equal(typeof formatTooltipHtml, "function");
    assert.equal(
        escapeHtml(`<script>alert("xss")</script> & 'test'`),
        "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt; &amp; &#39;test&#39;",
    );

    const payload = [
        "1. Maksud utama",
        `Penjelasan **penting** tentang \`fetchData()\` & <script>alert(1)</script> dengan \`**not-bold**\`.`,
        "2. Istilah penting: **Token** dan `authHeader`",
    ].join("\n");

    const html = formatTooltipHtml(payload);
    assert.equal(html.includes("<script>"), false, "Raw <script> tag must never appear");
    assert.equal(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"), true);
    assert.equal(html.includes("<strong>penting</strong>"), true);
    assert.equal(html.includes("<code>fetchData()</code>"), true);
    assert.equal(html.includes("<code>**not-bold**</code>"), true);
    assert.equal(html.includes("<strong>**not-bold**</strong>"), false);
    assert.equal(html.includes("1. Maksud utama"), true);
    assert.equal(html.includes("<strong>Token</strong>"), true);
    assert.equal(html.includes("<code>authHeader</code>"), true);
});

test("content.js tooltip uses Shadow DOM, supports Copy/Close/Escape, pause-on-hover, and sends badge updates", async () => {
    const timers = [];
    const clearedTimers = [];
    const runtimeMessages = [];
    const documentListeners = new Map();
    let messageHandler = null;
    let clipboardWritten = null;

    function createMiniDom() {
        const parseShadow = (html) => {
            const listeners = new Map();
            const copyBtn = {
                classList: {
                    _classes: new Set(),
                    add(c) { this._classes.add(c); },
                    remove(c) { this._classes.delete(c); },
                    contains(c) { return this._classes.has(c); },
                },
                innerHTML: html.includes("Salin") ? "Salin" : "",
                addEventListener(type, fn) { listeners.set(`copy:${type}`, fn); },
                click() { return listeners.get("copy:click")?.(); },
            };
            const closeBtn = {
                addEventListener(type, fn) { listeners.set(`close:${type}`, fn); },
                click() { return listeners.get("close:click")?.(); },
            };
            const card = {
                addEventListener(type, fn) { listeners.set(`card:${type}`, fn); },
                dispatch(type) { return listeners.get(`card:${type}`)?.(); },
            };
            return {
                _html: html,
                querySelector(sel) {
                    if (sel === ".mars-card") return card;
                    return null;
                },
                getElementById(id) {
                    if (id === "mars-tooltip-copy") return copyBtn;
                    if (id === "mars-tooltip-close") return closeBtn;
                    return null;
                },
            };
        };

        const bodyChildren = [];
        const createEl = (tag) => {
            const el = {
                tagName: tag.toUpperCase(),
                id: "",
                attributes: {},
                style: { cssText: "" },
                shadowRoot: null,
                removed: false,
                setAttribute(k, v) { this.attributes[k] = v; },
                getAttribute(k) { return this.attributes[k]; },
                attachShadow(opts) {
                    assert.equal(opts.mode, "open");
                    let shadowObj = null;
                    const proxy = {
                        set innerHTML(val) {
                            shadowObj = parseShadow(val);
                        },
                        get innerHTML() {
                            return shadowObj?._html || "";
                        },
                        querySelector(sel) { return shadowObj?.querySelector(sel); },
                        getElementById(id) { return shadowObj?.getElementById(id); },
                    };
                    el.shadowRoot = proxy;
                    return proxy;
                },
                remove() {
                    this.removed = true;
                },
            };
            return el;
        };

        const body = {
            appendChild(child) {
                bodyChildren.push(child);
                return child;
            },
        };

        return {
            bodyChildren,
            document: {
                body,
                documentElement: body,
                createElement: createEl,
                addEventListener(type, fn) {
                    documentListeners.set(type, fn);
                },
                removeEventListener(type, fn) {
                    if (documentListeners.get(type) === fn) {
                        documentListeners.delete(type);
                    }
                },
            },
        };
    }

    const { bodyChildren, document } = createMiniDom();

    await withGlobals(
        {
            document,
            window: {
                addEventListener() {},
                postMessage() {},
            },
            location: {
                hostname: "docs.example.com",
                pathname: "/guide",
            },
            history: {
                pushState() {},
                replaceState() {},
            },
            MutationObserver: class {
                observe() {}
            },
            navigator: {
                clipboard: {
                    async writeText(value) {
                        clipboardWritten = value;
                    },
                },
            },
            setTimeout(fn, delay) {
                const id = timers.length + 1;
                timers.push({ id, fn, delay });
                return id;
            },
            clearTimeout(id) {
                clearedTimers.push(id);
            },
            MarsTranslator: {
                constants: {
                    API_BASE_URL: "http://127.0.0.1:8000",
                    BLOCKED_HOSTS: [],
                    BLOCKED_PATHS: [],
                    MAX_BATCH_SIZE: 20,
                    SETTINGS_STORAGE_KEY: "marsTranslatorSettings",
                },
                messageTypes: {
                    TRANSLATE_VISIBLE_TEXT: "TRANSLATE_VISIBLE_TEXT",
                    RESTORE_ORIGINAL_TEXT: "RESTORE_ORIGINAL_TEXT",
                    MODEL_CHANGED: "MODEL_CHANGED",
                },
                api: {},
                domScanner: {
                    isTranslatableNode: () => true,
                },
                createTextReplacer: () => ({
                    initializePersistentCache: async () => {},
                    setCachedTranslation: () => {},
                }),
                createViewportTranslator: () => ({
                    clearTimers: () => {},
                    handleModelChange: () => {},
                    handlePageChange: () => {},
                    restoreOriginalText: () => {},
                    scheduleBackgroundTranslate: () => {},
                    scheduleViewportTranslate: () => {},
                    translateViewportNow: async () => ({ ok: true }),
                }),
            },
            chrome: {
                runtime: {
                    onMessage: {
                        addListener(fn) {
                            messageHandler = fn;
                        },
                    },
                    sendMessage(msg) {
                        runtimeMessages.push(msg);
                        return Promise.resolve();
                    },
                },
                storage: {
                    sync: {
                        get: async () => ({
                            marsTranslatorSettings: { autoTranslate: true, disabledHosts: [] },
                        }),
                    },
                    onChanged: {
                        addListener() {},
                    },
                },
            },
        },
        async () => {
            delete require.cache[require.resolve("../src/content/content.js")];
            require("../src/content/content.js");

            // Allow initialization Promise.all().finally() microtasks to settle
            await new Promise((r) => setImmediate(r));
            await new Promise((r) => setImmediate(r));

            assert.ok(
                runtimeMessages.some((m) => m.type === "MARS_UPDATE_BADGE" && m.state === "active"),
                "Initial active page should send MARS_UPDATE_BADGE: active",
            );

            // Trigger RESTORE_ORIGINAL_TEXT -> idle badge
            messageHandler({ type: "RESTORE_ORIGINAL_TEXT" }, {}, () => {});
            assert.ok(
                runtimeMessages.some((m) => m.type === "MARS_UPDATE_BADGE" && m.state === "idle"),
                "Restore should send MARS_UPDATE_BADGE: idle",
            );

            // Trigger SHOW_TRANSLATION_TOOLTIP
            messageHandler(
                { type: "SHOW_TRANSLATION_TOOLTIP", text: "1. Maksud utama\n**Halo** `world`", mode: "explain" },
                {},
                () => {},
            );
            assert.equal(bodyChildren.length, 1);
            const host = bodyChildren[0];
            assert.equal(host.id, "mars-translator-tooltip");
            assert.equal(host.getAttribute("data-mars-ui"), "true");
            assert.ok(host.shadowRoot, "Tooltip must attach an open Shadow DOM");
            assert.ok(host.shadowRoot.innerHTML.includes("<strong>Halo</strong>"));
            assert.ok(host.shadowRoot.innerHTML.includes("<code>world</code>"));

            // Initial 30s timer
            const initialTimer = timers.find((t) => t.delay === 30000);
            assert.ok(initialTimer, "Initial 30s auto-dismiss timer should be scheduled");

            // Hover pauses auto-dismiss, mouseleave schedules 8s timer
            const card = host.shadowRoot.querySelector(".mars-card");
            card.dispatch("mouseenter");
            assert.ok(clearedTimers.includes(initialTimer.id), "mouseenter should pause auto-dismiss timer");
            card.dispatch("mouseleave");
            assert.ok(timers.some((t) => t.delay === 8000), "mouseleave should resume with 8s timer");

            // Copy button copies raw text and updates feedback
            const copyBtn = host.shadowRoot.getElementById("mars-tooltip-copy");
            await copyBtn.click();
            assert.equal(clipboardWritten, "1. Maksud utama\n**Halo** `world`");
            assert.ok(copyBtn.innerHTML.includes("Tersalin ✓"));
            assert.equal(copyBtn.classList.contains("is-copied"), true);

            // Escape dismisses tooltip and cleans up listener
            const keydownFn = documentListeners.get("keydown");
            assert.equal(typeof keydownFn, "function");
            keydownFn({ key: "Escape" });
            assert.equal(host.removed, true);
            assert.equal(documentListeners.has("keydown"), false);
        },
    );
});

test("subtitle_translator.js renders Shadow DOM toast with SVG icons and animated progress bar", async () => {
    const docRootChildren = [];
    let progressTrackDisplay = "";
    let progressBarWidth = "";
    let iconHtml = "";
    let labelText = "";

    await withGlobals(
        {
            document: {
                getElementById: () => null,
                head: { appendChild() {} },
                documentElement: {
                    appendChild(node) {
                        docRootChildren.push(node);
                        return node;
                    },
                },
                querySelectorAll: () => [],
                createElement(tag) {
                    return {
                        tagName: tag.toUpperCase(),
                        id: "",
                        attributes: {},
                        style: { cssText: "" },
                        shadowRoot: null,
                        setAttribute(k, v) { this.attributes[k] = v; },
                        getAttribute(k) { return this.attributes[k]; },
                        attachShadow(opts) {
                            assert.equal(opts.mode, "open");
                            const pill = {
                                classList: {
                                    _c: new Set(),
                                    add(c) { this._c.add(c); },
                                    remove(c) { this._c.delete(c); },
                                },
                                addEventListener() {},
                            };
                            const iconEl = {
                                set innerHTML(v) { iconHtml = v; },
                                get innerHTML() { return iconHtml; },
                            };
                            const labelEl = {
                                set textContent(v) { labelText = v; },
                                get textContent() { return labelText; },
                            };
                            const trackEl = {
                                style: {
                                    set display(v) { progressTrackDisplay = v; },
                                    get display() { return progressTrackDisplay; },
                                },
                            };
                            const barEl = {
                                style: {
                                    set width(v) { progressBarWidth = v; },
                                    get width() { return progressBarWidth; },
                                },
                            };
                            let rawHtml = "";
                            const shadow = {
                                set innerHTML(v) { rawHtml = v; },
                                get innerHTML() { return rawHtml; },
                                querySelector(sel) { return sel === ".mars-toast" ? pill : null; },
                                getElementById(id) {
                                    if (id === "mars-toast-icon") return iconEl;
                                    if (id === "mars-toast-label") return labelEl;
                                    if (id === "mars-toast-progress-track") return trackEl;
                                    if (id === "mars-toast-progress-bar") return barEl;
                                    return null;
                                },
                            };
                            this.shadowRoot = shadow;
                            return shadow;
                        },
                        remove() {},
                    };
                },
            },
            window: {
                addEventListener() {},
            },
            location: {
                hostname: "www.youtube.com",
            },
            MutationObserver: class {
                observe() {}
            },
            MarsTranslator: {
                api: {},
            },
            chrome: {
                runtime: {
                    getURL: (p) => `chrome-extension://test/${p}`,
                    onMessage: { addListener() {} },
                },
            },
        },
        () => {
            delete require.cache[require.resolve("../src/content/subtitle_translator.js")];
            require("../src/content/subtitle_translator.js");

            const showSubtitleStatus = global.MarsTranslator.showSubtitleStatus;
            assert.equal(typeof showSubtitleStatus, "function");

            showSubtitleStatus("Menerjemahkan Subtitle...", 45);
            const toastHost = docRootChildren.find((n) => n.attributes?.["data-mars-ui"] === "true");
            assert.ok(toastHost, "Subtitle toast host must have data-mars-ui='true'");
            assert.ok(toastHost.shadowRoot, "Subtitle toast must use Shadow DOM");
            assert.ok(iconHtml.includes("<svg") && iconHtml.includes("mars-spin"));
            assert.equal(labelText, "Menerjemahkan Subtitle... (45%)");
            assert.equal(progressTrackDisplay, "block");
            assert.equal(progressBarWidth, "45%");

            showSubtitleStatus("Subtitle Diterjemahkan", 100, true, false);
            assert.ok(iconHtml.includes("<svg") && iconHtml.includes("mars-success"));
            assert.equal(progressBarWidth, "100%");

            showSubtitleStatus("Gagal menerjemahkan subtitle", null, false, true);
            assert.ok(iconHtml.includes("<svg") && iconHtml.includes("mars-error"));
            assert.equal(progressTrackDisplay, "none");
        },
    );
});
