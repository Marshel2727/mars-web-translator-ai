import React, { useState } from 'react';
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
 * Translation behavior card: batch size, active Ollama model, auto-translate toggle,
 * and excluded hosts management (chip list + normalized textarea sync).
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

  const handleAddHosts = () => {
    const entries = parseDisabledHosts(hostDraft);
    if (entries.length === 0) return;

    const merged = parseDisabledHosts([...disabledHosts, ...entries]);
    setHostDraft('');
    if (merged.length !== disabledHosts.length) {
      onDisabledHostsChange(merged);
    }
  };

  const handleRemoveHost = (hostToRemove: string) => {
    const nextHosts = disabledHosts.filter((host) => host !== hostToRemove);
    onDisabledHostsChange(nextHosts);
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
    <section className="mb-5 rounded-2xl border border-white/8 bg-white/[0.04] p-6 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="mb-[18px] flex items-center gap-2.5">
        <span
          className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
          aria-hidden="true"
        >
          <Globe className="h-[18px] w-[18px]" />
        </span>
        <h2 className="text-[15px] font-semibold text-violet-200">Terjemahan</h2>
      </div>

      <div className="mb-[18px]">
        <label htmlFor="maxBatchSize" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
          Ukuran Batch Maksimal
        </label>
        <input
          type="number"
          id="maxBatchSize"
          min={1}
          max={20}
          value={maxBatchSizeInput}
          onChange={(e) => onMaxBatchSizeChange(e.target.value)}
          placeholder="20"
          className="w-full rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
        />
        <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
          Jumlah teks yang dikirim sekaligus ke server per request.
        </span>
      </div>

      <div className="mb-[18px]">
        <label htmlFor="modelSelect" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
          Model Ollama Aktif
        </label>
        <select
          id="modelSelect"
          value={selectedModel}
          onChange={(e) => onSelectedModelChange(e.target.value)}
          className="w-full cursor-pointer rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] font-semibold text-violet-300 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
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
              Tidak ada model tersedia
            </option>
          ) : (
            models.map((model) => (
              <option key={model} value={model} className="bg-[#1a1035] font-normal text-[#e2e0ef]">
                {model}
              </option>
            ))
          )}
        </select>
        <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
          Model yang digunakan untuk menerjemahkan.
        </span>
      </div>

      <div className="mb-[18px] flex items-center justify-between gap-3">
        <div className="flex-1">
          <label htmlFor="autoTranslate" className="mb-[3px] block text-[13px] font-medium text-[#c9c7de]">
            Auto-Translate saat halaman dimuat
          </label>
          <span className="block text-xs leading-normal text-[#9492ab]">
            Terjemahkan halaman secara otomatis tanpa klik tombol.
          </span>
        </div>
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
        <div className="mb-[7px] flex items-center justify-between gap-2">
          <label htmlFor="addHostInput" className="block text-[13px] font-medium text-[#c9c7de]">
            Situs yang Dikecualikan (Auto-Translate Dijeda)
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
            placeholder="Tambah domain, mis. github.com atau mail.google.com"
            aria-label="Tambah domain yang dikecualikan"
            className="flex-1 rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          />
          <button
            type="button"
            id="addHostBtn"
            onClick={handleAddHosts}
            className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-white/14 bg-white/8 px-3.5 py-2.5 text-[13px] font-semibold whitespace-nowrap text-[#e2e0ef] transition-all duration-250 hover:-translate-y-px hover:bg-white/13 active:scale-[0.98]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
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
            className="mt-2.5 w-full resize-y rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] leading-normal text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          />
        ) : (
          <>
            <div
              id="disabledHostsChips"
              aria-live="polite"
              className="mt-2.5 flex min-h-9 flex-wrap items-center gap-2 rounded-[10px] border border-white/8 bg-black/22 px-2.5 py-2"
            >
              {disabledHosts.length === 0 ? (
                <span className="text-xs text-[#9492ab]">Belum ada situs yang dikecualikan</span>
              ) : (
                disabledHosts.map((host) => (
                  <span
                    key={host}
                    className="inline-flex items-center gap-1.5 rounded-full border border-violet-400/35 bg-violet-500/20 py-1 pr-2 pl-[11px] text-xs font-medium text-violet-100"
                  >
                    <span>{host}</span>
                    <button
                      type="button"
                      onClick={() => handleRemoveHost(host)}
                      aria-label={`Hapus ${host}`}
                      title={`Hapus ${host}`}
                      className="inline-flex h-[18px] w-[18px] cursor-pointer items-center justify-center rounded-full bg-white/10 text-[#e2e0ef] transition-colors duration-150 hover:bg-red-500/38 hover:text-white"
                    >
                      <X className="h-3 w-3" aria-hidden="true" />
                    </button>
                  </span>
                ))
              )}
            </div>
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

        <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
          Tekan Enter atau klik Tambah untuk memasukkan domain. Subdomain ikut dijeda (mis.{' '}
          <code className="rounded bg-violet-500/18 px-1.5 py-[1px] text-[11.5px] text-violet-300">
            github.com
          </code>{' '}
          juga menjeda{' '}
          <code className="rounded bg-violet-500/18 px-1.5 py-[1px] text-[11.5px] text-violet-300">
            docs.github.com
          </code>
          ).
        </span>
      </div>
    </section>
  );
};
