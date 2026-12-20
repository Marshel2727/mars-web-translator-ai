import type { WxtBrowser } from 'wxt/browser';
import { browser as wxtBrowser } from 'wxt/browser';
import {
  API_BASE_URL,
  MAX_BATCH_SIZE,
  SETTINGS_STORAGE_KEY,
} from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { BadgeState, MarsSettings, SessionCacheSnapshot } from '~/utils/types';
import { clearSubtitleCache } from './subtitle_translator';
import type { TextReplacer } from './text_replacer';
import { isAiChatBlocked, isHostMatched, showTranslationTooltip } from './tooltip';
import type { ContentTranslationState, ViewportTranslator } from './viewport_translator';

interface ContentRuntimeMessage {
  type?: string;
  model?: string | null;
  text?: string;
  mode?: string;
}

export function createInitialContentState(): ContentTranslationState {
  return {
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
    maxBatchSize: MAX_BATCH_SIZE,
    activeModel: null,
    translationProfile: null,
    optionsFingerprint: '',
    cacheContext: null,
    apiBaseUrl: API_BASE_URL,
    priorityTimer: null,
    backgroundTimer: null,
    navigationRetryTimers: [],
    isProcessingQueue: false,
    isApplyingTranslations: false,
    activePageToken: 0,
  };
}

export function getExtensionBrowser(): Partial<WxtBrowser> {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser ?? wxtBrowser;
}

export function isPageBlocked(disabledHosts: string[] = []): boolean {
  return (
    isAiChatBlocked(location.hostname, location.pathname) ||
    isHostMatched(location.hostname, disabledHosts)
  );
}

export function getBadgeState(state: ContentTranslationState): BadgeState {
  if (isPageBlocked(state.disabledHosts ?? [])) return 'paused';
  if (state.autoTranslateEnabled) return 'active';
  return 'idle';
}

export function sendBadgeUpdate(
  state: ContentTranslationState,
  explicitState: BadgeState | null = null,
): void {
  const badgeState = explicitState || getBadgeState(state);
  try {
    const maybePromise = getExtensionBrowser().runtime?.sendMessage({
      type: MESSAGE_TYPES.UPDATE_BADGE,
      state: badgeState,
    }) as Promise<unknown> | undefined;
    if (maybePromise && typeof maybePromise.catch === 'function') {
      maybePromise.catch(() => {});
    }
  } catch {
    // Abaikan jika context ekstensi tidak aktif.
  }
}

export function applyRuntimeSettings(
  state: ContentTranslationState,
  settings: Partial<MarsSettings>,
): void {
  const requestedBatchSize = Number.parseInt(
    String(settings.maxBatchSize ?? ''),
    10,
  );
  state.maxBatchSize = Number.isFinite(requestedBatchSize)
    ? Math.max(1, Math.min(requestedBatchSize, MAX_BATCH_SIZE))
    : MAX_BATCH_SIZE;
  state.disabledHosts = Array.isArray(settings.disabledHosts)
    ? settings.disabledHosts
        .map((host) => String(host || '').trim().toLowerCase())
        .filter(Boolean)
    : [];
  state.autoTranslatePreference = settings.autoTranslate !== false;
  state.autoTranslateEnabled =
    state.autoTranslatePreference && !isPageBlocked(state.disabledHosts);
  state.activeModel = settings.selectedModel || state.activeModel;
  state.apiBaseUrl = settings.apiBaseUrl || API_BASE_URL;

  const profileOptions: Record<string, unknown> = {};
  if (settings.numCtx != null) profileOptions.numCtx = settings.numCtx;
  if (settings.numPredict != null) profileOptions.numPredict = settings.numPredict;
  if (settings.temperature != null) profileOptions.temperature = settings.temperature;
  if (settings.topP != null) profileOptions.topP = settings.topP;
  state.optionsFingerprint = JSON.stringify(profileOptions);
}

export async function loadRuntimeSettings(
  state: ContentTranslationState,
): Promise<void> {
  try {
    const syncStorage = getExtensionBrowser().storage?.sync;
    const data = (await syncStorage?.get(SETTINGS_STORAGE_KEY)) as
      | Record<string, unknown>
      | undefined;
    applyRuntimeSettings(
      state,
      (data?.[SETTINGS_STORAGE_KEY] as Partial<MarsSettings> | undefined) || {},
    );
  } catch (error) {
    console.warn('Mars Translator gagal memuat pengaturan:', error);
    applyRuntimeSettings(state, {});
  }
}

export interface CreateLazyCacheHydratorDeps {
  state: ContentTranslationState;
  textReplacer: Pick<
    TextReplacer,
    'initializePersistentCache' | 'hydrateFromSessionSnapshot' | 'releaseInMemoryCache'
  >;
  getSessionCacheSnapshot?: () => Promise<SessionCacheSnapshot | null>;
  updateTranslationProfile: (profile: string, model: string) => void;
  isInvalidated?: () => boolean;
}

export interface LazyCacheHydrator {
  ensureCacheHydrated: () => Promise<void>;
  releaseCache: () => void;
  isHydrated: () => boolean;
}

/**
 * Coordinates idempotent on-demand hydration of persistent & session caches into tab RAM,
 * plus safe in-memory release when a tab is paused, blocked, or disabled.
 */
export function createLazyCacheHydrator({
  state,
  textReplacer,
  getSessionCacheSnapshot,
  updateTranslationProfile,
  isInvalidated = () => false,
}: CreateLazyCacheHydratorDeps): LazyCacheHydrator {
  let hydrated = false;
  let inflight: Promise<void> | null = null;
  let hydrationEpoch = 0;

  function ensureCacheHydrated(): Promise<void> {
    if (hydrated) return Promise.resolve();
    if (inflight) return inflight;

    const myEpoch = hydrationEpoch;
    const run = Promise.all([
      textReplacer.initializePersistentCache().catch((error) => {
        console.warn('Mars Translator gagal memuat cache:', error);
      }),
      getSessionCacheSnapshot?.().catch(() => null) ?? Promise.resolve(null),
    ])
      .then(([, sessionSnapshot]) => {
        if (isInvalidated()) return;
        if (myEpoch !== hydrationEpoch) {
          // Released while hydration was in flight: drop any entries just loaded into RAM.
          textReplacer.releaseInMemoryCache?.();
          return;
        }
        if (sessionSnapshot && textReplacer.hydrateFromSessionSnapshot) {
          const hydratedContext = textReplacer.hydrateFromSessionSnapshot(
            sessionSnapshot,
            state.optionsFingerprint,
          );
          if (
            hydratedContext &&
            (!state.activeModel || hydratedContext.model === state.activeModel)
          ) {
            updateTranslationProfile(
              hydratedContext.translationProfile ?? '',
              hydratedContext.model ?? '',
            );
          }
        }
        hydrated = true;
      })
      .finally(() => {
        if (inflight === run) {
          inflight = null;
        }
      });

    inflight = run;
    return run;
  }

  function releaseCache(): void {
    hydrationEpoch += 1;
    hydrated = false;
    inflight = null;
    textReplacer.releaseInMemoryCache?.();
  }

  return {
    ensureCacheHydrated,
    releaseCache,
    isHydrated: () => hydrated,
  };
}

export interface RegisterRuntimeListenersDeps {
  state: ContentTranslationState;
  viewportTranslator: ViewportTranslator;
  clearNavigationRetries: () => void;
  ensureCacheHydrated?: () => Promise<void>;
  releaseCache?: () => void;
}

export function registerRuntimeListeners({
  state,
  viewportTranslator,
  clearNavigationRetries,
  ensureCacheHydrated,
  releaseCache,
}: RegisterRuntimeListenersDeps): () => void {
  const extBrowser = getExtensionBrowser();

  type RuntimeOnMessageListener = Parameters<
    WxtBrowser['runtime']['onMessage']['addListener']
  >[0];
  const onRuntimeMessage: RuntimeOnMessageListener = (
    rawMessage,
    _sender,
    sendResponse,
  ) => {
    const message = rawMessage as ContentRuntimeMessage | undefined;
    if (message?.type === MESSAGE_TYPES.TRANSLATE_VISIBLE_TEXT) {
      if (isAiChatBlocked(location.hostname, location.pathname)) {
        sendBadgeUpdate(state, 'paused');
        sendResponse({
          ok: false,
          message: 'Halaman AI chat dilewati agar tidak diterjemahkan',
        });
        return false;
      }

      state.autoTranslateEnabled = true;
      sendBadgeUpdate(state, 'active');
      Promise.resolve(ensureCacheHydrated?.())
        .then(() => viewportTranslator.translateViewportNow())
        .then((results) => sendResponse(results))
        .catch((error: unknown) =>
          sendResponse({
            ok: false,
            error: error instanceof Error ? error.message : String(error),
          }),
        );
      return true;
    }

    if (message?.type === MESSAGE_TYPES.RESTORE_ORIGINAL_TEXT) {
      clearNavigationRetries();
      viewportTranslator.restoreOriginalText();
      releaseCache?.();
      sendBadgeUpdate(
        state,
        isPageBlocked(state.disabledHosts ?? []) ? 'paused' : 'idle',
      );
      sendResponse({ ok: true, message: 'Teks asli telah dipulihkan' });
      return false;
    }

    if (message?.type === MESSAGE_TYPES.MODEL_CHANGED) {
      clearSubtitleCache();
      viewportTranslator.handleModelChange(message.model);
      sendResponse({
        ok: true,
        message: 'Cache halaman disesuaikan dengan model aktif',
      });
      return false;
    }

    if (message?.type === MESSAGE_TYPES.SHOW_TRANSLATION_TOOLTIP) {
      showTranslationTooltip(String(message.text ?? ''), message.mode);
      sendResponse({ ok: true });
      return false;
    }

    return false;
  };

  type StorageOnChangedListener = Parameters<
    WxtBrowser['storage']['onChanged']['addListener']
  >[0];
  const onStorageChanged: StorageOnChangedListener = (changes, areaName) => {
    const settingsChange = changes[SETTINGS_STORAGE_KEY];
    if (areaName !== 'sync' || !settingsChange) return;

    const previousModel = state.activeModel;
    const previousOptions = state.optionsFingerprint;
    const previousApiBase = state.apiBaseUrl;
    applyRuntimeSettings(
      state,
      (settingsChange.newValue as Partial<MarsSettings> | undefined) || {},
    );

    if (isPageBlocked(state.disabledHosts ?? [])) {
      clearNavigationRetries();
      viewportTranslator.restoreOriginalText();
      releaseCache?.();
      sendBadgeUpdate(state, 'paused');
      return;
    }

    const profileInputsChanged =
      state.activeModel !== previousModel ||
      state.optionsFingerprint !== previousOptions ||
      state.apiBaseUrl !== previousApiBase;
    if (profileInputsChanged) {
      state.translationProfile = null;
      state.cacheContext = null;
      clearSubtitleCache();
      if (!state.autoTranslateEnabled) {
        viewportTranslator.handleModelChange(state.activeModel);
        releaseCache?.();
      } else if (ensureCacheHydrated) {
        void ensureCacheHydrated().then(() => {
          if (!state.autoTranslateEnabled || isPageBlocked(state.disabledHosts ?? [])) return;
          viewportTranslator.handleModelChange(state.activeModel);
        });
      } else {
        viewportTranslator.handleModelChange(state.activeModel);
      }
    } else if (state.autoTranslateEnabled) {
      const runScheduled = (): void => {
        if (!state.autoTranslateEnabled || isPageBlocked(state.disabledHosts ?? [])) return;
        viewportTranslator.scheduleViewportTranslate(0);
        viewportTranslator.scheduleBackgroundTranslate();
      };
      if (ensureCacheHydrated) {
        void ensureCacheHydrated().then(runScheduled);
      } else {
        runScheduled();
      }
    } else {
      clearNavigationRetries();
      viewportTranslator.clearTimers();
      releaseCache?.();
    }
    sendBadgeUpdate(state);
  };

  extBrowser.runtime?.onMessage?.addListener(onRuntimeMessage);
  extBrowser.storage?.onChanged?.addListener(onStorageChanged);

  return () => {
    extBrowser.runtime?.onMessage?.removeListener(onRuntimeMessage);
    extBrowser.storage?.onChanged?.removeListener(onStorageChanged);
  };
}
