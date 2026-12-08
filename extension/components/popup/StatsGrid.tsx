interface StatsGridProps {
  localCacheCount: string;
  serverCacheCount: string;
}

/**
 * Displays local browser cache and remote FastAPI server cache entry counts.
 */
export function StatsGrid({ localCacheCount, serverCacheCount }: StatsGridProps) {
  return (
    <div className="mb-[14px]">
      <h3 className="mb-[8px] text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8f8ca6]">
        Statistik
      </h3>

      <div className="grid grid-cols-2 gap-[8px]">
        <div className="flex flex-col items-center rounded-[10px] border border-white/7 bg-white/[0.035] px-[10px] py-[12px] transition-colors hover:border-violet-500/32">
          <span id="cacheCount" className="text-[20px] font-bold leading-[1.2] text-[#c4b5fd]">
            {localCacheCount}
          </span>
          <span className="mt-[3px] text-[11px] text-[#8f8ca6]">Cache Browser</span>
        </div>

        <div className="flex flex-col items-center rounded-[10px] border border-white/7 bg-white/[0.035] px-[10px] py-[12px] transition-colors hover:border-violet-500/32">
          <span
            id="serverCacheCount"
            className="text-[20px] font-bold leading-[1.2] text-[#c4b5fd]"
          >
            {serverCacheCount}
          </span>
          <span className="mt-[3px] text-[11px] text-[#8f8ca6]">Cache Server</span>
        </div>
      </div>
    </div>
  );
}
