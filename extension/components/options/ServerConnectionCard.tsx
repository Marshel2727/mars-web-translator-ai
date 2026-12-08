import React, { useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Server,
  Trash2,
  XCircle,
} from 'lucide-react';
import type { ConnectionStatusState, ConnectionStatusVariant } from './helpers.ts';

interface ServerConnectionCardProps {
  apiBaseUrl: string;
  tokenInput: string;
  hasStoredToken: boolean;
  isTestingConnection: boolean;
  connectionStatus: ConnectionStatusState | null;
  onApiBaseUrlChange: (value: string) => void;
  onTokenInputChange: (value: string) => void;
  onTestConnection: () => void;
  onClearToken: () => void;
}

const STATUS_STYLES: Record<ConnectionStatusVariant, string> = {
  loading: 'border-violet-400/30 bg-violet-500/12 text-violet-200',
  success: 'border-emerald-500/38 bg-emerald-500/13 text-emerald-200',
  warning: 'border-amber-500/38 bg-amber-500/13 text-amber-200',
  error: 'border-red-500/40 bg-red-500/13 text-red-200',
};

const STATUS_ICONS: Record<ConnectionStatusVariant, React.ReactNode> = {
  loading: <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />,
  success: <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />,
  warning: <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />,
  error: <XCircle className="h-4 w-4 shrink-0" aria-hidden="true" />,
};

/**
 * Server URL, local MARS_API_TOKEN management, and connection health check card.
 */
export const ServerConnectionCard: React.FC<ServerConnectionCardProps> = ({
  apiBaseUrl,
  tokenInput,
  hasStoredToken,
  isTestingConnection,
  connectionStatus,
  onApiBaseUrlChange,
  onTokenInputChange,
  onTestConnection,
  onClearToken,
}) => {
  const [isTokenVisible, setIsTokenVisible] = useState(false);

  const toggleLabel = isTokenVisible ? 'Sembunyikan token' : 'Tampilkan token';

  const handleClearTokenClick = () => {
    setIsTokenVisible(false);
    onClearToken();
  };

  return (
    <section className="mb-5 rounded-2xl border border-white/8 bg-white/[0.04] p-6 backdrop-blur-sm transition-colors duration-250 hover:border-violet-400/18">
      <div className="mb-[18px] flex items-center gap-2.5">
        <span
          className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-lg bg-violet-500/14 text-violet-300"
          aria-hidden="true"
        >
          <Server className="h-[18px] w-[18px]" />
        </span>
        <h2 className="text-[15px] font-semibold text-violet-200">Koneksi Server</h2>
      </div>

      <div className="mb-[18px]">
        <label htmlFor="apiBaseUrl" className="mb-[7px] block text-[13px] font-medium text-[#c9c7de]">
          Server URL
        </label>
        <input
          type="url"
          id="apiBaseUrl"
          value={apiBaseUrl}
          onChange={(e) => onApiBaseUrlChange(e.target.value)}
          placeholder="http://127.0.0.1:8000"
          className="w-full rounded-[9px] border border-white/12 bg-black/34 px-3.5 py-2.5 text-[13px] text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
        />
        <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
          Alamat backend FastAPI yang sedang berjalan.
        </span>
      </div>

      <div className="mb-[18px]">
        <div className="mb-[7px] flex flex-wrap items-center justify-between gap-2">
          <label htmlFor="apiToken" className="block text-[13px] font-medium text-[#c9c7de]">
            Token API
          </label>
          <span
            id="tokenStatusIndicator"
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
              hasStoredToken
                ? 'border-emerald-500/35 bg-emerald-500/12 text-emerald-200'
                : 'border-amber-500/30 bg-amber-500/12 text-amber-200'
            }`}
          >
            {hasStoredToken ? (
              <>
                <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                <span>Token tersimpan</span>
              </>
            ) : (
              <>
                <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                <span>Belum dikonfigurasi</span>
              </>
            )}
          </span>
        </div>

        <div className="relative flex items-center">
          <input
            type={isTokenVisible ? 'text' : 'password'}
            id="apiToken"
            autoComplete="new-password"
            value={tokenInput}
            onChange={(e) => onTokenInputChange(e.target.value)}
            placeholder={
              hasStoredToken
                ? 'Token tersimpan — isi untuk mengganti'
                : 'Masukkan MARS_API_TOKEN'
            }
            className="w-full rounded-[9px] border border-white/12 bg-black/34 py-2.5 pr-[42px] pl-3.5 text-[13px] text-[#f1f0f8] placeholder-[#8b89a6] transition-[border-color,box-shadow] duration-200 outline-none focus:border-violet-400/60 focus:shadow-[0_0_0_3px_rgba(139,92,246,0.12)]"
          />
          <button
            type="button"
            id="toggleTokenVisibilityBtn"
            onClick={() => setIsTokenVisible((prev) => !prev)}
            aria-label={toggleLabel}
            aria-pressed={isTokenVisible}
            title={toggleLabel}
            className="absolute top-1/2 right-2 inline-flex h-[30px] w-[30px] -translate-y-1/2 cursor-pointer items-center justify-center rounded-[7px] text-[#a4a2bc] transition-colors duration-200 hover:bg-white/8 hover:text-violet-100 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-violet-400/75"
          >
            {isTokenVisible ? (
              <EyeOff className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Eye className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
        <span className="mt-1.5 block text-xs leading-normal text-[#9492ab]">
          Disimpan hanya di perangkat ini melalui chrome.storage.local dan tidak disinkronkan. Kosongkan jika tidak ingin mengubah token tersimpan.
        </span>
      </div>

      <div className="flex flex-col gap-2.5 sm:flex-row">
        <button
          type="button"
          id="testConnectionBtn"
          disabled={isTestingConnection}
          onClick={onTestConnection}
          className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-white/14 bg-white/8 px-[18px] py-[11px] text-[13px] font-semibold text-[#e2e0ef] transition-all duration-250 hover:not-disabled:-translate-y-px hover:not-disabled:bg-white/13 active:not-disabled:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-65"
        >
          {isTestingConnection ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <Activity className="h-4 w-4" aria-hidden="true" />
          )}
          <span>Tes Koneksi Server</span>
        </button>

        <button
          type="button"
          id="clearTokenBtn"
          onClick={handleClearTokenClick}
          className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[10px] border border-amber-500/28 bg-amber-500/15 px-[18px] py-[11px] text-[13px] font-semibold text-amber-300 transition-all duration-250 hover:not-disabled:-translate-y-px hover:not-disabled:bg-amber-500/25 active:not-disabled:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-65"
        >
          <Trash2 className="h-4 w-4" aria-hidden="true" />
          <span>Hapus Token Tersimpan</span>
        </button>
      </div>

      {connectionStatus && (
        <div
          id="connectionStatus"
          aria-live="polite"
          className={`mt-3 flex items-start gap-2 rounded-[10px] border px-3.5 py-2.5 text-[12.5px] leading-normal ${STATUS_STYLES[connectionStatus.variant]}`}
        >
          <span className="mt-0.5">{STATUS_ICONS[connectionStatus.variant]}</span>
          <span>{connectionStatus.text}</span>
        </div>
      )}
    </section>
  );
};
