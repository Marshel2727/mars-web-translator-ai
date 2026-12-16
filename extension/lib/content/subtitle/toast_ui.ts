export const TOAST_ICONS = {
  spinner:
    '<svg class="mars-svg mars-spin" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>',
  success:
    '<svg class="mars-svg mars-success" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>',
  error:
    '<svg class="mars-svg mars-error" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/></svg>',
} as const;

export type ToastIconType = keyof typeof TOAST_ICONS;

let subtitleToast: HTMLDivElement | null = null;
let toastShadow: ShadowRoot | null = null;
let currentToastIconType: ToastIconType | null = null;
let toastSafetyTimer: ReturnType<typeof setTimeout> | null = null;
let toastHideTimer: ReturnType<typeof setTimeout> | null = null;
let toastRemoveTimer: ReturnType<typeof setTimeout> | null = null;

function clearToastTimers(): void {
  if (toastSafetyTimer) {
    clearTimeout(toastSafetyTimer);
    toastSafetyTimer = null;
  }
  if (toastHideTimer) {
    clearTimeout(toastHideTimer);
    toastHideTimer = null;
  }
  if (toastRemoveTimer) {
    clearTimeout(toastRemoveTimer);
    toastRemoveTimer = null;
  }
}

/**
 * Dismisses the floating Shadow DOM subtitle status toast.
 */
export function dismissSubtitleToast(immediate = false): void {
  clearToastTimers();
  if (!subtitleToast) return;

  const pill = toastShadow?.querySelector('.mars-toast');
  if (immediate || !pill) {
    subtitleToast.remove();
    subtitleToast = null;
    toastShadow = null;
    currentToastIconType = null;
    return;
  }

  pill.classList.add('is-hiding');
  toastRemoveTimer = setTimeout(() => {
    subtitleToast?.remove();
    subtitleToast = null;
    toastShadow = null;
    currentToastIconType = null;
    toastRemoveTimer = null;
  }, 300);
}

function ensureSubtitleToast(): void {
  if (
    typeof document === 'undefined' ||
    !document.documentElement ||
    typeof document.createElement !== 'function'
  ) {
    return;
  }
  if (subtitleToast && toastShadow) {
    const existingPill = toastShadow.querySelector('.mars-toast');
    if (existingPill) existingPill.classList.remove('is-hiding');
    return;
  }

  currentToastIconType = null;
  subtitleToast = document.createElement('div');
  subtitleToast.id = 'mars-subtitle-toast';
  subtitleToast.setAttribute('data-mars-ui', 'true');
  subtitleToast.style.cssText = [
    'all: initial',
    'position: fixed',
    'top: 20px',
    'left: 50%',
    'transform: translateX(-50%)',
    'z-index: 2147483647',
    'display: block',
  ].join(';');

  toastShadow = subtitleToast.attachShadow({ mode: 'open' });
  toastShadow.innerHTML = `
    <style>
      :host {
        all: initial;
        position: fixed;
        top: 20px;
        left: 50%;
        transform: translateX(-50%);
        z-index: 2147483647;
        font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
      }
      @keyframes marsSpin {
        from { transform: rotate(0deg); }
        to { transform: rotate(360deg); }
      }
      .mars-toast {
        position: relative;
        overflow: hidden;
        display: inline-flex;
        align-items: center;
        gap: 9px;
        padding: 9px 16px 11px;
        border-radius: 999px;
        background: linear-gradient(145deg, rgba(15, 11, 30, 0.96), rgba(26, 16, 53, 0.96));
        backdrop-filter: blur(10px);
        border: 1px solid rgba(139, 92, 246, 0.35);
        color: #e2e0ef;
        font-size: 13px;
        font-weight: 500;
        line-height: 1.3;
        box-shadow: 0 8px 28px rgba(0, 0, 0, 0.5);
        cursor: pointer;
        transition: opacity 0.3s ease;
        white-space: nowrap;
        user-select: none;
      }
      .mars-toast.is-hiding {
        opacity: 0;
      }
      .mars-icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
      }
      .mars-svg {
        display: block;
      }
      .mars-spin {
        color: #a78bfa;
        animation: marsSpin 0.9s linear infinite;
      }
      .mars-success {
        color: #34d399;
      }
      .mars-error {
        color: #f87171;
      }
      .mars-label {
        color: #e2e0ef;
      }
      .mars-progress-track {
        position: absolute;
        left: 0;
        right: 0;
        bottom: 0;
        height: 3px;
        background: rgba(255, 255, 255, 0.08);
      }
      .mars-progress-bar {
        height: 100%;
        width: 0%;
        background: linear-gradient(90deg, #8b5cf6, #34d399);
        transition: width 0.25s ease;
      }
    </style>
    <div class="mars-toast" title="Klik untuk menutup notifikasi ini">
      <span class="mars-icon" id="mars-toast-icon"></span>
      <span class="mars-label" id="mars-toast-label"></span>
      <div class="mars-progress-track" id="mars-toast-progress-track">
        <div class="mars-progress-bar" id="mars-toast-progress-bar"></div>
      </div>
    </div>
  `;

  const pill = toastShadow.querySelector('.mars-toast');
  pill?.addEventListener('click', () => dismissSubtitleToast(false));
  document.documentElement.appendChild(subtitleToast);
}

/**
 * Displays or updates the floating Shadow DOM subtitle translation status toast.
 */
export function showSubtitleStatus(
  text: string,
  progress: number | null = null,
  isSuccess = false,
  isError = false,
): void {
  clearToastTimers();
  ensureSubtitleToast();

  if (!toastShadow) return;

  const iconEl = toastShadow.getElementById('mars-toast-icon');
  const labelEl = toastShadow.getElementById('mars-toast-label');
  const progressTrackEl = toastShadow.getElementById('mars-toast-progress-track');
  const progressBarEl = toastShadow.getElementById('mars-toast-progress-bar');

  const iconType: ToastIconType = isError ? 'error' : isSuccess ? 'success' : 'spinner';
  if (iconEl && iconType !== currentToastIconType) {
    iconEl.innerHTML = TOAST_ICONS[iconType];
    currentToastIconType = iconType;
  }

  const hasProgress =
    progress !== null && progress !== undefined && Number.isFinite(Number(progress));
  if (hasProgress) {
    const clamped = Math.max(0, Math.min(100, Math.round(Number(progress))));
    if (labelEl) labelEl.textContent = `${text} (${clamped}%)`;
    if (progressTrackEl) progressTrackEl.style.display = 'block';
    if (progressBarEl) progressBarEl.style.width = `${clamped}%`;
  } else {
    if (labelEl) labelEl.textContent = String(text ?? '');
    if (progressTrackEl) progressTrackEl.style.display = 'none';
    if (progressBarEl) progressBarEl.style.width = '0%';
  }

  if (isSuccess || isError) {
    toastHideTimer = setTimeout(() => {
      dismissSubtitleToast(false);
    }, 3000);
  } else {
    // Safety timer: Jika lebih dari 40 detik tidak ada update, otomatis tutup toast
    toastSafetyTimer = setTimeout(() => {
      dismissSubtitleToast(false);
    }, 40000);
  }
}
