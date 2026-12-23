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
  AlertCircle,
  Pencil,
  X
} from 'lucide-react';
import { ReportArtifact } from '../../types/api';
import { api } from '../../api/client';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';
import { useTheme } from '../ui/ThemeContext';
import { useTimezone } from '../ui/TimezoneContext';
import { MarkdownView } from '../ui/MarkdownView';
import { useDialog } from '../ui/DialogContext';

interface ReportCanvasProps {
  artifact: ReportArtifact;
  versionsInScope: ReportArtifact[];
  onSelectVersion: (artifact: ReportArtifact) => void;
  onBack: () => void;
  onRenameArtifact?: (artifactId: number, title: string) => Promise<void>;
  onDeleteArtifact: (artifactId: number) => Promise<void>;
}

export const ReportCanvas: React.FC<ReportCanvasProps> = ({
  artifact,
  versionsInScope,
  onSelectVersion,
  onBack,
  onRenameArtifact,
  onDeleteArtifact
}) => {
  const { confirm } = useDialog();
  const { theme } = useTheme();
  const { formatDateTime } = useTimezone();
  const [copiedMd, setCopiedMd] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);
  const [showDownloadMenu, setShowDownloadMenu] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isRenaming, setIsRenaming] = useState(false);
  const [renameText, setRenameText] = useState('');
  const [savingRename, setSavingRename] = useState(false);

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
    <div className="h-full flex flex-col overflow-hidden rounded-xl border border-indigo-500/30 bg-slate-950/90">
      {/* Row 1: Navigation + Full Readable Title + Non-Wrapping Compact Actions */}
      <div className="shrink-0 flex items-center justify-between gap-2 px-3 py-2.5 border-b border-slate-800 bg-slate-900/80">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <Button variant="ghost" size="sm" onClick={onBack} title="Back to Agent" className="shrink-0 px-2">
            <ArrowLeft className="w-4 h-4 sm:mr-1" />
            <span className="hidden sm:inline">Agent</span>
          </Button>
          <span className="text-slate-700 shrink-0">|</span>
          <div className="flex items-center gap-1.5 min-w-0 flex-1">
            <FileText className="w-4 h-4 text-indigo-400 shrink-0" />
            {isRenaming && onRenameArtifact ? (
              <div className="flex items-center gap-1 flex-1 min-w-0">
                <input
                  type="text"
                  value={renameText}
                  onChange={(e) => setRenameText(e.target.value)}
                  onKeyDown={async (e) => {
                    if (e.key === 'Enter' && renameText.trim()) {
                      setSavingRename(true);
                      try {
                        await onRenameArtifact(artifact.id, renameText.trim());
                        setIsRenaming(false);
                      } finally {
                        setSavingRename(false);
                      }
                    } else if (e.key === 'Escape') {
                      setIsRenaming(false);
                    }
                  }}
                  autoFocus
                  className="flex-1 min-w-0 bg-slate-950 border border-indigo-500 rounded px-2 py-0.5 text-xs text-slate-100 focus:outline-none"
                />
                <button
                  type="button"
                  disabled={savingRename || !renameText.trim()}
                  onClick={async () => {
                    if (!renameText.trim()) return;
                    setSavingRename(true);
                    try {
                      await onRenameArtifact(artifact.id, renameText.trim());
                      setIsRenaming(false);
                    } finally {
                      setSavingRename(false);
                    }
                  }}
                  className="p-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-40 cursor-pointer"
                  title="Save title"
                >
                  <Check className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => setIsRenaming(false)}
                  className="p-1 rounded text-slate-400 hover:text-slate-200 cursor-pointer"
                  title="Cancel"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            ) : (
              <>
                <span
                  className="text-xs sm:text-sm font-semibold text-slate-100 leading-snug line-clamp-2 break-words"
                  title={artifact.title}
                >
                  {artifact.title}
                </span>
                {onRenameArtifact && (
                  <button
                    type="button"
                    onClick={() => {
                      setRenameText(artifact.title || '');
                      setIsRenaming(true);
                    }}
                    className="p-1 rounded text-slate-400 hover:text-indigo-300 hover:bg-slate-800 shrink-0 cursor-pointer"
                    title="Rename report title"
                  >
                    <Pencil className="w-3.5 h-3.5" />
                  </button>
                )}
              </>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0 relative">
          <Button
            variant="outline"
            size="sm"
            onClick={handleCopyMarkdown}
            title="Copy Markdown"
            className="whitespace-nowrap px-2 2xl:px-2.5"
          >
            {copiedMd ? <Check className="w-3.5 h-3.5 2xl:mr-1 text-emerald-400" /> : <Copy className="w-3.5 h-3.5 2xl:mr-1" />}
            <span className="hidden 2xl:inline">{copiedMd ? 'Copied' : 'Copy MD'}</span>
          </Button>

          <div className="relative">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowDownloadMenu((v) => !v)}
              title="Export report"
              className="whitespace-nowrap px-2 2xl:px-2.5"
            >
              <Download className="w-3.5 h-3.5 2xl:mr-1" />
              <span className="hidden 2xl:inline">Export</span>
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

          <Button
            variant="outline"
            size="sm"
            onClick={handleShareLink}
            title="Copy shareable link"
            className="whitespace-nowrap px-2 2xl:px-2.5"
          >
            {copiedLink ? <Check className="w-3.5 h-3.5 2xl:mr-1 text-emerald-400" /> : <Share2 className="w-3.5 h-3.5 2xl:mr-1" />}
            <span className="hidden 2xl:inline">{copiedLink ? 'Link Copied' : 'Share'}</span>
          </Button>

          <Button
            variant="ghost"
            size="sm"
            onClick={handleDelete}
            disabled={isDeleting}
            title={`Delete v${artifact.version}`}
            className="text-rose-400 hover:text-rose-300 px-2"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Row 2: Styled Version Switcher & Compact Metadata */}
      <div className="shrink-0 px-3 py-1.5 border-b border-slate-800/70 bg-slate-900/45 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          {sortedVersions.length > 0 && (
            <Select
              size="sm"
              searchable={false}
              value={String(artifact.id)}
              onChange={(val) => {
                const chosen = sortedVersions.find((v) => v.id === Number(val));
                if (chosen) onSelectVersion(chosen);
              }}
              options={sortedVersions.map((v, idx) => ({
                value: String(v.id),
                label: `v${v.version} · ${formatDateTime(v.created_at, { includeYear: false })}${idx === 0 ? ' · Latest' : ''}`,
                badge: v.mode === 'interactive' ? 'Agent' : 'One-Shot',
              }))}
              className="w-auto min-w-[220px] max-w-[290px]"
              aria-label="Report version selector"
            />
          )}
          <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
            Scope: {artifact.scope}
          </span>
        </div>
        {artifact.metadata?.model && (
          <span className="text-[10px] font-mono text-slate-400 truncate max-w-[240px]" title={artifact.metadata.model}>
            {artifact.metadata.model}
          </span>
        )}
      </div>

      {/* Older Version Warning Banner */}
      {isOlderVersion && latestVersion && (
        <div className="shrink-0 px-4 py-2 bg-amber-500/10 border-b border-amber-500/30 flex items-center justify-between gap-2 text-xs text-amber-200">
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

      {/* Full-Pane Markdown Canvas */}
      <div className={`flex-1 min-h-0 p-5 sm:p-6 overflow-y-auto prose ${theme === 'dark' ? 'prose-invert' : ''} prose-sm max-w-none text-slate-200`}>
        <MarkdownView content={artifact.content_md || ''} />
      </div>
    </div>
  );
};
