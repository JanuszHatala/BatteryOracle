import React from 'react';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Sparkles, RefreshCw, FileText, Download, ExternalLink } from 'lucide-react';
import { MarkdownView } from '../ui/MarkdownView';
import { useTheme } from '../ui/ThemeContext';

interface DiagnosisCardProps {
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
  diagnosisMarkdown,
  analysisMode,
  artifactId,
  artifactVersion,
  isDiagnosing,
  onDiagnose,
  onExportMarkdown,
  onOpenInCanvas,
  scope = 'all'
}) => {
  const { theme } = useTheme();
  const scopeLabel = SCOPE_LABELS[scope] || scope;

  return (
    <Card className="@container p-4 sm:p-5 flex flex-col space-y-3">
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-2.5 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden">
          <Sparkles className="w-4 h-4 text-indigo-400 shrink-0" />
          <h3 className="text-sm font-semibold text-slate-100 truncate">AI Diagnostic Summary</h3>
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 font-medium whitespace-nowrap shrink-0">
            {scopeLabel}
          </span>
          {diagnosisMarkdown && analysisMode && (
            <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium whitespace-nowrap shrink-0 ${
              analysisMode === 'interactive'
                ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                : 'bg-slate-800 text-slate-400 border-slate-700'
            }`}>
              {artifactVersion ? `v${artifactVersion}` : ''}
              <span className="hidden @[480px]:inline">
                {artifactVersion ? ' · ' : ''}{analysisMode === 'interactive' ? 'Agent' : 'One-Shot'}
              </span>
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {diagnosisMarkdown && artifactId && onOpenInCanvas && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => onOpenInCanvas(artifactId)}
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
            onClick={onExportMarkdown}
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
            onClick={onDiagnose}
            disabled={isDiagnosing}
            title={diagnosisMarkdown ? 'Re-run One-Shot Diagnosis' : 'Run One-Shot Diagnosis'}
            aria-label={diagnosisMarkdown ? 'Re-run One-Shot Diagnosis' : 'Run One-Shot Diagnosis'}
            className="whitespace-nowrap px-2 py-1"
          >
            <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${isDiagnosing ? 'animate-spin' : ''}`} />
            <span className="hidden @[520px]:inline ml-1">{diagnosisMarkdown ? 'Re-Run' : 'Diagnose'}</span>
          </Button>
        </div>
      </div>

      <div className={`prose ${theme === 'dark' ? 'prose-invert' : ''} prose-sm max-w-none text-slate-300`}>
        {isDiagnosing ? (
          <div className="py-12 flex flex-col items-center justify-center space-y-3">
            <RefreshCw className="w-8 h-8 text-indigo-500 animate-spin" />
            <p className="text-sm text-slate-400">
              Generating deep battery telemetry diagnosis for {scopeLabel} with LLM...
            </p>
          </div>
        ) : diagnosisMarkdown ? (
          <MarkdownView content={diagnosisMarkdown} />
        ) : (
          <div className="py-8 flex flex-col items-center justify-center text-center space-y-2">
            <FileText className="w-8 h-8 text-slate-600" />
            <p className="text-sm text-slate-400">
              No diagnosis generated for {scopeLabel} yet. Click "One-Shot Diagnosis" above or start the Interactive Agent in the right pane.
            </p>
          </div>
        )}
      </div>
    </Card>
  );
};
