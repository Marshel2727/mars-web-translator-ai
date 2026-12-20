import type { VideoSubtitleInfo } from '~/utils/types';

interface VideoInfoCardProps {
  info: Partial<VideoSubtitleInfo> | null;
}

const SUBTITLE_STATUS_LABELS: Record<string, string> = {
  idle: 'Siap',
  translating: 'Menerjemahkan...',
  done: 'Selesai',
  cancelled: 'Dibatalkan',
  error: 'Gagal',
};

/**
 * Diagnostic card showing detected video platform, subtitle format, load method, status, and tracks.
 */
export function VideoInfoCard({ info }: VideoInfoCardProps) {
  if (!info) {
    return null;
  }

  const isDetected = Boolean(info.detected);
  const isSubtitleEnabled = Boolean(info.subtitleEnabled);
  const formatText = info.subtitleFormat || (isDetected ? info.type : '—') || '—';
  const statusKey = info.subtitleStatus || '';
  const statusText = SUBTITLE_STATUS_LABELS[statusKey] || info.subtitleStatus || '—';
  const hasTracks = Array.isArray(info.tracks) && info.tracks.length > 0;
  const tracksText = hasTracks
    ? info.tracks!.map((t) => `${t.lang || '?'} (${t.kind || '?'})`).join(', ')
    : '';

  return (
    <div id="videoInfoSection" className="animate-mars-fade-in mb-[14px]">
      <h3 className="mb-[8px] text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8f8ca6]">
        Info Video
      </h3>

      <div className="flex flex-col gap-[2px] rounded-[10px] border border-white/7 bg-white/[0.03] px-[12px] py-[8px]">
        <InfoRow label="Platform" value={info.platform || '—'} />
        <InfoRow
          label="Video"
          value={info.videoCount != null ? `${info.videoCount} video` : '—'}
        />
        <InfoRow
          label="Mode Subtitle"
          value={isSubtitleEnabled ? 'Aktif (Tab ini)' : 'Nonaktif (Manual)'}
          valueClassName={isSubtitleEnabled ? 'text-emerald-400' : 'text-amber-300'}
        />
        <InfoRow
          label="Subtitle"
          value={isDetected ? 'Terdeteksi' : 'Tidak ada'}
          valueClassName={isDetected ? 'text-emerald-400' : 'text-red-400'}
        />
        <InfoRow label="Format" value={formatText} />
        <InfoRow label="Muat via" value={info.subtitleLoadMethod || '—'} />
        <InfoRow label="Status" value={statusText} isLast={!hasTracks} />
        {hasTracks && (
          <InfoRow
            label="Track"
            value={tracksText}
            valueClassName="text-[11px] font-medium"
            isLast
          />
        )}
      </div>
    </div>
  );
}

interface InfoRowProps {
  label: string;
  value: string;
  valueClassName?: string;
  isLast?: boolean;
}

function InfoRow({ label, value, valueClassName = '', isLast = false }: InfoRowProps) {
  return (
    <div
      className={`flex items-center justify-between gap-[10px] py-[4px] ${
        isLast ? '' : 'border-b border-white/[0.04]'
      }`}
    >
      <span className="shrink-0 text-[11px] font-medium text-[#8f8ca6]">{label}</span>
      <span
        className={`break-words text-right text-[12px] font-semibold text-[#e4e2f2] ${valueClassName}`}
      >
        {value}
      </span>
    </div>
  );
}
