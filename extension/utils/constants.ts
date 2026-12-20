import type { BackendOperationName, BlockedPathRule } from './types';

export const DEFAULT_API_BASE = 'http://127.0.0.1:8000';
export const API_BASE_URL = DEFAULT_API_BASE;

export const SETTINGS_STORAGE_KEY = 'marsTranslatorSettings';
export const TOKEN_STORAGE_KEY = 'marsApiToken';
export const CACHE_STORAGE_KEY = 'marsTranslationCacheV2';
export const LEGACY_CACHE_STORAGE_KEY = 'marsTranslationCacheV1';

export const REQUEST_MESSAGE = 'MARS_BACKEND_REQUEST';
export const CANCEL_REQUEST_MESSAGE = 'MARS_BACKEND_CANCEL';
export const BADGE_MESSAGE = 'MARS_UPDATE_BADGE';
export const NATIVE_HOST_NAME = 'com.mars.translator';
export const NATIVE_HOST_REQUEST_MESSAGE = 'MARS_NATIVE_HOST_REQUEST';
export const WS_PORT_NAME = 'mars-translate-stream';
export const SESSION_CACHE_STORAGE_KEY = 'marsSessionTranslationCacheV1';
export const SESSION_PROFILE_STORAGE_KEY = 'marsSessionProfileV1';
export const SESSION_CACHE_GET_MESSAGE = 'MARS_SESSION_CACHE_GET';
export const SESSION_CACHE_PUT_MESSAGE = 'MARS_SESSION_CACHE_PUT';

export interface BackendOperationSpec {
  readonly method: 'GET' | 'POST' | 'DELETE';
  readonly path: string;
  readonly timeoutMs: number;
}

export const OPERATIONS: Readonly<Record<BackendOperationName, BackendOperationSpec>> = Object.freeze({
  translate: { method: 'POST', path: '/api/v1/translate/batch', timeoutMs: 135000 },
  health: { method: 'GET', path: '/api/v1/health/', timeoutMs: 8000 },
  models: { method: 'GET', path: '/api/v1/models/', timeoutMs: 10000 },
  activateModel: { method: 'POST', path: '/api/v1/models/active', timeoutMs: 120000 },
  cacheStats: { method: 'GET', path: '/api/v1/cache/stats', timeoutMs: 8000 },
  clearServerCache: { method: 'DELETE', path: '/api/v1/cache/clear', timeoutMs: 10000 },
});

export const SKIP_SELECTOR = [
  'script',
  'style',
  'noscript',
  'code',
  'pre',
  'kbd',
  'samp',
  'textarea',
  'input',
  'select',
  'option',
  'svg',
  '.highlight',
  '.hljs',
  '.prism-code',
  '.shiki',
  '.code-block',
  '.CodeMirror',
  '.monaco-editor',
  '[data-language]',
  '[data-lang]',
  '.token',
  '.language-markup',
  '.language-javascript',
  '.language-python',
  '.language-typescript',
  '.language-css',
  '.language-html',
  '.language-json',
  '.language-bash',
  '.language-shell',
  '.language-yaml',
  '.language-xml',
  'time',
  '[contenteditable="true"]',
  '[contenteditable=""]',
  '[aria-live="polite"]',
  '[aria-live="assertive"]',
  '.ytp-caption-segment',
  '.captions-text',
  '.caption-window',
  '.vjs-text-track-display',
  '.shaka-text-container',
  '.jw-captions',
  '.plyr__captions',
  '[data-purpose="captions-cue-text"]',
].join(', ');

export const BLOCKED_HOSTS: readonly string[] = [
  'chat.openai.com',
  'chatgpt.com',
  'claude.ai',
  'gemini.google.com',
  'bard.google.com',
  'aistudio.google.com',
  'copilot.microsoft.com',
  'perplexity.ai',
  'poe.com',
  'you.com',
  'phind.com',
  'grok.com',
  'x.ai',
  'character.ai',
  'meta.ai',
  'notebooklm.google.com',
];

export const BLOCKED_PATHS: readonly BlockedPathRule[] = [
  {
    host: 'huggingface.co',
    pathPrefix: '/chat',
  },
];

export const MAX_BATCH_SIZE = 20;
export const MAX_TRANSLATE_ITEM_CHARS = 4000;
export const MAX_BATCH_TOTAL_CHARS = 40000;
export const PRIORITY_MICRO_BATCH_SIZE = 5;
export const BACKGROUND_BATCH_SIZE = 12;
export const MAX_PRIORITY_NODES_PER_SCAN = 40;
export const MAX_BACKGROUND_NODES_PER_SCAN = 500;
export const PRIORITY_TRANSLATE_DELAY_MS = 250;
export const BACKGROUND_TRANSLATE_DELAY_MS = 1500;
export const BACKGROUND_BATCH_PAUSE_MS = 100;
export const MAX_PERSISTENT_CACHE_ITEMS = 3000;
export const MAX_SESSION_CACHE_ITEMS = 1500;
export const CACHE_SAVE_DELAY_MS = 2500;
