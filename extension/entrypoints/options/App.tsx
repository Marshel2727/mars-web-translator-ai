import React, { useCallback, useEffect, useRef, useState } from 'react';
import { browser } from 'wxt/browser';
import { ActionsBar } from '~/components/options/ActionsBar';
import { CacheManagementCard } from '~/components/options/CacheManagementCard';
import {
  type ConnectionStatusState,
  type ToastState,
  MIN_TOKEN_LENGTH,
  clampMaxBatchSize,
  clampNumPredict,
  describeApiError,
  formatHealthSummary,
  isValidLocalApiUrl,
} from '~/components/options/helpers';
import { InferenceParamsCard } from '~/components/options/InferenceParamsCard';
import { OptionsHeader } from '~/components/options/OptionsHeader';
import { ServerConnectionCard } from '~/components/options/ServerConnectionCard';
import { ToastBanner } from '~/components/options/ToastBanner';
import { TranslationSettingsCard } from '~/components/options/TranslationSettingsCard';
import { api, MarsExtensionApiError } from '~/utils/api';
import {
  CACHE_STORAGE_KEY,
  LEGACY_CACHE_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
} from '~/utils/constants';
import {
  DEFAULT_SETTINGS,
  PRESETS,
  loadSettings,
  parseDisabledHosts,
  saveSettings,
} from '~/utils/settings';
import type { HealthResponse, MarsSettings, PresetKey } from '~/utils/types';

export function App() {
  const [apiBaseUrl, setApiBaseUrl] = useState(DEFAULT_SETTINGS.apiBaseUrl);
  const [tokenInput, setTokenInput] = useState('');
  const [hasStoredToken, setHasStoredToken] = useState(false);

  const [maxBatchSizeInput, setMaxBatchSizeInput] = useState(
    String(DEFAULT_SETTINGS.maxBatchSize),
  );
  const [selectedModel, setSelectedModel] = useState(DEFAULT_SETTINGS.selectedModel);
  const [models, setModels] = useState<string[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [modelsError, setModelsError] = useState<string | null>(null);

  const [autoTranslate, setAutoTranslate] = useState(DEFAULT_SETTINGS.autoTranslate);
  const [disabledHosts, setDisabledHosts] = useState<string[]>(DEFAULT_SETTINGS.disabledHosts);

  const [numCtx, setNumCtx] = useState(DEFAULT_SETTINGS.numCtx);
  const [numPredict, setNumPredict] = useState(DEFAULT_SETTINGS.numPredict);
  const [temperature, setTemperature] = useState(DEFAULT_SETTINGS.temperature);
  const [topP, setTopP] = useState(DEFAULT_SETTINGS.topP);
  const [keepAlive, setKeepAlive] = useState(DEFAULT_SETTINGS.keepAlive);

  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isTestingConnection, setIsTestingConnection] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatusState | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);

  const loadedBackendActiveModelRef = useRef('');
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((message: string, ok = true) => {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
    }
    setToast({ id: Date.now(), message, ok });
    toastTimerRef.current = setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, 2800);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) {
        clearTimeout(toastTimerRef.current);
      }
    };
  }, []);

  const fetchModels = useCallback(async () => {
    setModelsLoading(true);
    setModelsError(null);
    try {
      const data = await api.getModels();
      const activeModel = data.active_model || '';
      loadedBackendActiveModelRef.current = activeModel;
      setModels(data.models);
      setSelectedModel(activeModel || data.models[0] || '');
    } catch (error) {
      loadedBackendActiveModelRef.current = '';
      setModels([]);
      setModelsError(describeApiError(error));
      setSelectedModel('');
    } finally {
      setModelsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;

    async function init() {
      const [settings, localData] = await Promise.all([
        loadSettings(),
        browser.storage.local.get(TOKEN_STORAGE_KEY),
      ]);
      if (!active) return;

      setApiBaseUrl(settings.apiBaseUrl);
      setMaxBatchSizeInput(String(settings.maxBatchSize));
      setAutoTranslate(settings.autoTranslate);
      setDisabledHosts(parseDisabledHosts(settings.disabledHosts));
      setTokenInput('');
      setHasStoredToken(Boolean(localData[TOKEN_STORAGE_KEY]));

      const parseFiniteSettingNumber = (value: unknown, fallback: number, requirePositive = false): number => {
        if (value == null || typeof value === 'boolean' || String(value).trim() === '') {
          return fallback;
        }
        const parsed = Number(value);
        if (!Number.isFinite(parsed)) return fallback;
        if (requirePositive && parsed <= 0) return fallback;
        return parsed;
      };
      setNumCtx(parseFiniteSettingNumber(settings.numCtx, DEFAULT_SETTINGS.numCtx, true));
      setNumPredict(clampNumPredict(settings.numPredict, DEFAULT_SETTINGS.numPredict));
      setTemperature(parseFiniteSettingNumber(settings.temperature, DEFAULT_SETTINGS.temperature));
      setTopP(parseFiniteSettingNumber(settings.topP, DEFAULT_SETTINGS.topP));
      setKeepAlive(settings.keepAlive ?? DEFAULT_SETTINGS.keepAlive);
      setSelectedModel(settings.selectedModel || '');
      setHasUnsavedChanges(false);

      await fetchModels();
    }

    void init();
    return () => {
      active = false;
    };
  }, [fetchModels]);

  const handleTestConnection = async () => {
    setIsTestingConnection(true);
    setConnectionStatus({
      variant: 'loading',
      text: 'Menguji koneksi ke server backend...',
    });
    try {
      const health = await api.getHealth();
      setConnectionStatus(formatHealthSummary(health));
    } catch (error) {
      if (
        error instanceof MarsExtensionApiError &&
        error.status === 503 &&
        error.data &&
        typeof error.data === 'object' &&
        (error.data as Partial<HealthResponse>).status === 'degraded'
      ) {
        setConnectionStatus(formatHealthSummary(error.data as HealthResponse));
      } else {
        setConnectionStatus({
          variant: 'error',
          text: `Gagal terhubung: ${describeApiError(error)}`,
        });
      }
    } finally {
      setIsTestingConnection(false);
    }
  };

  const handleClearToken = async () => {
    try {
      await browser.storage.local.remove(TOKEN_STORAGE_KEY);
      setTokenInput('');
      setHasStoredToken(false);
      showToast('Token API dihapus');
    } catch (error) {
      showToast(describeApiError(error), false);
    }
  };

  const handleApplyPreset = (presetKey: PresetKey) => {
    const preset = PRESETS[presetKey];
    setNumCtx(preset.numCtx);
    setNumPredict(preset.numPredict);
    setTemperature(preset.temperature);
    setTopP(preset.topP);
    setKeepAlive(preset.keepAlive);
    setHasUnsavedChanges(true);
    showToast(`Preset "${preset.label}" diterapkan`);
  };

  const handleClearBrowserCache = async () => {
    try {
      await browser.storage.local.remove([CACHE_STORAGE_KEY, LEGACY_CACHE_STORAGE_KEY]);
      showToast('Cache browser dihapus');
    } catch (error) {
      showToast(describeApiError(error), false);
    }
  };

  const handleClearServerCache = async () => {
    try {
      await api.clearServerCache();
      showToast('Cache server dihapus');
    } catch (error) {
      showToast(describeApiError(error), false);
    }
  };

  const handleSave = async () => {
    const baseUrl = apiBaseUrl.trim() || DEFAULT_SETTINGS.apiBaseUrl;
    const enteredToken = tokenInput.trim();

    if (enteredToken && enteredToken.length < MIN_TOKEN_LENGTH) {
      showToast('Token API minimal 32 karakter', false);
      return;
    }

    if (!isValidLocalApiUrl(baseUrl)) {
      showToast('Server URL harus HTTP localhost/127.0.0.1', false);
      return;
    }

    const previousSettings = await loadSettings();
    const previousSelectedModel = previousSettings.selectedModel || '';
    const normalizedHosts = parseDisabledHosts(disabledHosts);
    const requestedBatchSize = parseInt(maxBatchSizeInput, 10);

    const needsModelActivation = Boolean(
      selectedModel && selectedModel !== loadedBackendActiveModelRef.current,
    );
    const connectionChanged =
      Boolean(enteredToken) || baseUrl !== previousSettings.apiBaseUrl;
    const nextSettings: MarsSettings = {
      apiBaseUrl: baseUrl,
      maxBatchSize: clampMaxBatchSize(requestedBatchSize, DEFAULT_SETTINGS.maxBatchSize),
      autoTranslate,
      disabledHosts: normalizedHosts,
      selectedModel: needsModelActivation ? previousSelectedModel : selectedModel,
      numCtx: Number.isFinite(numCtx) && numCtx > 0 ? numCtx : DEFAULT_SETTINGS.numCtx,
      numPredict: clampNumPredict(numPredict, DEFAULT_SETTINGS.numPredict),
      temperature: Number.isFinite(temperature) ? temperature : DEFAULT_SETTINGS.temperature,
      topP: Number.isFinite(topP) ? topP : DEFAULT_SETTINGS.topP,
      keepAlive: keepAlive || DEFAULT_SETTINGS.keepAlive,
    };

    setIsSaving(true);
    try {
      if (enteredToken) {
        await browser.storage.local.set({ [TOKEN_STORAGE_KEY]: enteredToken });
        setTokenInput('');
        setHasStoredToken(true);
      }

      await saveSettings(nextSettings);

      let activationError: unknown = null;
      if (needsModelActivation) {
        showToast('Memuat model ke GPU...');
        try {
          const activated = await api.setActiveModel(selectedModel);
          nextSettings.selectedModel = activated.active_model;
          loadedBackendActiveModelRef.current = activated.active_model;
          setSelectedModel(activated.active_model);
          await saveSettings(nextSettings);
        } catch (error) {
          setSelectedModel(previousSelectedModel);
          activationError = error;
        }
      } else if (connectionChanged && models.length === 0) {
        await fetchModels();
      }

      setApiBaseUrl(nextSettings.apiBaseUrl);
      setMaxBatchSizeInput(String(nextSettings.maxBatchSize));
      setDisabledHosts(normalizedHosts);
      setHasUnsavedChanges(false);

      if (activationError) {
        showToast(`Pengaturan disimpan; ${describeApiError(activationError)}`, false);
      } else {
        showToast('Pengaturan disimpan');
      }
    } catch (error) {
      showToast(describeApiError(error), false);
    } finally {
      setIsSaving(false);
    }
  };

  const handleReset = async () => {
    setIsSaving(true);
    try {
      await saveSettings(DEFAULT_SETTINGS);

      setApiBaseUrl(DEFAULT_SETTINGS.apiBaseUrl);
      setMaxBatchSizeInput(String(DEFAULT_SETTINGS.maxBatchSize));
      setAutoTranslate(DEFAULT_SETTINGS.autoTranslate);
      setDisabledHosts(DEFAULT_SETTINGS.disabledHosts);
      setNumCtx(DEFAULT_SETTINGS.numCtx);
      setNumPredict(DEFAULT_SETTINGS.numPredict);
      setTemperature(DEFAULT_SETTINGS.temperature);
      setTopP(DEFAULT_SETTINGS.topP);
      setKeepAlive(DEFAULT_SETTINGS.keepAlive);
      setHasUnsavedChanges(false);

      await fetchModels();
      showToast('Pengaturan di-reset ke default');
    } catch (error) {
      showToast(describeApiError(error), false);
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-[linear-gradient(145deg,#0f0b1e_0%,#1a1035_50%,#0d1b2a_100%)] text-[#e2e0ef]">
      <div className="mx-auto max-w-[600px] px-4 pt-6 pb-24 sm:px-6">
        <OptionsHeader />

        <ServerConnectionCard
          apiBaseUrl={apiBaseUrl}
          tokenInput={tokenInput}
          hasStoredToken={hasStoredToken}
          isTestingConnection={isTestingConnection}
          connectionStatus={connectionStatus}
          onApiBaseUrlChange={(value) => {
            setApiBaseUrl(value);
            setHasUnsavedChanges(true);
          }}
          onTokenInputChange={(value) => {
            setTokenInput(value);
            setHasUnsavedChanges(true);
          }}
          onTestConnection={() => void handleTestConnection()}
          onClearToken={() => void handleClearToken()}
        />

        <TranslationSettingsCard
          maxBatchSizeInput={maxBatchSizeInput}
          selectedModel={selectedModel}
          models={models}
          modelsLoading={modelsLoading}
          modelsError={modelsError}
          autoTranslate={autoTranslate}
          disabledHosts={disabledHosts}
          onMaxBatchSizeChange={(value) => {
            setMaxBatchSizeInput(value);
            setHasUnsavedChanges(true);
          }}
          onSelectedModelChange={(value) => {
            setSelectedModel(value);
            setHasUnsavedChanges(true);
          }}
          onAutoTranslateChange={(checked) => {
            setAutoTranslate(checked);
            setHasUnsavedChanges(true);
          }}
          onDisabledHostsChange={(hosts) => {
            setDisabledHosts(hosts);
            setHasUnsavedChanges(true);
          }}
        />

        <InferenceParamsCard
          numCtx={numCtx}
          numPredict={numPredict}
          temperature={temperature}
          topP={topP}
          keepAlive={keepAlive}
          onNumCtxChange={(value) => {
            setNumCtx(value);
            setHasUnsavedChanges(true);
          }}
          onNumPredictChange={(value) => {
            setNumPredict(value);
            setHasUnsavedChanges(true);
          }}
          onTemperatureChange={(value) => {
            setTemperature(value);
            setHasUnsavedChanges(true);
          }}
          onTopPChange={(value) => {
            setTopP(value);
            setHasUnsavedChanges(true);
          }}
          onKeepAliveChange={(value) => {
            setKeepAlive(value);
            setHasUnsavedChanges(true);
          }}
          onApplyPreset={handleApplyPreset}
        />

        <CacheManagementCard
          onClearBrowserCache={() => void handleClearBrowserCache()}
          onClearServerCache={() => void handleClearServerCache()}
        />

        <ActionsBar
          hasUnsavedChanges={hasUnsavedChanges}
          isSaving={isSaving}
          onSave={() => void handleSave()}
          onReset={() => void handleReset()}
        />

        <ToastBanner toast={toast} />
      </div>
    </div>
  );
}

export default App;
