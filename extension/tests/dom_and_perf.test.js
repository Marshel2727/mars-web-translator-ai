const test = require("node:test");
const assert = require("node:assert/strict");

function createMockElement({
    tagName = "DIV",
    className = "",
    dataset = {},
    children = [],
    parentElement = null,
    style = { display: "block", visibility: "visible", opacity: "1" },
    rect = { top: 10, left: 10, bottom: 30, right: 200, width: 190, height: 20 },
    closestMatch = null,
    counters = null,
} = {}) {
    const element = {
        nodeType: 1,
        tagName,
        className,
        dataset,
        children,
        parentElement,
        _style: style,
        _rect: rect,
        closest(selector) {
            if (counters) counters.closest += 1;
            if (typeof closestMatch === "function") return closestMatch(selector);
            return closestMatch;
        },
        getBoundingClientRect() {
            if (counters) counters.getBoundingClientRect += 1;
            return this._rect;
        },
        contains(target) {
            let current = target;
            while (current) {
                if (current === this) return true;
                current = current.parentElement;
            }
            return false;
        },
    };

    for (const child of children) {
        if (child && !child.parentElement) {
            child.parentElement = element;
        }
    }

    return element;
}

function createTextNode(nodeValue, parentElement) {
    return {
        nodeType: 3,
        nodeValue,
        parentElement,
    };
}

async function withDomEnvironment(fn) {
    const prev = {
        MarsTranslator: global.MarsTranslator,
        chrome: global.chrome,
        document: global.document,
        window: global.window,
        NodeFilter: global.NodeFilter,
        fetch: global.fetch,
    };

    try {
        return await fn();
    } finally {
        for (const [key, value] of Object.entries(prev)) {
            if (value === undefined) {
                delete global[key];
            } else {
                global[key] = value;
            }
        }
    }
}

function loadExtensionModules({ lang = "en", textNodes = [], getComputedStyleSpy } = {}) {
    delete global.chrome;
    global.MarsTranslator = {};

    const body = createMockElement({ tagName: "BODY" });
    global.NodeFilter = {
        SHOW_TEXT: 4,
        FILTER_ACCEPT: 1,
        FILTER_REJECT: 2,
    };
    global.window = {
        innerHeight: 800,
        innerWidth: 1200,
        getComputedStyle(el) {
            if (getComputedStyleSpy) getComputedStyleSpy(el);
            return el._style || { display: "block", visibility: "visible", opacity: "1" };
        },
    };
    global.document = {
        documentElement: { lang },
        body,
        createTreeWalker(_root, _whatToShow, filter) {
            let index = 0;
            return {
                nextNode() {
                    while (index < textNodes.length) {
                        const candidate = textNodes[index++];
                        if (!filter || filter.acceptNode(candidate) === global.NodeFilter.FILTER_ACCEPT) {
                            return candidate;
                        }
                    }
                    return null;
                },
            };
        },
    };

    for (const relPath of [
        "../src/shared/constants.js",
        "../src/shared/language_detector.js",
        "../src/content/dom_scanner.js",
        "../src/content/text_replacer.js",
        "../src/content/viewport_translator.js",
    ]) {
        const resolved = require.resolve(relPath);
        delete require.cache[resolved];
        require(relPath);
    }

    return {
        body,
        ...global.MarsTranslator,
    };
}

test("languageDetector strips URLs, inline code, and placeholders and detects technical ID/EN", async () => {
    await withDomEnvironment(() => {
        const { languageDetector } = loadExtensionModules();

        const techId = "Pastikan berkas konfigurasi di https://example.com/docs/setup/guide/index.html dan perintah `npm run build` serta {{CODE_0}} tersedia untuk pengguna.";
        const idResult = languageDetector.detectLanguage(techId);
        assert.equal(idResult.language, "id");
        assert.equal(languageDetector.shouldSkipTranslation(techId), true);

        const techEn = "Before you configure `my_service` at https://example.com/api/v1/docs with {{CODE_0}}, each step should ensure these values will work without errors.";
        const enResult = languageDetector.detectLanguage(techEn);
        assert.equal(enResult.language, "en");
        assert.equal(languageDetector.shouldSkipTranslation(techEn), false);

        const onlyTechTokens = "See https://example.com/a/b/c `fooBarBaz` {{CODE_12}}";
        assert.equal(languageDetector.detectLanguage(onlyTechTokens).language, "unknown");
    });
});

test("domScanner caches per-parent visibility and viewport checks within a scan", async () => {
    await withDomEnvironment(() => {
        const styleCalls = [];
        const counters = { closest: 0, getBoundingClientRect: 0 };
        const textNodes = [];

        const { body, domScanner } = loadExtensionModules({
            textNodes,
            getComputedStyleSpy: (el) => styleCalls.push(el),
        });

        const paragraph = createMockElement({
            tagName: "P",
            parentElement: body,
            counters,
        });
        const hiddenCounters = { closest: 0, getBoundingClientRect: 0 };
        const hiddenDiv = createMockElement({
            tagName: "DIV",
            parentElement: body,
            style: { display: "none", visibility: "visible", opacity: "1" },
            counters: hiddenCounters,
        });
        const codeCounters = { closest: 0, getBoundingClientRect: 0 };
        const codeBlock = createMockElement({
            tagName: "CODE",
            parentElement: body,
            closestMatch: () => ({ tagName: "CODE" }),
            counters: codeCounters,
        });

        const visibleSiblings = [
            createTextNode("First sibling prose sentence.", paragraph),
            createTextNode("Second sibling prose sentence.", paragraph),
            createTextNode("Third sibling prose sentence.", paragraph),
            createTextNode("Fourth sibling prose sentence.", paragraph),
        ];
        const hiddenSiblings = [
            createTextNode("Hidden sibling text one.", hiddenDiv),
            createTextNode("Hidden sibling text two.", hiddenDiv),
        ];
        const skippedSiblings = [
            createTextNode("Skipped code prose one.", codeBlock),
            createTextNode("Skipped code prose two.", codeBlock),
        ];

        textNodes.push(...visibleSiblings, ...hiddenSiblings, ...skippedSiblings);

        const collected = domScanner.collectTextNodes({ visibleOnly: true }, new Map());

        assert.equal(collected.length, 4);
        assert.deepEqual(collected, visibleSiblings);
        assert.equal(styleCalls.filter((el) => el === paragraph).length, 1);
        assert.equal(counters.getBoundingClientRect, 1);
        assert.equal(counters.closest, 1);

        assert.equal(styleCalls.filter((el) => el === hiddenDiv).length, 1);
        assert.equal(hiddenCounters.getBoundingClientRect, 0);
        assert.equal(hiddenCounters.closest, 1);

        assert.equal(codeCounters.closest, 1);
        assert.equal(styleCalls.filter((el) => el === codeBlock).length, 0);

        // Direct single-node call without scanCache remains backward compatible
        assert.equal(domScanner.isTranslatableNode(visibleSiblings[0], { visibleOnly: true }, new Map()), true);
        assert.equal(counters.getBoundingClientRect, 2);
        assert.equal(counters.closest, 2);
    });
});

test("domScanner accepts short prose fragments and rejects code-like tokens", async () => {
    await withDomEnvironment(() => {
        const { body, domScanner } = loadExtensionModules();

        const inlineCodeChild = createMockElement({ tagName: "CODE" });
        const proseWithInline = createMockElement({
            tagName: "P",
            parentElement: body,
            children: [inlineCodeChild],
        });
        const headingWithSpan = createMockElement({
            tagName: "H2",
            parentElement: body,
            children: [createMockElement({ tagName: "SPAN" })],
        });
        const plainParagraph = createMockElement({
            tagName: "P",
            parentElement: body,
        });
        const plainButton = createMockElement({
            tagName: "BUTTON",
            parentElement: body,
        });
        const plainDiv = createMockElement({
            tagName: "DIV",
            parentElement: body,
        });

        // Rejected empty, pure punctuation/digits, and code-like tokens
        for (const bad of [
            "",
            "   ",
            "--- === ***",
            "1234567890",
            "camelCaseIdentifier",
            "snake_case_identifier",
            "--verbose-flag",
            "v1.2.3",
            "/path/to/file",
            "src/content/dom_scanner.js",
            "runTask()",
        ]) {
            assert.equal(
                domScanner.isTranslatableNode(createTextNode(bad, plainDiv), {}, new Map()),
                false,
                `Expected token to be rejected: ${bad}`,
            );
        }

        // Accepted >= 10 char prose
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("Configuration", plainDiv), {}, new Map()),
            true,
        );

        // Accepted 4 <= len < 10 with space and alphabetic word
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("See also", plainDiv), {}, new Map()),
            true,
        );

        // Accepted 4 <= len < 10 inside prose element with inline child element
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("Call ", proseWithInline), {}, new Map()),
            true,
        );
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("Setup", headingWithSpan), {}, new Map()),
            true,
        );

        // Rejected < 10 single words without spaces outside inline-child prose parents, or < 4 chars
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("Save", plainButton), {}, new Map()),
            false,
        );
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("Click", plainParagraph), {}, new Map()),
            false,
        );
        assert.equal(
            domScanner.isTranslatableNode(createTextNode("For ", proseWithInline), {}, new Map()),
            false,
        );
    });
});

test("viewportTranslator deduplicates identical trimmed text in translateNodeBatch", async () => {
    await withDomEnvironment(async () => {
        const textNodes = [];
        const { body, constants, domScanner, createTextReplacer, createViewportTranslator } = loadExtensionModules({
            textNodes,
        });

        const container = createMockElement({ tagName: "DIV", parentElement: body });
        const node1 = createTextNode("Submit form", container);
        const node2 = createTextNode("  Submit form  ", container);
        const node3 = createTextNode("Cancel order", container);
        const node4 = createTextNode("Submit form", container);
        textNodes.push(node1, node2, node3, node4);

        const state = {
            originalTextMap: new Map(),
            translationCache: new Map(),
            priorityQueue: [],
            backgroundQueue: [],
            queuedNodeSet: new Set(),
            priorityNodeSet: new Set(),
            backgroundNodeSet: new Set(),
            autoTranslatePreference: true,
            autoTranslateEnabled: true,
            maxBatchSize: constants.MAX_BATCH_SIZE,
            activeModel: "test-model",
            translationProfile: "profile-1",
            optionsFingerprint: "",
            cacheContext: {
                translationProfile: "profile-1",
                model: "test-model",
                optionsFingerprint: "",
            },
            priorityTimer: null,
            backgroundTimer: null,
            isProcessingQueue: false,
            isApplyingTranslations: false,
            activePageToken: 1,
        };

        const textReplacer = createTextReplacer({
            originalTextMap: state.originalTextMap,
            translationCache: state.translationCache,
            isTranslatableNode: (node, options = {}) => domScanner.isTranslatableNode(node, options, state.originalTextMap),
            getApplyingState: () => state.isApplyingTranslations,
            setApplyingState: (val) => { state.isApplyingTranslations = val; },
            getCacheContext: () => state.cacheContext,
        });

        const apiCalls = [];
        const api = {
            async translateBatch(items) {
                apiCalls.push(items);
                return {
                    model: "test-model",
                    translation_profile: "profile-1",
                    results: items.map((item) => ({
                        id: item.id,
                        translated_text: item.text === "Submit form" ? "Kirim formulir" : "Batalkan pesanan",
                    })),
                };
            },
        };

        const viewportTranslator = createViewportTranslator({
            state,
            domScanner,
            textReplacer,
            api,
        });

        const response = await viewportTranslator.translateViewportNow();
        assert.equal(response.ok, true);
        assert.equal(apiCalls.length, 1);
        assert.equal(apiCalls[0].length, 2);
        assert.deepEqual(
            apiCalls[0].map((item) => item.text),
            ["Submit form", "Cancel order"],
        );

        assert.equal(node1.nodeValue, "Kirim formulir");
        assert.equal(node2.nodeValue, "  Kirim formulir  ");
        assert.equal(node3.nodeValue, "Batalkan pesanan");
        assert.equal(node4.nodeValue, "Kirim formulir");
    });
});

test("api.js and service_worker.js cache storage reads when onChanged exists and invalidate cleanly", async () => {
    await withDomEnvironment(async () => {
        const listeners = [];
        let syncReads = 0;
        let currentSettings = { numCtx: 1024, apiBaseUrl: "http://127.0.0.1:8000" };
        const sendCalls = [];

        const syncRef1 = {
            get: async () => {
                syncReads += 1;
                return { marsTranslatorSettings: { ...currentSettings } };
            },
        };
        const onChanged = {
            addListener(fn) {
                listeners.push(fn);
            },
        };

        global.MarsTranslator = {};
        global.chrome = {
            runtime: {
                sendMessage: async (msg) => {
                    sendCalls.push(msg);
                    return { ok: true, data: { results: [] } };
                },
            },
            storage: {
                sync: syncRef1,
                onChanged,
            },
        };

        delete require.cache[require.resolve("../src/shared/api.js")];
        require("../src/shared/api.js");
        const api = global.MarsTranslator.api;

        await api.translateBatch([{ id: "1", text: "First" }]);
        await api.translateBatch([{ id: "2", text: "Second" }]);
        assert.equal(syncReads, 1);
        assert.equal(sendCalls[0].payload.options.num_ctx, 1024);
        assert.equal(sendCalls[1].payload.options.num_ctx, 1024);

        // Fire storage.onChanged to invalidate cache
        currentSettings = { numCtx: 2048, apiBaseUrl: "http://127.0.0.1:8000" };
        listeners.forEach((fn) => fn({ marsTranslatorSettings: { newValue: currentSettings } }, "sync"));

        await api.translateBatch([{ id: "3", text: "Third" }]);
        assert.equal(syncReads, 2);
        assert.equal(sendCalls[2].payload.options.num_ctx, 2048);

        // Replace chrome.storage.sync reference directly (like tests do)
        let sync2Reads = 0;
        global.chrome.storage.sync = {
            get: async () => {
                sync2Reads += 1;
                return { marsTranslatorSettings: { numCtx: 4096 } };
            },
        };
        await api.translateBatch([{ id: "4", text: "Fourth" }]);
        assert.equal(sync2Reads, 1);
        assert.equal(sendCalls[3].payload.options.num_ctx, 4096);

        // Remove onChanged -> caching must stay disabled
        let uncachedReads = 0;
        global.chrome = {
            runtime: global.chrome.runtime,
            storage: {
                sync: {
                    get: async () => {
                        uncachedReads += 1;
                        return { marsTranslatorSettings: { numCtx: uncachedReads * 100 } };
                    },
                },
            },
        };
        await api.translateBatch([{ id: "5", text: "Fifth" }]);
        await api.translateBatch([{ id: "6", text: "Sixth" }]);
        assert.equal(uncachedReads, 2);
        assert.equal(sendCalls[4].payload.options.num_ctx, 100);
        assert.equal(sendCalls[5].payload.options.num_ctx, 200);

        // Verify service_worker.js caching with onChanged + selective invalidation
        const swListeners = [];
        let swSyncReads = 0;
        let swLocalReads = 0;
        let swBaseUrl = "http://127.0.0.1:8000";
        let swToken = "abcdefghijklmnopqrstuvwxyz-0123456789-token";

        global.chrome = {
            storage: {
                sync: {
                    get: async () => {
                        swSyncReads += 1;
                        return { marsTranslatorSettings: { apiBaseUrl: swBaseUrl } };
                    },
                },
                local: {
                    get: async () => {
                        swLocalReads += 1;
                        return { marsApiToken: swToken };
                    },
                },
                onChanged: {
                    addListener(fn) {
                        swListeners.push(fn);
                    },
                },
            },
        };

        const fetchedUrls = [];
        global.fetch = async (url) => {
            fetchedUrls.push(url);
            return { ok: true, status: 200, json: async () => ({ status: "ok" }) };
        };

        delete require.cache[require.resolve("../src/background/service_worker.js")];
        const worker = require("../src/background/service_worker.js");

        await worker.requestBackend("health");
        await worker.requestBackend("health");
        assert.equal(swSyncReads, 1);
        assert.equal(swLocalReads, 1);

        // Invalidate only sync
        swBaseUrl = "http://localhost:9000";
        swListeners.forEach((fn) => fn({ marsTranslatorSettings: { newValue: { apiBaseUrl: swBaseUrl } } }, "sync"));
        await worker.requestBackend("health");
        assert.equal(swSyncReads, 2);
        assert.equal(swLocalReads, 1);
        assert.equal(fetchedUrls[2], "http://localhost:9000/api/v1/health/");
    });
});

test("options presets and disabledHosts parser prevent batch truncation and normalize host rules", () => {
    delete require.cache[require.resolve("../src/options/options.js")];
    const { DEFAULTS, PRESETS, parseDisabledHosts } = require("../src/options/options.js");

    assert.equal(DEFAULTS.numCtx, 4096);
    assert.ok(DEFAULTS.numPredict >= 1024);
    assert.ok(PRESETS.subtitle.numPredict >= 512);
    assert.ok(PRESETS.balanced.numPredict >= 1024);
    assert.ok(PRESETS.quality.numPredict >= 2048);
    assert.ok(PRESETS.balanced.numCtx <= 4096);
    assert.ok(PRESETS.quality.numCtx <= 4096);

    const parsed = parseDisabledHosts(
        "https://docs.github.com/en/actions\nGITHUB.COM\nlocalhost:3000, docs.github.com\n"
    );
    assert.deepEqual(parsed, ["docs.github.com", "github.com", "localhost"]);
});
