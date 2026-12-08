import { Activity, Settings } from 'lucide-react';

interface CacheFooterProps {
  testingApi: boolean;
  onTestApi: () => void;
  onOpenOptions: () => void;
}

/**
 * Footer bar with Test API and Open Options actions.
 */
export function CacheFooter({ testingApi, onTestApi, onOpenOptions }: CacheFooterProps) {
  return (
    <footer className="flex items-center justify-between gap-[8px] border-t border-white/[0.06] pt-[8px]">
      <button
        id="testApiBtn"
        type="button"
        disabled={testingApi}
        onClick={onTestApi}
        title="Uji koneksi & terjemahan API lokal"
        className="inline-flex cursor-pointer items-center gap-[6px] rounded-full border border-white/8 bg-white/[0.04] px-[11px] py-[6px] text-[12px] font-semibold text-[#b4b1ca] transition-colors hover:enabled:border-violet-500/35 hover:enabled:bg-violet-500/14 hover:enabled:text-[#f3f1ff] disabled:pointer-events-none disabled:opacity-70"
      >
        <span className="inline-flex shrink-0 items-center justify-center" aria-hidden="true">
          <Activity className="h-[16px] w-[16px]" />
        </span>
        <span>{testingApi ? 'Tes API...' : 'Tes API'}</span>
      </button>

      <button
        id="openOptionsLink"
        type="button"
        onClick={onOpenOptions}
        className="inline-flex cursor-pointer items-center gap-[6px] rounded-full border border-white/8 bg-white/[0.04] px-[11px] py-[6px] text-[12px] font-semibold text-[#b4b1ca] transition-colors hover:border-violet-500/35 hover:bg-violet-500/14 hover:text-[#f3f1ff]"
      >
        <span className="inline-flex shrink-0 items-center justify-center" aria-hidden="true">
          <Settings className="h-[16px] w-[16px]" />
        </span>
        <span>Pengaturan</span>
      </button>
    </footer>
  );
}
