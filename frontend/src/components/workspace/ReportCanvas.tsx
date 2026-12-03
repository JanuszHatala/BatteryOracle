import React, { useState } from 'react';
import {
  ArrowLeft,
  Copy,
  Check,
  Download,
  Printer,
  Share2,
  Trash2,
  FileText,
  AlertCircle
} from 'lucide-react';
import { ReportArtifact } from '../../types/api';
import { api } from '../../api/client';
import { Button } from '../ui/Button';
import { useTheme } from '../ui/ThemeContext';
import { useTimezone } from '../ui/TimezoneContext';
import { MarkdownView } from '../ui/MarkdownView';
import { useDialog } from '../ui/DialogContext';

interface ReportCanvasProps {
  artifact: ReportArtifact;
  versionsInScope: ReportArtifact[];
  onSelectVersion: (artifact: ReportArtifact) => void;
  onBack: () => void;
  onDeleteArtifact: (artifactId: number) => Promise<void>;
}

export const ReportCanvas: React.FC<ReportCanvasProps> = ({
  artifact,
  versionsInScope,
  onSelectVersion,
  onBack,
  onDeleteArtifact
}) => {
  const { confirm } = useDialog();
  const { theme } = useTheme();
  const { formatDateTime } = useTimezone();
  const [copiedMd, setCopiedMd] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const [showDownloadMenu, setShowDownloadMenu] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const sortedVersions = [...versionsInScope].sort((a, b) => b.version - a.version);
  const latestVersion = sortedVersions[0];
  const isOlderVersion = latestVersion && latestVersion.id !== artifact.id;

  const handleCopyMarkdown = async () => {
    try {
      await navigator.clipboard.writeText(artifact.content_md || '');
      setCopiedMd(true);
      setTimeout(() => setCopiedMd(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  const handleShareLink = async () => {
    const url = `${window.location.origin}${window.location.pathname}?report=${artifact.report_id}&scope=${encodeURIComponent(artifact.scope)}&artifact=${artifact.id}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 2000);
    } catch {
      window.history.replaceState(null, '', `?report=${artifact.report_id}&scope=${encodeURIComponent(artifact.scope)}&artifact=${artifact.id}`);
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 2000);
    }
  };

  const handlePrintPdf = async () => {
    setShowDownloadMenu(false);
    try {
      const exportUrl = api.getArtifactExportUrl(artifact.id, 'html');
      const res = await fetch(exportUrl);
      const htmlText = await res.text();
      const win = window.open('', '_blank', 'width=960,height=800');
      if (!win) return;
      win.document.open();
      win.document.write(htmlText);
      win.document.close();
      win.focus();
      setTimeout(() => {
        win.print();
      }, 250);
    } catch {
      window.open(api.getArtifactExportUrl(artifact.id, 'html'), '_blank');
    }
  };

  const handleDownloadFormat = (fmt: 'md' | 'html' | 'json') => {
    setShowDownloadMenu(false);
    window.open(api.getArtifactExportUrl(artifact.id, fmt), '_blank');
  };

  const handleDelete = async () => {
    const ok = await confirm({
      title: `Delete Report v${artifact.version}?`,
      message: `This will permanently remove v${artifact.version} (${artifact.mode === 'interactive' ? 'Interactive' : 'One-Shot'}) from the Artifacts Library.`,
      confirmLabel: 'Delete Version',
      variant: 'danger'
    });
    if (!ok) return;
    setIsDeleting(true);
    try {
      await onDeleteArtifact(artifact.id);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="rounded-xl border border-indigo-500/30 bg-slate-950/90 flex flex-col overflow-hidden">
      {/* Top Canvas Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-800 bg-slate-900/80">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <Button variant="ghost" size="sm" onClick={onBack}>
            <ArrowLeft className="w-4 h-4 mr-1" />
            Back to Agent
          </Button>
          <span className="text-slate-700">|</span>
          <div className="flex items-center gap-1.5 min-w-0">
            <FileText className="w-4 h-4 text-indigo-400 shrink-0" />
            <span className="text-sm font-semibold text-slate-100 truncate max-w-[260px]" title={artifact.title}>
              {artifact.title}
            </span>
          </div>

          {sortedVersions.length > 0 && (
            <select
              value={artifact.id}
              onChange={(e) => {
                const chosen = sortedVersions.find((v) => v.id === Number(e.target.value));
                if (chosen) onSelectVersion(chosen);
              }}
              className="text-xs px-2.5 py-1 rounded-md bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-indigo-500"
              aria-label="Report version selector"
            >
              {sortedVersions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version} · {v.mode === 'interactive' ? 'Interactive' : 'One-Shot'} · {formatDateTime(v.created_at)}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 relative">
          <Button variant="outline" size="sm" onClick={handleCopyMarkdown}>
            {copiedMd ? <Check className="w-3.5 h-3.5 mr-1 text-emerald-400" /> : <Copy className="w-3.5 h-3.5 mr-1" />}
            {copiedMd ? 'Copied' : 'Copy MD'}
          </Button>

          <div className="relative">
            <Button variant="outline" size="sm" onClick={() => setShowDownloadMenu((v) => !v)}>
              <Download className="w-3.5 h-3.5 mr-1" />
              Export
            </Button>
            {showDownloadMenu && (
              <div className="absolute right-0 mt-1 w-44 rounded-lg border border-slate-700 bg-slate-900 shadow-xl z-20 py-1 text-xs">
                <button
                  type="button"
                  onClick={() => handleDownloadFormat('md')}
                  className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                >
                  <Download className="w-3.5 h-3.5 text-indigo-400" />
                  Markdown (.md)
                </button>
                <button
                  type="button"
                  onClick={() => handleDownloadFormat('html')}
                  className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                >
                  <Download className="w-3.5 h-3.5 text-indigo-400" />
                  HTML (.html)
                </button>
                <button
                  type="button"
                  onClick={() => handleDownloadFormat('json')}
                  className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                >
                  <Download className="w-3.5 h-3.5 text-indigo-400" />
                  JSON (.json)
                </button>
                <div className="border-t border-slate-800 my-1" />
                <button
                  type="button"
                  onClick={handlePrintPdf}
                  className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                >
                  <Printer className="w-3.5 h-3.5 text-emerald-400" />
                  Print / Save PDF
                </button>
              </div>
            )}
          </div>

          <Button variant="outline" size="sm" onClick={handleShareLink}>
            {copiedLink ? <Check className="w-3.5 h-3.5 mr-1 text-emerald-400" /> : <Share2 className="w-3.5 h-3.5 mr-1" />}
            {copiedLink ? 'Link Copied' : 'Share'}
          </Button>

          <Button variant="ghost" size="sm" onClick={handleDelete} disabled={isDeleting} className="text-rose-400 hover:text-rose-300">
            <Trash2 className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Older Version Warning Banner */}
      {isOlderVersion && latestVersion && (
        <div className="px-4 py-2 bg-amber-500/10 border-b border-amber-500/30 flex items-center justify-between gap-2 text-xs text-amber-200">
          <div className="flex items-center gap-1.5">
            <AlertCircle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
            <span>You are viewing an older version (v{artifact.version}). Follow-up agent chat uses the latest version (v{latestVersion.version}).</span>
          </div>
          <button
            type="button"
            onClick={() => onSelectVersion(latestVersion)}
            className="text-amber-300 underline hover:text-amber-200 font-medium shrink-0"
          >
            Jump to Latest (v{latestVersion.version})
          </button>
        </div>
      )}

      {/* Metadata Strip */}
      <div className="px-5 py-2 border-b border-slate-800/70 bg-slate-950/60 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
        <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-medium">
          v{artifact.version}
        </span>
        <span className={`px-2 py-0.5 rounded-full border font-medium ${
          artifact.mode === 'interactive'
            ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
            : 'bg-slate-800 text-slate-300 border-slate-700'
        }`}>
          {artifact.mode === 'interactive' ? 'Interactive Agent' : 'One-Shot'}
        </span>
        <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
          Scope: {artifact.scope}
        </span>
        <span>Created: {formatDateTime(artifact.created_at)}</span>
        {artifact.metadata?.model && (
          <span>Model: <code className="text-slate-300">{artifact.metadata.model}</code></span>
        )}
      </div>

      {/* Full-Pane Markdown Canvas */}
      <div className={`p-6 overflow-y-auto max-h-[75vh] prose ${theme === 'dark' ? 'prose-invert' : ''} prose-sm max-w-none text-slate-200`}>
        <MarkdownView content={artifact.content_md || ''} />
      </div>
    </div>
  );
};
