import React from 'react';
import { SlidersHorizontal } from 'lucide-react';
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
  'h-1 w-full cursor-pointer appearance-none rounded bg-white/14 outline-none [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-[linear-gradient(135deg,#7c3aed,#6366f1)] [&::-webkit-slider-thumb]:shadow-[0_2px_8px_rgba(99,102,241,0.5)] [&::-webkit-slider-thumb]:transition-transform [&::-webkit-slider-thumb]:duration-150 [&::-webkit-slider-thumb:hover]:scale-115';

/**
 * Ollama inference parameter controls with inline segmented preset pills.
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
    <section className="mb-4 rounded-2xl border border-white/[0.07] bg-white/[0.035] p-5 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2.5">
          <span
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
            aria-hidden="true"
          >
            <SlidersHorizontal className="h-4 w-4" />
          </span>
          <h2 className="text-[14.5px] font-semibold text-violet-200">Parameter Model AI</h2>
        </div>

        <div className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-white/8 bg-black/25 p-1">
          {PRESET_ORDER.map((presetKey) => {
            const preset = PRESETS[presetKey];
            const isActive = activePreset === presetKey;
            return (
              <button
                key={presetKey}
                type="button"
                data-preset={presetKey}
                onClick={() => onApplyPreset(presetKey)}
                className={`cursor-pointer rounded-lg px-2.5 py-1 text-[11px] font-semibold transition-all duration-150 ${
                  isActive
                    ? 'bg-violet-500/35 text-violet-100 shadow-[0_0_0_1px_rgba(167,139,250,0.3)]'
                    : 'text-[#a8a6c0] hover:bg-white/6 hover:text-violet-100'
                }`}
              >
                {preset.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-x-5 gap-y-4 sm:grid-cols-2">
        {/* num_ctx */}
        <div>
          <label htmlFor="numCtx" className="mb-1.5 block text-[12.5px] font-medium text-[#c9c7de]">
            Context Window
          </label>
          <select
            id="numCtx"
            value={String(numCtx)}
            onChange={(e) => onNumCtxChange(parseInt(e.target.value, 10))}
            className="w-full cursor-pointer rounded-[9px] border border-white/12 bg-black/34 px-3 py-2 text-[13px] font-semibold text-violet-300 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          >
            <option value="512" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              512 — Sangat cepat
            </option>
            <option value="1024" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              1024 — Cepat
            </option>
            <option value="2048" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              2048 — Subtitle
            </option>
            <option value="4096" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              4096 — Seimbang
            </option>
            <option value="8192" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              8192 — Panjang
            </option>
            <option value="16384" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              16384 — Sangat panjang
            </option>
            <option value="32768" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              32768 — Maksimal
            </option>
          </select>
        </div>

        {/* keep_alive */}
        <div>
          <label htmlFor="keepAlive" className="mb-1.5 block text-[12.5px] font-medium text-[#c9c7de]">
            Simpan VRAM
          </label>
          <select
            id="keepAlive"
            value={keepAlive}
            onChange={(e) => onKeepAliveChange(e.target.value)}
            className="w-full cursor-pointer rounded-[9px] border border-white/12 bg-black/34 px-3 py-2 text-[13px] font-semibold text-violet-300 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          >
            <option value="0m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              0m — Langsung lepas
            </option>
            <option value="5m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              5m — 5 menit
            </option>
            <option value="15m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              15m — 15 menit
            </option>
            <option value="30m" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              30m — 30 menit
            </option>
            <option value="1h" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              1h — 1 jam
            </option>
            <option value="2h" className="bg-[#1a1035] font-normal text-[#e2e0ef]">
              2h — 2 jam
            </option>
          </select>
        </div>

        {/* num_predict */}
        <div className="sm:col-span-2">
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="numPredict" className="text-[12.5px] font-medium text-[#c9c7de]">
              Max Output Token
            </label>
            <span
              id="numPredictValue"
              className="text-[12.5px] font-bold text-violet-300 tabular-nums"
            >
              {numPredict}
            </span>
          </div>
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
        </div>

        {/* temperature */}
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="temperature" className="text-[12.5px] font-medium text-[#c9c7de]">
              Temperature
            </label>
            <span
              id="temperatureValue"
              className="text-[12.5px] font-bold text-violet-300 tabular-nums"
            >
              {temperature.toFixed(2)}
            </span>
          </div>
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
        </div>

        {/* top_p */}
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="topP" className="text-[12.5px] font-medium text-[#c9c7de]">
              Top P
            </label>
            <span
              id="topPValue"
              className="text-[12.5px] font-bold text-violet-300 tabular-nums"
            >
              {topP.toFixed(2)}
            </span>
          </div>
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
        </div>
      </div>
    </section>
  );
};
