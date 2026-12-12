import React from 'react';
import { Loader2, RotateCcw, Save } from 'lucide-react';

interface ActionsBarProps {
  hasUnsavedChanges: boolean;
  isSaving: boolean;
  onSave: () => void;
  onReset: () => void;
}

/**
 * Compact sticky bottom action bar with unsaved indicator, Reset, and Save buttons.
 */
export const ActionsBar: React.FC<ActionsBarProps> = ({
  hasUnsavedChanges,
  isSaving,
  onSave,
  onReset,
}) => {
  return (
    <div
      id="actionsBar"
      className={`sticky bottom-4 z-50 mt-2 rounded-[14px] border bg-[#120d26]/92 px-4 py-2.5 backdrop-blur-md transition-[border-color,box-shadow] duration-250 ${
        hasUnsavedChanges
          ? 'border-amber-500/42 shadow-[0_12px_32px_rgba(0,0,0,0.5),0_0_0_1px_rgba(245,158,11,0.14)]'
          : 'border-white/10 shadow-[0_12px_30px_rgba(0,0,0,0.45)]'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        {hasUnsavedChanges ? (
          <span
            id="unsavedBadge"
            className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/32 bg-amber-500/14 px-2.5 py-1 text-[11.5px] font-semibold text-amber-300"
          >
            <span
              className="h-1.5 w-1.5 rounded-full bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.75)]"
              aria-hidden="true"
            />
            <span>Belum disimpan</span>
          </span>
        ) : (
          <span className="hidden text-[12px] text-[#7f7d99] sm:inline">Semua tersimpan</span>
        )}

        <div className="flex flex-1 justify-end gap-2 sm:flex-initial">
          <button
            type="button"
            id="resetBtn"
            disabled={isSaving}
            onClick={onReset}
            className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-[10px] border border-white/12 bg-white/[0.07] px-3.5 py-2 text-[12.5px] font-semibold text-[#e2e0ef] transition-all duration-200 hover:not-disabled:bg-white/12 active:not-disabled:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-65"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Reset</span>
          </button>

          <button
            type="button"
            id="saveBtn"
            disabled={isSaving}
            onClick={onSave}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-[10px] bg-[linear-gradient(135deg,#7c3aed,#6366f1)] px-5 py-2 text-[12.5px] font-semibold text-white shadow-[0_4px_15px_rgba(99,102,241,0.32)] transition-all duration-200 hover:not-disabled:-translate-y-px hover:not-disabled:shadow-[0_6px_20px_rgba(99,102,241,0.45)] active:not-disabled:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-65 sm:flex-initial"
          >
            {isSaving ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>Simpan</span>
          </button>
        </div>
      </div>
    </div>
  );
};
