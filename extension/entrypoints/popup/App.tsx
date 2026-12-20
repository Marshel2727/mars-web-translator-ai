import { ActionPanel } from '~/components/popup/ActionPanel';
import { CacheFooter } from '~/components/popup/CacheFooter';
import { Header } from '~/components/popup/Header';
import { ModelSelector } from '~/components/popup/ModelSelector';
import { ResultBanner } from '~/components/popup/ResultBanner';
import { StatsGrid } from '~/components/popup/StatsGrid';
import { StatusBar } from '~/components/popup/StatusBar';
import { VideoInfoCard } from '~/components/popup/VideoInfoCard';
import { usePopupData } from './hooks/usePopupData';
import { useServerControl } from './hooks/useServerControl';

export function App() {
  const {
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
  } = usePopupData();

  const { serverControl, handleStartServer, handleStopServer } = useServerControl({
    checkServerHealth,
    loadModels,
    loadStats,
    applyServerStoppedUi,
    showResult,
  });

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
        showSubtitleToggle={Boolean(videoInfo?.isVideoPage || videoInfo?.subtitleEnabled)}
        subtitleEnabled={Boolean(videoInfo?.subtitleEnabled)}
        showRestoreSubtitle={showRestoreSubtitle}
        onTranslateVisible={handleTranslateVisible}
        onRestoreOriginal={handleRestoreOriginal}
        onCheckSubtitle={handleCheckSubtitle}
        onToggleSubtitleTab={handleToggleSubtitleTab}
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
