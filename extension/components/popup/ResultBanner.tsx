import type { ResultState } from './helpers';

interface ResultBannerProps {
  result: ResultState | null;
}

const TONE_CLASSES: Record<ResultState['tone'], string> = {
  info: 'border-white/8 text-[#d4d2e4]',
  success: 'border-emerald-500/30 text-emerald-100',
  error: 'border-red-500/35 text-red-200',
};

/**
 * Auto-hidden feedback banner displaying action outcomes and error messages.
 */
export function ResultBanner({ result }: ResultBannerProps) {
  if (!result) {
    return null;
  }

  return (
    <div id="resultSection" className="animate-mars-fade-in mb-[14px]">
      <h3 className="mb-[8px] text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8f8ca6]">
        Status
      </h3>
      <div
        id="result"
        className={`max-h-[160px] overflow-y-auto whitespace-pre-wrap break-words rounded-[10px] border bg-black/28 px-[12px] py-[10px] text-[12px] leading-[1.5] [scrollbar-color:rgba(139,92,246,0.35)_transparent] [scrollbar-width:thin] ${TONE_CLASSES[result.tone]}`}
      >
        {result.message}
      </div>
    </div>
  );
}
