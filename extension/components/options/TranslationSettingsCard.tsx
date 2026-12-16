import React, { useEffect, useState } from 'react';
import { Globe, Plus, X } from 'lucide-react';
import { parseDisabledHosts } from '~/utils/settings';

interface TranslationSettingsCardProps {
  maxBatchSizeInput: string;
  selectedModel: string;
  models: string[];
  modelsLoading: boolean;
  modelsError: string | null;
  autoTranslate: boolean;
  disabledHosts: string[];
  onMaxBatchSizeChange: (value: string) => void;
  onSelectedModelChange: (value: string) => void;
  onAutoTranslateChange: (checked: boolean) => void;
  onDisabledHostsChange: (hosts: string[]) => void;
}

/**
 * Translation behavior card: active Ollama model, batch size, auto-translate toggle,
 * and excluded hosts management (chip list + bulk text mode).
 */
export const TranslationSettingsCard: React.FC<TranslationSettingsCardProps> = ({
  maxBatchSizeInput,
  selectedModel,
  models,
  modelsLoading,
  modelsError,
  autoTranslate,
  disabledHosts,
  onMaxBatchSizeChange,
  onSelectedModelChange,
  onAutoTranslateChange,
  onDisabledHostsChange,
}) => {
  const [hostDraft, setHostDraft] = useState('');
  const [isBulkEdit, setIsBulkEdit] = useState(false);
  const [bulkText, setBulkText] = useState('');

  useEffect(() => {
    if (!isBulkEdit) return;
    const normalizedBulk = parseDisabledHosts(bulkText);
    const sameHosts =
      normalizedBulk.length === disabledHosts.length &&
      normalizedBulk.every((host, idx) => host === disabledHosts[idx]);
    if (!sameHosts) {
      setBulkText(disabledHosts.join('\n'));
    }
  }, [disabledHosts, isBulkEdit]);

  const handleAddHosts = () => {
    const entries = parseDisabledHosts(hostDraft);
    if (entries.length === 0) return;

    const merged = parseDisabledHosts([...disabledHosts, ...entries]);
    setHostDraft('');
    if (merged.length !== disabledHosts.length) {
      onDisabledHostsChange(merged);
      if (isBulkEdit) {
        setBulkText(merged.join('\n'));
      }
    }
  };

  const handleRemoveHost = (hostToRemove: string) => {
    onDisabledHostsChange(disabledHosts.filter((host) => host !== hostToRemove));
  };

  const handleToggleBulkEdit = () => {
    if (!isBulkEdit) {
      setBulkText(disabledHosts.join('\n'));
      setIsBulkEdit(true);
    } else {
      onDisabledHostsChange(parseDisabledHosts(bulkText));
      setIsBulkEdit(false);
    }
  };

  const handleBulkTextBlur = () => {
    const normalized = parseDisabledHosts(bulkText);
    setBulkText(normalized.join('\n'));
    onDisabledHostsChange(normalized);
  };

  return (
    <section className="mb-4 rounded-2xl border border-white/[0.07] bg-white/[0.035] p-5 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="mb-4 flex items-center gap-2.5">
        <span
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
          aria-hidden="true"
        >
          <Globe className="h-4 w-4" />
        </span>
        <h2 className="text-[14.5px] font-semibold text-violet-200">Terjemahan</h2>
      </div>

      <div className="mb-4 grid grid-cols-1 gap-3.5 sm:grid-cols-[1fr_120px]">
        <div>
          <label htmlFor="modelSelect" className="mb-1.5 block text-[12.5px] font-medium text-[#c9c7de]">
            Model Ollama
          </label>
          <select
            id="modelSelect"
            value={selectedModel}
            onChange={(e) => onSelectedModelChange(e.target.value)}
            className="w-full cursor-pointer rounded-[9px] border border-white/12 bg-black/34 px-3 py-2 text-[13px] font-semibold text-violet-300 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          >
            {modelsLoading ? (
              <option value="" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
                Memuat model...
              </option>
            ) : modelsError ? (
              <option value="" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
                {modelsError}
              </option>
            ) : models.length === 0 ? (
              <option value="" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
                Tidak ada model
              </option>
            ) : (
              models.map((model) => (
                <option key={model} value={model} className="bg-[#1a1035] font-normal text-[#e2e0ef]">
                  {model}
                </option>
              ))
            )}
          </select>
        </div>

        <div>
          <label htmlFor="maxBatchSize" className="mb-1.5 block text-[12.5px] font-medium text-[#c9c7de]">
            Batch (1–20)
          </label>
          <input
            type="number"
            id="maxBatchSize"
            min={1}
            max={20}
            value={maxBatchSizeInput}
            onChange={(e) => onMaxBatchSizeChange(e.target.value)}
            placeholder="20"
            className="w-full rounded-[9px] border border-white/12 bg-black/34 px-3 py-2 text-[13px] text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          />
        </div>
      </div>

      <div className="mb-4 flex items-center justify-between gap-3 rounded-[10px] border border-white/[0.06] bg-black/20 px-3.5 py-2.5">
        <label htmlFor="autoTranslate" className="cursor-pointer text-[13px] font-medium text-[#d6d4ea]">
          Auto-Translate saat halaman dimuat
        </label>
        <label className="relative h-6 w-11 shrink-0 cursor-pointer">
          <input
            type="checkbox"
            id="autoTranslate"
            checked={autoTranslate}
            onChange={(e) => onAutoTranslateChange(e.target.checked)}
            className="peer sr-only"
          />
          <span className="absolute inset-0 rounded-full bg-white/14 transition-colors duration-300 peer-checked:bg-[linear-gradient(135deg,#7c3aed,#6366f1)] peer-focus-visible:ring-2 peer-focus-visible:ring-violet-400" />
          <span className="absolute top-[3px] left-[3px] h-[18px] w-[18px] rounded-full bg-white transition-transform duration-300 peer-checked:translate-x-5" />
        </label>
      </div>

      <div>
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <label htmlFor="addHostInput" className="block text-[12.5px] font-medium text-[#c9c7de]">
            Situs Dikecualikan
          </label>
          <button
            type="button"
            onClick={handleToggleBulkEdit}
            className="cursor-pointer rounded-md px-2 py-0.5 text-[11px] font-medium text-violet-300 transition-colors hover:bg-violet-500/15 hover:text-violet-200"
          >
            {isBulkEdit ? 'Mode Chip' : 'Edit Teks'}
          </button>
        </div>

        <div className="flex flex-col items-stretch gap-2 sm:flex-row">
          <input
            type="text"
            id="addHostInput"
            value={hostDraft}
            onChange={(e) => setHostDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                handleAddHosts();
              }
            }}
            placeholder="github.com (tekan Enter, termasuk subdomain)"
            aria-label="Tambah domain yang dikecualikan"
            className="flex-1 rounded-[9px] border border-white/12 bg-black/34 px-3 py-2 text-[13px] text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          />
          <button
            type="button"
            id="addHostBtn"
            onClick={handleAddHosts}
            className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[10px] border border-white/12 bg-white/[0.07] px-3.5 py-2 text-[12.5px] font-semibold whitespace-nowrap text-[#e2e0ef] transition-all duration-200 hover:bg-white/12 active:scale-[0.98]"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Tambah</span>
          </button>
        </div>

        {isBulkEdit ? (
          <textarea
            id="disabledHosts"
            rows={4}
            value={bulkText}
            onChange={(e) => {
              setBulkText(e.target.value);
              onDisabledHostsChange(parseDisabledHosts(e.target.value));
            }}
            onBlur={handleBulkTextBlur}
            placeholder="Satu domain per baris atau dipisahkan koma"
            className="mt-2.5 w-full resize-y rounded-[9px] border border-white/12 bg-black/34 px-3 py-2 text-[13px] leading-normal text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          />
        ) : (
          <>
            {disabledHosts.length > 0 && (
              <div
                id="disabledHostsChips"
                aria-live="polite"
                className="mt-2.5 flex flex-wrap items-center gap-1.5 rounded-[10px] border border-white/8 bg-black/22 px-2.5 py-2"
              >
                {disabledHosts.map((host) => (
                  <span
                    key={host}
                    className="inline-flex items-center gap-1.5 rounded-full border border-violet-400/35 bg-violet-500/20 py-0.5 pr-1.5 pl-2.5 text-[11.5px] font-medium text-violet-100"
                  >
                    <span>{host}</span>
                    <button
                      type="button"
                      onClick={() => handleRemoveHost(host)}
                      aria-label={`Hapus ${host}`}
                      title={`Hapus ${host}`}
                      className="inline-flex h-4 w-4 cursor-pointer items-center justify-center rounded-full bg-white/10 text-[#e2e0ef] transition-colors duration-150 hover:bg-red-500/38 hover:text-white"
                    >
                      <X className="h-2.5 w-2.5" aria-hidden="true" />
                    </button>
                  </span>
                ))}
              </div>
            )}
            <textarea
              id="disabledHosts"
              className="sr-only"
              rows={4}
              value={disabledHosts.join('\n')}
              readOnly
              aria-hidden="true"
              tabIndex={-1}
            />
          </>
        )}
      </div>
    </section>
  );
};
