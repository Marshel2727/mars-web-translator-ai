import type { WxtBrowser } from 'wxt/browser';
import { extractOllamaOptions } from '../../utils/api';
import {
  LEGACY_CACHE_STORAGE_KEY,
  MAX_TRANSLATE_ITEM_CHARS,
  NATIVE_HOST_NAME,
  SETTINGS_STORAGE_KEY,
} from '../../utils/constants';
import { MESSAGE_TYPES } from '../../utils/message_types';
import type {
  BadgeState,
  MarsSettings,
  NativeHostAction,
  NativeHostResponse,
  OllamaInferenceOptions,
  SerializedWorkerError,
  TranslateBatchResponse,
  TranslateItem,
} from '../../utils/types';
import { requestBackend, WorkerApiError } from './backend_http';
import { getExtensionBrowser } from './session_cache';

const ALLOWED_NATIVE_HOST_ACTIONS = new Set<string>(['status', 'start', 'stop']);

/**
 * Serializes an arbitrary error into a structured `SerializedWorkerError` payload.
 */
export function serializeError(error: unknown): SerializedWorkerError {
  const err = error as Partial<WorkerApiError> | undefined;
  return {
    code: err?.code || 'INTERNAL_ERROR',
    message: err?.message || 'Terjadi kesalahan internal pada service worker.',
    status: Number(err?.status || 0),
    data: err?.data ?? null,
  };
}

function callBadgeMethod(
  action: NonNullable<WxtBrowser['action']>,
  methodName: 'setBadgeText' | 'setBadgeBackgroundColor' | 'setBadgeTextColor',
  payload: unknown,
): void {
  const fn = action[methodName] as ((details: unknown) => unknown) | undefined;
  if (typeof fn !== 'function') return;
  try {
    Promise.resolve(fn.call(action, payload)).catch(() => {});
  } catch {
    // Abaikan error jika tab sudah ditutup.
  }
}

/**
 * Updates the extension toolbar badge state (`active`, `paused`, or cleared) for a tab.
 */
export function updateTabBadge(
  tabId: number | null | undefined,
  badgeState: BadgeState | string,
): void {
  const action = getExtensionBrowser()?.action;
  if (!action?.setBadgeText || tabId == null) return;

  if (badgeState === 'active') {
    callBadgeMethod(action, 'setBadgeText', { tabId, text: 'ON' });
    callBadgeMethod(action, 'setBadgeBackgroundColor', { tabId, color: '#10b981' });
    callBadgeMethod(action, 'setBadgeTextColor', { tabId, color: '#ffffff' });
  } else if (badgeState === 'paused') {
    callBadgeMethod(action, 'setBadgeText', { tabId, text: 'OFF' });
    callBadgeMethod(action, 'setBadgeBackgroundColor', { tabId, color: '#64748b' });
    callBadgeMethod(action, 'setBadgeTextColor', { tabId, color: '#ffffff' });
  } else {
    callBadgeMethod(action, 'setBadgeText', { tabId, text: '' });
  }
}

/**
 * Invokes the local native messaging host for an allowlisted lifecycle action.
 */
export async function callNativeHost(action: string): Promise<NativeHostResponse> {
  if (!ALLOWED_NATIVE_HOST_ACTIONS.has(action)) {
    throw new WorkerApiError('ACTION_FORBIDDEN', 'Aksi native host tidak diizinkan.');
  }

  const runtime = getExtensionBrowser()?.runtime;
  if (typeof runtime?.sendNativeMessage !== 'function') {
    throw new WorkerApiError('NATIVE_HOST_ERROR', 'Native messaging runtime tidak tersedia.', 0);
  }

  try {
    const response = await runtime.sendNativeMessage(NATIVE_HOST_NAME, {
      action: action as NativeHostAction,
    });
    if (!response || typeof response !== 'object') {
      throw new WorkerApiError('NATIVE_HOST_ERROR', 'Respons native host tidak valid.', 0);
    }
    return response as NativeHostResponse;
  } catch (error) {
    if (error instanceof WorkerApiError) throw error;
    const message = error instanceof Error ? error.message : String(error ?? '');
    if (/specified native messaging host not found|native messaging host.*not found/i.test(message)) {
      throw new WorkerApiError(
        'NATIVE_HOST_NOT_INSTALLED',
        'Native host belum terpasang. Jalankan native_host\\install_host.bat terlebih dahulu.',
        0,
      );
    }
    throw new WorkerApiError(
      'NATIVE_HOST_ERROR',
      message || 'Gagal menghubungi native host lokal.',
      0,
    );
  }
}

/**
 * Clears legacy cache storage and registers the extension's selection context menus.
 */
export async function setupContextMenusAndStorage(): Promise<void> {
  const extBrowser = getExtensionBrowser();
  if (extBrowser?.storage?.local?.remove) {
    await extBrowser.storage.local.remove(LEGACY_CACHE_STORAGE_KEY);
  }
  if (extBrowser?.contextMenus) {
    await extBrowser.contextMenus.removeAll();
    extBrowser.contextMenus.create({
      id: 'mars-translate-selection',
      title: '🪐 Terjemahkan ke Indonesia',
      contexts: ['selection'],
    });
    extBrowser.contextMenus.create({
      id: 'mars-explain-selection',
      title: '🪐 Jelaskan dengan AI',
      contexts: ['selection'],
    });
  }
}

/**
 * Registers the `contextMenus.onClicked` handler for selection translation and explanation.
 */
export function registerContextMenuListener(extBrowser: Partial<WxtBrowser>): void {
  extBrowser.contextMenus?.onClicked?.addListener(async (info, tab) => {
    if (
      info.menuItemId !== 'mars-translate-selection' &&
      info.menuItemId !== 'mars-explain-selection'
    ) {
      return;
    }
    if (!info.selectionText || !tab?.id) return;
    const mode = info.menuItemId === 'mars-explain-selection' ? 'explain' : 'translate';
    const rawSelectedText = info.selectionText.trim();
    if (rawSelectedText.length < 3) return;
    const selectedText =
      rawSelectedText.length > MAX_TRANSLATE_ITEM_CHARS
        ? rawSelectedText.slice(0, MAX_TRANSLATE_ITEM_CHARS).trim()
        : rawSelectedText;
    if (!selectedText) return;

    let options: OllamaInferenceOptions = {};
    try {
      const syncStorage = extBrowser.storage?.sync;
      if (syncStorage && typeof syncStorage.get === 'function') {
        const syncData = (await syncStorage.get(SETTINGS_STORAGE_KEY)) as
          | Record<string, unknown>
          | undefined;
        const settings = (syncData?.[SETTINGS_STORAGE_KEY] ?? {}) as Partial<MarsSettings>;
        options = extractOllamaOptions(settings);
      }
    } catch {
      options = {};
    }

    const body: {
      mode: 'explain' | 'translate';
      items: TranslateItem[];
      options?: OllamaInferenceOptions;
    } = {
      mode,
      items: [{ id: 'ctx-1', text: selectedText }],
    };
    if (Object.keys(options).length > 0) {
      body.options = options;
    }

    try {
      const data = await requestBackend<TranslateBatchResponse>('translate', body);
      await extBrowser.tabs?.sendMessage(tab.id, {
        type: MESSAGE_TYPES.SHOW_TRANSLATION_TOOLTIP,
        text: data.results?.[0]?.translated_text || 'Tidak ada hasil.',
        mode,
      });
    } catch (error) {
      try {
        await extBrowser.tabs?.sendMessage(tab.id, {
          type: MESSAGE_TYPES.SHOW_TRANSLATION_TOOLTIP,
          text: serializeError(error).message,
          mode: 'error',
        });
      } catch {
        // Content script tidak tersedia pada tab internal browser.
      }
    }
  });
}
