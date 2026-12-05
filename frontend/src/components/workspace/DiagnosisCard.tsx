import React, { useState, useEffect, useMemo } from 'react';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';
import { Sparkles, RefreshCw, FileText, Download, ExternalLink, Bot } from 'lucide-react';
import { MarkdownView } from '../ui/MarkdownView';
import { useTheme } from '../ui/ThemeContext';
import { useTimezone } from '../ui/TimezoneContext';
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
  scope = 'all'
}) => {
  const { theme } = useTheme();
  const { formatDateTime } = useTimezone();
  const scopeLabel = SCOPE_LABELS[scope] || scope;

  const [viewMode, setViewMode] = useState<'one_shot' | 'interactive'>('one_shot');
  const [selectedArtifactId, setSelectedArtifactId] = useState<number | null>(null);

  // Always default back to One-Shot when switching reports or scopes
  useEffect(() => {
    setViewMode('one_shot');
    setSelectedArtifactId(null);
  }, [reportId, scope]);

  // Reset selected version when toggling mode
  useEffect(() => {
    setSelectedArtifactId(null);
  }, [viewMode]);

  const scopeArtifacts = useMemo(
    () => artifacts.filter((a) => a.scope === scope),
    [artifacts, scope]
  );
  const oneShotVersions = useMemo(
    () => scopeArtifacts.filter((a) => a.mode === 'one_shot').sort((a, b) => b.version - a.version),
    [scopeArtifacts]
  );
  const agentVersions = useMemo(
    () => scopeArtifacts.filter((a) => a.mode === 'interactive').sort((a, b) => b.version - a.version),
    [scopeArtifacts]
  );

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

  return (
    <Card className="@container p-4 sm:p-5 flex flex-col space-y-3">
      {/* Row 1: Single-Line Top Bar */}
      <div className="flex items-center justify-between gap-2 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden">
          <Sparkles className="w-4 h-4 text-indigo-400 shrink-0" />
          <h3 className="text-sm font-semibold text-slate-100 truncate">AI Diagnostic Summary</h3>
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 font-medium whitespace-nowrap shrink-0">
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
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-slate-800">
        <div className="inline-flex items-center rounded-lg bg-slate-900/90 border border-slate-800 p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setViewMode('one_shot')}
            className={`px-2.5 py-1 rounded-md font-medium transition inline-flex items-center gap-1.5 cursor-pointer ${
              viewMode === 'one_shot'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Sparkles className="w-3 h-3" />
            <span>One-Shot</span>
            {oneShotVersions.length > 0 && (
              <span className={`text-[10px] px-1 rounded ${viewMode === 'one_shot' ? 'bg-indigo-500/50 text-white' : 'bg-slate-800 text-slate-400'}`}>
                {oneShotVersions.length}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setViewMode('interactive')}
            className={`px-2.5 py-1 rounded-md font-medium transition inline-flex items-center gap-1.5 cursor-pointer ${
              viewMode === 'interactive'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Bot className="w-3 h-3" />
            <span>Agent</span>
            {agentVersions.length > 0 && (
              <span className={`text-[10px] px-1 rounded ${viewMode === 'interactive' ? 'bg-emerald-500/50 text-white' : 'bg-slate-800 text-slate-400'}`}>
                {agentVersions.length}
              </span>
            )}
          </button>
        </div>

        {activeVersions.length > 0 && (
          <Select
            size="sm"
            searchable={false}
            value={String(activeArtifact?.id || activeVersions[0].id)}
            onChange={(val) => setSelectedArtifactId(Number(val))}
            options={activeVersions.map((v, idx) => ({
              value: String(v.id),
              label: `v${v.version} · ${formatDateTime(v.created_at, { includeYear: false })}${idx === 0 ? ' · Latest' : ''}`,
              badge: v.mode === 'interactive' ? 'Agent' : 'One-Shot',
            }))}
            className="w-auto min-w-[210px] max-w-[275px]"
            aria-label="Select report version"
          />
        )}
      </div>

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
                ? `No Interactive Agent report for ${scopeLabel} yet. Run the Interactive Agent in the right panel to generate one.`
                : `No One-Shot diagnosis generated for ${scopeLabel} yet. Click "One-Shot" above to run it.`}
            </p>
          </div>
        )}
      </div>
    </Card>
  );
};
