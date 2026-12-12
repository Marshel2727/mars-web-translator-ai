import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { api, invalidateOptionsCache, MarsExtensionApiError } from '~/utils/api';
import { SETTINGS_STORAGE_KEY } from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { NativeHostResponse } from '~/utils/types';

describe('shared API', () => {
  beforeEach(() => {
    fakeBrowser.reset();
    invalidateOptionsCache();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    invalidateOptionsCache();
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
});
