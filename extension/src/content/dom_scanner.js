(() => {
    globalThis.MarsTranslator = globalThis.MarsTranslator || {};

    const { SKIP_SELECTOR } = globalThis.MarsTranslator.constants;
    const languageDetector = globalThis.MarsTranslator.languageDetector;

    const SYNTAX_HIGHLIGHT_PATTERN = /\b(hljs|highlight|prism|shiki|CodeMirror|monaco|code-block|syntax|token|language-)\b/i;
    const PROSE_PARENT_TAGS = new Set([
        "P", "LI", "TD", "TH", "DD", "DT", "BLOCKQUOTE",
        "H1", "H2", "H3", "H4", "H5", "H6",
    ]);
    const INLINE_CHILD_TAGS = new Set([
        "CODE", "A", "STRONG", "EM", "SPAN", "B", "I",
    ]);
    const ALPHA_WORD_PATTERN = /[a-zA-Z]{3,}/;
    const PURE_NON_WORD_PATTERN = /^[\d\s\p{P}\p{S}]+$/u;

    function isVisibleStyle(style) {
        return (
            style.display !== "none" &&
            style.visibility !== "hidden" &&
            style.opacity !== "0"
        );
    }

    function isRectVisible(rect) {
        return rect.width > 0 && rect.height > 0;
    }

    function isRectInViewport(rect) {
        return (
            rect.bottom > 0 &&
            rect.right > 0 &&
            rect.top < window.innerHeight &&
            rect.left < window.innerWidth
        );
    }

    function isCodeLikeToken(cleanText) {
        if (/\s/.test(cleanText)) return false;
        if (/^-/.test(cleanText)) return true;
        if (/[_\/\\]/.test(cleanText)) return true;
        if (/[a-z][A-Z]/.test(cleanText)) return true;
        if (/[a-zA-Z0-9]\.[a-zA-Z0-9]/.test(cleanText)) return true;
        if (/[a-zA-Z0-9]:[a-zA-Z0-9]/.test(cleanText)) return true;
        if (/[a-zA-Z0-9_]\(/.test(cleanText)) return true;
        if (/^0x[0-9a-f]+$/i.test(cleanText)) return true;
        if (/^\d+[a-zA-Z]+$/.test(cleanText)) return true;
        if (/^[@#$~]|::|->|=>|[={}[\]<>`]/.test(cleanText)) return true;
        return false;
    }

    function hasProseParentWithInlineChildren(parent) {
        if (!parent) return false;
        const tagName = String(parent.tagName || "").toUpperCase();
        if (!PROSE_PARENT_TAGS.has(tagName)) return false;

        const children = parent.children || (parent.childNodes
            ? Array.from(parent.childNodes).filter((child) => child && child.nodeType === 1)
            : null);
        if (!children) return false;

        for (let i = 0; i < children.length; i += 1) {
            const childTag = String(children[i]?.tagName || "").toUpperCase();
            if (INLINE_CHILD_TAGS.has(childTag)) {
                return true;
            }
        }

        return false;
    }

    function isGoodText(text, parent = null) {
        if (!text) return false;

        const cleanText = String(text).trim();
        if (!cleanText) return false;
        if (PURE_NON_WORD_PATTERN.test(cleanText)) return false;
        if (isCodeLikeToken(cleanText)) return false;

        if (cleanText.length >= 10) return true;

        if (cleanText.length >= 4 && ALPHA_WORD_PATTERN.test(cleanText)) {
            if (/\s/.test(cleanText) || hasProseParentWithInlineChildren(parent)) {
                return true;
            }
        }

        return false;
    }

    function hasSyntaxHighlightAncestor(element) {
        let current = element;
        while (current && current !== document.body) {
            if (current.className && typeof current.className === "string" && SYNTAX_HIGHLIGHT_PATTERN.test(current.className)) {
                return true;
            }
            if (current.dataset && (current.dataset.language || current.dataset.lang)) {
                return true;
            }
            current = current.parentElement;
        }
        return false;
    }

    function computeParentScanState(parent) {
        if (!document.body.contains(parent)) {
            return { allowedParent: false, inViewport: false };
        }
        if (parent.closest(SKIP_SELECTOR)) {
            return { allowedParent: false, inViewport: false };
        }
        if (hasSyntaxHighlightAncestor(parent)) {
            return { allowedParent: false, inViewport: false };
        }

        const style = window.getComputedStyle(parent);
        if (!isVisibleStyle(style)) {
            return { allowedParent: false, inViewport: false };
        }

        const rect = parent.getBoundingClientRect();
        if (!isRectVisible(rect)) {
            return { allowedParent: false, inViewport: false };
        }

        return {
            allowedParent: true,
            inViewport: isRectInViewport(rect),
        };
    }

    function isTranslatableNode(node, options = {}, originalTextMap = new Map(), scanCache = null) {
        const parent = node.parentElement;
        const text = node.nodeValue?.trim();

        if (languageDetector.isIndonesianPage()) return false;
        if (!parent) return false;
        if (originalTextMap.has(node)) return false;
        if (!isGoodText(text, parent)) return false;

        let parentState = scanCache ? scanCache.get(parent) : undefined;
        if (!parentState) {
            parentState = computeParentScanState(parent);
            if (scanCache) {
                scanCache.set(parent, parentState);
            }
        }

        if (!parentState.allowedParent) return false;
        if (options.visibleOnly && !parentState.inViewport) return false;
        if (languageDetector.shouldSkipTranslation(text)) return false;

        return true;
    }

    function collectTextNodes(options = {}, originalTextMap = new Map()) {
        if (!document.body || languageDetector.isIndonesianPage()) return [];

        const nodes = [];
        const limit = options.limit ?? Infinity;
        const scanCache = new WeakMap();
        const walker = document.createTreeWalker(
            document.body,
            NodeFilter.SHOW_TEXT,
            {
                acceptNode(node) {
                    if (!isTranslatableNode(node, options, originalTextMap, scanCache)) {
                        return NodeFilter.FILTER_REJECT;
                    }

                    return NodeFilter.FILTER_ACCEPT;
                },
            }
        );

        let node = walker.nextNode();
        while (node && nodes.length < limit) {
            nodes.push(node);
            node = walker.nextNode();
        }

        return nodes;
    }

    function cleanupState(originalTextMap, nodeSets) {
        originalTextMap.forEach((originalText, node) => {
            if (!node.parentElement || !document.body.contains(node.parentElement)) {
                originalTextMap.delete(node);
            }
        });

        nodeSets.queuedNodeSet.forEach((node) => {
            if (!node.parentElement || !document.body.contains(node.parentElement) || originalTextMap.has(node)) {
                nodeSets.queuedNodeSet.delete(node);
                nodeSets.priorityNodeSet.delete(node);
                nodeSets.backgroundNodeSet.delete(node);
            }
        });
    }

    globalThis.MarsTranslator.domScanner = {
        collectTextNodes,
        cleanupState,
        isGoodText,
        isTranslatableNode,
    };
})();
