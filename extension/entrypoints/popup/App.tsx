import { useCallback, useEffect, useState } from 'react';
import { browser } from 'wxt/browser';
import { ActionPanel, type BusyAction } from '~/components/popup/ActionPanel';
import { CacheFooter } from '~/components/popup/CacheFooter';
import { Header } from '~/components/popup/Header';
import {
  describeApiError,
  formatNativeHostPhase,
  formatVram,
  getActiveTab,
  getApiErrorCode,
  getErrorMessage,
  isHostMatched,
  type ResultState,
  type ResultTone,
  type ServerControlUiState,
  type ServerHealthState,
} from '~/components/popup/helpers';
import { ModelSelector } from '~/components/popup/ModelSelector';
import { ResultBanner } from '~/components/popup/ResultBanner';
import { StatsGrid } from '~/components/popup/StatsGrid';
import { StatusBar } from '~/components/popup/StatusBar';
import { VideoInfoCard } from '~/components/popup/VideoInfoCard';
import { api } from '~/utils/api';
import { CACHE_STORAGE_KEY } from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import { loadSettings, saveSettings } from '~/utils/settings';
import type { NativeHostResponse, VideoSubtitleInfo } from '~/utils/types';

interface TabActionResponse {
  ok?: boolean;
  message?: string;
  error?: string;
}

const OFFLINE_STOPPED_HEALTH: ServerHealthState = {
  dot: 'offline',
  text: 'Server lokal dimatikan',
  gpuPill: null,
  isPartialGpu: false,
};

function toServerControlState(
  res: NativeHostResponse,
  pendingAction: 'start' | 'stop' | null = null,
): ServerControlUiState {
  return {
    status: res.status,
    phase: res.phase,
    phaseLabel: formatNativeHostPhase(res.phase, res.status),
    hostInstalled: true,
    pendingAction,
    message: res.message || null,
  };
}

export function App() {
  const [autoTranslate, setAutoTranslate] = useState(true);
  const [togglingAuto, setTogglingAuto] = useState(false);

  const [health, setHealth] = useState<ServerHealthState>({
    dot: 'checking',
    text: 'Memeriksa server...',
    gpuPill: null,
    isPartialGpu: false,
  });

  const [serverControl, setServerControl] = useState<ServerControlUiState>({
    status: 'unknown',
    phase: null,
    phaseLabel: null,
    hostInstalled: true,
    pendingAction: null,
    message: null,
  });

  const [models, setModels] = useState<string[]>([]);
  const [activeModel, setActiveModel] = useState('');
  const [modelPlaceholder, setModelPlaceholder] = useState('Memuat daftar model...');
  const [modelSwitching, setModelSwitching] = useState(false);

  const [busyAction, setBusyAction] = useState<BusyAction>(null);
  const [activeTabHost, setActiveTabHost] = useState<string | null>(null);
  const [isSitePaused, setIsSitePaused] = useState(false);

  const [videoInfo, setVideoInfo] = useState<Partial<VideoSubtitleInfo> | null>(null);
  const [showRestoreSubtitle, setShowRestoreSubtitle] = useState(false);

  const [localCacheCount, setLocalCacheCount] = useState('—');
  const [serverCacheCount, setServerCacheCount] = useState('—');

  const [result, setResult] = useState<ResultState | null>(null);
  const [testingApi, setTestingApi] = useState(false);

  const showResult = useCallback((message: string, tone: ResultTone = 'info') => {
    setResult({ message, tone });
  }, []);

  const checkServerHealth = useCallback(async () => {
    try {
      const data = await api.getHealth();
      if (data.status === 'ok') {
        const gpuPercent = data.active_model?.gpu_percent;
        const vramText = formatVram(data.active_model?.vram_bytes);
        const hasGpuPercent = typeof gpuPercent === 'number' && Number.isFinite(gpuPercent);
        const isPartialGpu = hasGpuPercent && gpuPercent < 100;

        const pillParts: string[] = [];
        if (vramText) pillParts.push(vramText);
        if (hasGpuPercent) pillParts.push(`${gpuPercent}% GPU`);

        setHealth({
          dot: isPartialGpu ? 'warning' : 'online',
          text: isPartialGpu
            ? gpuPercent > 0
              ? 'Server aktif (sebagian CPU)'
              : 'Server aktif (tanpa GPU)'
            : 'Server & GPU siap',
          gpuPill: pillParts.length > 0 ? pillParts.join(' · ') : null,
          isPartialGpu,
        });
      } else {
        setHealth({
          dot: 'offline',
          text: 'Server terdegradasi',
          gpuPill: null,
          isPartialGpu: false,
        });
      }
    } catch (error) {
      setHealth({
        dot: 'offline',
        text: describeApiError(error),
        gpuPill: null,
        isPartialGpu: false,
      });
    }
  }, []);

  const loadStats = useCallback(async () => {
    try {
      const data = await browser.storage.local.get(CACHE_STORAGE_KEY);
      const cache = data[CACHE_STORAGE_KEY] as Record<string, unknown> | undefined;
      setLocalCacheCount(cache ? String(Object.keys(cache).length) : '0');
    } catch {
      setLocalCacheCount('—');
    }

    try {
      const stats = await api.getServerCacheStats();
      setServerCacheCount(stats.total_entries != null ? String(stats.total_entries) : '—');
    } catch {
      setServerCacheCount('—');
    }
  }, []);

  const loadModels = useCallback(async () => {
    try {
      const data = await api.getModels();
      setModels(data.models);
      setActiveModel(data.active_model || data.models[0] || '');
      if (data.models.length === 0) {
        setModelPlaceholder('Tidak ada model tersedia');
      }
    } catch (error) {
      setModels([]);
      setActiveModel('');
      setModelPlaceholder(describeApiError(error));
    }
  }, []);

  const applyServerStoppedUi = useCallback(() => {
    setHealth(OFFLINE_STOPPED_HEALTH);
    setModels([]);
    setActiveModel('');
    setModelPlaceholder('Server lokal dimatikan');
    setServerCacheCount('—');
  }, []);

  const syncServerControlStatus = useCallback(async () => {
    try {
      const res = await api.getServerControlStatus();
      setServerControl(toServerControlState(res));
    } catch (error) {
      if (getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED') {
        setServerControl((prev) => ({
          ...prev,
          status: 'unknown',
          phase: null,
          phaseLabel: null,
          hostInstalled: false,
          pendingAction: null,
        }));
      }
    }
  }, []);

  const initSiteToggle = useCallback(async () => {
    try {
      const tab = await getActiveTab();
      if (!tab?.url) return;
      const parsed = new URL(tab.url);
      if (!['http:', 'https:'].includes(parsed.protocol)) return;

      const host = parsed.hostname.toLowerCase();
      setActiveTabHost(host);
      const settings = await loadSettings();
      setIsSitePaused(isHostMatched(host, settings.disabledHosts));
    } catch {
      setActiveTabHost(null);
    }
  }, []);

  useEffect(() => {
    loadSettings()
      .then((settings) => {
        setAutoTranslate(settings.autoTranslate !== false);
      })
      .catch(() => {
        setAutoTranslate(true);
      });

    void checkServerHealth();
    void loadStats();
    void loadModels();
    void initSiteToggle();
    void syncServerControlStatus();
  }, [checkServerHealth, loadStats, loadModels, initSiteToggle, syncServerControlStatus]);

  useEffect(() => {
    if (serverControl.status !== 'starting' && serverControl.status !== 'stopping') {
      return;
    }

    let cancelled = false;
    let inFlight = false;

    const pollOnce = async () => {
      if (cancelled || inFlight) return;
      inFlight = true;
      try {
        const res = await api.getServerControlStatus();
        if (cancelled) return;

        setServerControl(toServerControlState(res));

        if (res.status === 'running') {
          void checkServerHealth();
          void loadModels();
          void loadStats();
          showResult(res.message || 'Server lokal & model GPU siap digunakan.', 'success');
        } else if (res.status === 'stopped') {
          applyServerStoppedUi();
          showResult(res.message || 'Server lokal & Ollama dimatikan.', 'info');
        } else if (res.status === 'error') {
          void checkServerHealth();
          showResult(res.message || 'Proses server lokal gagal.', 'error');
        }
      } catch (error) {
        if (cancelled) return;
        const isMissing = getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED';
        setServerControl((prev) => ({
          ...prev,
          status: 'error',
          phase: null,
          phaseLabel: null,
          hostInstalled: isMissing ? false : prev.hostInstalled,
          pendingAction: null,
        }));
        showResult(`Gagal memantau status server: ${describeApiError(error)}`, 'error');
      } finally {
        inFlight = false;
      }
    };

    const timerId = window.setInterval(() => {
      void pollOnce();
    }, 1000);

    return () => {
      cancelled = true;
      window.clearInterval(timerId);
    };
  }, [
    serverControl.status,
    checkServerHealth,
    loadModels,
    loadStats,
    applyServerStoppedUi,
    showResult,
  ]);

  const handleStartServer = async () => {
    setServerControl((prev) => ({
      ...prev,
      status: 'starting',
      phase: 'starting_ollama',
      phaseLabel: formatNativeHostPhase('starting_ollama', 'starting'),
      pendingAction: 'start',
    }));
    showResult('Menyalakan Ollama & server lokal...');

    try {
      const res = await api.startLocalServer();
      setServerControl(toServerControlState(res));

      if (res.status === 'running') {
        void checkServerHealth();
        void loadModels();
        void loadStats();
        showResult(res.message || 'Server lokal & model GPU siap digunakan.', 'success');
      } else if (res.status === 'error') {
        showResult(res.message || 'Gagal menyalakan server lokal.', 'error');
      }
    } catch (error) {
      const isMissing = getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED';
      setServerControl((prev) => ({
        ...prev,
        status: isMissing ? 'unknown' : 'error',
        phase: null,
        phaseLabel: null,
        hostInstalled: isMissing ? false : prev.hostInstalled,
        pendingAction: null,
      }));
      showResult(`Gagal menyalakan server: ${describeApiError(error)}`, 'error');
    }
  };

  const handleStopServer = async () => {
    setServerControl((prev) => ({
      ...prev,
      status: 'stopping',
      phase: 'unloading_model',
      phaseLabel: formatNativeHostPhase('unloading_model', 'stopping'),
      pendingAction: 'stop',
    }));
    showResult('Melepas VRAM & menghentikan server lokal...');

    try {
      const res = await api.stopLocalServer();
      setServerControl(toServerControlState(res));

      if (res.status === 'stopped') {
        applyServerStoppedUi();
        showResult(res.message || 'Server lokal & Ollama dimatikan.', 'success');
      } else if (res.status === 'error') {
        void checkServerHealth();
        showResult(res.message || 'Gagal menghentikan server lokal.', 'error');
      }
    } catch (error) {
      const isMissing = getApiErrorCode(error) === 'NATIVE_HOST_NOT_INSTALLED';
      setServerControl((prev) => ({
        ...prev,
        status: isMissing ? 'unknown' : 'error',
        phase: null,
        phaseLabel: null,
        hostInstalled: isMissing ? false : prev.hostInstalled,
        pendingAction: null,
      }));
      showResult(`Gagal menghentikan server: ${describeApiError(error)}`, 'error');
    }
  };

  const handleToggleAutoTranslate = async (enabled: boolean) => {
    setTogglingAuto(true);
    setAutoTranslate(enabled);

    try {
      const currentSettings = await loadSettings();
      await saveSettings({ ...currentSettings, autoTranslate: enabled });
      showResult(
        enabled ? 'Terjemahan otomatis diaktifkan.' : 'Terjemahan otomatis dimatikan.',
        'success',
      );
    } catch (error) {
      setAutoTranslate(!enabled);
      showResult(`Gagal menyimpan pengaturan otomatis: ${getErrorMessage(error)}`, 'error');
    } finally {
      setTogglingAuto(false);
    }
  };

  const handleSelectModel = async (selectedModel: string) => {
    if (!selectedModel) return;

    setModelSwitching(true);
    setActiveModel(selectedModel);
    showResult(`Mengubah model aktif ke "${selectedModel}"...`);

    try {
      const data = await api.setActiveModel(selectedModel);
      setActiveModel(data.active_model);
      showResult(`Model aktif diubah ke ${data.active_model}.`, 'success');

      const currentSettings = await loadSettings();
      await saveSettings({ ...currentSettings, selectedModel: data.active_model });

      try {
        const tab = await getActiveTab();
        if (tab?.id) {
          await browser.tabs.sendMessage(tab.id, {
            type: MESSAGE_TYPES.MODEL_CHANGED,
            model: data.active_model,
          });
        }
      } catch {
        // Tab aktif mungkin halaman internal browser tanpa content script.
      }

      void checkServerHealth();
    } catch (error) {
      showResult(`Gagal mengubah model: ${describeApiError(error)}`, 'error');
    } finally {
      setModelSwitching(false);
    }
  };

  const handleTranslateVisible = async () => {
    setBusyAction('translate');
    showResult('Menerjemahkan teks yang terlihat...');

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        showResult('Tidak ada tab aktif.', 'error');
        return;
      }
      const response = (await browser.tabs.sendMessage(tab.id, {
        type: MESSAGE_TYPES.TRANSLATE_VISIBLE_TEXT,
      })) as TabActionResponse | undefined;

      if (response?.error) {
        showResult(response.error, 'error');
      } else {
        showResult(response?.message || 'Halaman berhasil diterjemahkan.', 'success');
      }
    } catch (error) {
      showResult(
        `Gagal: ${getErrorMessage(error)}\nMuat ulang halaman web lalu coba lagi.`,
        'error',
      );
    } finally {
      setBusyAction(null);
      void loadStats();
    }
  };

  const handleRestoreOriginal = async () => {
    setBusyAction('restore');
    showResult('Mengembalikan teks asli...');

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        showResult('Tidak ada tab aktif.', 'error');
        return;
      }
      const response = (await browser.tabs.sendMessage(tab.id, {
        type: MESSAGE_TYPES.RESTORE_ORIGINAL_TEXT,
      })) as TabActionResponse | undefined;

      if (response?.error) {
        showResult(response.error, 'error');
      } else {
        showResult(response?.message || 'Teks asli halaman dipulihkan.', 'success');
      }
    } catch (error) {
      showResult(
        `Gagal: ${getErrorMessage(error)}\nMuat ulang halaman web lalu coba lagi.`,
        'error',
      );
    } finally {
      setBusyAction(null);
    }
  };

  const handleCheckSubtitle = async () => {
    setBusyAction('checkSubtitle');
    showResult('Memeriksa subtitle video...');

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        showResult('Tidak ada tab aktif.', 'error');
        return;
      }
      const response = (await browser.tabs.sendMessage(tab.id, {
        type: MESSAGE_TYPES.CHECK_SUBTITLE_STATUS,
      })) as Partial<VideoSubtitleInfo> | undefined;

      const info: Partial<VideoSubtitleInfo> = response || {};
      setVideoInfo(info);
      setShowRestoreSubtitle(Boolean(info.detected));

      if (info.detected) {
        showResult(`Subtitle ditemukan (${info.subtitleFormat || info.type}).`, 'success');
      } else {
        showResult('Tidak ada subtitle terdeteksi di halaman ini.');
      }
    } catch (error) {
      showResult(
        `Gagal: ${getErrorMessage(error)}\nMuat ulang halaman web lalu coba lagi.`,
        'error',
      );
    } finally {
      setBusyAction(null);
    }
  };

  const handleRestoreSubtitle = async () => {
    setBusyAction('restoreSubtitle');
    showResult('Mengembalikan subtitle asli...');

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        showResult('Tidak ada tab aktif.', 'error');
        return;
      }
      const response = (await browser.tabs.sendMessage(tab.id, {
        type: MESSAGE_TYPES.RESTORE_SUBTITLE,
      })) as TabActionResponse | undefined;

      if (response?.ok) {
        showResult(
          'Subtitle asli dipulihkan. Muat ulang halaman jika masih tampak terjemahan.',
          'success',
        );
      } else {
        showResult(
          `Gagal memulihkan subtitle: ${response?.error || 'tidak diketahui'}`,
          'error',
        );
      }
      setShowRestoreSubtitle(false);
      setVideoInfo(null);
    } catch (error) {
      showResult(
        `Gagal: ${getErrorMessage(error)}\nMuat ulang halaman web lalu coba lagi.`,
        'error',
      );
    } finally {
      setBusyAction(null);
    }
  };

  const handleToggleSite = async () => {
    if (!activeTabHost) return;
    setBusyAction('toggleSite');

    try {
      const currentSettings = await loadSettings();
      const currentList = Array.isArray(currentSettings.disabledHosts)
        ? currentSettings.disabledHosts.map((h) => String(h).trim().toLowerCase()).filter(Boolean)
        : [];

      let updatedList: string[];
      let nextPaused: boolean;
      if (isSitePaused) {
        updatedList = currentList.filter(
          (rule) => !(activeTabHost === rule || activeTabHost.endsWith(`.${rule}`)),
        );
        nextPaused = false;
        showResult(`Terjemahan otomatis diaktifkan kembali untuk ${activeTabHost}.`, 'success');
      } else {
        updatedList = currentList.includes(activeTabHost)
          ? currentList
          : [...currentList, activeTabHost];
        nextPaused = true;
        showResult(`Terjemahan otomatis dijeda untuk ${activeTabHost}.`, 'info');
      }

      await saveSettings({ ...currentSettings, disabledHosts: updatedList });
      setIsSitePaused(nextPaused);

      if (nextPaused) {
        const tab = await getActiveTab();
        if (tab?.id) {
          try {
            await browser.tabs.sendMessage(tab.id, {
              type: MESSAGE_TYPES.RESTORE_ORIGINAL_TEXT,
            });
          } catch {
            // Content script tidak tersedia di tab ini.
          }
        }
      }
    } catch (error) {
      showResult(`Gagal mengubah status situs: ${getErrorMessage(error)}`, 'error');
    } finally {
      setBusyAction(null);
    }
  };

  const handleTestApi = async () => {
    setTestingApi(true);
    showResult('Menguji koneksi ke FastAPI & Ollama...');
    const startedAt = Date.now();

    try {
      const data = await api.translateBatch([
        { id: '1', text: 'FastAPI is a modern web framework for building APIs with Python.' },
      ]);
      const elapsedMs = Date.now() - startedAt;
      const translated = data?.results?.[0]?.translated_text;
      if (translated) {
        showResult(`Tes API berhasil (${elapsedMs} ms)\n"${translated}"`, 'success');
      } else {
        showResult(`Tes API selesai (${elapsedMs} ms), namun hasil kosong.`, 'info');
      }
    } catch (error) {
      showResult(`Tes API gagal: ${describeApiError(error)}`, 'error');
    } finally {
      setTestingApi(false);
      void loadStats();
    }
  };

  const handleOpenOptions = () => {
    void browser.runtime.openOptionsPage();
  };

  return (
    <div className="animate-mars-fade-in w-[380px] p-[18px]">
      <Header
        autoTranslate={autoTranslate}
        disabled={togglingAuto}
        onToggleAutoTranslate={handleToggleAutoTranslate}
      />

      <StatusBar
        health={health}
        serverControl={serverControl}
        onStartServer={handleStartServer}
        onStopServer={handleStopServer}
      />

      <ModelSelector
        models={models}
        activeModel={activeModel}
        placeholder={modelPlaceholder}
        disabled={modelSwitching}
        onSelectModel={handleSelectModel}
      />

      <ActionPanel
        busyAction={busyAction}
        activeTabHost={activeTabHost}
        isSitePaused={isSitePaused}
        showRestoreSubtitle={showRestoreSubtitle}
        onTranslateVisible={handleTranslateVisible}
        onRestoreOriginal={handleRestoreOriginal}
        onCheckSubtitle={handleCheckSubtitle}
        onToggleSite={handleToggleSite}
        onRestoreSubtitle={handleRestoreSubtitle}
      />

      <VideoInfoCard info={videoInfo} />

      <StatsGrid localCacheCount={localCacheCount} serverCacheCount={serverCacheCount} />

      <ResultBanner result={result} />

      <CacheFooter
        testingApi={testingApi}
        onTestApi={handleTestApi}
        onOpenOptions={handleOpenOptions}
      />
    </div>
  );
}

export default App;
