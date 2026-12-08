import { Orbit } from 'lucide-react';

interface HeaderProps {
  autoTranslate: boolean;
  disabled?: boolean;
  onToggleAutoTranslate: (enabled: boolean) => void;
}

/**
 * Popup header displaying the Mars Translator branding, version badge, and auto-translate switch.
 */
export function Header({ autoTranslate, disabled = false, onToggleAutoTranslate }: HeaderProps) {
  return (
    <header className="mb-[14px] flex items-center justify-between gap-[10px]">
      <div className="flex min-w-0 items-center gap-[9px]">
        <span
          className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-[8px] border border-violet-500/30 bg-violet-500/12 text-violet-300 shadow-[0_0_12px_rgba(139,92,246,0.18)]"
          aria-hidden="true"
        >
          <Orbit className="h-[18px] w-[18px]" strokeWidth={2} />
        </span>

        <div className="flex min-w-0 items-center gap-[7px]">
          <h1 className="whitespace-nowrap text-[16px] font-bold tracking-[-0.01em] text-[#f3f1ff]">
            Mars Translator
          </h1>
          <span className="shrink-0 rounded-full border border-violet-500/25 bg-violet-500/14 px-[7px] py-[2px] text-[10px] font-semibold text-[#b8a8ff]">
            v1.2
          </span>
        </div>
      </div>

      <label
        htmlFor="autoTranslateToggle"
        title="Aktifkan atau jeda terjemahan otomatis"
        className="inline-flex shrink-0 cursor-pointer select-none items-center gap-[7px] rounded-full border border-white/8 bg-white/4 py-[4px] pl-[10px] pr-[8px] transition-colors hover:border-violet-500/35 hover:bg-white/7"
      >
        <span className="text-[11px] font-semibold text-[#b7b5cb]">Otomatis</span>
        <span className="relative inline-block h-[17px] w-[30px]">
          <input
            id="autoTranslateToggle"
            type="checkbox"
            checked={autoTranslate}
            disabled={disabled}
            onChange={(e) => onToggleAutoTranslate(e.target.checked)}
            className="peer sr-only"
          />
          <span className="absolute inset-0 rounded-full bg-slate-400/28 transition-colors peer-checked:bg-[#7c3aed] peer-disabled:opacity-60" />
          <span className="absolute left-[2px] top-[2px] h-[13px] w-[13px] rounded-full bg-slate-50 shadow-[0_1px_3px_rgba(0,0,0,0.35)] transition-transform peer-checked:translate-x-[13px]" />
        </span>
      </label>
    </header>
  );
}
