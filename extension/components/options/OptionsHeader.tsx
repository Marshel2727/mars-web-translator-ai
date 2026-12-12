import React from 'react';
import { Orbit } from 'lucide-react';

/**
 * Clean, compact header for the Options page.
 */
export const OptionsHeader: React.FC = () => {
  return (
    <header className="mb-5 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <span
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-violet-400/35 bg-violet-500/16 text-violet-300 shadow-[0_0_16px_rgba(139,92,246,0.22)]"
          aria-hidden="true"
        >
          <Orbit className="h-[18px] w-[18px]" />
        </span>
        <div className="flex items-baseline gap-2.5">
          <h1 className="text-[20px] leading-tight font-bold text-violet-100">Pengaturan</h1>
          <span className="text-[12px] font-medium text-[#8b89a6]">Mars Translator</span>
        </div>
      </div>
    </header>
  );
};
