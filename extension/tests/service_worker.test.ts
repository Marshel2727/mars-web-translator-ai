import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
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
import { SETTINGS_STORAGE_KEY, TOKEN_STORAGE_KEY } from '~/utils/constants';
import type { NativeHostResponse } from '~/utils/types';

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
  const runtimeMutable = fakeBrowser.runtime as unknown as {
    sendNativeMessage?: (application: string, message: unknown) => Promise<unknown>;
  };

  beforeEach(() => {
    fakeBrowser.reset();
    delete runtimeMutable.sendNativeMessage;
    resetWorkerStateForTests();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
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
});
