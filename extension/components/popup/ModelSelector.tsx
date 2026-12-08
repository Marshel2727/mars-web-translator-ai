import { ChevronDown } from 'lucide-react';

interface ModelSelectorProps {
  models: string[];
  activeModel: string;
  placeholder: string;
  disabled: boolean;
  onSelectModel: (model: string) => void;
}

/**
 * Ollama model dropdown selector with active model binding.
 */
export function ModelSelector({
  models,
  activeModel,
  placeholder,
  disabled,
  onSelectModel,
}: ModelSelectorProps) {
  return (
    <div className="mb-[14px]">
      <h3 className="mb-[8px] text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8f8ca6]">
        Model Ollama
      </h3>

      <div className="relative">
        <select
          id="modelSelect"
          value={models.length > 0 ? activeModel : ''}
          disabled={disabled || models.length === 0}
          onChange={(e) => {
            if (e.target.value) {
              onSelectModel(e.target.value);
            }
          }}
          className="w-full cursor-pointer appearance-none rounded-[10px] border border-violet-500/28 bg-white/[0.045] py-[10px] pl-[12px] pr-[34px] text-[13px] font-semibold text-[#ddd6fe] outline-none transition-colors hover:enabled:border-violet-500/55 hover:enabled:bg-white/[0.07] focus-visible:border-violet-500 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {models.length === 0 ? (
            <option value="" className="bg-[#171130] text-[#e4e2f2]">
              {placeholder}
            </option>
          ) : (
            models.map((model) => (
              <option key={model} value={model} className="bg-[#171130] text-[#e4e2f2]">
                {model}
              </option>
            ))
          )}
        </select>

        <ChevronDown
          className="pointer-events-none absolute right-[11px] top-1/2 h-[16px] w-[16px] -translate-y-1/2 text-violet-400"
          aria-hidden="true"
        />
      </div>
    </div>
  );
}
