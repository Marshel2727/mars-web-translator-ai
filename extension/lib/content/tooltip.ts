import { BLOCKED_HOSTS, BLOCKED_PATHS } from '~/utils/constants';
import type { BlockedPathRule } from '~/utils/types';

export type TooltipMode = 'translate' | 'explain' | 'error' | string;

const TOOLTIP_ICONS = {
  planet:
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="6"/><path d="M3 16c3.5 2 14.5-2 18-8"/><path d="M18.5 5.5c2 0 3.5.8 3.5 2 0 2.5-4.5 6.5-10 8.5S2 18 2 16c0-1 .8-2 2.2-2.7"/></svg>',
  copy:
    '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  check:
    '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>',
} as const;

let activeTooltip: HTMLDivElement | null = null;
let tooltipDismissTimer: ReturnType<typeof setTimeout> | null = null;
let tooltipCopyFeedbackTimer: ReturnType<typeof setTimeout> | null = null;
let tooltipKeydownHandler: ((event: KeyboardEvent) => void) | null = null;

/**
 * Escapes HTML special characters to prevent XSS in Shadow DOM tooltip rendering.
 */
export function escapeHtml(text: unknown): string {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * Formats inline markdown (`code` and **bold**) on an already HTML-escaped line.
 */
export function formatInlineMarkdown(escapedLine: string): string {
  const codeTokens: string[] = [];
  let formatted = escapedLine.replace(/`([^`\n]+)`/g, (_match, code: string) => {
    const token = `\u0000MARS_CODE_${codeTokens.length}\u0000`;
    codeTokens.push(`<code>${code}</code>`);
    return token;
  });

  formatted = formatted.replace(
    /\*\*([^\n*]+(?:\*(?!\*)[^\n*]*)*)\*\*/g,
    '<strong>$1</strong>',
  );

  return formatted.replace(
    /\u0000MARS_CODE_(\d+)\u0000/g,
    (_match, idx: string) => codeTokens[Number(idx)] || '',
  );
}

function findHeadingColonIndex(escapedRest: string): number {
  let inCode = false;
  let inBold = false;
  const maxIndex = Math.min(escapedRest.length - 1, 44);

  for (let i = 0; i <= maxIndex; i += 1) {
    const ch = escapedRest[i];
    if (ch === '`') {
      inCode = !inCode;
      continue;
    }
    if (!inCode && ch === '*' && escapedRest[i + 1] === '*') {
      inBold = !inBold;
      i += 1;
      continue;
    }
    if (!inCode && !inBold && ch === ':' && i > 0) {
      return i;
    }
  }
  return -1;
}

/**
 * Formats tooltip text into sanitized HTML blocks with headings, inline markdown, and spacers.
 */
export function formatTooltipHtml(text: unknown): string {
  const raw = String(text ?? '');
  if (!raw) return '';

  const escaped = escapeHtml(raw);
  const lines = escaped.split(/\r?\n/);

  return lines
    .map((line) => {
      const headingMatch = line.match(/^\s*(\d+\.)\s+(.+)$/);
      if (headingMatch) {
        const num = headingMatch[1] ?? '';
        const rest = headingMatch[2] ?? '';
        const colonIdx = findHeadingColonIndex(rest);
        if (colonIdx > 0) {
          const titlePart = formatInlineMarkdown(rest.slice(0, colonIdx + 1));
          const bodyPart = formatInlineMarkdown(rest.slice(colonIdx + 1));
          return `<div class="mars-section-item"><span class="mars-heading">${num} ${titlePart}</span>${bodyPart}</div>`;
        }
        return `<div class="mars-section-heading">${num} ${formatInlineMarkdown(rest)}</div>`;
      }

      if (line.trim() === '') {
        return '<div class="mars-spacer"></div>';
      }

      return `<div class="mars-line">${formatInlineMarkdown(line)}</div>`;
    })
    .join('');
}

/**
 * Checks whether a hostname matches any host or subdomain rule in `hostList`.
 */
export function isHostMatched(hostname: string, hostList: readonly string[] = []): boolean {
  const host = String(hostname || '').trim().toLowerCase();
  if (!host) return false;
  return hostList.some((entry) => {
    const rule = String(entry || '').trim().toLowerCase();
    return Boolean(rule) && (host === rule || host.endsWith(`.${rule}`));
  });
}

/**
 * Checks whether the given host/pathname matches built-in AI chat exclusions.
 */
export function isAiChatBlocked(
  hostname: string = typeof location !== 'undefined' ? location.hostname : '',
  pathname: string = typeof location !== 'undefined' ? location.pathname : '',
  blockedHosts: readonly string[] = BLOCKED_HOSTS,
  blockedPaths: readonly BlockedPathRule[] = BLOCKED_PATHS,
): boolean {
  const normalizedHost = String(hostname || '').trim().toLowerCase();
  const isBlockedByHost = isHostMatched(normalizedHost, blockedHosts);
  const isBlockedByPath = (blockedPaths || []).some((rule) => {
    const ruleHost = String(rule.host || '').trim().toLowerCase();
    const hostMatches =
      Boolean(ruleHost) &&
      (normalizedHost === ruleHost || normalizedHost.endsWith(`.${ruleHost}`));
    if (!hostMatches) return false;
    const prefix = rule.pathPrefix.replace(/\/+$/, '');
    return pathname === prefix || pathname.startsWith(`${prefix}/`);
  });

  return isBlockedByHost || isBlockedByPath;
}

/**
 * Checks whether a DOM node belongs to Mars Translator's injected UI elements.
 */
export function isMarsUiNode(node: Node | null | undefined): boolean {
  if (!node) return false;
  const element = node.nodeType === 1 ? (node as Element) : node.parentElement;
  return Boolean(element?.closest?.('[data-mars-ui="true"], #mars-translator-tooltip'));
}

function clearTooltipDismissTimer(): void {
  if (tooltipDismissTimer) {
    clearTimeout(tooltipDismissTimer);
    tooltipDismissTimer = null;
  }
}

function scheduleTooltipDismiss(delayMs: number): void {
  clearTooltipDismissTimer();
  tooltipDismissTimer = setTimeout(removeTooltip, delayMs);
}

/**
 * Copies text to clipboard using the Clipboard API with an `execCommand` fallback.
 */
export async function copyTooltipText(text: unknown): Promise<boolean> {
  const value = String(text ?? '');
  if (typeof globalThis.navigator?.clipboard?.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Fallback ke execCommand bila Clipboard API dibatasi.
    }
  }
  try {
    const textarea = document.createElement('textarea');
    textarea.value = value;
    textarea.setAttribute('readonly', '');
    textarea.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0;';
    (document.body || document.documentElement).appendChild(textarea);
    textarea.select();
    const ok = document.execCommand?.('copy');
    textarea.remove();
    return Boolean(ok);
  } catch {
    return false;
  }
}

/**
 * Removes the currently active translation tooltip and cleans up timers/listeners.
 */
export function removeTooltip(): void {
  clearTooltipDismissTimer();
  if (tooltipCopyFeedbackTimer) {
    clearTimeout(tooltipCopyFeedbackTimer);
    tooltipCopyFeedbackTimer = null;
  }
  if (tooltipKeydownHandler) {
    document.removeEventListener('keydown', tooltipKeydownHandler);
    tooltipKeydownHandler = null;
  }
  if (activeTooltip) {
    activeTooltip.remove();
    activeTooltip = null;
  }
}

/**
 * Displays a Shadow DOM translation/explanation tooltip at the bottom-right of the viewport.
 */
export function showTranslationTooltip(text: string, mode?: TooltipMode): void {
  removeTooltip();

  const tooltip = document.createElement('div');
  tooltip.id = 'mars-translator-tooltip';
  tooltip.setAttribute('data-mars-ui', 'true');
  tooltip.style.cssText = [
    'all: initial',
    'position: fixed',
    'bottom: 20px',
    'right: 20px',
    'z-index: 2147483647',
    'display: block',
  ].join(';');

  const modeLabel =
    mode === 'explain' ? 'Penjelasan AI' : mode === 'error' ? 'Error' : 'Terjemahan';
  const accentColor =
    mode === 'error' ? '#f87171' : mode === 'explain' ? '#34d399' : '#a78bfa';

  const shadow = tooltip.attachShadow({ mode: 'open' });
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

  const card = shadow.querySelector('.mars-card');
  const copyBtn = shadow.getElementById('mars-tooltip-copy');
  const closeBtn = shadow.getElementById('mars-tooltip-close');

  copyBtn?.addEventListener('click', () => {
    void copyTooltipText(text).then((copied) => {
      if (!copied || !copyBtn || activeTooltip !== tooltip) return;
      if (tooltipCopyFeedbackTimer) {
        clearTimeout(tooltipCopyFeedbackTimer);
      }
      copyBtn.classList.add('is-copied');
      copyBtn.innerHTML = `${TOOLTIP_ICONS.check}<span>Tersalin ✓</span>`;
      tooltipCopyFeedbackTimer = setTimeout(() => {
        copyBtn.classList.remove('is-copied');
        copyBtn.innerHTML = `${TOOLTIP_ICONS.copy}<span>Salin</span>`;
        tooltipCopyFeedbackTimer = null;
      }, 2000);
    });
  });

  closeBtn?.addEventListener('click', removeTooltip);
  card?.addEventListener('mouseenter', clearTooltipDismissTimer);
  card?.addEventListener('mouseleave', () => scheduleTooltipDismiss(8000));

  tooltipKeydownHandler = (event: KeyboardEvent) => {
    if (event.key === 'Escape') {
      removeTooltip();
    }
  };
  document.addEventListener('keydown', tooltipKeydownHandler);

  (document.body || document.documentElement).appendChild(tooltip);
  activeTooltip = tooltip;

  scheduleTooltipDismiss(30000);
}
