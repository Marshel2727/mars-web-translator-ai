import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  api,
  invalidateOptionsCache,
  MarsExtensionApiError,
  resetStreamPortForTests,
} from '~/utils/api';
import {
  SESSION_CACHE_GET_MESSAGE,
  SESSION_CACHE_PUT_MESSAGE,
  SETTINGS_STORAGE_KEY,
  WS_PORT_NAME,
} from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { NativeHostResponse, TranslateStreamItemEvent } from '~/utils/types';

describe('shared API', () => {
  const runtimeMutable = fakeBrowser.runtime as unknown as {
    connect?: (info?: { name?: string }) => unknown;
  };
  const originalConnect = runtimeMutable.connect;

  beforeEach(() => {
    fakeBrowser.reset();
    invalidateOptionsCache();
    resetStreamPortForTests();
  });

  afterEach(() => {
    runtimeMutable.connect = originalConnect;
    vi.restoreAllMocks();
    invalidateOptionsCache();
    resetStreamPortForTests();
  });

  it('sends allowlisted worker operation with inference options', async () => {
    await fakeBrowser.storage.sync.set({
      [SETTINGS_STORAGE_KEY]: {
        numCtx: 512,
        numPredict: 64,
        temperature: 0,
        topP: 0.8,
        keepAlive: '30m',
      },
    });

    let capturedMessage: Record<string, unknown> | undefined;
    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation(async (input: unknown) => {
      capturedMessage = input as Record<string, unknown>;
      return { ok: true, data: { results: [], translation_profile: 'profile' } };
    });

    const result = await api.translateBatch([{ id: '1', text: 'Hello' }]);

    expect(capturedMessage?.type).toBe(MESSAGE_TYPES.BACKEND_REQUEST);
    expect(capturedMessage?.operation).toBe('translate');
    const payload = capturedMessage?.payload as {
      options?: Record<string, unknown>;
    };
    expect(payload?.options?.num_ctx).toBe(512);
    expect(payload?.options?.keep_alive).toBe('30m');
    expect(result.translation_profile).toBe('profile');
  });

  it('exposes structured worker errors', async () => {
    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation(async () => ({
      ok: false,
      error: { code: 'AUTH_INVALID', status: 401, message: 'bad token' },
    }));

    await expect(api.getModels()).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof MarsExtensionApiError &&
        error.code === 'AUTH_INVALID' &&
        error.status === 401,
    );
  });

  it('dispatches native host control actions via getServerControlStatus, startLocalServer, and stopLocalServer', async () => {
    const sentMessages: Array<{ type?: string; action?: string }> = [];
    const responses: Record<string, NativeHostResponse> = {
      status: {
        ok: true,
        status: 'stopped',
        phase: null,
        backend_pid: null,
        ollama_pid: null,
        message: 'Server berhenti.',
      },
      start: {
        ok: true,
        status: 'starting',
        phase: 'starting_ollama',
        backend_pid: null,
        ollama_pid: null,
        message: 'Menyalakan server...',
      },
      stop: {
        ok: true,
        status: 'stopped',
        phase: null,
        backend_pid: null,
        ollama_pid: null,
        message: 'Server dihentikan.',
      },
    };

    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation(async (input: unknown) => {
      const msg = input as { type?: string; action?: string };
      sentMessages.push(msg);
      return {
        ok: true,
        data: responses[msg.action ?? 'status'],
      };
    });

    const statusRes = await api.getServerControlStatus();
    const startRes = await api.startLocalServer();
    const stopRes = await api.stopLocalServer();

    expect(sentMessages).toEqual([
      { type: MESSAGE_TYPES.NATIVE_HOST_REQUEST, action: 'status' },
      { type: MESSAGE_TYPES.NATIVE_HOST_REQUEST, action: 'start' },
      { type: MESSAGE_TYPES.NATIVE_HOST_REQUEST, action: 'stop' },
    ]);
    expect(statusRes).toEqual(responses.status);
    expect(startRes).toEqual(responses.start);
    expect(stopRes).toEqual(responses.stop);

    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation(async () => ({
      ok: false,
      error: {
        code: 'NATIVE_HOST_NOT_INSTALLED',
        status: 0,
        message: 'Native host belum terpasang.',
      },
    }));

    await expect(api.startLocalServer()).rejects.toSatisfy(
      (error: unknown) =>
        error instanceof MarsExtensionApiError && error.code === 'NATIVE_HOST_NOT_INSTALLED',
    );
  });

  function createClientMockPort() {
    const messageListeners: Array<(msg: unknown) => void> = [];
    const disconnectListeners: Array<() => void> = [];
    const posted: Array<{ type?: string; requestId?: string; payload?: unknown }> = [];
    return {
      name: WS_PORT_NAME,
      posted,
      postMessage: vi.fn((msg: unknown) => {
        posted.push(msg as { type?: string; requestId?: string; payload?: unknown });
      }),
      disconnect: vi.fn(),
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
      emitFrame: (frame: unknown) => {
        for (const cb of messageListeners) cb(frame);
      },
      emitDisconnect: () => {
        for (const cb of disconnectListeners) cb();
      },
    };
  }

  it('translateBatchStream streams progressive items and reuses connected port', async () => {
    await fakeBrowser.storage.sync.set({
      [SETTINGS_STORAGE_KEY]: { numCtx: 1024 },
    });

    const port = createClientMockPort();
    const connectSpy = vi.fn(() => port);
    runtimeMutable.connect = connectSpy;

    const streamedItems: TranslateStreamItemEvent[] = [];
    const profileCalls: Array<[string, string]> = [];

    const streamPromise = api.translateBatchStream(
      [
        { id: '1', text: 'First' },
        { id: '2', text: 'Second' },
      ],
      {
        mode: 'translate',
        microBatchSize: 5,
        onProfile: (profile, model) => profileCalls.push([profile, model]),
        onItem: (item) => streamedItems.push(item),
      },
    );

    await vi.waitFor(() => expect(port.posted.length).toBe(1));
    expect(connectSpy).toHaveBeenCalledWith({ name: WS_PORT_NAME });
    const req1 = port.posted[0]!.requestId!;
    expect(port.posted[0]).toMatchObject({
      type: 'translate_stream',
      requestId: req1,
      payload: {
        mode: 'translate',
        micro_batch_size: 5,
        options: { num_ctx: 1024 },
      },
    });

    port.emitFrame({
      event: 'translated_item',
      request_id: req1,
      id: '1',
      translated_text: 'Pertama',
      cached: true,
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
    });

    expect(profileCalls).toEqual([['prof-1', 'qwen3:4b']]);
    expect(streamedItems).toHaveLength(1);
    expect(streamedItems[0]).toMatchObject({ id: '1', translated_text: 'Pertama', cached: true });

    port.emitFrame({
      event: 'translated_item',
      request_id: req1,
      id: '2',
      translated_text: 'Kedua',
      cached: false,
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
    });
    port.emitFrame({
      event: 'batch_done',
      request_id: req1,
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
      count: 2,
    });

    const response = await streamPromise;
    expect(profileCalls).toHaveLength(1);
    expect(response).toEqual({
      results: [
        { id: '1', translated_text: 'Pertama', cached: true },
        { id: '2', translated_text: 'Kedua', cached: false },
      ],
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
    });

    // Second stream reuses existing port
    const p2 = api.translateBatchStream([{ id: '3', text: 'Third' }]);
    await vi.waitFor(() => expect(port.posted.length).toBe(2));
    expect(connectSpy).toHaveBeenCalledTimes(1);
    const req2 = port.posted[1]!.requestId!;
    port.emitFrame({
      event: 'translated_item',
      request_id: req2,
      id: '3',
      translated_text: 'Ketiga',
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
    });
    port.emitFrame({
      event: 'batch_done',
      request_id: req2,
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
      count: 1,
    });
    await expect(p2).resolves.toMatchObject({
      results: [{ id: '3', translated_text: 'Ketiga' }],
    });
  });

  it('translateBatchStream propagates AbortSignal cancel over port and rejects with ABORTED', async () => {
    const preAborted = new AbortController();
    preAborted.abort();
    await expect(
      api.translateBatchStream([{ id: '1', text: 'Hello' }], { signal: preAborted.signal }),
    ).rejects.toSatisfy(
      (err: unknown) => err instanceof MarsExtensionApiError && err.code === 'ABORTED',
    );

    const port = createClientMockPort();
    runtimeMutable.connect = vi.fn(() => port);
    const controller = new AbortController();

    const promise = api.translateBatchStream([{ id: '1', text: 'Slow text' }], {
      signal: controller.signal,
    });
    await vi.waitFor(() => expect(port.posted.length).toBe(1));
    const reqId = port.posted[0]!.requestId!;

    controller.abort();

    await expect(promise).rejects.toSatisfy(
      (err: unknown) => err instanceof MarsExtensionApiError && err.code === 'ABORTED',
    );
    expect(port.posted[1]).toEqual({ type: 'cancel', requestId: reqId });
  });

  it('translateBatchStream falls back to translateBatch when runtime.connect is unavailable or throws', async () => {
    runtimeMutable.connect = undefined;
    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation(async () => ({
      ok: true,
      data: {
        results: [{ id: '1', translated_text: 'Halo', cached: false }],
        model: 'qwen3:4b',
        translation_profile: 'prof-fallback',
      },
    }));

    const itemsSeen: TranslateStreamItemEvent[] = [];
    const profilesSeen: Array<[string, string]> = [];
    const res = await api.translateBatchStream([{ id: '1', text: 'Hello' }], {
      onProfile: (p, m) => profilesSeen.push([p, m]),
      onItem: (it) => itemsSeen.push(it),
    });

    expect(profilesSeen).toEqual([['prof-fallback', 'qwen3:4b']]);
    expect(itemsSeen).toEqual([
      {
        id: '1',
        translated_text: 'Halo',
        cached: false,
        model: 'qwen3:4b',
        translation_profile: 'prof-fallback',
      },
    ]);
    expect(res.results).toHaveLength(1);

    // Also test when runtime.connect throws before streaming
    runtimeMutable.connect = () => {
      throw new Error('Port connect not supported');
    };
    const res2 = await api.translateBatchStream([{ id: '1', text: 'Hello' }]);
    expect(res2.translation_profile).toBe('prof-fallback');
  });

  it('getSessionCacheSnapshot and putSessionCacheEntries communicate with worker and fail gracefully', async () => {
    const sendSpy = vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation(async (msg) => {
      const m = msg as { type?: string };
      if (m.type === SESSION_CACHE_GET_MESSAGE) {
        return {
          ok: true,
          data: {
            context: { translationProfile: 'p1', model: 'm1', optionsFingerprint: '{}' },
            entries: { k1: 'v1' },
          },
        };
      }
      if (m.type === SESSION_CACHE_PUT_MESSAGE) {
        return { ok: true, data: null };
      }
      return { ok: false };
    });

    const snapshot = await api.getSessionCacheSnapshot();
    expect(snapshot).toEqual({
      context: { translationProfile: 'p1', model: 'm1', optionsFingerprint: '{}' },
      entries: { k1: 'v1' },
    });

    await api.putSessionCacheEntries(
      { translationProfile: 'p1', model: 'm1', optionsFingerprint: '{}' },
      { k2: 'v2' },
    );
    expect(sendSpy).toHaveBeenCalledWith({
      type: SESSION_CACHE_PUT_MESSAGE,
      context: { translationProfile: 'p1', model: 'm1', optionsFingerprint: '{}' },
      entries: { k2: 'v2' },
    });

    // Empty entries should be a no-op
    sendSpy.mockClear();
    await api.putSessionCacheEntries(null, {});
    expect(sendSpy).not.toHaveBeenCalled();

    // Runtime rejection should degrade gracefully
    sendSpy.mockRejectedValue(new Error('No receiver'));
    await expect(api.getSessionCacheSnapshot()).resolves.toEqual({ context: null, entries: {} });
    await expect(
      api.putSessionCacheEntries(null, { k3: 'v3' }),
    ).resolves.toBeUndefined();
  });

  it('stale port onDisconnect does not fail pending stream requests on a newly reconnected port', async () => {
    const stalePort = createClientMockPort();
    const freshPort = createClientMockPort();
    let connectCount = 0;

    runtimeMutable.connect = vi.fn(() => {
      connectCount += 1;
      return connectCount === 1 ? stalePort : freshPort;
    });

    // First request establishes stalePort and completes
    const p1 = api.translateBatchStream([{ id: '1', text: 'First' }]);
    await vi.waitFor(() => expect(stalePort.posted.length).toBe(1));
    const req1 = stalePort.posted[0]!.requestId!;
    stalePort.emitFrame({
      event: 'batch_done',
      request_id: req1,
      model: 'm1',
      translation_profile: 'p1',
    });
    await p1;

    // Make stalePort.postMessage throw so second request reconnects onto freshPort
    stalePort.postMessage.mockImplementation(() => {
      throw new Error('Disconnected port');
    });

    const p2 = api.translateBatchStream([{ id: '2', text: 'Second' }]);
    await vi.waitFor(() => expect(freshPort.posted.length).toBe(1));
    const req2 = freshPort.posted[0]!.requestId!;

    // Stale port's delayed onDisconnect fires while req2 is in flight on freshPort
    stalePort.emitDisconnect();

    // freshPort completes req2 normally
    freshPort.emitFrame({
      event: 'translated_item',
      request_id: req2,
      id: '2',
      translated_text: 'Kedua',
      model: 'm1',
      translation_profile: 'p1',
    });
    freshPort.emitFrame({
      event: 'batch_done',
      request_id: req2,
      model: 'm1',
      translation_profile: 'p1',
    });

    await expect(p2).resolves.toMatchObject({
      results: [{ id: '2', translated_text: 'Kedua' }],
    });
  });

  it('translateBatch sends requestId and dispatches CANCEL_REQUEST when AbortSignal aborts', async () => {
    const sentMessages: Array<{ type?: string; requestId?: string; operation?: string }> = [];
    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation((msg: unknown) => {
      const m = msg as { type?: string; requestId?: string; operation?: string };
      sentMessages.push(m);
      if (m.type === MESSAGE_TYPES.CANCEL_REQUEST) {
        return Promise.resolve({ ok: true, data: { cancelled: true } });
      }
      return new Promise(() => {
        // Keep pending until aborted
      });
    });

    const controller = new AbortController();
    const pending = api.translateBatch(
      [{ id: 'sub_1', text: 'Hello subtitle' }],
      'subtitle',
      controller.signal,
    );

    await vi.waitFor(() => expect(sentMessages).toHaveLength(1));
    const reqId = sentMessages[0]?.requestId;
    expect(typeof reqId).toBe('string');
    expect(reqId?.length).toBeGreaterThan(0);

    controller.abort();

    await expect(pending).rejects.toSatisfy(
      (err: unknown) => err instanceof MarsExtensionApiError && err.code === 'ABORTED',
    );
    expect(sentMessages).toContainEqual({
      type: MESSAGE_TYPES.CANCEL_REQUEST,
      requestId: reqId,
    });
  });

  it('translateBatchStream HTTP fallback forwards AbortSignal and dispatches CANCEL_REQUEST on abort', async () => {
    runtimeMutable.connect = undefined;
    const sentMessages: Array<{ type?: string; requestId?: string; operation?: string }> = [];

    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockImplementation((msg: unknown) => {
      const m = msg as { type?: string; requestId?: string; operation?: string };
      sentMessages.push(m);
      if (m.type === MESSAGE_TYPES.CANCEL_REQUEST) {
        return Promise.resolve({ ok: true, data: { cancelled: true } });
      }
      return new Promise(() => {
        // Keep pending until aborted
      });
    });

    const controller = new AbortController();
    const pending = api.translateBatchStream([{ id: 'fb_1', text: 'Fallback cue' }], {
      mode: 'subtitle',
      signal: controller.signal,
    });

    await vi.waitFor(() => expect(sentMessages).toHaveLength(1));
    const reqId = sentMessages[0]?.requestId;
    expect(typeof reqId).toBe('string');
    expect(reqId?.length).toBeGreaterThan(0);

    controller.abort();

    await expect(pending).rejects.toSatisfy(
      (err: unknown) => err instanceof MarsExtensionApiError && err.code === 'ABORTED',
    );
    expect(sentMessages).toContainEqual({
      type: MESSAGE_TYPES.CANCEL_REQUEST,
      requestId: reqId,
    });
  });
});
