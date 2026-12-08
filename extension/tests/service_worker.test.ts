import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  normalizeApiBase,
  OPERATIONS,
  requestBackend,
  resetWorkerStateForTests,
  WorkerApiError,
} from '~/lib/background/worker_logic';
import { SETTINGS_STORAGE_KEY, TOKEN_STORAGE_KEY } from '~/utils/constants';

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

  beforeEach(() => {
    fakeBrowser.reset();
    resetWorkerStateForTests();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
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
});
