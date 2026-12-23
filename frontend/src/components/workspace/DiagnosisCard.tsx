import React, { useState, useEffect, useMemo, useRef } from 'react';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';
import { Sparkles, RefreshCw, FileText, Download, ExternalLink, Bot, Pencil, Trash2, Check, X } from 'lucide-react';
import { MarkdownView } from '../ui/MarkdownView';
import { useTheme } from '../ui/ThemeContext';
import { useTimezone } from '../ui/TimezoneContext';
import { useDialog } from '../ui/DialogContext';
import { ReportArtifact } from '../../types/api';
import { api } from '../../api/client';

interface DiagnosisCardProps {
  reportId?: number;
  artifacts?: ReportArtifact[];
  diagnosisMarkdown?: string;
  analysisMode?: 'one_shot' | 'interactive';
  artifactId?: number | null;
  artifactVersion?: number | null;
  isDiagnosing: boolean;
  onDiagnose: () => void;
  onExportMarkdown: () => void;
  onOpenInCanvas?: (artifactId?: number | null) => void;
  onArtifactsChanged?: () => void;
  scope?: string;
}

const SCOPE_LABELS: Record<string, string> = {
  all: 'Full Timeline',
  night: '🌙 Night Drain',
  screen_off: '📱 Screen Off',
  custom: '⏱️ Custom Window'
};

export const DiagnosisCard: React.FC<DiagnosisCardProps> = ({
  reportId,
  artifacts = [],
  diagnosisMarkdown,
  analysisMode,
  artifactId,
  isDiagnosing,
  onDiagnose,
  onExportMarkdown,
  onOpenInCanvas,
  onArtifactsChanged,
  scope = 'all'
}) => {
  const { theme } = useTheme();
  const { formatDateTime } = useTimezone();
  const { confirm, showError } = useDialog();
  const scopeLabel = SCOPE_LABELS[scope] || scope;

  const [viewMode, setViewMode] = useState<'one_shot' | 'interactive'>('one_shot');
  const [selectedArtifactId, setSelectedArtifactId] = useState<number | null>(null);
  const [isRenamingTitle, setIsRenamingTitle] = useState(false);
  const [renameTitleInput, setRenameTitleInput] = useState('');
  const [savingTitle, setSavingTitle] = useState(false);
  const [deletingVersion, setDeletingVersion] = useState(false);

  // Always default back to One-Shot when switching reports or scopes
  useEffect(() => {
    setViewMode('one_shot');
    setSelectedArtifactId(null);
    setIsRenamingTitle(false);
  }, [reportId, scope]);

  // Reset selected version when toggling mode
  useEffect(() => {
    setSelectedArtifactId(null);
    setIsRenamingTitle(false);
  }, [viewMode]);

  const scopeArtifacts = useMemo(
    () => artifacts.filter((a) => a.scope === scope),
    [artifacts, scope]
  );
  const oneShotVersions = useMemo(
    () => scopeArtifacts.filter((a) => a.mode === 'one_shot').sort((a, b) => b.version - a.version),
    [scopeArtifacts]
  );
  const agentVersions = useMemo(() => {
    const exact = artifacts.filter((a) => a.mode === 'interactive' && a.scope === scope);
    const holistic = scope !== 'all'
      ? artifacts.filter((a) => a.mode === 'interactive' && a.scope === 'all')
      : [];
    return [...exact, ...holistic].sort((a, b) => {
      if (a.scope === scope && b.scope !== scope) return -1;
      if (a.scope !== scope && b.scope === scope) return 1;
      return b.version - a.version;
    });
  }, [artifacts, scope]);

  const activeVersions = viewMode === 'one_shot' ? oneShotVersions : agentVersions;
  const activeArtifact =
    (selectedArtifactId ? activeVersions.find((a) => a.id === selectedArtifactId) : null) ||
    activeVersions[0] ||
    null;

  // When a new One-Shot version arrives, snap selection to latest if not pinned to an older one
  const latestOneShotId = oneShotVersions[0]?.id ?? null;
  useEffect(() => {
    if (viewMode === 'one_shot') {
      setSelectedArtifactId(null);
    }
  }, [latestOneShotId, viewMode]);

  // Auto-switch to the Agent tab only when a brand-new interactive Agent version arrives on the same report/scope
  const latestAgentId = agentVersions[0]?.id ?? null;
  const prevFocusAgentRef = useRef<{ focusKey: string; agentId: number | null }>({
    focusKey: `${reportId ?? ''}:${scope}`,
    agentId: latestAgentId,
  });
  useEffect(() => {
    const focusKey = `${reportId ?? ''}:${scope}`;
    const prev = prevFocusAgentRef.current;
    if (prev.focusKey !== focusKey) {
      prevFocusAgentRef.current = { focusKey, agentId: latestAgentId };
      return;
    }
    if (latestAgentId !== null && latestAgentId !== prev.agentId && (prev.agentId === null || latestAgentId > prev.agentId)) {
      setViewMode('interactive');
      setSelectedArtifactId(null);
    }
    prevFocusAgentRef.current = { focusKey, agentId: latestAgentId };
  }, [reportId, scope, latestAgentId]);

  const renderedMarkdown = activeArtifact
    ? activeArtifact.content_md
    : viewMode === 'one_shot' && analysisMode !== 'interactive'
    ? diagnosisMarkdown
    : undefined;

  const canvasTargetId = activeArtifact?.id ?? artifactId ?? null;

  const handleExport = () => {
    if (activeArtifact?.id) {
      window.open(api.getArtifactExportUrl(activeArtifact.id, 'md'), '_blank');
    } else {
      onExportMarkdown();
    }
  };

  const handleSaveRename = async () => {
    if (!activeArtifact || !renameTitleInput.trim()) return;
    setSavingTitle(true);
    try {
      await api.updateReportArtifact(activeArtifact.id, { title: renameTitleInput.trim() });
      setIsRenamingTitle(false);
      onArtifactsChanged?.();
    } catch (err) {
      showError(err, 'Renaming Report Version');
    } finally {
      setSavingTitle(false);
    }
  };

  const handleDeleteVersion = async () => {
    if (!activeArtifact) return;
    const ok = await confirm({
      title: `Delete Report v${activeArtifact.version}?`,
      message: `This will permanently remove v${activeArtifact.version} (${activeArtifact.mode === 'interactive' ? 'Agent' : 'One-Shot'}) from this report's history.`,
      confirmLabel: 'Delete Version',
      variant: 'danger'
    });
    if (!ok) return;
    setDeletingVersion(true);
    try {
      await api.deleteReportArtifact(activeArtifact.id);
      setSelectedArtifactId(null);
      setIsRenamingTitle(false);
      onArtifactsChanged?.();
    } catch (err) {
      showError(err, 'Deleting Report Version');
    } finally {
      setDeletingVersion(false);
    }
  };

  return (
    <Card className="@container p-4 sm:p-5 flex flex-col space-y-3">
      {/* Row 1: Single-Line Top Bar */}
      <div className="flex items-center justify-between gap-2 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden">
          <Sparkles className="w-4 h-4 text-indigo-400 shrink-0" />
          <h3 title="AI Diagnostic Summary" className="text-sm font-semibold text-slate-100 truncate">AI Diagnostic Summary</h3>
          <span
            title={`Active Scope: ${scopeLabel}`}
            className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 font-medium whitespace-nowrap shrink-0"
          >
            {scopeLabel}
          </span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {renderedMarkdown && canvasTargetId && onOpenInCanvas && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => onOpenInCanvas(canvasTargetId)}
              title="Open in Canvas"
              aria-label="Open in Canvas"
              className="whitespace-nowrap px-2 py-1"
            >
              <ExternalLink className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
              <span className="hidden @[640px]:inline ml-1">Canvas</span>
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={handleExport}
            title="Export Markdown"
            aria-label="Export Markdown"
            className="whitespace-nowrap px-2 py-1"
          >
            <Download className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden @[740px]:inline ml-1">Export</span>
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => {
              setViewMode('one_shot');
              setSelectedArtifactId(null);
              onDiagnose();
            }}
            disabled={isDiagnosing}
            title={oneShotVersions.length > 0 ? 'Re-run One-Shot Diagnosis' : 'Run One-Shot Diagnosis'}
            aria-label={oneShotVersions.length > 0 ? 'Re-run One-Shot Diagnosis' : 'Run One-Shot Diagnosis'}
            className="whitespace-nowrap px-2 py-1"
          >
            <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${isDiagnosing ? 'animate-spin' : ''}`} />
            <span className="hidden @[520px]:inline ml-1">{oneShotVersions.length > 0 ? 'Re-Run' : 'One-Shot'}</span>
          </Button>
        </div>
      </div>

      {/* Row 2: Mode Switcher (One-Shot default | Agent) & Version Picker */}
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-slate-800">
        <div role="tablist" aria-label="Diagnostic report source" className="inline-flex items-center gap-4 text-xs">
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === 'one_shot'}
            onClick={() => setViewMode('one_shot')}
            title={`View One-Shot Diagnostic Reports (${oneShotVersions.length})`}
            className={`pb-2 px-1 -mb-px border-b-2 transition inline-flex items-center gap-1.5 cursor-pointer ${
              viewMode === 'one_shot'
                ? 'border-indigo-500 text-indigo-400 font-semibold'
                : 'border-transparent text-slate-400 hover:text-slate-200 hover:border-slate-700 font-medium'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>One-Shot</span>
            {oneShotVersions.length > 0 && (
              <span className={`text-[10px] px-1.5 rounded-full ${viewMode === 'one_shot' ? 'bg-indigo-500/15 text-indigo-400' : 'bg-slate-800 text-slate-400'}`}>
                {oneShotVersions.length}
              </span>
            )}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === 'interactive'}
            onClick={() => setViewMode('interactive')}
            title={`View Interactive Agent Reports (${agentVersions.length})`}
            className={`pb-2 px-1 -mb-px border-b-2 transition inline-flex items-center gap-1.5 cursor-pointer ${
              viewMode === 'interactive'
                ? 'border-emerald-500 text-emerald-400 font-semibold'
                : 'border-transparent text-slate-400 hover:text-slate-200 hover:border-slate-700 font-medium'
            }`}
          >
            <Bot className="w-3.5 h-3.5" />
            <span>Agent</span>
            {agentVersions.length > 0 && (
              <span className={`text-[10px] px-1.5 rounded-full ${viewMode === 'interactive' ? 'bg-emerald-500/15 text-emerald-400' : 'bg-slate-800 text-slate-400'}`}>
                {agentVersions.length}
              </span>
            )}
          </button>
        </div>

        {activeVersions.length > 0 && (
          <div className="flex items-center gap-1.5 flex-wrap pb-2">
            <Select
              size="sm"
              searchable={false}
              value={String(activeArtifact?.id || activeVersions[0].id)}
              onChange={(val) => {
                setSelectedArtifactId(Number(val));
                setIsRenamingTitle(false);
              }}
              options={activeVersions.map((v, idx) => ({
                value: String(v.id),
                label: `v${v.version} · ${formatDateTime(v.created_at, { includeYear: false })}${v.scope !== scope ? ' · Holistic' : ''}${idx === 0 ? ' · Latest' : ''}`,
                badge: v.mode === 'interactive' ? 'Agent' : 'One-Shot',
              }))}
              className="w-auto min-w-[200px] max-w-[265px]"
              aria-label="Select report version"
            />
            {activeArtifact && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setRenameTitleInput(activeArtifact.title || '');
                    setIsRenamingTitle((v) => !v);
                  }}
                  title="Rename report version title"
                  className="p-1.5 rounded-md border border-slate-800 bg-slate-900/80 text-slate-400 hover:text-indigo-300 hover:border-indigo-500/40 transition cursor-pointer"
                >
                  <Pencil className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={handleDeleteVersion}
                  disabled={deletingVersion}
                  title={`Delete v${activeArtifact.version}`}
                  className="p-1.5 rounded-md border border-slate-800 bg-slate-900/80 text-slate-400 hover:text-rose-400 hover:border-rose-500/40 transition disabled:opacity-40 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </>
            )}
          </div>
        )}
      </div>

      {activeArtifact && (isRenamingTitle ? (
        <div className="flex items-center gap-1.5 bg-slate-900/70 border border-indigo-500/40 rounded-lg px-2.5 py-1.5">
          <input
            type="text"
            value={renameTitleInput}
            onChange={(e) => setRenameTitleInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleSaveRename();
              if (e.key === 'Escape') setIsRenamingTitle(false);
            }}
            placeholder="Report version title..."
            autoFocus
            className="flex-1 min-w-0 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-slate-100 focus:outline-none focus:border-indigo-500"
          />
          <button
            type="button"
            onClick={handleSaveRename}
            disabled={savingTitle || !renameTitleInput.trim()}
            className="p-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-40 cursor-pointer"
            title="Save title"
          >
            <Check className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setIsRenamingTitle(false)}
            className="p-1 rounded text-slate-400 hover:text-slate-200 cursor-pointer"
            title="Cancel"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      ) : (
        <div className="text-[11px] text-slate-400 truncate" title={activeArtifact.title}>
          <span className="text-slate-500">Title:</span> <span className="text-slate-300 font-medium">{activeArtifact.title}</span>
        </div>
      ))}

      <div className={`prose ${theme === 'dark' ? 'prose-invert' : ''} prose-sm max-w-none text-slate-300`}>
        {isDiagnosing && viewMode === 'one_shot' ? (
          <div className="py-12 flex flex-col items-center justify-center space-y-3">
            <RefreshCw className="w-8 h-8 text-indigo-500 animate-spin" />
            <p className="text-sm text-slate-400">
              Generating deep battery telemetry diagnosis for {scopeLabel} with LLM...
            </p>
          </div>
        ) : renderedMarkdown ? (
          <MarkdownView content={renderedMarkdown} />
        ) : (
          <div className="py-8 flex flex-col items-center justify-center text-center space-y-2">
            <FileText className="w-8 h-8 text-slate-600" />
            <p className="text-sm text-slate-400">
              {viewMode === 'interactive'
                ? `No Device Advisor Dossier for this report yet. Click "Audit Report" in the Device Advisor panel on the right.`
                : `No One-Shot diagnosis generated for ${scopeLabel} yet. Click "One-Shot" above to run it.`}
            </p>
          </div>
        )}
      </div>
    </Card>
  );
};
