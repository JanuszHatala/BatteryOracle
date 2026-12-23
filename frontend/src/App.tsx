import React, { useState, useEffect, useRef } from 'react';
import { api } from './api/client';
import { ReportSummary, ReportDetail, Settings, DeviceItem, AuthMeResponse } from './types/api';
import { Header, ChatLayoutMode, WorkspaceViewMode } from './components/layout/Header';
import { Sidebar } from './components/layout/Sidebar';
import { UploadModal } from './components/reports/UploadModal';
import { ComparativeView } from './components/reports/ComparativeView';
import { SettingsModal } from './components/settings/SettingsModal';
import { ReportWorkspace } from './components/workspace/ReportWorkspace';
import { EditReportModal } from './components/workspace/EditReportModal';
import { InteractiveInvestigationPanel } from './components/workspace/InteractiveInvestigationPanel';
import { AnalysisScope } from './components/workspace/ScopeSelector';
import { FloatingWindow } from './components/chat/FloatingWindow';
import { DeviceProfileView } from './components/profiles/DeviceProfileView';
import { MasterSynthesisView } from './components/synthesis/MasterSynthesisView';
import { AccountingView } from './components/accounting/AccountingView';
import { DialogProvider, useDialog } from './components/ui/DialogContext';
import { ThemeProvider, useTheme } from './components/ui/ThemeContext';
import { TimezoneProvider, useTimezone } from './components/ui/TimezoneContext';
import { PanelGroup, Panel, PanelResizeHandle } from 'react-resizable-panels';
import { Zap, Loader2, PanelLeftOpen } from 'lucide-react';

function AppContent({
  isSettingsOpen,
  setIsSettingsOpen
}: {
  isSettingsOpen: boolean;
  setIsSettingsOpen: (open: boolean) => void;
}) {
  const { showError } = useDialog();
  const { syncFromSettings } = useTheme();
  const { setDeviceTimezone } = useTimezone();
  const [reports, setReports] = useState<ReportSummary[]>([]);
  const [devices, setDevices] = useState<DeviceItem[]>([]);
  const [activeDeviceKey, setActiveDeviceKey] = useState<string>(() => {
    return localStorage.getItem('battery_oracle_active_device_key') || '';
  });
  const [selectedReportId, setSelectedReportId] = useState<number | null>(null);
  const [currentReport, setCurrentReport] = useState<ReportDetail | null>(null);
  const [loadingReport, setLoadingReport] = useState(false);
  const [selectedReportIds, setSelectedReportIds] = useState<number[]>([]);
  const [workspaceView, setWorkspaceView] = useState<WorkspaceViewMode>('single');
  const [settings, setSettings] = useState<Settings | null>(null);
  const [authUser, setAuthUser] = useState<AuthMeResponse | null>(null);
  const [chatLayout, setChatLayout] = useState<ChatLayoutMode>(() => {
    const saved = localStorage.getItem('battery_oracle_chat_layout');
    return (saved === 'split' || saved === 'stacked' || saved === 'floating' || saved === 'hidden')
      ? (saved as ChatLayoutMode)
      : 'split';
  });
  const [reportScope, setReportScope] = useState<AnalysisScope>('all');
  const [customStart, setCustomStart] = useState<string | undefined>(undefined);
  const [customEnd, setCustomEnd] = useState<string | undefined>(undefined);
  const [initialArtifactId, setInitialArtifactId] = useState<number | null>(null);
  const [artifactRefreshNonce, setArtifactRefreshNonce] = useState(0);
  const [profileInitialSubTab, setProfileInitialSubTab] = useState<'audit' | 'wifi' | 'chat' | 'brain'>('audit');
  const [profileInitialDeviceKey, setProfileInitialDeviceKey] = useState<string | undefined>(undefined);
  const [brainNavNonce, setBrainNavNonce] = useState(0);

  const handleOpenInCanvas = (artifactId?: number | null) => {
    if (!artifactId) return;
    setInitialArtifactId(artifactId);
    if (chatLayout === 'hidden') {
      handleSelectChatLayout('split');
    }
  };

  const handleInspectBrain = (devKey?: string) => {
    setProfileInitialSubTab('brain');
    setProfileInitialDeviceKey(devKey || activeDeviceKey || undefined);
    setBrainNavNonce((n) => n + 1);
    setWorkspaceView('profile');
  };

  const [sidebarWidth, setSidebarWidth] = useState<number>(() => {
    const saved = localStorage.getItem('battery_oracle_sidebar_width');
    return saved ? Math.min(Math.max(220, Number(saved)), 600) : 320;
  });
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    const saved = localStorage.getItem('battery_oracle_sidebar_collapsed');
    return saved === 'true';
  });
  const [isPeeking, setIsPeeking] = useState(false);
  const peekCloseTimerRef = useRef<NodeJS.Timeout | null>(null);
  const resizeSaveTimerRef = useRef<NodeJS.Timeout | null>(null);
  const [viewportWidth, setViewportWidth] = useState<number>(() =>
    typeof window !== 'undefined' ? window.innerWidth : 1440
  );

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [editingSidebarReport, setEditingSidebarReport] = useState<ReportSummary | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = async (preferredDeviceKey?: string) => {
    try {
      const me = await api.getAuthMe().catch(() => null);
      if (me) {
        setAuthUser(me);
      }
      const isAdmin = !me || me.role === 'admin';
      const [reps, s, devs] = await Promise.all([
        api.getReports(),
        isAdmin ? api.getSettings().catch(() => null) : Promise.resolve(null),
        api.getDevices().catch(() => [] as DeviceItem[])
      ]);
      setReports(reps);
      setDevices(devs);

      let effDevice = preferredDeviceKey || activeDeviceKey;
      if (!effDevice || !devs.some((d) => d.device_key === effDevice)) {
        effDevice = devs[0]?.device_key || reps[0]?.device_key || '';
      }
      if (effDevice && effDevice !== activeDeviceKey) {
        setActiveDeviceKey(effDevice);
        localStorage.setItem('battery_oracle_active_device_key', effDevice);
      }

      const deviceReps = effDevice ? reps.filter((r) => (r.device_key || '') === effDevice) : reps;
      if (s) {
        setSettings(s);
        syncFromSettings(s.app_theme);
        if (s.device_timezone) {
          setDeviceTimezone(s.device_timezone);
        }
        if (localStorage.getItem('battery_oracle_sidebar_width') === null && s.sidebar_width) {
          setSidebarWidth(s.sidebar_width);
        }
        if (localStorage.getItem('battery_oracle_sidebar_collapsed') === null && s.sidebar_collapsed !== undefined) {
          setSidebarCollapsed(s.sidebar_collapsed);
        }
      }
      if (deviceReps.length > 0 && selectedReportId === null) {
        setSelectedReportId(deviceReps[0].id);
      } else if (reps.length > 0 && selectedReportId === null) {
        setSelectedReportId(reps[0].id);
      }
    } catch (err) {
      console.error('Failed to load initial data', err);
    } finally {
      setLoading(false);
    }
  };

  const handleSelectDevice = (deviceKey: string) => {
    setActiveDeviceKey(deviceKey);
    localStorage.setItem('battery_oracle_active_device_key', deviceKey);
    setSelectedReportIds([]);
    const devReps = reports.filter((r) => (r.device_key || '') === deviceKey);
    if (devReps.length > 0) {
      setSelectedReportId(devReps[0].id);
    } else {
      setSelectedReportId(null);
      setCurrentReport(null);
    }
  };

  const handleSidebarResize = (newWidth: number) => {
    setSidebarWidth(newWidth);
    localStorage.setItem('battery_oracle_sidebar_width', String(newWidth));
    if (resizeSaveTimerRef.current) clearTimeout(resizeSaveTimerRef.current);
    resizeSaveTimerRef.current = setTimeout(() => {
      if (!authUser || authUser.role === 'admin') {
        api.updateSettings({ sidebar_width: newWidth }).catch(() => {});
      }
    }, 500);
  };

  const handleToggleSidebarCollapse = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem('battery_oracle_sidebar_collapsed', String(next));
      if (!authUser || authUser.role === 'admin') {
        api.updateSettings({ sidebar_collapsed: next }).catch(() => {});
      }
      return next;
    });
    setIsPeeking(false);
  };

  const handleSchedulePeekClose = () => {
    if (peekCloseTimerRef.current) clearTimeout(peekCloseTimerRef.current);
    peekCloseTimerRef.current = setTimeout(() => {
      setIsPeeking(false);
    }, 250);
  };

  const handleCancelPeekClose = () => {
    if (peekCloseTimerRef.current) {
      clearTimeout(peekCloseTimerRef.current);
      peekCloseTimerRef.current = null;
    }
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const qRep = params.get('report');
    const qScope = params.get('scope');
    const qArt = params.get('artifact');
    if (qRep && !Number.isNaN(Number(qRep))) {
      setSelectedReportId(Number(qRep));
    }
    if (qScope && ['all', 'night', 'screen_off', 'custom'].includes(qScope)) {
      setReportScope(qScope as AnalysisScope);
    }
    if (qArt && !Number.isNaN(Number(qArt))) {
      setInitialArtifactId(Number(qArt));
    }
    loadData();
  }, []);

  const loadReportDetail = async (id: number, silent = false) => {
    if (!silent) setLoadingReport(true);
    try {
      const rep = await api.getReport(id);
      setCurrentReport(rep);
    } catch (err) {
      console.error('Failed to load report detail', err);
    } finally {
      if (!silent) setLoadingReport(false);
    }
  };

  useEffect(() => {
    if (selectedReportId) {
      loadReportDetail(selectedReportId);
    } else {
      setCurrentReport(null);
    }
  }, [selectedReportId]);

  const handleToggleReportSelection = (id: number) => {
    setSelectedReportIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleDeleteReport = async (id: number) => {
    try {
      await api.deleteReport(id);
      setReports((prev) => prev.filter((r) => r.id !== id));
      setSelectedReportIds((prev) => prev.filter((x) => x !== id));
      if (selectedReportId === id) {
        const remaining = reports.filter((r) => r.id !== id);
        setSelectedReportId(remaining.length > 0 ? remaining[0].id : null);
      }
    } catch (err: any) {
      showError(err, 'Deleting Bugreport');
    }
  };

  const handleUploadSuccess = (report: ReportDetail, _autoDiagnosed = false) => {
    const dk = report.device_key || activeDeviceKey;
    if (dk) {
      setActiveDeviceKey(dk);
      localStorage.setItem('battery_oracle_active_device_key', dk);
    }
    loadData(dk);
    setSelectedReportId(report.id);
    setCurrentReport(report);
    setWorkspaceView('single');
    setReportScope('all');
  };

  const handleChangeEnterMode = (mode: 'newline' | 'send') => {
    setSettings((prev) => (prev ? { ...prev, chat_enter_mode: mode } : prev));
  };

  const handleSelectChatLayout = (mode: ChatLayoutMode) => {
    setChatLayout(mode);
    localStorage.setItem('battery_oracle_chat_layout', mode);
  };

  const showSidebar = workspaceView === 'single' || workspaceView === 'compare';
  const isCompactViewport = viewportWidth < 1024;
  const effectiveChatLayout: ChatLayoutMode =
    isCompactViewport && chatLayout === 'split' ? 'stacked' : chatLayout;
  const effectiveSidebarWidth = isCompactViewport
    ? Math.min(sidebarWidth, Math.max(260, Math.floor(viewportWidth * 0.82)))
    : Math.min(sidebarWidth, Math.max(220, Math.floor(viewportWidth * 0.25)));
  const visibleReports = activeDeviceKey
    ? reports.filter((r) => !r.device_key || r.device_key === activeDeviceKey)
    : reports;
  const activeDeviceObj = devices.find((d) => d.device_key === activeDeviceKey) || null;

  return (
    <div className="flex flex-col h-screen bg-slate-950 text-slate-100 overflow-hidden font-sans">
      {/* Top Header */}
      <Header
        settings={settings}
        authUser={authUser}
        devices={devices}
        activeDeviceKey={activeDeviceKey}
        onSelectDevice={handleSelectDevice}
        onOpenUpload={() => setIsUploadOpen(true)}
        onOpenSettings={() => {
          if (!authUser || authUser.role === 'admin') {
            setIsSettingsOpen(true);
          }
        }}
        workspaceView={workspaceView}
        onSelectWorkspaceView={setWorkspaceView}
        selectedCount={selectedReportIds.length}
        chatLayout={chatLayout}
        onSelectChatLayout={handleSelectChatLayout}
        showSidebarToggle={showSidebar}
        sidebarOpen={!sidebarCollapsed}
        onToggleSidebar={handleToggleSidebarCollapse}
        isCompactViewport={isCompactViewport}
      />

      {/* Main Container */}
      <div className="flex flex-1 overflow-hidden relative">
        {/* Hover activation strip on left edge when collapsed (Desktop) */}
        {showSidebar && sidebarCollapsed && !isCompactViewport && (
          <div
            className="absolute left-0 top-0 bottom-0 w-3 z-30 group cursor-pointer flex items-center justify-center hover:bg-sky-500/10 transition-colors"
            onMouseEnter={() => {
              handleCancelPeekClose();
              setIsPeeking(true);
            }}
            title="Hover to peek reports sidebar"
          >
            <div className="w-1 h-8 rounded-full bg-slate-700 group-hover:bg-sky-400 group-hover:h-16 transition-all" />
          </div>
        )}

        {/* Sidebar (Docked on >= 1024px, Overlay Drawer on < 1024px) */}
        {showSidebar && !sidebarCollapsed && isCompactViewport && (
          <div
            className="absolute inset-0 z-30 bg-slate-950/60 backdrop-blur-[1px]"
            onClick={handleToggleSidebarCollapse}
          />
        )}
        {showSidebar && !sidebarCollapsed && (
          <div className={isCompactViewport ? 'absolute inset-y-0 left-0 z-40 shadow-2xl flex' : 'flex shrink-0 h-full'}>
            <Sidebar
              reports={visibleReports}
              selectedReportId={selectedReportId}
              onSelectReport={(id) => {
                setSelectedReportId(id);
                if (workspaceView !== 'single' && workspaceView !== 'compare') {
                  setWorkspaceView('single');
                }
                if (isCompactViewport) {
                  handleToggleSidebarCollapse();
                }
              }}
              onDeleteReport={handleDeleteReport}
              onEditReport={(r) => setEditingSidebarReport(r)}
              isComparativeMode={workspaceView === 'compare'}
              selectedReportIds={selectedReportIds}
              onToggleReportSelection={handleToggleReportSelection}
              width={effectiveSidebarWidth}
              onResize={isCompactViewport ? undefined : handleSidebarResize}
              onToggleCollapse={handleToggleSidebarCollapse}
            />
          </div>
        )}

        {/* Slide-out peek drawer when collapsed and hovered (Desktop) */}
        {showSidebar && sidebarCollapsed && isPeeking && !isCompactViewport && (
          <div
            className="absolute left-0 top-0 bottom-0 z-40 shadow-2xl flex"
            onMouseEnter={handleCancelPeekClose}
            onMouseLeave={handleSchedulePeekClose}
          >
            <Sidebar
              reports={visibleReports}
              selectedReportId={selectedReportId}
              onSelectReport={(id) => {
                setSelectedReportId(id);
                if (workspaceView !== 'single' && workspaceView !== 'compare') {
                  setWorkspaceView('single');
                }
                setIsPeeking(false);
              }}
              onDeleteReport={handleDeleteReport}
              onEditReport={(r) => setEditingSidebarReport(r)}
              isComparativeMode={workspaceView === 'compare'}
              selectedReportIds={selectedReportIds}
              onToggleReportSelection={handleToggleReportSelection}
              width={effectiveSidebarWidth}
              onResize={handleSidebarResize}
              isPeeking={true}
              onPin={handleToggleSidebarCollapse}
            />
          </div>
        )}

        {/* Workspace Area */}
        <main className="flex-1 flex flex-col overflow-hidden bg-slate-950">
          {loading ? (
            <div className="flex-1 flex items-center justify-center text-slate-500 gap-2">
              <Loader2 className="w-5 h-5 animate-spin" />
              <span className="text-sm">Loading Battery Oracle Workspace...</span>
            </div>
          ) : workspaceView === 'profile' ? (
            <div className="flex-1 overflow-y-auto p-6">
              <DeviceProfileView
                initialSubTab={profileInitialSubTab}
                initialDeviceKey={profileInitialDeviceKey || activeDeviceKey || undefined}
                navNonce={brainNavNonce}
              />
            </div>
          ) : workspaceView === 'master' ? (
            <div className="flex-1 overflow-y-auto p-6">
              <MasterSynthesisView />
            </div>
          ) : workspaceView === 'accounting' ? (
            <div className="flex-1 overflow-y-auto p-6">
              <AccountingView />
            </div>
          ) : workspaceView === 'compare' ? (
            <div className="flex-1 overflow-y-auto p-6">
              <ComparativeView
                selectedReportIds={selectedReportIds}
                reports={visibleReports}
              />
            </div>
          ) : loadingReport ? (
            <div className="flex-1 flex items-center justify-center text-slate-500 gap-2">
              <Loader2 className="w-5 h-5 animate-spin" />
              <span className="text-sm">Loading report telemetry...</span>
            </div>
          ) : currentReport ? (
            effectiveChatLayout === 'split' ? (
              // Side-by-side Resizable Panels (inner wrapper scrolls independently inside Panel)
              <PanelGroup
                autoSaveId="battery_oracle_chat_split"
                direction="horizontal"
                className="flex-1 w-full h-full"
              >
                <Panel id="workspace" defaultSize={55} minSize={35}>
                  <div className="h-full w-full overflow-y-auto p-3 sm:p-4 lg:p-5">
                    <ReportWorkspace
                      report={currentReport}
                      nightStartHour={settings?.night_start_hour}
                      nightEndHour={settings?.night_end_hour}
                      activeScope={reportScope}
                      onScopeChange={setReportScope}
                      onCustomWindowChange={(s, e) => {
                        setCustomStart(s);
                        setCustomEnd(e);
                      }}
                      onOpenInCanvas={handleOpenInCanvas}
                      artifactRefreshNonce={artifactRefreshNonce}
                      onRefreshReport={() => {
                        if (selectedReportId) loadReportDetail(selectedReportId, true);
                        setArtifactRefreshNonce((n) => n + 1);
                        loadData();
                      }}
                    />
                  </div>
                </Panel>
                <PanelResizeHandle className="w-1.5 bg-slate-800 hover:bg-indigo-500 transition-colors cursor-col-resize" />
                <Panel id="chat" defaultSize={45} minSize={28}>
                  <div className="p-2.5 sm:p-3 flex flex-col h-full w-full overflow-hidden bg-slate-900/30">
                    <InteractiveInvestigationPanel
                      reportId={currentReport.id}
                      reportName={currentReport.custom_name || currentReport.filename}
                      hasArchive={Boolean(currentReport.has_archive)}
                      deviceKey={currentReport.device_key || activeDeviceKey}
                      deviceDisplayName={activeDeviceObj?.display_name}
                      deviceInfo={currentReport.device_info}
                      scope={reportScope}
                      customStart={customStart}
                      customEnd={customEnd}
                      initialArtifactId={initialArtifactId}
                      onClearInitialArtifact={() => setInitialArtifactId(null)}
                      artifactRefreshNonce={artifactRefreshNonce}
                      autoStartAgent={Boolean(settings?.auto_start_agent)}
                      chatEnterMode={settings?.chat_enter_mode || 'newline'}
                      onChangeEnterMode={handleChangeEnterMode}
                      onInspectBrain={handleInspectBrain}
                      onReportImported={async (newReportId) => {
                        await loadData();
                        setSelectedReportId(newReportId);
                      }}
                      onCompleted={() => {
                        if (selectedReportId) loadReportDetail(selectedReportId, true);
                        setArtifactRefreshNonce((n) => n + 1);
                        loadData();
                      }}
                      onClose={() => handleSelectChatLayout('hidden')}
                    />
                  </div>
                </Panel>
              </PanelGroup>
            ) : effectiveChatLayout === 'stacked' ? (
              // Stacked Top / Bottom Resizable Panels
              <PanelGroup
                autoSaveId="battery_oracle_chat_stacked"
                direction="vertical"
                className="flex-1 w-full h-full"
              >
                <Panel id="workspace" defaultSize={60} minSize={30}>
                  <div className="h-full w-full overflow-y-auto p-3 sm:p-4 lg:p-5">
                    <ReportWorkspace
                      report={currentReport}
                      nightStartHour={settings?.night_start_hour}
                      nightEndHour={settings?.night_end_hour}
                      activeScope={reportScope}
                      onScopeChange={setReportScope}
                      onCustomWindowChange={(s, e) => {
                        setCustomStart(s);
                        setCustomEnd(e);
                      }}
                      onOpenInCanvas={handleOpenInCanvas}
                      artifactRefreshNonce={artifactRefreshNonce}
                      onRefreshReport={() => {
                        if (selectedReportId) loadReportDetail(selectedReportId, true);
                        setArtifactRefreshNonce((n) => n + 1);
                        loadData();
                      }}
                    />
                  </div>
                </Panel>
                <PanelResizeHandle className="h-1.5 bg-slate-800 hover:bg-indigo-500 transition-colors cursor-row-resize" />
                <Panel id="chat" defaultSize={40} minSize={20}>
                  <div className="p-3 flex flex-col h-full w-full overflow-hidden bg-slate-900/30">
                    <InteractiveInvestigationPanel
                      reportId={currentReport.id}
                      reportName={currentReport.custom_name || currentReport.filename}
                      hasArchive={Boolean(currentReport.has_archive)}
                      deviceKey={currentReport.device_key || activeDeviceKey}
                      deviceDisplayName={activeDeviceObj?.display_name}
                      deviceInfo={currentReport.device_info}
                      scope={reportScope}
                      customStart={customStart}
                      customEnd={customEnd}
                      initialArtifactId={initialArtifactId}
                      onClearInitialArtifact={() => setInitialArtifactId(null)}
                      artifactRefreshNonce={artifactRefreshNonce}
                      autoStartAgent={Boolean(settings?.auto_start_agent)}
                      chatEnterMode={settings?.chat_enter_mode || 'newline'}
                      onChangeEnterMode={handleChangeEnterMode}
                      onInspectBrain={handleInspectBrain}
                      onReportImported={async (newReportId) => {
                        await loadData();
                        setSelectedReportId(newReportId);
                      }}
                      onCompleted={() => {
                        if (selectedReportId) loadReportDetail(selectedReportId, true);
                        setArtifactRefreshNonce((n) => n + 1);
                        loadData();
                      }}
                      onClose={() => handleSelectChatLayout('hidden')}
                    />
                  </div>
                </Panel>
              </PanelGroup>
            ) : (
              // Floating / Hidden Full View
              <div className="flex-1 overflow-y-auto p-3 sm:p-4 lg:p-5">
                <ReportWorkspace
                  report={currentReport}
                  nightStartHour={settings?.night_start_hour}
                  nightEndHour={settings?.night_end_hour}
                  activeScope={reportScope}
                  onScopeChange={setReportScope}
                  onCustomWindowChange={(s, e) => {
                    setCustomStart(s);
                    setCustomEnd(e);
                  }}
                  onOpenInCanvas={handleOpenInCanvas}
                  artifactRefreshNonce={artifactRefreshNonce}
                  onRefreshReport={() => {
                    if (selectedReportId) loadReportDetail(selectedReportId, true);
                    setArtifactRefreshNonce((n) => n + 1);
                    loadData();
                  }}
                />
                <FloatingWindow
                  isOpen={chatLayout === 'floating'}
                  onClose={() => handleSelectChatLayout('hidden')}
                  onDock={() => handleSelectChatLayout('split')}
                  title={`AI Investigation - ${currentReport.custom_name || currentReport.filename}`}
                >
                  <InteractiveInvestigationPanel
                    reportId={currentReport.id}
                    reportName={currentReport.custom_name || currentReport.filename}
                    hasArchive={Boolean(currentReport.has_archive)}
                    deviceKey={currentReport.device_key || activeDeviceKey}
                    deviceDisplayName={activeDeviceObj?.display_name}
                    deviceInfo={currentReport.device_info}
                    scope={reportScope}
                    customStart={customStart}
                    customEnd={customEnd}
                    initialArtifactId={initialArtifactId}
                    onClearInitialArtifact={() => setInitialArtifactId(null)}
                    artifactRefreshNonce={artifactRefreshNonce}
                    autoStartAgent={Boolean(settings?.auto_start_agent)}
                    chatEnterMode={settings?.chat_enter_mode || 'newline'}
                    onChangeEnterMode={handleChangeEnterMode}
                    onInspectBrain={handleInspectBrain}
                    onReportImported={async (newReportId) => {
                      await loadData();
                      setSelectedReportId(newReportId);
                    }}
                    onCompleted={() => {
                      if (selectedReportId) loadReportDetail(selectedReportId, true);
                      loadData();
                    }}
                    onClose={() => handleSelectChatLayout('hidden')}
                  />
                </FloatingWindow>
              </div>
            )
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-center p-8">
              <div className="w-12 h-12 rounded-xl bg-slate-800 flex items-center justify-center text-slate-400 mb-3">
                <Zap className="w-6 h-6" />
              </div>
              <h3 className="text-base font-semibold text-slate-200">No Report Selected</h3>
              <p className="text-xs text-slate-400 max-w-sm mt-1">
                Select an Android bugreport from the sidebar or click "Upload Bugreport" above to begin.
              </p>
            </div>
          )}
        </main>
      </div>

      {/* Upload Modal */}
      <UploadModal
        isOpen={isUploadOpen}
        onClose={() => setIsUploadOpen(false)}
        onUploadSuccess={handleUploadSuccess}
        defaultTimezone={settings?.device_timezone || 'Europe/Warsaw'}
        activeDeviceKey={activeDeviceKey}
        autoDiagnoseDefault={Boolean(settings?.auto_diagnose_on_import)}
        onAutoDiagnoseChange={async (enabled) => {
          if (authUser && authUser.role !== 'admin') return;
          setSettings((prev) => (prev ? { ...prev, auto_diagnose_on_import: enabled } : prev));
          try {
            await api.updateSettings({ auto_diagnose_on_import: enabled });
          } catch (e) {
            console.error('Failed to persist auto_diagnose_on_import:', e);
          }
        }}
      />

      {/* Settings Modal */}
      <SettingsModal
        isOpen={isSettingsOpen && (!authUser || authUser.role === 'admin')}
        onClose={() => setIsSettingsOpen(false)}
        currentSettings={settings}
        onSettingsUpdated={(newSettings) => {
          setSettings(newSettings);
          if (newSettings.app_theme) {
            syncFromSettings(newSettings.app_theme);
          }
          if (newSettings.device_timezone) {
            setDeviceTimezone(newSettings.device_timezone);
          }
        }}
      />

      {editingSidebarReport && (
        <EditReportModal
          isOpen={Boolean(editingSidebarReport)}
          onClose={() => setEditingSidebarReport(null)}
          report={editingSidebarReport}
          onSaved={() => {
            loadData();
            if (editingSidebarReport.id === selectedReportId) {
              loadReportDetail(editingSidebarReport.id, true);
            }
          }}
        />
      )}
    </div>
  );
}

export default function App() {
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);

  return (
    <ThemeProvider>
      <TimezoneProvider>
        <DialogProvider onOpenSettings={() => setIsSettingsOpen(true)}>
          <AppContent isSettingsOpen={isSettingsOpen} setIsSettingsOpen={setIsSettingsOpen} />
        </DialogProvider>
      </TimezoneProvider>
    </ThemeProvider>
  );
}
