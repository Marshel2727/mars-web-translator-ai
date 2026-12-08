import React from 'react';
import { Orbit } from 'lucide-react';

/**
 * Page header displaying the Mars Translator branding and subtitle.
 */
export const OptionsHeader: React.FC = () => {
  return (
    <header className="mb-7 flex items-center gap-3.5">
      <span
        className="inline-flex h-[42px] w-[42px] shrink-0 items-center justify-center rounded-xl border border-violet-400/35 bg-violet-500/16 text-violet-300 shadow-[0_0_18px_rgba(139,92,246,0.25)]"
        aria-hidden="true"
      >
        <Orbit className="h-5 w-5" />
      </span>
      <div>
        <h1 className="text-[22px] leading-[1.3] font-bold text-violet-100">
          Mars Translator — Pengaturan
        </h1>
        <p className="mt-[3px] text-[13px] text-[#a4a2bc]">
          Konfigurasikan koneksi server, model, performa, dan cache terjemahan
        </p>
      </div>
    </header>
  );
};
