import React from 'react';
import type { ToastState } from './helpers.ts';

interface ToastBannerProps {
  toast: ToastState | null;
}

/**
 * Floating feedback banner for save, reset, preset, token, and cache actions.
 */
export const ToastBanner: React.FC<ToastBannerProps> = ({ toast }) => {
  return (
    <div
      id="toast"
      role="status"
      aria-live="polite"
      className={`pointer-events-none fixed bottom-[84px] left-1/2 z-[120] -translate-x-1/2 rounded-[10px] px-6 py-3 text-[13px] font-medium whitespace-nowrap text-white shadow-[0_10px_24px_rgba(0,0,0,0.35)] backdrop-blur-[10px] transition-all duration-350 ${
        toast?.ok === false ? 'bg-red-600/88' : 'bg-violet-500/94'
      } ${toast ? 'translate-y-0 opacity-100' : 'translate-y-20 opacity-0'}`}
    >
      {toast?.message ?? ''}
    </div>
  );
};
