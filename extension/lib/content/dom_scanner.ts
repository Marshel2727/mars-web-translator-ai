import { MAX_TRANSLATE_ITEM_CHARS, SKIP_SELECTOR } from '~/utils/constants';
import { isIndonesianPage, shouldSkipTranslation } from '~/utils/language_detector';

export interface DomScannerOptions {
  visibleOnly?: boolean;
  limit?: number;
  isElementFrozen?: (el: Element) => boolean;
  visibleElements?: WeakSet<Element> | Set<Element>;
  skipPageLangCheck?: boolean;
}

export interface ParentScanState {
  allowedParent: boolean;
  inViewport: boolean;
}

export interface DomScannerNodeSets {
  queuedNodeSet: Set<Text>;
  priorityNodeSet: Set<Text>;
  backgroundNodeSet: Set<Text>;
}

export interface DomScanner {
  collectTextNodes: (
    options?: DomScannerOptions,
    originalTextMap?: Map<Text, string>,
  ) => Text[];
  cleanupState: (
    originalTextMap: Map<Text, string>,
    nodeSets: DomScannerNodeSets,
  ) => void;
  isGoodText: (text: string | null | undefined, parent?: Element | null) => boolean;
  isTranslatableNode: (
    node: Text,
    options?: DomScannerOptions,
    originalTextMap?: Map<Text, string>,
    scanCache?: WeakMap<Element, ParentScanState> | null,
  ) => boolean;
}

const SYNTAX_HIGHLIGHT_PATTERN =
  /\b(hljs|highlight|prism|shiki|CodeMirror|monaco|code-block|syntax|token|language-)\b/i;
const PROSE_PARENT_TAGS = new Set([
  'P',
  'LI',
  'TD',
  'TH',
  'DD',
  'DT',
  'BLOCKQUOTE',
  'H1',
  'H2',
  'H3',
  'H4',
  'H5',
  'H6',
]);
const INLINE_CHILD_TAGS = new Set([
  'CODE',
  'A',
  'STRONG',
  'EM',
  'SPAN',
  'B',
  'I',
]);
const ALPHA_WORD_PATTERN = /[a-zA-Z]{3,}/;
const PURE_NON_WORD_PATTERN = /^[\d\s\p{P}\p{S}]+$/u;
const URL_OR_PATH_PATTERN = /^(?:https?:\/\/|mailto:|\/[\w.-]+\/|[A-Za-z]:\\)\S+$/i;
const SOCIAL_HANDLE_PATTERN = /^@[a-zA-Z0-9_.-]+(?:\s*[·•|]\s*.*)?$/;
const HASHTAG_PATTERN = /^#[a-zA-Z0-9_-]+$/;
const ISO_TIMESTAMP_PATTERN =
  /^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:\s*[A-Z]{2,5}|Z)?)?$/;
const COMPACT_META_PATTERN =
  /^(?:v?\d+(?:\.\d+)+(?:\s*(?:alpha|beta|rc\d*))?|\d+(?:[.,]\d+)?\s*(?:B|KB|MB|GB|TB|ms|fps|Hz|kHz|%)|HTTP\s+\d{3}|[0-9a-f]{12,64})$/i;
const CLI_COMMANDS = new Set([
  'npm',
  'pnpm',
  'yarn',
  'npx',
  'pip',
  'pip3',
  'uv',
  'python',
  'python3',
  'node',
  'git',
  'docker',
  'kubectl',
  'curl',
  'wget',
  'cd',
  'ls',
  'mkdir',
  'rm',
  'cp',
  'mv',
  'chmod',
  'sudo',
  'cargo',
  'go',
  'pytest',
  'vitest',
]);
const CLI_SUBCOMMANDS = new Set([
  'install',
  'add',
  'run',
  'build',
  'exec',
  'commit',
  'push',
  'pull',
  'clone',
  'checkout',
  'rebase',
  'compose',
  'ps',
  'logs',
  'test',
  'init',
  'serve',
  'dev',
]);
const CODE_STATEMENT_PREFIX =
  /^(?:async\s+function|INSERT\s+INTO|const|let|var|function|import|export|def|class|interface|type|return|SELECT|UPDATE)\b/;
const CODE_SYMBOL_DENSITY_PATTERN = /=>|->|===|!==|::|[{}[\];]/g;

function isVisibleStyle(style: CSSStyleDeclaration): boolean {
  return (
    style.display !== 'none' &&
    style.visibility !== 'hidden' &&
    style.opacity !== '0'
  );
}

function isRectVisible(rect: DOMRect): boolean {
  return rect.width > 0 && rect.height > 0;
}

function isRectInViewport(rect: DOMRect): boolean {
  return (
    rect.bottom > 0 &&
    rect.right > 0 &&
    rect.top < window.innerHeight &&
    rect.left < window.innerWidth
  );
}

function isCodeLikeToken(cleanText: string): boolean {
  if (/\s/.test(cleanText)) return false;
  if (/^-/.test(cleanText)) return true;
  if (/[_/\\]/.test(cleanText)) return true;
  if (/[a-z][A-Z]/.test(cleanText)) return true;
  if (/[a-zA-Z0-9]\.[a-zA-Z0-9]/.test(cleanText)) return true;
  if (/[a-zA-Z0-9]:[a-zA-Z0-9]/.test(cleanText)) return true;
  if (/[a-zA-Z0-9_]\(/.test(cleanText)) return true;
  if (/^0x[0-9a-f]+$/i.test(cleanText)) return true;
  if (/^\d+[a-zA-Z]+$/.test(cleanText)) return true;
  if (/^[@#$~]|::|->|=>|[={}[\]<>`]/.test(cleanText)) return true;
  return false;
}

function hasProseParentWithInlineChildren(parent: Element | null | undefined): boolean {
  if (!parent) return false;
  const tagName = String(parent.tagName || '').toUpperCase();
  if (!PROSE_PARENT_TAGS.has(tagName)) return false;

  const children =
    parent.children ||
    (parent.childNodes
      ? Array.from(parent.childNodes).filter(
          (child): child is Element => Boolean(child) && child.nodeType === 1,
        )
      : null);
  if (!children) return false;

  for (let i = 0; i < children.length; i += 1) {
    const childTag = String(children[i]?.tagName || '').toUpperCase();
    if (INLINE_CHILD_TAGS.has(childTag)) {
      return true;
    }
  }

  return false;
}

function isCompactMetadataOrUrl(cleanText: string): boolean {
  const unwrapped = cleanText.replace(/^[(\[]+|[)\]]+$/g, '').trim();
  if (unwrapped && URL_OR_PATH_PATTERN.test(unwrapped)) return true;
  if (SOCIAL_HANDLE_PATTERN.test(cleanText)) return true;
  if (HASHTAG_PATTERN.test(cleanText)) return true;
  if (ISO_TIMESTAMP_PATTERN.test(cleanText)) return true;
  if (COMPACT_META_PATTERN.test(cleanText)) return true;
  return false;
}

function isCliCommandLine(cleanText: string): boolean {
  const tokens = cleanText.split(/\s+/);
  if (tokens.length < 2) return false;
  const firstRaw = tokens[0] ?? '';
  const firstLower = firstRaw.toLowerCase();
  if (!CLI_COMMANDS.has(firstLower)) return false;

  const rest = tokens.slice(1);
  const hasFlagOrPathToken = rest.some(
    (token) =>
      /^--?[a-zA-Z0-9][\w-]*$/.test(token) ||
      /[\\/]/.test(token) ||
      /^https?:\/\//i.test(token) ||
      /^@[a-zA-Z0-9_-]+\/[a-zA-Z0-9_.-]+/.test(token) ||
      /\.(?:js|ts|jsx|tsx|py|sh|json|ya?ml|toml|lock|txt|env)$/i.test(token) ||
      /==|>=|<=/.test(token),
  );
  if (hasFlagOrPathToken) return true;

  const secondLower = (rest[0] ?? '').toLowerCase();
  if (firstRaw === firstLower && CLI_SUBCOMMANDS.has(secondLower)) {
    return true;
  }

  return false;
}

function isCodeLikeMultiWord(cleanText: string): boolean {
  if (!/\s/.test(cleanText)) return false;
  if (isCliCommandLine(cleanText)) return true;

  if (CODE_STATEMENT_PREFIX.test(cleanText)) {
    const hasCoreSyntax =
      /[={};]|=>|::|\([^)]*\)/.test(cleanText) ||
      (/^(?:import|export)\b/.test(cleanText) && /\bfrom\s+['"`]/.test(cleanText)) ||
      (/^SELECT\b/.test(cleanText) && /\bFROM\b/i.test(cleanText));
    if (hasCoreSyntax) return true;
  }

  if (cleanText.length < 120) {
    const symbolMatches = cleanText.match(CODE_SYMBOL_DENSITY_PATTERN);
    if (symbolMatches && symbolMatches.length >= 3) {
      return true;
    }
  }

  return false;
}

/**
 * Determines whether a text fragment is likely natural-language prose worth translating.
 */
export function isGoodText(
  text: string | null | undefined,
  parent: Element | null = null,
): boolean {
  if (!text) return false;

  const cleanText = String(text).trim();
  if (!cleanText) return false;
  if (cleanText.length > MAX_TRANSLATE_ITEM_CHARS) return false;
  if (PURE_NON_WORD_PATTERN.test(cleanText)) return false;
  if (isCompactMetadataOrUrl(cleanText)) return false;
  if (isCodeLikeToken(cleanText)) return false;
  if (isCodeLikeMultiWord(cleanText)) return false;

  if (cleanText.length >= 10) return true;

  if (cleanText.length >= 4 && ALPHA_WORD_PATTERN.test(cleanText)) {
    if (/\s/.test(cleanText) || hasProseParentWithInlineChildren(parent)) {
      return true;
    }
  }

  return false;
}

function hasSyntaxHighlightAncestor(element: Element | null): boolean {
  let current: Element | null = element;
  while (current && current !== document.body) {
    if (
      current.className &&
      typeof current.className === 'string' &&
      SYNTAX_HIGHLIGHT_PATTERN.test(current.className)
    ) {
      return true;
    }
    const dataset = (current as HTMLElement).dataset;
    if (dataset && (dataset.language || dataset.lang)) {
      return true;
    }
    current = current.parentElement;
  }
  return false;
}

function isFrozenElementOrAncestor(
  parent: Element,
  isElementFrozen?: (el: Element) => boolean,
): boolean {
  if (!isElementFrozen) return false;
  const body = typeof document !== 'undefined' ? document.body : null;
  let current: Element | null = parent;
  while (current) {
    if (isElementFrozen(current)) return true;
    if (current === body) break;
    current = current.parentElement;
  }
  return false;
}

function isNodeConnectedToBody(node: Node | null | undefined): boolean {
  if (!node) return false;
  if (typeof node.isConnected === 'boolean') {
    return node.isConnected;
  }
  const el = node.nodeType === 1 ? (node as Element) : node.parentElement;
  return Boolean(el && document.body?.contains(el));
}

function computeParentScanState(
  parent: Element,
  isElementFrozen?: (el: Element) => boolean,
  visibleElements?: WeakSet<Element> | Set<Element>,
): ParentScanState {
  if (!isNodeConnectedToBody(parent)) {
    return { allowedParent: false, inViewport: false };
  }
  if (isFrozenElementOrAncestor(parent, isElementFrozen)) {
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

  if (visibleElements && visibleElements.has(parent)) {
    return {
      allowedParent: true,
      inViewport: true,
    };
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

/**
 * Checks whether a DOM text node is eligible for translation under the current options.
 */
export function isTranslatableNode(
  node: Text,
  options: DomScannerOptions = {},
  originalTextMap: Map<Text, string> = new Map(),
  scanCache: WeakMap<Element, ParentScanState> | null = null,
): boolean {
  const parent = node.parentElement;
  const text = node.nodeValue?.trim() ?? '';

  if (!options.skipPageLangCheck && isIndonesianPage()) return false;
  if (!parent) return false;
  if (originalTextMap.has(node)) return false;
  if (!isGoodText(text, parent)) return false;

  let parentState = scanCache ? scanCache.get(parent) : undefined;
  if (!parentState) {
    parentState = computeParentScanState(
      parent,
      options.isElementFrozen,
      options.visibleElements,
    );
    if (scanCache) {
      scanCache.set(parent, parentState);
    }
  }

  if (!parentState.allowedParent) return false;
  if (options.visibleOnly && !parentState.inViewport) return false;
  if (shouldSkipTranslation(text)) return false;

  return true;
}

/**
 * Collects translatable DOM text nodes from `document.body`.
 */
export function collectTextNodes(
  options: DomScannerOptions = {},
  originalTextMap: Map<Text, string> = new Map(),
): Text[] {
  if (!document.body || isIndonesianPage()) return [];

  const nodes: Text[] = [];
  const limit = options.limit ?? Infinity;
  const scanCache = new WeakMap<Element, ParentScanState>();
  const scanOptions: DomScannerOptions = { ...options, skipPageLangCheck: true };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
    acceptNode(node: Node): number {
      if (!isTranslatableNode(node as Text, scanOptions, originalTextMap, scanCache)) {
        return NodeFilter.FILTER_REJECT;
      }

      return NodeFilter.FILTER_ACCEPT;
    },
  });

  let node = walker.nextNode();
  while (node && nodes.length < limit) {
    nodes.push(node as Text);
    node = walker.nextNode();
  }

  return nodes;
}

/**
 * Removes detached or already-processed text nodes from tracking maps and sets.
 */
export function cleanupState(
  originalTextMap: Map<Text, string>,
  nodeSets: DomScannerNodeSets,
): void {
  originalTextMap.forEach((_originalText, node) => {
    if (!node.parentElement || !isNodeConnectedToBody(node)) {
      originalTextMap.delete(node);
    }
  });

  nodeSets.queuedNodeSet.forEach((node) => {
    if (
      !node.parentElement ||
      !isNodeConnectedToBody(node) ||
      originalTextMap.has(node)
    ) {
      nodeSets.queuedNodeSet.delete(node);
      nodeSets.priorityNodeSet.delete(node);
      nodeSets.backgroundNodeSet.delete(node);
    }
  });
}

export const domScanner: DomScanner = {
  collectTextNodes,
  cleanupState,
  isGoodText,
  isTranslatableNode,
};
