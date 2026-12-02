import React, { useState, useEffect } from 'react';
import { Card } from '../ui/Card';
import { Button } from '../ui/Button';
import { Sparkles, RefreshCw, FileText, Download, Bot, ExternalLink } from 'lucide-react';
import { MarkdownView } from '../ui/MarkdownView';
import { InteractiveInvestigationPanel } from './InteractiveInvestigationPanel';
import { useTheme } from '../ui/ThemeContext';

interface DiagnosisCardProps {
  reportId: number;
  deviceInfo?: string;
  diagnosisMarkdown?: string;
  analysisMode?: 'one_shot' | 'interactive';
  artifactId?: number | null;
  artifactVersion?: number | null;
  initialOpenArtifactId?: number | null;
  onClearInitialArtifact?: () => void;
  isDiagnosing: boolean;
  onDiagnose: () => void;
  onExportMarkdown: () => void;
  onInvestigationCompleted: () => void;
  scope?: string;
  customStart?: string;
  customEnd?: string;
  chatEnterMode?: 'newline' | 'send';
  onChangeEnterMode?: (mode: 'newline' | 'send') => void;
  onInspectBrain?: (deviceKey?: string) => void;
}

const SCOPE_LABELS: Record<string, string> = {
  all: 'Full Timeline',
  night: '🌙 Night Drain',
  screen_off: '📱 Screen Off',
  custom: '⏱️ Custom Window'
};

export const DiagnosisCard: React.FC<DiagnosisCardProps> = ({
  reportId,
  deviceInfo,
  diagnosisMarkdown,
  analysisMode,
  artifactId,
  artifactVersion,
  initialOpenArtifactId,
  onClearInitialArtifact,
  isDiagnosing,
  onDiagnose,
  onExportMarkdown,
  onInvestigationCompleted,
  scope = 'all',
  customStart,
  customEnd,
  chatEnterMode,
  onChangeEnterMode,
  onInspectBrain
}) => {
  const { theme } = useTheme();
  const scopeLabel = SCOPE_LABELS[scope] || scope;
  const [showInteractive, setShowInteractive] = useState(Boolean(initialOpenArtifactId));
  const [requestedArtifactId, setRequestedArtifactId] = useState<number | null>(initialOpenArtifactId || null);

  useEffect(() => {
    if (initialOpenArtifactId) {
      setRequestedArtifactId(initialOpenArtifactId);
      setShowInteractive(true);
    }
  }, [initialOpenArtifactId]);

  const handleOpenCanvas = () => {
    if (artifactId) {
      setRequestedArtifactId(artifactId);
    }
    setShowInteractive(true);
  };

  return (
    <Card className="p-5 flex flex-col space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Sparkles className="w-5 h-5 text-indigo-400" />
          <h3 className="text-base font-semibold text-slate-100">AI Diagnostic Summary</h3>
          <span className="text-xs px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 font-medium">
            {scopeLabel}
          </span>
          {diagnosisMarkdown && analysisMode && (
            <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${
              analysisMode === 'interactive'
                ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                : 'bg-slate-800 text-slate-400 border-slate-700'
            }`}>
              {artifactVersion ? `v${artifactVersion} · ` : ''}{analysisMode === 'interactive' ? 'Interactive Agent' : 'One-Shot'}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!showInteractive && diagnosisMarkdown && artifactId && (
            <Button
              variant="outline"
              size="sm"
              onClick={handleOpenCanvas}
            >
              <ExternalLink className="w-4 h-4 mr-1.5 text-indigo-400" />
              Open Canvas
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={onExportMarkdown}
          >
            <Download className="w-4 h-4 mr-1.5" />
            Export Markdown
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowInteractive((v) => !v)}
            disabled={isDiagnosing}
          >
            <Bot className="w-4 h-4 mr-1.5 text-indigo-400" />
            {showInteractive ? 'Hide Investigation' : 'Interactive Investigation'}
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={onDiagnose}
            disabled={isDiagnosing}
          >
            <RefreshCw className={`w-4 h-4 mr-1.5 ${isDiagnosing ? 'animate-spin' : ''}`} />
            {diagnosisMarkdown ? 'One-Shot Re-Run' : 'One-Shot Diagnosis'}
          </Button>
        </div>
      </div>

      {showInteractive ? (
        <InteractiveInvestigationPanel
          reportId={reportId}
          deviceInfo={deviceInfo}
          scope={scope}
          customStart={customStart}
          customEnd={customEnd}
          chatEnterMode={chatEnterMode}
          onChangeEnterMode={onChangeEnterMode}
          initialArtifactId={requestedArtifactId}
          onClearInitialArtifact={() => {
            setRequestedArtifactId(null);
            onClearInitialArtifact?.();
          }}
          onCompleted={() => {
            onInvestigationCompleted();
          }}
          onClose={() => setShowInteractive(false)}
          onInspectBrain={onInspectBrain}
        />
      ) : (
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
                No diagnosis generated for {scopeLabel} yet. Click "One-Shot Diagnosis" or "Interactive Investigation" above.
              </p>
            </div>
          )}
        </div>
      )}
    </Card>
  );
};
