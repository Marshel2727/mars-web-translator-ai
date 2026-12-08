import React from 'react';
import { SlidersHorizontal, Zap } from 'lucide-react';
import { PRESETS, detectMatchingPreset } from '~/utils/settings';
import type { PresetKey } from '~/utils/types';
import { NUM_PREDICT_MAX, NUM_PREDICT_MIN } from './helpers.ts';

interface InferenceParamsCardProps {
  numCtx: number;
  numPredict: number;
  temperature: number;
  topP: number;
  keepAlive: string;
  onNumCtxChange: (value: number) => void;
  onNumPredictChange: (value: number) => void;
  onTemperatureChange: (value: number) => void;
  onTopPChange: (value: number) => void;
  onKeepAliveChange: (value: string) => void;
  onApplyPreset: (presetKey: PresetKey) => void;
}

const PRESET_ORDER: PresetKey[] = ['subtitle', 'balanced', 'quality'];

const RANGE_CLASS =
  'h-1 flex-1 cursor-pointer appearance-none rounded bg-white/14 outline-none [&::-webkit-slider-thumb]:h-[18px] [&::-webkit-slider-thumb]:w-[18px] [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-[linear-gradient(135deg,#7c3aed,#6366f1)] [&::-webkit-slider-thumb]:shadow-[0_2px_8px_rgba(99,102,241,0.5)] [&::-webkit-slider-thumb]:transition-transform [&::-webkit-slider-thumb]:duration-150 [&::-webkit-slider-thumb:hover]:scale-115';

/**
 * Ollama inference parameter sliders/selects and quick-pick preset selector.
 */
export const InferenceParamsCard: React.FC<InferenceParamsCardProps> = ({
  numCtx,
  numPredict,
  temperature,
  topP,
  keepAlive,
  onNumCtxChange,
  onNumPredictChange,
  onTemperatureChange,
  onTopPChange,
  onKeepAliveChange,
  onApplyPreset,
}) => {
  const activePreset = detectMatchingPreset({
    numCtx,
    numPredict,
    temperature,
    topP,
    keepAlive,
  });

  return (
    <section className="mb-5 rounded-2xl border border-white/8 bg-white/[0.04] p-6 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="mb-[18px] flex items-center gap-2.5">
        <span
          className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
          aria-hidden="true"
        >
          <SlidersHorizontal className="h-[18px] w-[18px]" />
        </span>
        <h2 className="text-[15px] font-semibold text-violet-200">Parameter Model AI</h2>
      </div>

      <p className="mb-5 text-[13px] leading-relaxed text-[#a6a4be]">
        Atur parameter inferensi Ollama untuk menyesuaikan antara{' '}
        <strong className="text-[#e2e0ef]">kecepatan</strong> dan{' '}
        <strong className="text-[#e2e0ef]">kualitas</strong> terjemahan. Untuk subtitle video atau
        teks pendek, kecilkan{' '}
        <code className="rounded bg-violet-500/18 px-1.5 py-[1px] text-[11.5px] text-violet-300">
          num_ctx
        </code>{' '}
        dan{' '}
        <code className="rounded bg-violet-500/18 px-1.5 py-[1px] text-[11.5px] text-violet-300">
          num_predict
        </code>{' '}
        agar jauh lebih cepat.
      </p>

      <div className="grid grid-cols-1 gap-x-5 gap-y-[18px] sm:grid-cols-2">
        {/* num_ctx */}
        <div>
          <label htmlFor="numCtx" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
            Context Window{' '}
            <code className="ml-1 rounded bg-violet-500/18 px-1.5 py-[1px] text-[11px] text-violet-300">
              num_ctx
            </code>
          </label>
          <select
            id="numCtx"
            value={String(numCtx)}
            onChange={(e) => onNumCtxChange(parseInt(e.target.value, 10))}
            className="w-full cursor-pointer rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] font-semibold text-violet-300 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          >
            <option value="512" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              512 — Sangat cepat (subtitle pendek)
            </option>
            <option value="1024" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              1024 — Cepat (teks pendek)
            </option>
            <option value="2048" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              2048 — Subtitle &amp; batch ringan
            </option>
            <option value="4096" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              4096 — Seimbang (rekomendasi GPU 8 GB)
            </option>
            <option value="8192" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              8192 — Dokumen panjang
            </option>
            <option value="16384" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              16384 — Sangat panjang
            </option>
            <option value="32768" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              32768 — Maksimal
            </option>
          </select>
          <span
            id="numCtxBadge"
            className="mt-1.5 inline-block rounded-full border border-violet-400/35 bg-violet-500/20 px-2.5 py-0.5 text-[11px] font-semibold text-violet-300"
          >
            {numCtx} token
          </span>
          <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
            Jumlah token konteks yang diproses model. 4096 token ideal untuk GPU 8 GB VRAM.
          </span>
        </div>

        {/* num_predict */}
        <div>
          <label htmlFor="numPredict" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
            Max Output Token{' '}
            <code className="ml-1 rounded bg-violet-500/18 px-1.5 py-[1px] text-[11px] text-violet-300">
              num_predict
            </code>
          </label>
          <div className="flex items-center gap-3">
            <input
              type="range"
              id="numPredict"
              min={NUM_PREDICT_MIN}
              max={NUM_PREDICT_MAX}
              step={64}
              value={numPredict}
              onChange={(e) => onNumPredictChange(parseInt(e.target.value, 10))}
              className={RANGE_CLASS}
            />
            <span
              id="numPredictValue"
              className="min-w-10 text-right text-[13px] font-bold text-violet-300 tabular-nums"
            >
              {numPredict}
            </span>
          </div>
          <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
            Batas output seluruh batch (hingga 20 item). Gunakan 512 untuk subtitle atau 1024–2048
            untuk halaman web agar batch tidak terpotong.
          </span>
        </div>

        {/* temperature */}
        <div>
          <label htmlFor="temperature" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
            Temperature{' '}
            <code className="ml-1 rounded bg-violet-500/18 px-1.5 py-[1px] text-[11px] text-violet-300">
              temperature
            </code>
          </label>
          <div className="flex items-center gap-3">
            <input
              type="range"
              id="temperature"
              min={0.0}
              max={1.0}
              step={0.05}
              value={temperature}
              onChange={(e) => onTemperatureChange(parseFloat(e.target.value))}
              className={RANGE_CLASS}
            />
            <span
              id="temperatureValue"
              className="min-w-10 text-right text-[13px] font-bold text-violet-300 tabular-nums"
            >
              {temperature.toFixed(2)}
            </span>
          </div>
          <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
            Kreativitas model. 0.0–0.1 konsisten dan direkomendasikan untuk terjemahan teknis.
          </span>
        </div>

        {/* top_p */}
        <div>
          <label htmlFor="topP" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
            Top P{' '}
            <code className="ml-1 rounded bg-violet-500/18 px-1.5 py-[1px] text-[11px] text-violet-300">
              top_p
            </code>
          </label>
          <div className="flex items-center gap-3">
            <input
              type="range"
              id="topP"
              min={0.1}
              max={1.0}
              step={0.05}
              value={topP}
              onChange={(e) => onTopPChange(parseFloat(e.target.value))}
              className={RANGE_CLASS}
            />
            <span
              id="topPValue"
              className="min-w-10 text-right text-[13px] font-bold text-violet-300 tabular-nums"
            >
              {topP.toFixed(2)}
            </span>
          </div>
          <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
            Nucleus sampling. Nilai lebih rendah = output lebih terfokus.
          </span>
        </div>

        {/* keep_alive */}
        <div>
          <label htmlFor="keepAlive" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
            VRAM Retention{' '}
            <code className="ml-1 rounded bg-violet-500/18 px-1.5 py-[1px] text-[11px] text-violet-300">
              keep_alive
            </code>
          </label>
          <select
            id="keepAlive"
            value={keepAlive}
            onChange={(e) => onKeepAliveChange(e.target.value)}
            className="w-full cursor-pointer rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] font-semibold text-violet-300 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          >
            <option value="0m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              0m — Langsung bebaskan VRAM setelah selesai
            </option>
            <option value="5m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              5m — Simpan 5 menit
            </option>
            <option value="15m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              15m — Simpan 15 menit
            </option>
            <option value="30m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              30m — Simpan 30 menit (default)
            </option>
            <option value="1h" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              1h — Simpan 1 jam
            </option>
            <option value="2h" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              2h — Simpan 2 jam
            </option>
          </select>
          <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
            Berapa lama model tetap di VRAM setelah digunakan. Lebih lama = request berikutnya
            lebih cepat.
          </span>
        </div>
      </div>

      {/* Quick Presets */}
      <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-white/8 pt-[18px]">
        <span className="mr-0.5 inline-flex items-center gap-1.5 text-xs font-semibold text-[#a4a2bc]">
          <Zap className="h-4 w-4 text-violet-300" aria-hidden="true" />
          <span>Quick Preset:</span>
        </span>

        {PRESET_ORDER.map((presetKey) => {
          const preset = PRESETS[presetKey];
          const isActive = activePreset === presetKey;
          return (
            <button
              key={presetKey}
              type="button"
              data-preset={presetKey}
              onClick={() => onApplyPreset(presetKey)}
              className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-all duration-200 ${
                isActive
                  ? 'border-violet-400/65 bg-violet-500/30 text-violet-100 shadow-[0_0_0_1px_rgba(167,139,250,0.2)]'
                  : 'border-white/12 bg-white/6 text-[#c2c0d6] hover:-translate-y-px hover:border-violet-400/45 hover:bg-violet-500/22 hover:text-violet-100'
              }`}
            >
              {preset.label}
            </button>
          );
        })}
      </div>
    </section>
  );
};
