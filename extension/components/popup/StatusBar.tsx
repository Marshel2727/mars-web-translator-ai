import type { ServerHealthState } from './helpers';

interface StatusBarProps {
  health: ServerHealthState;
}

const DOT_CLASSES: Record<ServerHealthState['dot'], string> = {
  checking: 'bg-slate-500',
  online: 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.55)]',
  warning: 'bg-amber-500 shadow-[0_0_8px_rgba(245,158,11,0.55)]',
  offline: 'bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.55)]',
};

/**
 * Displays backend health status dot, label, and optional GPU/VRAM pill.
 */
export function StatusBar({ health }: StatusBarProps) {
  return (
    <div
      id="serverStatus"
      className="mb-[14px] flex items-center justify-between gap-[10px] rounded-[10px] border border-white/7 bg-white/[0.035] px-[12px] py-[9px]"
    >
      <div className="flex min-w-0 items-center gap-[8px]">
        <span
          id="statusDot"
          className={`h-[8px] w-[8px] shrink-0 rounded-full transition-all duration-200 ${DOT_CLASSES[health.dot]}`}
        />
        <span
          id="statusText"
          className="truncate text-[12px] font-medium text-[#c2c0d4]"
          title={health.text}
        >
          {health.text}
        </span>
      </div>

      {health.gpuPill && (
        <span
          id="gpuPill"
          className={`inline-flex shrink-0 whitespace-nowrap rounded-full border px-[8px] py-[3px] text-[11px] font-semibold ${
            health.isPartialGpu
              ? 'border-amber-500/30 bg-amber-500/14 text-amber-300'
              : 'border-emerald-500/28 bg-emerald-500/12 text-emerald-300'
          }`}
        >
          {health.gpuPill}
        </span>
      )}
    </div>
  );
}
