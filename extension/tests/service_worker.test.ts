import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  cacheTranslatedItemInSession,
  clearSessionCacheState,
  getSessionCacheSnapshotData,
} from '~/lib/background/session_cache';
import {
  callNativeHost,
  NATIVE_HOST_NAME,
  NATIVE_HOST_REQUEST_MESSAGE,
  normalizeApiBase,
  OPERATIONS,
  registerBackgroundListeners,
  requestBackend,
  resetWorkerStateForTests,
  WorkerApiError,
} from '~/lib/background/worker_logic';
import {
  CANCEL_REQUEST_MESSAGE,
  REQUEST_MESSAGE,
  SETTINGS_STORAGE_KEY,
  SESSION_CACHE_GET_MESSAGE,
  SESSION_CACHE_PUT_MESSAGE,
  SESSION_CACHE_STORAGE_KEY,
  SESSION_PROFILE_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
  WS_PORT_NAME,
} from '~/utils/constants';
import type { NativeHostResponse, SessionCacheSnapshot } from '~/utils/types';

const TOKEN = 'abcdefghijklmnopqrstuvwxyz-0123456789-token';

async function seedConnectionConfig({
  token = TOKEN,
  baseUrl = 'http://127.0.0.1:8000',
}: { token?: string; baseUrl?: string } = {}): Promise<void> {
  await fakeBrowser.storage.sync.set({
    [SETTINGS_STORAGE_KEY]: { apiBaseUrl: baseUrl },
  });
  await fakeBrowser.storage.local.set({
    [TOKEN_STORAGE_KEY]: token,
  });
}

describe('service worker logic', () => {
  const originalFetch = globalThis.fetch;
  const originalWebSocket = globalThis.WebSocket;
  const runtimeMutable = fakeBrowser.runtime as unknown as {
    sendNativeMessage?: (application: string, message: unknown) => Promise<unknown>;
  };

  beforeEach(() => {
    fakeBrowser.reset();
    delete runtimeMutable.sendNativeMessage;
    globalThis.WebSocket = originalWebSocket;
    resetWorkerStateForTests();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    globalThis.WebSocket = originalWebSocket;
    delete runtimeMutable.sendNativeMessage;
    fakeBrowser.reset();
    vi.restoreAllMocks();
    resetWorkerStateForTests();
  });

  it('backend operations are fixed and translation/model activation timeouts are sufficient', () => {
    expect(OPERATIONS.translate.timeoutMs).toBe(135000);
    expect(OPERATIONS.activateModel.timeoutMs).toBe(120000);
    expect(OPERATIONS.health.timeoutMs).toBe(8000);
    expect((OPERATIONS as Record<string, unknown>).customPath).toBeUndefined();
  });

  it('API base is restricted to local HTTP', () => {
    expect(normalizeApiBase('http://localhost:9000/path')).toBe('http://localhost:9000');
    expect(() => normalizeApiBase('https://example.com')).toThrow(/localhost/);
    expect(() => normalizeApiBase('file:///tmp/server')).toThrow(/localhost/);
  });

  it('token is loaded from local storage and attached only by worker', async () => {
    await seedConnectionConfig();
    let capturedUrl: string | undefined;
    let capturedOptions: RequestInit | undefined;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      capturedUrl = String(input);
      capturedOptions = init;
      return {
        ok: true,
        status: 200,
        json: async () => ({ status: 'ok' }),
      } as Response;
    }) as typeof fetch;

    const data = await requestBackend<{ status: string }>('health');
    expect(data.status).toBe('ok');
    expect((capturedOptions?.headers as Record<string, string>)['X-Mars-Token']).toBe(TOKEN);
    expect(capturedUrl).toBe('http://127.0.0.1:8000/api/v1/health/');
  });

  it('missing token fails before fetch', async () => {
    await seedConnectionConfig({ token: 'short' });
    let called = false;
    globalThis.fetch = (async () => {
      called = true;
      return {} as Response;
    }) as typeof fetch;

    await expect(requestBackend('health')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError && error.code === 'AUTH_MISSING' && error.status === 401,
    );
    expect(called).toBe(false);
  });

  it('structured backend errors retain code and status', async () => {
    await seedConnectionConfig();
    globalThis.fetch = (async () =>
      ({
        ok: false,
        status: 503,
        json: async () => ({ code: 'GPU_REQUIRED', detail: 'GPU wajib' }),
      }) as Response) as typeof fetch;

    await expect(requestBackend('health')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError && error.code === 'GPU_REQUIRED' && error.status === 503,
    );
  });

  it('unknown operation never reaches fetch', async () => {
    await seedConnectionConfig();
    let called = false;
    globalThis.fetch = (async () => {
      called = true;
      return {} as Response;
    }) as typeof fetch;

    await expect(requestBackend('arbitrary')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError && error.code === 'OPERATION_FORBIDDEN',
    );
    expect(called).toBe(false);
  });

  it('callNativeHost enforces action allowlist before sending native message', async () => {
    const sendNativeMock = vi.fn();
    runtimeMutable.sendNativeMessage = sendNativeMock;

    await expect(callNativeHost('restart')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError && error.code === 'ACTION_FORBIDDEN',
    );
    expect(sendNativeMock).not.toHaveBeenCalled();
  });

  it('callNativeHost returns parsed response for allowlisted actions', async () => {
    const mockResponse: NativeHostResponse = {
      ok: true,
      status: 'starting',
      phase: 'starting_ollama',
      backend_pid: null,
      ollama_pid: 1234,
      message: 'Menyalakan Ollama...',
    };
    const sendNativeMock = vi.fn().mockResolvedValue(mockResponse);
    runtimeMutable.sendNativeMessage = sendNativeMock;

    const result = await callNativeHost('start');
    expect(sendNativeMock).toHaveBeenCalledWith(NATIVE_HOST_NAME, { action: 'start' });
    expect(result).toEqual(mockResponse);
  });

  it('callNativeHost maps missing host error to NATIVE_HOST_NOT_INSTALLED', async () => {
    runtimeMutable.sendNativeMessage = vi
      .fn()
      .mockRejectedValue(new Error('Specified native messaging host not found.'));

    await expect(callNativeHost('status')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError && error.code === 'NATIVE_HOST_NOT_INSTALLED',
    );
  });

  it('callNativeHost maps other native messaging failures and invalid responses to NATIVE_HOST_ERROR', async () => {
    runtimeMutable.sendNativeMessage = vi
      .fn()
      .mockRejectedValue(new Error('Native host has exited.'));

    await expect(callNativeHost('stop')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError &&
        error.code === 'NATIVE_HOST_ERROR' &&
        error.message === 'Native host has exited.',
    );

    runtimeMutable.sendNativeMessage = vi.fn().mockResolvedValue(null);
    await expect(callNativeHost('status')).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError && error.code === 'NATIVE_HOST_ERROR',
    );
  });

  it('MARS_NATIVE_HOST_REQUEST message listener handles success and serialized errors asynchronously', async () => {
    const mockStatus: NativeHostResponse = {
      ok: true,
      status: 'running',
      phase: null,
      backend_pid: 4321,
      ollama_pid: 1234,
      message: 'Server aktif.',
    };
    runtimeMutable.sendNativeMessage = vi.fn().mockResolvedValue(mockStatus);

    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    const sendResponseSuccess = vi.fn();
    const results = await fakeBrowser.runtime.onMessage.trigger(
      { type: NATIVE_HOST_REQUEST_MESSAGE, action: 'status' },
      {},
      sendResponseSuccess,
    );
    expect(results).toContain(true);
    await vi.waitFor(() => {
      expect(sendResponseSuccess).toHaveBeenCalledWith({ ok: true, data: mockStatus });
    });

    const sendResponseError = vi.fn();
    const errorResults = await fakeBrowser.runtime.onMessage.trigger(
      { type: NATIVE_HOST_REQUEST_MESSAGE, action: 'invalid' },
      {},
      sendResponseError,
    );
    expect(errorResults).toContain(true);
    await vi.waitFor(() => {
      expect(sendResponseError).toHaveBeenCalledWith(
        expect.objectContaining({
          ok: false,
          error: expect.objectContaining({ code: 'ACTION_FORBIDDEN' }),
        }),
      );
    });
  });

  it('context menu forwards user Ollama options from storage.sync when translating selection', async () => {
    await fakeBrowser.storage.sync.set({
      [SETTINGS_STORAGE_KEY]: {
        apiBaseUrl: 'http://127.0.0.1:8000',
        numCtx: 2048,
        numPredict: 512,
        temperature: 0.2,
        topP: 0.85,
        keepAlive: '15m',
      },
    });
    await fakeBrowser.storage.local.set({
      [TOKEN_STORAGE_KEY]: TOKEN,
    });

    let capturedBody: {
      mode?: string;
      items?: Array<{ id: string; text: string }>;
      options?: Record<string, unknown>;
    } | null = null;
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
      capturedBody = JSON.parse(String(init?.body || '{}'));
      return {
        ok: true,
        status: 200,
        json: async () => ({
          results: [{ id: 'ctx-1', translated_text: 'Penjelasan ringkas' }],
        }),
      } as Response;
    }) as typeof fetch;

    let contextMenuListener:
      | ((
          info: { menuItemId: string | number; selectionText?: string },
          tab?: { id?: number },
        ) => Promise<void> | void)
      | undefined;
    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation((fn) => {
      contextMenuListener = fn as typeof contextMenuListener;
    });

    const sendMessageSpy = vi.spyOn(fakeBrowser.tabs, 'sendMessage').mockResolvedValue(undefined);
    registerBackgroundListeners();

    expect(typeof contextMenuListener).toBe('function');
    await contextMenuListener?.(
      {
        menuItemId: 'mars-explain-selection',
        selectionText: '  Explain async iterators  ',
      },
      { id: 77 },
    );

    await vi.waitFor(() => {
      expect(sendMessageSpy).toHaveBeenCalledWith(77, {
        type: 'SHOW_TRANSLATION_TOOLTIP',
        text: 'Penjelasan ringkas',
        mode: 'explain',
      });
    });

    expect(capturedBody).toEqual({
      mode: 'explain',
      items: [{ id: 'ctx-1', text: 'Explain async iterators' }],
      options: {
        num_ctx: 2048,
        num_predict: 512,
        temperature: 0.2,
        top_p: 0.85,
        keep_alive: '15m',
      },
    });
  });

  it('requestBackend aborts immediately on external AbortSignal without timeout confusion', async () => {
    await seedConnectionConfig();

    const alreadyAborted = new AbortController();
    alreadyAborted.abort();
    let fetchCalled = false;
    globalThis.fetch = (async () => {
      fetchCalled = true;
      return {} as Response;
    }) as typeof fetch;

    await expect(
      requestBackend('translate', { mode: 'translate', items: [] }, alreadyAborted.signal),
    ).rejects.toSatisfy(
      (err: unknown) => err instanceof WorkerApiError && err.code === 'ABORTED' && err.status === 0,
    );
    expect(fetchCalled).toBe(false);

    const inflightController = new AbortController();
    let fetchEntered = false;
    globalThis.fetch = ((_input: RequestInfo | URL, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        fetchEntered = true;
        init?.signal?.addEventListener('abort', () => {
          const abortErr = new Error('Aborted');
          abortErr.name = 'AbortError';
          reject(abortErr);
        });
      })) as typeof fetch;

    const promise = requestBackend(
      'translate',
      { mode: 'translate', items: [{ id: '1', text: 'Hello' }] },
      inflightController.signal,
    );
    await vi.waitFor(() => {
      expect(fetchEntered).toBe(true);
    });
    inflightController.abort();

    await expect(promise).rejects.toSatisfy(
      (err: unknown) => err instanceof WorkerApiError && err.code === 'ABORTED' && err.status === 0,
    );
  });

  function createFakePort(name = WS_PORT_NAME) {
    const messageListeners: Array<(msg: unknown) => void> = [];
    const disconnectListeners: Array<() => void> = [];
    const posted: unknown[] = [];
    return {
      name,
      posted,
      postMessage: vi.fn((msg: unknown) => {
        posted.push(msg);
      }),
      onMessage: {
        addListener: (cb: (msg: unknown) => void) => {
          messageListeners.push(cb);
        },
      },
      onDisconnect: {
        addListener: (cb: () => void) => {
          disconnectListeners.push(cb);
        },
      },
      emitMessage: (msg: unknown) => {
        for (const cb of messageListeners) cb(msg);
      },
      emitDisconnect: () => {
        for (const cb of disconnectListeners) cb();
      },
    };
  }

  function installFakeWebSocket() {
    const instances: Array<{
      url: string;
      readyState: number;
      sent: Array<Record<string, unknown>>;
      onopen: (() => void) | null;
      onmessage: ((ev: { data: string }) => void) | null;
      onerror: (() => void) | null;
      onclose: (() => void) | null;
      send: (raw: string) => void;
      close: () => void;
      emitServer: (payload: unknown) => void;
      emitClose: () => void;
      emitError: () => void;
    }> = [];

    class FakeWebSocket {
      static OPEN = 1;
      url: string;
      readyState = 1;
      sent: Array<Record<string, unknown>> = [];
      onopen: (() => void) | null = null;
      onmessage: ((ev: { data: string }) => void) | null = null;
      onerror: (() => void) | null = null;
      onclose: (() => void) | null = null;

      constructor(url: string) {
        this.url = url;
        instances.push(this);
        queueMicrotask(() => {
          this.onopen?.();
        });
      }

      send(raw: string) {
        this.sent.push(JSON.parse(raw) as Record<string, unknown>);
      }

      close() {
        this.readyState = 3;
      }

      emitServer(payload: unknown) {
        this.onmessage?.({ data: JSON.stringify(payload) });
      }

      emitClose() {
        this.readyState = 3;
        this.onclose?.();
      }

      emitError() {
        this.onerror?.();
      }
    }

    globalThis.WebSocket = FakeWebSocket as unknown as typeof WebSocket;
    return instances;
  }

  it('streams progressive translated_item and batch_done over WS port and stores into L1.5 session cache', async () => {
    await seedConnectionConfig();
    const wsInstances = installFakeWebSocket();

    let connectListener: ((port: unknown) => void) | undefined;
    vi.spyOn(fakeBrowser.runtime.onConnect, 'addListener').mockImplementation((fn) => {
      connectListener = fn as (port: unknown) => void;
    });
    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    const port = createFakePort(WS_PORT_NAME);
    connectListener?.(port);

    port.emitMessage({
      type: 'translate_stream',
      requestId: 'req-ws-1',
      payload: {
        mode: 'translate',
        micro_batch_size: 5,
        items: [
          { id: '1', text: 'Hello world' },
          { id: '2', text: 'Save changes' },
        ],
        options: { num_ctx: 1024 },
      },
    });

    await vi.waitFor(() => {
      expect(wsInstances.length).toBe(1);
      expect(wsInstances[0]?.sent[0]).toEqual({ action: 'auth', token: TOKEN });
    });
    const ws = wsInstances[0]!;
    expect(ws.url).toBe('ws://127.0.0.1:8000/api/v1/ws/translate');

    ws.emitServer({ event: 'authenticated', channel: 'translate' });

    await vi.waitFor(() => {
      expect(ws.sent.length).toBe(2);
    });
    expect(ws.sent[1]).toEqual({
      action: 'translate',
      request_id: 'req-ws-1',
      mode: 'translate',
      items: [
        { id: '1', text: 'Hello world' },
        { id: '2', text: 'Save changes' },
      ],
      options: { num_ctx: 1024 },
      micro_batch_size: 5,
    });

    ws.emitServer({
      event: 'translated_item',
      request_id: 'req-ws-1',
      id: '1',
      original_text: 'Hello world',
      translated_text: 'Halo dunia',
      cached: true,
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
    });

    expect(port.posted).toHaveLength(1);
    expect(port.posted[0]).toMatchObject({
      event: 'translated_item',
      id: '1',
      translated_text: 'Halo dunia',
      cached: true,
    });

    ws.emitServer({
      event: 'translated_item',
      request_id: 'req-ws-1',
      id: '2',
      original_text: 'Save changes',
      translated_text: 'Simpan perubahan',
      cached: false,
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
    });
    ws.emitServer({
      event: 'batch_done',
      request_id: 'req-ws-1',
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
      count: 2,
    });

    expect(port.posted).toHaveLength(3);
    expect(port.posted[2]).toMatchObject({ event: 'batch_done', request_id: 'req-ws-1', count: 2 });

    const sendResponse = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger(
      { type: SESSION_CACHE_GET_MESSAGE },
      {},
      sendResponse,
    );
    await vi.waitFor(() => {
      expect(sendResponse).toHaveBeenCalled();
    });
    const snapshot = (sendResponse.mock.calls[0]?.[0] as { ok: boolean; data: SessionCacheSnapshot })
      .data;
    expect(snapshot.context).toEqual({
      translationProfile: 'prof-1',
      model: 'qwen3:4b',
      optionsFingerprint: JSON.stringify({ numCtx: 1024 }),
    });
    const expectedKey = JSON.stringify([
      'translate',
      'prof-1',
      'qwen3:4b',
      JSON.stringify({ numCtx: 1024 }),
      'Hello world',
    ]);
    expect(snapshot.entries[expectedKey]).toBe('Halo dunia');
  });

  it('propagates cancel message and port.onDisconnect to active WS and HTTP requests', async () => {
    await seedConnectionConfig();
    const wsInstances = installFakeWebSocket();

    let connectListener: ((port: unknown) => void) | undefined;
    vi.spyOn(fakeBrowser.runtime.onConnect, 'addListener').mockImplementation((fn) => {
      connectListener = fn as (port: unknown) => void;
    });
    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    const port = createFakePort(WS_PORT_NAME);
    connectListener?.(port);

    port.emitMessage({
      type: 'translate_stream',
      requestId: 'req-cancel-1',
      payload: { mode: 'translate', items: [{ id: '1', text: 'One' }] },
    });
    await vi.waitFor(() => expect(wsInstances[0]?.sent.length).toBe(1));
    const ws = wsInstances[0]!;
    ws.emitServer({ event: 'authenticated' });
    await vi.waitFor(() => expect(ws.sent.length).toBe(2));

    port.emitMessage({ type: 'cancel', requestId: 'req-cancel-1' });
    expect(ws.sent[2]).toEqual({ action: 'cancel', request_id: 'req-cancel-1' });
    expect(port.posted).toContainEqual({ event: 'cancelled', request_id: 'req-cancel-1' });

    // Second request cancelled by port.onDisconnect
    port.emitMessage({
      type: 'translate_stream',
      requestId: 'req-disconnect-2',
      payload: { mode: 'translate', items: [{ id: '2', text: 'Two' }] },
    });
    await vi.waitFor(() => expect(ws.sent.length).toBe(4));

    port.emitDisconnect();
    expect(ws.sent[4]).toEqual({ action: 'cancel', request_id: 'req-disconnect-2' });
  });

  it('falls back transparently to HTTP when WebSocket is unavailable or drops before any item, and supports HTTP cancel', async () => {
    await seedConnectionConfig();
    // Case 1: WebSocket unavailable
    (globalThis as Record<string, unknown>).WebSocket = undefined;

    globalThis.fetch = (async () =>
      ({
        ok: true,
        status: 200,
        json: async () => ({
          results: [{ id: '1', translated_text: 'Teks terjemahan', cached: false }],
          model: 'qwen3:4b',
          translation_profile: 'prof-http',
        }),
      }) as Response) as typeof fetch;

    let connectListener: ((port: unknown) => void) | undefined;
    vi.spyOn(fakeBrowser.runtime.onConnect, 'addListener').mockImplementation((fn) => {
      connectListener = fn as (port: unknown) => void;
    });
    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    const port1 = createFakePort(WS_PORT_NAME);
    connectListener?.(port1);
    port1.emitMessage({
      type: 'translate_stream',
      requestId: 'req-http-1',
      payload: { mode: 'translate', items: [{ id: '1', text: 'Source text' }] },
    });

    await vi.waitFor(() => {
      expect(port1.posted).toHaveLength(2);
    });
    expect(port1.posted[0]).toMatchObject({
      event: 'translated_item',
      request_id: 'req-http-1',
      id: '1',
      translated_text: 'Teks terjemahan',
    });
    expect(port1.posted[1]).toMatchObject({
      event: 'batch_done',
      request_id: 'req-http-1',
      model: 'qwen3:4b',
      translation_profile: 'prof-http',
    });

    // Case 2: WebSocket drops before any item -> falls back to HTTP, then gets aborted by cancel
    const wsInstances = installFakeWebSocket();
    let fetchEntered = false;
    let abortedFetch = false;
    globalThis.fetch = ((_input: RequestInfo | URL, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        fetchEntered = true;
        init?.signal?.addEventListener('abort', () => {
          abortedFetch = true;
          const err = new Error('Aborted');
          err.name = 'AbortError';
          reject(err);
        });
      })) as typeof fetch;

    const port2 = createFakePort(WS_PORT_NAME);
    connectListener?.(port2);
    port2.emitMessage({
      type: 'translate_stream',
      requestId: 'req-ws-drop-2',
      payload: { mode: 'translate', items: [{ id: '1', text: 'Drop fallback' }] },
    });

    await vi.waitFor(() => expect(wsInstances.length).toBe(1));
    const ws = wsInstances[0]!;
    ws.emitServer({ event: 'authenticated' });
    await vi.waitFor(() => expect(ws.sent.length).toBe(2));

    // Close WS before sending any translated_item
    ws.emitClose();

    await vi.waitFor(() => {
      expect(fetchEntered).toBe(true);
    });
    port2.emitMessage({ type: 'cancel', requestId: 'req-ws-drop-2' });

    await vi.waitFor(() => {
      expect(abortedFetch).toBe(true);
      expect(port2.posted).toContainEqual({ event: 'cancelled', request_id: 'req-ws-drop-2' });
    });
  });

  it('manages L1.5 session cache hydration, context-change invalidation, and settings/model clear', async () => {
    await seedConnectionConfig();
    const sessionStore: Record<string, unknown> = {
      [SESSION_PROFILE_STORAGE_KEY]: {
        translationProfile: 'prof-a',
        model: 'model-a',
        optionsFingerprint: '{}',
      },
      [SESSION_CACHE_STORAGE_KEY]: {
        '["translate","prof-a","model-a","{}","Hello"]': 'Halo',
      },
    };
    const storageMutable = fakeBrowser.storage as unknown as {
      session?: {
        get: (keys: string[]) => Promise<Record<string, unknown>>;
        set: (items: Record<string, unknown>) => Promise<void>;
        remove: (keys: string[]) => Promise<void>;
      };
    };
    storageMutable.session = {
      get: vi.fn(async () => ({ ...sessionStore })),
      set: vi.fn(async (items: Record<string, unknown>) => {
        Object.assign(sessionStore, items);
      }),
      remove: vi.fn(async (keys: string[]) => {
        for (const k of keys) delete sessionStore[k];
      }),
    };

    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    // 1. Lazy hydrate from storage.session
    const getResp1 = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger({ type: SESSION_CACHE_GET_MESSAGE }, {}, getResp1);
    await vi.waitFor(() => expect(getResp1).toHaveBeenCalled());
    expect((getResp1.mock.calls[0]?.[0] as { data: SessionCacheSnapshot }).data).toEqual({
      context: { translationProfile: 'prof-a', model: 'model-a', optionsFingerprint: '{}' },
      entries: { '["translate","prof-a","model-a","{}","Hello"]': 'Halo' },
    });

    // 2. Put with changed model clears old entries
    const putResp = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger(
      {
        type: SESSION_CACHE_PUT_MESSAGE,
        context: { translationProfile: 'prof-b', model: 'model-b', optionsFingerprint: '{}' },
        entries: { '["translate","prof-b","model-b","{}","World"]': 'Dunia' },
      },
      {},
      putResp,
    );
    await vi.waitFor(() => expect(putResp).toHaveBeenCalled());

    const getResp2 = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger({ type: SESSION_CACHE_GET_MESSAGE }, {}, getResp2);
    await vi.waitFor(() => expect(getResp2).toHaveBeenCalled());
    expect((getResp2.mock.calls[0]?.[0] as { data: SessionCacheSnapshot }).data).toEqual({
      context: { translationProfile: 'prof-b', model: 'model-b', optionsFingerprint: '{}' },
      entries: { '["translate","prof-b","model-b","{}","World"]': 'Dunia' },
    });

    // 3. activateModel clears session cache
    globalThis.fetch = (async () =>
      ({
        ok: true,
        status: 200,
        json: async () => ({ active_model: 'model-c' }),
      }) as Response) as typeof fetch;
    await requestBackend('activateModel', { model: 'model-c' });

    const getResp3 = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger({ type: SESSION_CACHE_GET_MESSAGE }, {}, getResp3);
    await vi.waitFor(() => expect(getResp3).toHaveBeenCalled());
    expect((getResp3.mock.calls[0]?.[0] as { data: SessionCacheSnapshot }).data).toEqual({
      context: null,
      entries: {},
    });

    // 4. SETTINGS_STORAGE_KEY change clears session cache
    const putResp2 = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger(
      {
        type: SESSION_CACHE_PUT_MESSAGE,
        context: { translationProfile: 'prof-c', model: 'model-c', optionsFingerprint: '{}' },
        entries: { k1: 'v1' },
      },
      {},
      putResp2,
    );
    await vi.waitFor(() => expect(putResp2).toHaveBeenCalled());

    await fakeBrowser.storage.sync.set({
      [SETTINGS_STORAGE_KEY]: { apiBaseUrl: 'http://127.0.0.1:8000', numCtx: 4096 },
    });
    const getResp4 = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger({ type: SESSION_CACHE_GET_MESSAGE }, {}, getResp4);
    await vi.waitFor(() => expect(getResp4).toHaveBeenCalled());
    expect((getResp4.mock.calls[0]?.[0] as { data: SessionCacheSnapshot }).data).toEqual({
      context: null,
      entries: {},
    });

    delete storageMutable.session;
  });

  it('formats FastAPI 422 VALIDATION_ERROR array detail cleanly without [object Object]', async () => {
    await seedConnectionConfig();
    globalThis.fetch = (async () =>
      ({
        ok: false,
        status: 422,
        json: async () => ({
          code: 'VALIDATION_ERROR',
          detail: [
            {
              type: 'string_too_long',
              loc: ['body', 'items', 0, 'text'],
              msg: 'String should have at most 4000 characters',
            },
          ],
        }),
      }) as Response) as typeof fetch;

    await expect(requestBackend('translate', { mode: 'translate', items: [] })).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof WorkerApiError &&
        error.code === 'VALIDATION_ERROR' &&
        error.status === 422 &&
        !error.message.includes('[object Object]') &&
        error.message.includes('body.items.0.text') &&
        error.message.includes('4000'),
    );
  });

  it('does not hang pending WS requests when resetWsConnection runs on config/token change', async () => {
    await seedConnectionConfig();
    const wsInstances = installFakeWebSocket();
    globalThis.fetch = (async () =>
      ({
        ok: true,
        status: 200,
        json: async () => ({
          results: [{ id: '1', translated_text: 'Fallback berhasil', cached: false }],
          model: 'qwen3:4b',
          translation_profile: 'prof-1',
        }),
      }) as Response) as typeof fetch;

    let connectListener: ((port: unknown) => void) | undefined;
    vi.spyOn(fakeBrowser.runtime.onConnect, 'addListener').mockImplementation((fn) => {
      connectListener = fn as (port: unknown) => void;
    });
    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    const port = createFakePort(WS_PORT_NAME);
    connectListener?.(port);

    // Request 1 stays in-flight on WS #1
    port.emitMessage({
      type: 'translate_stream',
      requestId: 'req-inflight-reset',
      payload: { mode: 'translate', items: [{ id: '1', text: 'Inflight item' }] },
    });
    await vi.waitFor(() => expect(wsInstances.length).toBe(1));
    wsInstances[0]!.emitServer({ event: 'authenticated' });
    await vi.waitFor(() => expect(wsInstances[0]!.sent.length).toBe(2));

    // Change base URL -> next WS connect triggers resetWsConnection()
    await fakeBrowser.storage.sync.set({
      [SETTINGS_STORAGE_KEY]: { apiBaseUrl: 'http://localhost:8000' },
    });

    port.emitMessage({
      type: 'translate_stream',
      requestId: 'req-after-change',
      payload: { mode: 'translate', items: [{ id: '2', text: 'Second item' }] },
    });

    // Request 1 must settle via HTTP fallback rather than hanging forever
    await vi.waitFor(() => {
      expect(port.posted).toContainEqual(
        expect.objectContaining({
          event: 'batch_done',
          request_id: 'req-inflight-reset',
        }),
      );
    });
    expect(wsInstances.length).toBe(2);
  });

  it('context menu truncates selections longer than 4000 characters and ignores unknown menu IDs', async () => {
    await seedConnectionConfig();
    const capturedTexts: string[] = [];
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body || '{}')) as {
        items?: Array<{ text: string }>;
      };
      if (body.items?.[0]) capturedTexts.push(body.items[0].text);
      return {
        ok: true,
        status: 200,
        json: async () => ({
          results: [{ id: 'ctx-1', translated_text: 'Terjemahan singkat' }],
        }),
      } as Response;
    }) as typeof fetch;

    let contextMenuListener:
      | ((
          info: { menuItemId: string | number; selectionText?: string },
          tab?: { id?: number },
        ) => Promise<void> | void)
      | undefined;
    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation((fn) => {
      contextMenuListener = fn as typeof contextMenuListener;
    });
    vi.spyOn(fakeBrowser.tabs, 'sendMessage').mockResolvedValue(undefined);
    registerBackgroundListeners();

    await contextMenuListener?.(
      { menuItemId: 'unrelated-menu', selectionText: 'Hello world' },
      { id: 10 },
    );
    expect(capturedTexts).toHaveLength(0);

    const oversized = 'A'.repeat(4500);
    await contextMenuListener?.(
      { menuItemId: 'mars-translate-selection', selectionText: oversized },
      { id: 10 },
    );
    expect(capturedTexts).toHaveLength(1);
    expect(capturedTexts[0]?.length).toBe(4000);
  });

  it('aborts in-flight HTTP REQUEST_MESSAGE when CANCEL_REQUEST_MESSAGE arrives for its requestId', async () => {
    await seedConnectionConfig();
    let fetchAborted = false;
    let fetchEntered = false;

    globalThis.fetch = ((_input: RequestInfo | URL, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        fetchEntered = true;
        init?.signal?.addEventListener('abort', () => {
          fetchAborted = true;
          const err = new Error('Aborted');
          err.name = 'AbortError';
          reject(err);
        });
      })) as typeof fetch;

    vi.spyOn(fakeBrowser.contextMenus.onClicked, 'addListener').mockImplementation(() => {});
    registerBackgroundListeners();

    const sendResp = vi.fn();
    void fakeBrowser.runtime.onMessage.trigger(
      {
        type: REQUEST_MESSAGE,
        operation: 'translate',
        payload: { mode: 'subtitle', items: [{ id: '1', text: 'Cancel me' }] },
        requestId: 'req-http-rpc-cancel',
      },
      {},
      sendResp,
    );

    await vi.waitFor(() => expect(fetchEntered).toBe(true));

    const cancelResp = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger(
      { type: CANCEL_REQUEST_MESSAGE, requestId: 'req-http-rpc-cancel' },
      {},
      cancelResp,
    );

    await vi.waitFor(() => {
      expect(fetchAborted).toBe(true);
      expect(sendResp).toHaveBeenCalledWith(
        expect.objectContaining({
          ok: false,
          error: expect.objectContaining({ code: 'ABORTED' }),
        }),
      );
    });
  });

  it('preserves sessionCacheDirty when cacheTranslatedItemInSession writes during cold hydration', async () => {
    vi.useFakeTimers();
    const storageMutable = fakeBrowser.storage as unknown as {
      session?: {
        get: (keys?: unknown) => Promise<Record<string, unknown>>;
        set: (items: Record<string, unknown>) => Promise<void>;
        remove: (keys: string | string[]) => Promise<void>;
      };
    };

    let resolveGet!: (val: Record<string, unknown>) => void;
    const setSpy = vi.fn(async (_items: Record<string, unknown>) => {});
    storageMutable.session = {
      get: () =>
        new Promise((resolve) => {
          resolveGet = resolve;
        }),
      set: setSpy,
      remove: async () => {},
    };

    try {
      clearSessionCacheState(false);
      const hydratePromise = getSessionCacheSnapshotData();

      cacheTranslatedItemInSession(
        { translationProfile: 'prof-race', model: 'model-race', optionsFingerprint: '{}' },
        'Fresh text',
        'Teks segar',
      );

      resolveGet({
        [SESSION_PROFILE_STORAGE_KEY]: {
          translationProfile: 'prof-race',
          model: 'model-race',
          optionsFingerprint: '{}',
        },
        [SESSION_CACHE_STORAGE_KEY]: {
          '["translate","prof-race","model-race","{}","Old text"]': 'Teks lama',
        },
      });
      await hydratePromise;

      await vi.advanceTimersByTimeAsync(1100);
      expect(setSpy).toHaveBeenCalledTimes(1);
      const savedMap = setSpy.mock.calls[0]?.[0]?.[SESSION_CACHE_STORAGE_KEY] as Record<
        string,
        string
      >;
      expect(savedMap['["translate","prof-race","model-race","{}","Fresh text"]']).toBe(
        'Teks segar',
      );
      expect(savedMap['["translate","prof-race","model-race","{}","Old text"]']).toBe(
        'Teks lama',
      );
    } finally {
      delete storageMutable.session;
    }
  });
});
