import { useCallback, useEffect, useRef, useState } from 'react';
import {
  describeApiError,
  formatNativeHostPhase,
  getApiErrorCode,
  type ResultTone,
  type ServerControlUiState,
} from '~/components/popup/helpers';
import { api } from '~/utils/api';
import type { NativeHostResponse } from '~/utils/types';

function toServerControlState(
  res: NativeHostResponse,
  pendingAction: 'start' | 'stop' | null = null,
): ServerControlUiState {
  return {
    status: res.status,
    phase: res.phase,
    phaseLabel: formatNativeHostPhase(res.phase, res.status),
    hostInstalled: true,
    pendingAction,
    message: res.message || null,
  };
}

export interface UseServerControlParams {
  checkServerHealth: () => Promise<void>;
  loadModels: () => Promise<void>;
  loadStats: () => Promise<void>;
  applyServerStoppedUi: () => void;
  showResult: (message: string, tone?: ResultTone) => void;
}

/**
 * Manages local Native Host server ON/OFF lifecycle, polling, and status transitions.
 */
export function useServerControl({
  checkServerHealth,
  loadModels,
  loadStats,
  applyServerStoppedUi,
  showResult,
}: UseServerControlParams) {
  const [serverControl, setServerControl] = useState<ServerControlUiState>({
    status: 'unknown',
    phase: null,
    phaseLabel: null,
    hostInstalled: true,
    pendingAction: null,
    message: null,
  });
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const syncServerControlStatus = useCallback(async () => {
    try {
      const res = await api.getServerControlStatus();
      if (!mountedRef.current) return;
      setServerControl((prev) =>
        prev.pendingAction || prev.status === 'starting' || prev.status === 'stopping'
          ? prev
          : toServerControlState(res),
      );
    } catch (error) {
      if (!mountedRef.current) return;
      if (getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED') {
        setServerControl((prev) => ({
          ...prev,
          status: prev.pendingAction ? prev.status : 'unknown',
          phase: prev.pendingAction ? prev.phase : null,
          phaseLabel: prev.pendingAction ? prev.phaseLabel : null,
          hostInstalled: false,
          pendingAction: prev.pendingAction,
        }));
      }
    }
  }, []);

  useEffect(() => {
    void syncServerControlStatus();
  }, [syncServerControlStatus]);

  useEffect(() => {
    if (
      serverControl.pendingAction !== null ||
      (serverControl.status !== 'starting' && serverControl.status !== 'stopping')
    ) {
      return;
    }

    let cancelled = false;
    let inFlight = false;

    const pollOnce = async () => {
      if (cancelled || inFlight) return;
      inFlight = true;
      try {
        const res = await api.getServerControlStatus();
        if (cancelled) return;

        setServerControl(toServerControlState(res));

        if (res.status === 'running') {
          void checkServerHealth();
          void loadModels();
          void loadStats();
          showResult(res.message || 'Server lokal & model GPU siap digunakan.', 'success');
        } else if (res.status === 'stopped') {
          applyServerStoppedUi();
          showResult(res.message || 'Server lokal & Ollama dimatikan.', 'info');
        } else if (res.status === 'error') {
          void checkServerHealth();
          showResult(res.message || 'Proses server lokal gagal.', 'error');
        }
      } catch (error) {
        if (cancelled) return;
        const isMissing = getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED';
        setServerControl((prev) => ({
          ...prev,
          status: 'error',
          phase: null,
          phaseLabel: null,
          hostInstalled: isMissing ? false : prev.hostInstalled,
          pendingAction: null,
        }));
        showResult(`Gagal memantau status server: ${describeApiError(error)}`, 'error');
      } finally {
        inFlight = false;
      }
    };

    const timerId = window.setInterval(() => {
      void pollOnce();
    }, 1000);

    return () => {
      cancelled = true;
      window.clearInterval(timerId);
    };
  }, [
    serverControl.status,
    serverControl.pendingAction,
    checkServerHealth,
    loadModels,
    loadStats,
    applyServerStoppedUi,
    showResult,
  ]);

  const applyNativeActionFailure = useCallback(
    (error: unknown, label: string) => {
      const isMissing = getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED';
      setServerControl((prev) => ({
        ...prev,
        status: isMissing ? 'unknown' : 'error',
        phase: null,
        phaseLabel: null,
        hostInstalled: isMissing ? false : prev.hostInstalled,
        pendingAction: null,
      }));
      showResult(`${label}: ${describeApiError(error)}`, 'error');
    },
    [showResult],
  );

  const handleStartServer = useCallback(async () => {
    setServerControl((prev) => ({
      ...prev,
      status: 'starting',
      phase: 'starting_ollama',
      phaseLabel: formatNativeHostPhase('starting_ollama', 'starting'),
      pendingAction: 'start',
    }));
    showResult('Menyalakan Ollama & server lokal...');

    try {
      const res = await api.startLocalServer();
      if (!mountedRef.current) return;
      setServerControl(toServerControlState(res));

      if (res.status === 'running') {
        void checkServerHealth();
        void loadModels();
        void loadStats();
        showResult(res.message || 'Server lokal & model GPU siap digunakan.', 'success');
      } else if (res.status === 'error') {
        showResult(res.message || 'Gagal menyalakan server lokal.', 'error');
      }
    } catch (error) {
      if (!mountedRef.current) return;
      applyNativeActionFailure(error, 'Gagal menyalakan server');
    }
  }, [applyNativeActionFailure, checkServerHealth, loadModels, loadStats, showResult]);

  const handleStopServer = useCallback(async () => {
    setServerControl((prev) => ({
      ...prev,
      status: 'stopping',
      phase: 'unloading_model',
      phaseLabel: formatNativeHostPhase('unloading_model', 'stopping'),
      pendingAction: 'stop',
    }));
    showResult('Melepas VRAM & menghentikan server lokal...');

    try {
      const res = await api.stopLocalServer();
      if (!mountedRef.current) return;
      setServerControl(toServerControlState(res));

      if (res.status === 'stopped') {
        applyServerStoppedUi();
        showResult(res.message || 'Server lokal & Ollama dimatikan.', 'success');
      } else if (res.status === 'error') {
        void checkServerHealth();
        showResult(res.message || 'Gagal menghentikan server lokal.', 'error');
      }
    } catch (error) {
      if (!mountedRef.current) return;
      applyNativeActionFailure(error, 'Gagal menghentikan server');
    }
  }, [applyNativeActionFailure, applyServerStoppedUi, checkServerHealth, showResult]);

  return {
    serverControl,
    handleStartServer,
    handleStopServer,
  };
}
