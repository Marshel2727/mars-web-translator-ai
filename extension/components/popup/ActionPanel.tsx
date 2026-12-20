import { Captions, CaptionsOff, Languages, Pause, Play, RotateCcw, Undo2 } from 'lucide-react';

export type BusyAction =
  | 'translate'
  | 'restore'
  | 'checkSubtitle'
  | 'toggleSubtitle'
  | 'restoreSubtitle'
  | 'toggleSite'
  | null;

interface ActionPanelProps {
  busyAction: BusyAction;
  activeTabHost: string | null;
  isSitePaused: boolean;
  showSubtitleToggle?: boolean;
  subtitleEnabled?: boolean;
  showRestoreSubtitle: boolean;
  onTranslateVisible: () => void;
  onRestoreOriginal: () => void;
  onCheckSubtitle: () => void;
  onToggleSubtitleTab?: () => void;
  onToggleSite: () => void;
  onRestoreSubtitle: () => void;
}

/**
 * Primary and secondary translation/subtitle/site-pause action buttons.
 */
export function ActionPanel({
  busyAction,
  activeTabHost,
  isSitePaused,
  showSubtitleToggle = false,
  subtitleEnabled = false,
  showRestoreSubtitle,
  onTranslateVisible,
  onRestoreOriginal,
  onCheckSubtitle,
  onToggleSubtitleTab,
  onToggleSite,
  onRestoreSubtitle,
}: ActionPanelProps) {
  const siteVisible = Boolean(activeTabHost);
  const spanTwoCols = siteVisible && !showRestoreSubtitle;

  return (
    <div className="mb-[14px] flex flex-col gap-[8px]">
      <button
        id="translateVisibleBtn"
        type="button"
        disabled={busyAction === 'translate'}
        onClick={onTranslateVisible}
        className="flex w-full cursor-pointer items-center justify-center gap-[8px] rounded-[10px] border border-violet-400/35 bg-[linear-gradient(135deg,#7c3aed_0%,#5b54f0_100%)] px-[16px] py-[12px] text-[13px] font-semibold text-white shadow-[0_6px_18px_rgba(99,102,241,0.28)] transition-all hover:enabled:-translate-y-px hover:enabled:bg-[linear-gradient(135deg,#8b5cf6_0%,#6366f1_100%)] hover:enabled:shadow-[0_8px_22px_rgba(99,102,241,0.4)] active:enabled:scale-[0.985] disabled:pointer-events-none disabled:opacity-70"
      >
        <span className="inline-flex shrink-0 items-center justify-center" aria-hidden="true">
          <Languages className="h-[16px] w-[16px]" />
        </span>
        <span>
          {busyAction === 'translate' ? 'Terjemahkan Halaman...' : 'Terjemahkan Halaman'}
        </span>
      </button>

      {showSubtitleToggle && onToggleSubtitleTab && (
        <button
          id="toggleSubtitleTabBtn"
          type="button"
          disabled={busyAction === 'toggleSubtitle'}
          onClick={onToggleSubtitleTab}
          className={`flex w-full cursor-pointer items-center justify-center gap-[8px] rounded-[10px] border px-[14px] py-[10px] text-[12.5px] font-semibold transition-all active:enabled:scale-[0.985] disabled:pointer-events-none disabled:opacity-70 ${
            subtitleEnabled
              ? 'border-emerald-400/45 bg-emerald-500/18 text-emerald-100 shadow-[0_4px_14px_rgba(16,185,129,0.2)] hover:enabled:border-emerald-300/60 hover:enabled:bg-emerald-500/24'
              : 'border-violet-400/30 bg-violet-500/14 text-violet-100 hover:enabled:border-violet-400/50 hover:enabled:bg-violet-500/22'
          }`}
        >
          <span className="inline-flex shrink-0 items-center justify-center" aria-hidden="true">
            {subtitleEnabled ? (
              <CaptionsOff className="h-[16px] w-[16px] text-emerald-300" />
            ) : (
              <Captions className="h-[16px] w-[16px] text-violet-300" />
            )}
          </span>
          <span>
            {busyAction === 'toggleSubtitle'
              ? subtitleEnabled
                ? 'Mematikan Subtitle...'
                : 'Mengaktifkan Subtitle...'
              : subtitleEnabled
                ? 'Matikan Subtitle Tab Ini'
                : 'Aktifkan Subtitle Tab Ini'}
          </span>
        </button>
      )}

      <div className="grid grid-cols-2 gap-[8px]">
        <button
          id="restoreBtn"
          type="button"
          disabled={busyAction === 'restore'}
          onClick={onRestoreOriginal}
          className="group flex w-full cursor-pointer items-center justify-start gap-[8px] rounded-[10px] border border-white/8 bg-white/[0.04] px-[11px] py-[10px] text-[12px] font-semibold text-[#d6d3e8] transition-all hover:enabled:border-emerald-500/38 hover:enabled:bg-emerald-500/[0.11] hover:enabled:text-emerald-50 active:enabled:scale-[0.985] disabled:pointer-events-none disabled:opacity-70"
        >
          <span
            className="inline-flex shrink-0 items-center justify-center transition-colors group-hover:text-emerald-400"
            aria-hidden="true"
          >
            <RotateCcw className="h-[16px] w-[16px]" />
          </span>
          <span className="truncate">
            {busyAction === 'restore' ? 'Pulihkan Asli...' : 'Pulihkan Asli'}
          </span>
        </button>

        <button
          id="checkSubtitleBtn"
          type="button"
          disabled={busyAction === 'checkSubtitle'}
          onClick={onCheckSubtitle}
          className="group flex w-full cursor-pointer items-center justify-start gap-[8px] rounded-[10px] border border-white/8 bg-white/[0.04] px-[11px] py-[10px] text-[12px] font-semibold text-[#d6d3e8] transition-all hover:enabled:border-sky-400/38 hover:enabled:bg-sky-400/[0.11] hover:enabled:text-sky-50 active:enabled:scale-[0.985] disabled:pointer-events-none disabled:opacity-70"
        >
          <span
            className="inline-flex shrink-0 items-center justify-center transition-colors group-hover:text-sky-400"
            aria-hidden="true"
          >
            <Captions className="h-[16px] w-[16px]" />
          </span>
          <span className="truncate">
            {busyAction === 'checkSubtitle' ? 'Cek Subtitle...' : 'Cek Subtitle'}
          </span>
        </button>

        {siteVisible && (
          <button
            id="toggleSiteBtn"
            type="button"
            disabled={busyAction === 'toggleSite'}
            onClick={onToggleSite}
            title={
              isSitePaused
                ? `Aktifkan kembali di ${activeTabHost}`
                : `Jeda terjemahan di ${activeTabHost}`
            }
            className={`group flex w-full cursor-pointer items-center gap-[8px] rounded-[10px] border px-[11px] py-[10px] text-[12px] font-semibold transition-all active:enabled:scale-[0.985] disabled:cursor-not-allowed disabled:opacity-55 ${
              spanTwoCols ? 'col-span-2 justify-center' : 'justify-start'
            } ${
              isSitePaused
                ? 'border-violet-500/35 bg-violet-500/12 text-violet-100 hover:enabled:border-violet-400/50 hover:enabled:bg-violet-500/18'
                : 'border-white/8 bg-white/[0.04] text-[#d6d3e8] hover:enabled:border-amber-500/38 hover:enabled:bg-amber-500/[0.11] hover:enabled:text-amber-50'
            }`}
          >
            <span
              className={`inline-flex shrink-0 items-center justify-center transition-colors ${
                isSitePaused ? 'text-violet-400' : 'group-hover:text-amber-400'
              }`}
              aria-hidden="true"
            >
              {isSitePaused ? (
                <Play className="h-[16px] w-[16px]" />
              ) : (
                <Pause className="h-[16px] w-[16px]" />
              )}
            </span>
            <span className="truncate">
              {isSitePaused ? 'Aktifkan Situs' : 'Jeda Situs'}
            </span>
          </button>
        )}

        {showRestoreSubtitle && (
          <button
            id="restoreSubtitleBtn"
            type="button"
            disabled={busyAction === 'restoreSubtitle'}
            onClick={onRestoreSubtitle}
            className="group flex w-full cursor-pointer items-center justify-start gap-[8px] rounded-[10px] border border-white/8 bg-white/[0.04] px-[11px] py-[10px] text-[12px] font-semibold text-[#d6d3e8] transition-all hover:enabled:border-rose-500/38 hover:enabled:bg-rose-500/[0.11] hover:enabled:text-rose-50 active:enabled:scale-[0.985] disabled:pointer-events-none disabled:opacity-70"
          >
            <span
              className="inline-flex shrink-0 items-center justify-center transition-colors group-hover:text-rose-400"
              aria-hidden="true"
            >
              <Undo2 className="h-[16px] w-[16px]" />
            </span>
            <span className="truncate">
              {busyAction === 'restoreSubtitle' ? 'Pulihkan Subtitle...' : 'Pulihkan Subtitle'}
            </span>
          </button>
        )}
      </div>
    </div>
  );
}
