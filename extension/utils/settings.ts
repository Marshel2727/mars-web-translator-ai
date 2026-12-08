import type { WxtBrowser } from 'wxt/browser';
import { DEFAULT_API_BASE, SETTINGS_STORAGE_KEY } from './constants';
import type { MarsSettings, PresetKey } from './types';

export interface OllamaPreset {
  readonly numCtx: number;
  readonly numPredict: number;
  readonly temperature: number;
  readonly topP: number;
  readonly keepAlive: string;
  readonly label: string;
}

export const PRESETS: Readonly<Record<PresetKey, OllamaPreset>> = {
  subtitle: {
    numCtx: 2048,
    numPredict: 512,
    temperature: 0.0,
    topP: 0.8,
    keepAlive: '30m',
    label: 'Subtitle Video',
  },
  balanced: {
    numCtx: 4096,
    numPredict: 1024,
    temperature: 0.1,
    topP: 0.9,
    keepAlive: '30m',
    label: 'Seimbang',
  },
  quality: {
    numCtx: 4096,
    numPredict: 2048,
    temperature: 0.1,
    topP: 0.9,
    keepAlive: '1h',
    label: 'Kualitas Tinggi',
  },
};

export const DEFAULT_SETTINGS: MarsSettings = {
  apiBaseUrl: DEFAULT_API_BASE,
  maxBatchSize: 20,
  autoTranslate: true,
  disabledHosts: [],
  selectedModel: '',
  numCtx: 4096,
  numPredict: 1024,
  temperature: 0.1,
  topP: 0.9,
  keepAlive: '30m',
};

function getSyncStorage(): WxtBrowser['storage']['sync'] | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return (g.chrome ?? g.browser)?.storage?.sync;
}

export function parseDisabledHosts(raw: unknown): string[] {
  const entries = Array.isArray(raw) ? raw : String(raw || '').split(/[\r\n,]+/);
  const normalized: string[] = [];
  const seen = new Set<string>();

  for (const entry of entries) {
    let candidate = String(entry || '').trim().toLowerCase();
    if (!candidate) continue;

    if (candidate.includes('://')) {
      try {
        candidate = new URL(candidate).hostname.toLowerCase();
      } catch {
        continue;
      }
    } else {
      const hostPart = candidate.split('/')[0] ?? '';
      candidate = (hostPart.split(':')[0] ?? '').trim();
    }

    candidate = candidate.replace(/^\.+|\.+$/g, '');
    if (!candidate || seen.has(candidate)) continue;
    seen.add(candidate);
    normalized.push(candidate);
  }

  return normalized;
}

/**
 * Return the preset key matching the provided Ollama settings, or null if customized.
 */
export function detectMatchingPreset(
  settings: Partial<MarsSettings> | null | undefined,
): PresetKey | null {
  if (!settings || typeof settings !== 'object') return null;

  const numCtx = Number(settings.numCtx);
  const numPredict = Number(settings.numPredict);
  const temperature = Number(settings.temperature);
  const topP = Number(settings.topP);
  const keepAlive = String(settings.keepAlive ?? '');

  if (
    !Number.isFinite(numCtx) ||
    !Number.isFinite(numPredict) ||
    !Number.isFinite(temperature) ||
    !Number.isFinite(topP)
  ) {
    return null;
  }

  for (const [key, preset] of Object.entries(PRESETS) as [PresetKey, OllamaPreset][]) {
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

export async function loadSettings(): Promise<MarsSettings> {
  const syncStorage = getSyncStorage();
  if (!syncStorage || typeof syncStorage.get !== 'function') {
    return { ...DEFAULT_SETTINGS, disabledHosts: [...DEFAULT_SETTINGS.disabledHosts] };
  }

  const data = (await syncStorage.get(SETTINGS_STORAGE_KEY)) as Record<string, unknown> | undefined;
  const stored = (data?.[SETTINGS_STORAGE_KEY] ?? {}) as Partial<MarsSettings>;
  const merged: MarsSettings = {
    ...DEFAULT_SETTINGS,
    ...stored,
    disabledHosts: parseDisabledHosts(stored.disabledHosts ?? DEFAULT_SETTINGS.disabledHosts),
  };
  return merged;
}

export async function saveSettings(partial: Partial<MarsSettings>): Promise<MarsSettings> {
  const current = await loadSettings();
  const next: MarsSettings = {
    ...current,
    ...partial,
    disabledHosts:
      partial.disabledHosts !== undefined
        ? parseDisabledHosts(partial.disabledHosts)
        : [...current.disabledHosts],
  };

  const syncStorage = getSyncStorage();
  if (syncStorage && typeof syncStorage.set === 'function') {
    await syncStorage.set({ [SETTINGS_STORAGE_KEY]: next });
  }

  return next;
}
