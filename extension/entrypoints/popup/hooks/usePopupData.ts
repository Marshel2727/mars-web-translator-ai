import { useCallback, useEffect, useState } from 'react';
import { browser } from 'wxt/browser';
import type { BusyAction } from '~/components/popup/ActionPanel';
import {
  describeApiError,
  formatVram,
  getActiveTab,
  getErrorMessage,
  isHostMatched,
  type ResultState,
  type ResultTone,
  type ServerHealthState,
} from '~/components/popup/helpers';
import { api } from '~/utils/api';
import { CACHE_STORAGE_KEY } from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import { loadSettings, saveSettings } from '~/utils/settings';
import type { VideoSubtitleInfo } from '~/utils/types';

interface TabActionResponse {
  ok?: boolean;
  enabled?: boolean;
  message?: string;
  error?: string;
  info?: Partial<VideoSubtitleInfo>;
}

const OFFLINE_STOPPED_HEALTH: ServerHealthState = {
  dot: 'offline',
  text: 'Server lokal dimatikan',
  gpuPill: null,
  isPartialGpu: false,
};

/**
 * Manages popup data fetching (health, models, cache stats, active tab state) and UI action handlers.
 */
export function usePopupData() {
  const [autoTranslate, setAutoTranslate] = useState(true);
  const [togglingAuto, setTogglingAuto] = useState(false);

  const [health, setHealth] = useState<ServerHealthState>({
    dot: 'checking',
    text: 'Memeriksa server...',
    gpuPill: null,
    isPartialGpu: false,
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
      const modelList = Array.isArray(data?.models) ? data.models : [];
      setModels(modelList);
      setActiveModel(data.active_model || modelList[0] || '');
      if (modelList.length === 0) {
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

  const initVideoInfo = useCallback(async () => {
    try {
      const tab = await getActiveTab();
      if (!tab?.id || !tab.url) return;
      const parsed = new URL(tab.url);
      if (!['http:', 'https:'].includes(parsed.protocol)) return;

      const response = (await browser.tabs.sendMessage(tab.id, {
        type: MESSAGE_TYPES.CHECK_SUBTITLE_STATUS,
      })) as Partial<VideoSubtitleInfo> | undefined;

      if (!response) return;
      if (response.isVideoPage || response.subtitleEnabled || response.detected) {
        setVideoInfo(response);
        setShowRestoreSubtitle(Boolean(response.detected && response.subtitleEnabled));
      }
    } catch {
      // Abaikan tab internal browser atau tab tanpa content script.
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
    void initVideoInfo();
  }, [checkServerHealth, loadStats, loadModels, initSiteToggle, initVideoInfo]);

  const handleToggleAutoTranslate = useCallback(
    async (enabled: boolean) => {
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
    },
    [showResult],
  );

  const handleSelectModel = useCallback(
    async (selectedModel: string) => {
      if (!selectedModel) return;

      const previousModel = activeModel;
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
        setActiveModel(previousModel);
        showResult(`Gagal mengubah model: ${describeApiError(error)}`, 'error');
      } finally {
        setModelSwitching(false);
      }
    },
    [activeModel, checkServerHealth, showResult],
  );

  const runTabTextAction = useCallback(
    async (
      action: 'translate' | 'restore',
      pendingText: string,
      messageType: string,
      fallbackSuccessText: string,
      refreshStats = false,
    ) => {
      setBusyAction(action);
      showResult(pendingText);

      try {
        const tab = await getActiveTab();
        if (!tab?.id) {
          showResult('Tidak ada tab aktif.', 'error');
          return;
        }
        const response = (await browser.tabs.sendMessage(tab.id, {
          type: messageType,
        })) as TabActionResponse | undefined;

        if (response?.error) {
          showResult(response.error, 'error');
        } else if (response?.ok === false) {
          showResult(response.message || 'Tidak dapat memproses halaman ini.', 'info');
        } else {
          showResult(response?.message || fallbackSuccessText, 'success');
        }
      } catch (error) {
        showResult(
          `Gagal: ${getErrorMessage(error)}\nMuat ulang halaman web lalu coba lagi.`,
          'error',
        );
      } finally {
        setBusyAction(null);
        if (refreshStats) {
          void loadStats();
        }
      }
    },
    [loadStats, showResult],
  );

  const handleTranslateVisible = useCallback(
    () =>
      runTabTextAction(
        'translate',
        'Menerjemahkan teks yang terlihat...',
        MESSAGE_TYPES.TRANSLATE_VISIBLE_TEXT,
        'Halaman berhasil diterjemahkan.',
        true,
      ),
    [runTabTextAction],
  );

  const handleRestoreOriginal = useCallback(
    () =>
      runTabTextAction(
        'restore',
        'Mengembalikan teks asli...',
        MESSAGE_TYPES.RESTORE_ORIGINAL_TEXT,
        'Teks asli halaman dipulihkan.',
      ),
    [runTabTextAction],
  );

  const handleCheckSubtitle = useCallback(async () => {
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
      setShowRestoreSubtitle(Boolean(info.detected && info.subtitleEnabled));

      if (info.detected) {
        showResult(
          info.subtitleEnabled
            ? `Subtitle ditemukan (${info.subtitleFormat || info.type}).`
            : `Subtitle ditemukan (${info.subtitleFormat || info.type}), mode subtitle tab ini masih nonaktif.`,
          'success',
        );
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
  }, [showResult]);

  const handleToggleSubtitleTab = useCallback(async () => {
    const nextEnabled = !Boolean(videoInfo?.subtitleEnabled);
    setBusyAction('toggleSubtitle');
    showResult(
      nextEnabled
        ? 'Mengaktifkan terjemahan subtitle untuk tab ini...'
        : 'Mematikan terjemahan subtitle untuk tab ini...',
    );

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        showResult('Tidak ada tab aktif.', 'error');
        return;
      }

      const response = (await browser.tabs.sendMessage(tab.id, {
        type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED,
        enabled: nextEnabled,
      })) as TabActionResponse | undefined;

      if (response?.info) {
        setVideoInfo(response.info);
        setShowRestoreSubtitle(Boolean(response.info.detected && response.info.subtitleEnabled));
      } else if (response?.ok) {
        setVideoInfo((prev) => (prev ? { ...prev, subtitleEnabled: nextEnabled } : prev));
        setShowRestoreSubtitle(nextEnabled && Boolean(videoInfo?.detected));
      }

      if (!response?.ok) {
        showResult(
          response?.error ||
            response?.message ||
            'Gagal mengubah mode subtitle untuk tab ini.',
          response?.error ? 'error' : 'info',
        );
      } else if (nextEnabled) {
        showResult('Terjemahan subtitle diaktifkan untuk tab ini.', 'success');
      } else {
        showResult('Terjemahan subtitle dimatikan untuk tab ini.', 'info');
      }
    } catch (error) {
      showResult(
        `Gagal: ${getErrorMessage(error)}\nMuat ulang halaman web lalu coba lagi.`,
        'error',
      );
    } finally {
      setBusyAction(null);
    }
  }, [showResult, videoInfo]);

  const handleRestoreSubtitle = useCallback(async () => {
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
  }, [showResult]);

  const handleToggleSite = useCallback(async () => {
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
  }, [activeTabHost, isSitePaused, showResult]);

  const handleTestApi = useCallback(async () => {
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
  }, [loadStats, showResult]);

  const handleOpenOptions = useCallback(() => {
    void browser.runtime.openOptionsPage();
  }, []);

  return {
    autoTranslate,
    togglingAuto,
    health,
    models,
    activeModel,
    modelPlaceholder,
    modelSwitching,
    busyAction,
    activeTabHost,
    isSitePaused,
    videoInfo,
    showRestoreSubtitle,
    localCacheCount,
    serverCacheCount,
    result,
    testingApi,
    showResult,
    checkServerHealth,
    loadStats,
    loadModels,
    applyServerStoppedUi,
    handleToggleAutoTranslate,
    handleSelectModel,
    handleTranslateVisible,
    handleRestoreOriginal,
    handleCheckSubtitle,
    handleToggleSubtitleTab,
    handleRestoreSubtitle,
    handleToggleSite,
    handleTestApi,
    handleOpenOptions,
  };
}
