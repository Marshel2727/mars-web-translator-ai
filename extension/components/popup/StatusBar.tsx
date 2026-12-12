import { Loader2, Power } from 'lucide-react';
import type { ServerControlUiState, ServerHealthState } from './helpers';

interface StatusBarProps {
  health: ServerHealthState;
  serverControl: ServerControlUiState;
  onStartServer: () => void;
  onStopServer: () => void;
}

const DOT_CLASSES: Record<ServerHealthState['dot'], string> = {
  checking: 'bg-slate-500',
  online: 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.55)]',
  warning: 'bg-amber-500 shadow-[0_0_8px_rgba(245,158,11,0.55)]',
  offline: 'bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.55)]',
};

/**
 * Displays backend health status dot, label, Power ON/OFF button, and GPU/lifecycle progress row.
 */
export function StatusBar({
  health,
  serverControl,
  onStartServer,
  onStopServer,
}: StatusBarProps) {
  const isStarting =
    serverControl.pendingAction === 'start' || serverControl.status === 'starting';
  const isStopping =
    serverControl.pendingAction === 'stop' || serverControl.status === 'stopping';
  const isTransitioning = isStarting || isStopping;

  const isServerRunning =
    !isTransitioning &&
    (health.dot === 'online' ||
      health.dot === 'warning' ||
      serverControl.status === 'running');

  const dotClass = isTransitioning
    ? 'animate-pulse bg-amber-400 shadow-[0_0_8px_rgba(245,158,11,0.55)]'
    : DOT_CLASSES[health.dot];

  const primaryText = isStarting
    ? 'Menyalakan server lokal'
    : isStopping
      ? 'Menghentikan server lokal'
      : health.text;

  const phaseText = isTransitioning
    ? serverControl.phaseLabel ||
      (isStopping ? 'Menghentikan server...' : 'Menyalakan server...')
    : null;

  const showSecondRow = Boolean(
    phaseText || health.gpuPill || !serverControl.hostInstalled,
  );

  return (
    <div
      id="serverStatus"
      className="mb-[14px] flex flex-col gap-[7px] rounded-[10px] border border-white/7 bg-white/[0.035] px-[12px] py-[9px]"
    >
      <div className="flex items-center justify-between gap-[8px]">
        <div className="flex min-w-0 items-center gap-[8px]">
          <span
            id="statusDot"
            className={`h-[8px] w-[8px] shrink-0 rounded-full transition-all duration-200 ${dotClass}`}
          />
          <span
            id="statusText"
            className="truncate text-[12px] font-medium text-[#c2c0d4]"
            title={primaryText}
          >
            {primaryText}
          </span>
        </div>

        <button
          id="serverPowerBtn"
          type="button"
          disabled={isTransitioning}
          onClick={isServerRunning ? onStopServer : onStartServer}
          title={
            isTransitioning
              ? phaseText || 'Sedang memproses server lokal...'
              : isServerRunning
                ? 'Lepas VRAM & matikan server lokal'
                : 'Nyalakan Ollama & server lokal'
          }
          className={`inline-flex shrink-0 cursor-pointer items-center gap-[5px] rounded-full border px-[9px] py-[4px] text-[11px] font-semibold transition-all active:enabled:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-65 ${
            isTransitioning
              ? 'border-amber-500/35 bg-amber-500/14 text-amber-200'
              : isServerRunning
                ? 'border-rose-500/35 bg-rose-500/14 text-rose-200 hover:enabled:border-rose-400/50 hover:enabled:bg-rose-500/22'
                : 'border-emerald-500/35 bg-emerald-500/14 text-emerald-200 hover:enabled:border-emerald-400/50 hover:enabled:bg-emerald-500/22'
          }`}
        >
          {isTransitioning ? (
            <Loader2 className="h-[12px] w-[12px] animate-spin" aria-hidden="true" />
          ) : (
            <Power className="h-[12px] w-[12px]" aria-hidden="true" />
          )}
          <span>
            {isTransitioning
              ? isStopping
                ? 'Mematikan'
                : 'Menyalakan'
              : isServerRunning
                ? 'Matikan'
                : 'Nyalakan'}
          </span>
        </button>
      </div>

      {showSecondRow && (
        <div className="flex flex-wrap items-center justify-between gap-[6px] border-t border-white/[0.05] pt-[6px]">
          {phaseText ? (
            <span
              id="serverPhaseText"
              className="inline-flex items-center gap-[6px] text-[11px] font-medium text-amber-300"
            >
              <span className="h-[5px] w-[5px] rounded-full bg-amber-400 animate-ping" />
              <span>{phaseText}</span>
            </span>
          ) : (
            <>
              {health.gpuPill && (
                <span
                  id="gpuPill"
                  className={`inline-flex shrink-0 whitespace-nowrap rounded-full border px-[8px] py-[2px] text-[11px] font-semibold ${
                    health.isPartialGpu
                      ? 'border-amber-500/30 bg-amber-500/14 text-amber-300'
                      : 'border-emerald-500/28 bg-emerald-500/12 text-emerald-300'
                  }`}
                >
                  {health.gpuPill}
                </span>
              )}

              {!serverControl.hostInstalled && (
                <span
                  id="nativeHostHint"
                  className="text-[10.5px] font-medium text-amber-300/85"
                  title="Native host belum terpasang. Jalankan native_host\install_host.bat untuk mengaktifkan kontrol ON/OFF"
                >
                  Setup ON/OFF: <code className="text-amber-200">native_host\install_host.bat</code>
                </span>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
