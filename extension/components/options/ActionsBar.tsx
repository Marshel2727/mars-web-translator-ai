import React from 'react';
import { Loader2, RotateCcw, Save } from 'lucide-react';

interface ActionsBarProps {
  hasUnsavedChanges: boolean;
  isSaving: boolean;
  onSave: () => void;
  onReset: () => void;
}

/**
 * Sticky bottom action bar displaying unsaved state, Save button, and Reset Defaults button.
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
      className={`sticky bottom-4 z-50 mt-3 rounded-[14px] border bg-[#120d26]/90 px-4 py-3 backdrop-blur-md transition-[border-color,box-shadow] duration-250 ${
        hasUnsavedChanges
          ? 'border-amber-500/42 shadow-[0_12px_32px_rgba(0,0,0,0.5),0_0_0_1px_rgba(245,158,11,0.14)]'
          : 'border-white/12 shadow-[0_12px_30px_rgba(0,0,0,0.45)]'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        {hasUnsavedChanges && (
          <span
            id="unsavedBadge"
            className="inline-flex items-center gap-[7px] rounded-full border border-amber-500/32 bg-amber-500/14 px-2.5 py-[5px] text-xs font-semibold text-amber-300"
          >
            <span
              className="h-[7px] w-[7px] rounded-full bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.75)]"
              aria-hidden="true"
            />
            <span>Perubahan belum disimpan</span>
          </span>
        )}

        <div className="flex w-full flex-1 flex-col justify-end gap-2.5 sm:w-auto sm:flex-row">
          <button
            type="button"
            id="saveBtn"
            disabled={isSaving}
            onClick={onSave}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] bg-[linear-gradient(135deg,#7c3aed,#6366f1)] px-[18px] py-[11px] text-[13px] font-semibold text-white shadow-[0_4px_15px_rgba(99,102,241,0.32)] transition-all duration-250 hover:not-disabled:-translate-y-px hover:not-disabled:shadow-[0_6px_20px_rgba(99,102,241,0.45)] active:not-disabled:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-65"
          >
            {isSaving ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Save className="h-4 w-4" aria-hidden="true" />
            )}
            <span>Simpan Pengaturan</span>
          </button>

          <button
            type="button"
            id="resetBtn"
            disabled={isSaving}
            onClick={onReset}
            className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-white/14 bg-white/8 px-[18px] py-[11px] text-[13px] font-semibold text-[#e2e0ef] transition-all duration-250 hover:not-disabled:-translate-y-px hover:not-disabled:bg-white/13 active:not-disabled:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-65"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Reset ke Default</span>
          </button>
        </div>
      </div>
    </div>
  );
};
