import React from 'react';
import { Database, Trash2 } from 'lucide-react';

interface CacheManagementCardProps {
  onClearBrowserCache: () => void;
  onClearServerCache: () => void;
}

/**
 * Local browser cache and server-side translation cache clearing actions.
 */
export const CacheManagementCard: React.FC<CacheManagementCardProps> = ({
  onClearBrowserCache,
  onClearServerCache,
}) => {
  return (
    <section className="mb-5 rounded-2xl border border-white/8 bg-white/[0.04] p-6 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="mb-[18px] flex items-center gap-2.5">
        <span
          className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
          aria-hidden="true"
        >
          <Database className="h-[18px] w-[18px]" />
        </span>
        <h2 className="text-[15px] font-semibold text-violet-200">Cache</h2>
      </div>

      <p className="mb-5 text-[13px] leading-relaxed text-[#a6a4be]">
        Cache browser menyimpan hasil terjemahan di perangkat ini agar halaman yang sama tidak perlu
        diterjemahkan ulang.
      </p>

      <div className="flex flex-col gap-2.5 sm:flex-row">
        <button
          type="button"
          id="clearBrowserCacheBtn"
          onClick={onClearBrowserCache}
          className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-amber-500/28 bg-amber-500/15 px-[18px] py-[11px] text-[13px] font-semibold text-amber-300 transition-all duration-250 hover:not-disabled:-translate-y-px hover:not-disabled:bg-amber-500/25 active:not-disabled:scale-[0.98]"
        >
          <Trash2 className="h-4 w-4" aria-hidden="true" />
          <span>Hapus Cache Browser</span>
        </button>

        <button
          type="button"
          id="clearServerCacheBtn"
          onClick={onClearServerCache}
          className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-amber-500/28 bg-amber-500/15 px-[18px] py-[11px] text-[13px] font-semibold text-amber-300 transition-all duration-250 hover:not-disabled:-translate-y-px hover:not-disabled:bg-amber-500/25 active:not-disabled:scale-[0.98]"
        >
          <Trash2 className="h-4 w-4" aria-hidden="true" />
          <span>Hapus Cache Server</span>
        </button>
      </div>
    </section>
  );
};
