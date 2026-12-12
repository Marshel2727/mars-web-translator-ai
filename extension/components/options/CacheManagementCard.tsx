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
    <section className="mb-4 rounded-2xl border border-white/[0.07] bg-white/[0.035] p-5 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2.5">
          <span
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
            aria-hidden="true"
          >
            <Database className="h-4 w-4" />
          </span>
          <h2 className="text-[14.5px] font-semibold text-violet-200">Cache</h2>
        </div>

        <div className="flex flex-col gap-2 sm:flex-row">
          <button
            type="button"
            id="clearBrowserCacheBtn"
            onClick={onClearBrowserCache}
            className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-[10px] border border-amber-500/24 bg-amber-500/10 px-3.5 py-2 text-[12.5px] font-semibold text-amber-300 transition-all duration-200 hover:bg-amber-500/20 active:scale-[0.98]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Hapus Cache Browser</span>
          </button>

          <button
            type="button"
            id="clearServerCacheBtn"
            onClick={onClearServerCache}
            className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-[10px] border border-amber-500/24 bg-amber-500/10 px-3.5 py-2 text-[12.5px] font-semibold text-amber-300 transition-all duration-200 hover:bg-amber-500/20 active:scale-[0.98]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Hapus Cache Server</span>
          </button>
        </div>
      </div>
    </section>
  );
};
