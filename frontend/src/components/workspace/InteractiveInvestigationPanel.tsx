import React, { useState, useEffect } from 'react';
import { api } from '../../api/client';
import {
  AgentQuestion,
  AgentAnswerItem,
  AgentToolInfo,
  ContextStats,
  AgentStreamEvent
} from '../../types/api';
import { Button } from '../ui/Button';
import { MarkdownView } from '../ui/MarkdownView';
import { useDialog } from '../ui/DialogContext';
import {
  Bot,
  Brain,
  CheckCircle2,
  Loader2,
  Send,
  ShieldAlert,
  Sliders,
  Sparkles,
  Wrench,
  Minimize2,
  FileText,
  ChevronDown,
  ChevronRight,
  X
} from 'lucide-react';

interface InteractiveInvestigationPanelProps {
  reportId: number;
  deviceInfo?: string;
  scope: string;
  customStart?: string;
  customEnd?: string;
  onCompleted: () => void;
  onClose: () => void;
  onInspectBrain?: (deviceKey?: string) => void;
}

interface InvestigationStep {
  id: string;
  kind: 'init' | 'reasoning' | 'tool' | 'compacted' | 'error';
  title: string;
  detail?: string;
  resultPreview?: string;
  toolName?: string;
  status: 'in_progress' | 'done';
}

export const InteractiveInvestigationPanel: React.FC<InteractiveInvestigationPanelProps> = ({
  reportId,
  deviceInfo,
  scope,
  customStart,
  customEnd,
  onCompleted,
  onClose,
  onInspectBrain
}) => {
  const { showError } = useDialog();
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [status, setStatus] = useState<'idle' | 'running' | 'awaiting_user' | 'awaiting_approval' | 'completed' | 'error'>('idle');
  const [modelLabel, setModelLabel] = useState<string>('');
  const [steps, setSteps] = useState<InvestigationStep[]>([]);
  const [traceExpanded, setTraceExpanded] = useState<boolean>(false);
  const [questions, setQuestions] = useState<AgentQuestion[]>([]);
  const [findingsSoFar, setFindingsSoFar] = useState<string>('');
  const [answers, setAnswers] = useState<Record<string, { answer: string; notes: string }>>({});
  const [pendingApproval, setPendingApproval] = useState<{ tool: string; args: Record<string, any>; thought?: string } | null>(null);
  const [contextStats, setContextStats] = useState<ContextStats | null>(null);
  const [interimSummary, setInterimSummary] = useState<string>('');
  const [memoryUpdates, setMemoryUpdates] = useState<Array<Record<string, any>>>([]);
  const [tools, setTools] = useState<AgentToolInfo[]>([]);
  const [toolOverrides, setToolOverrides] = useState<Record<string, 'auto' | 'ask' | 'disabled'>>({});
  const [showToolConfig, setShowToolConfig] = useState(false);
  const [compacting, setCompacting] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [slashInput, setSlashInput] = useState('');

  useEffect(() => {
    api.getAgentTools()
      .then((res) => {
        setTools(res.tools || []);
        const map: Record<string, 'auto' | 'ask' | 'disabled'> = {};
        (res.tools || []).forEach((t) => { map[t.id] = t.policy; });
        setToolOverrides(map);
      })
      .catch(() => {});
  }, []);

  const markAllStepsDone = () => {
    setSteps((prev) => prev.map((s) => (s.status === 'in_progress' ? { ...s, status: 'done' } : s)));
  };

  const pushActiveStep = (step: Omit<InvestigationStep, 'id' | 'status'>, initialStatus: 'in_progress' | 'done' = 'in_progress') => {
    setSteps((prev) => [
      ...prev.map((s) => (s.status === 'in_progress' ? { ...s, status: 'done' as const } : s)),
      { ...step, id: `${Date.now()}-${Math.random()}`, status: initialStatus }
    ]);
  };

  const handleStreamEvent = (ev: AgentStreamEvent) => {
    if (ev.context_stats) {
      setContextStats(ev.context_stats);
    }
    if (ev.type === 'session_created') {
      if (ev.session_id) setSessionId(ev.session_id);
      if (ev.model) setModelLabel(`${ev.provider ? ev.provider + ' · ' : ''}${ev.model}`);
      pushActiveStep({ kind: 'init', title: 'Investigation initialized', detail: ev.model ? `Model: ${ev.model}` : undefined }, 'done');
    } else if (ev.type === 'step') {
      pushActiveStep({ kind: 'reasoning', title: ev.message || 'Agent reasoning...' }, 'in_progress');
    } else if (ev.type === 'tool_start') {
      pushActiveStep(
        {
          kind: 'tool',
          toolName: ev.tool,
          title: `Running ${ev.tool}`,
          detail: ev.thought || JSON.stringify(ev.args || {})
        },
        'in_progress'
      );
    } else if (ev.type === 'tool_result') {
      setSteps((prev) => {
        const idx = [...prev].reverse().findIndex((s) => s.kind === 'tool' && s.toolName === ev.tool && s.status === 'in_progress');
        if (idx === -1) {
          return [
            ...prev.map((s) => (s.status === 'in_progress' ? { ...s, status: 'done' as const } : s)),
            {
              id: `${Date.now()}-${Math.random()}`,
              kind: 'tool',
              toolName: ev.tool,
              title: `Completed ${ev.tool}`,
              resultPreview: ev.preview,
              status: 'done'
            }
          ];
        }
        const realIdx = prev.length - 1 - idx;
        return prev.map((s, i) =>
          i === realIdx
            ? { ...s, title: `Completed ${ev.tool}`, resultPreview: ev.preview, status: 'done' as const }
            : s
        );
      });
    } else if (ev.type === 'context_compacted') {
      pushActiveStep({ kind: 'compacted', title: `Context compacted (~${ev.before} -> ~${ev.after} tokens)` }, 'done');
    } else if (ev.type === 'tool_approval_required') {
      markAllStepsDone();
      setPendingApproval({ tool: ev.tool || '', args: ev.args || {}, thought: ev.thought });
      setStatus('awaiting_approval');
    } else if (ev.type === 'questions') {
      markAllStepsDone();
      setQuestions(ev.questions || []);
      setFindingsSoFar(ev.findings_so_far || '');
      const initAns: Record<string, { answer: string; notes: string }> = {};
      (ev.questions || []).forEach((q) => {
        initAns[q.id] = { answer: '', notes: '' };
      });
      setAnswers(initAns);
      setStatus('awaiting_user');
    } else if (ev.type === 'completed') {
      markAllStepsDone();
      setTraceExpanded(false);
      setMemoryUpdates(ev.memory_updates || []);
      setStatus('completed');
      onCompleted();
    } else if (ev.type === 'error') {
      pushActiveStep({ kind: 'error', title: 'Investigation Error', detail: ev.message || 'Unknown error' }, 'done');
      setStatus('error');
      showError(ev.detail || ev.message || 'Interactive investigation failed', 'Interactive Agent');
    }
  };

  const handleStart = async () => {
    setStatus('running');
    setSteps([]);
    setTraceExpanded(false);
    setQuestions([]);
    setPendingApproval(null);
    setMemoryUpdates([]);
    setInterimSummary('');
    try {
      await api.startAgentInvestigationStream(
        reportId,
        { scope, custom_start: customStart, custom_end: customEnd, tool_policy_overrides: toolOverrides },
        handleStreamEvent
      );
    } catch (err) {
      setStatus('error');
      showError(err, 'Starting Interactive Investigation');
    }
  };

  useEffect(() => {
    if (status === 'idle') {
      handleStart();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmitAnswers = async (forceFinalize = false) => {
    if (!sessionId) return;
    setStatus('running');
    const payload: AgentAnswerItem[] = questions.map((q) => ({
      question_id: q.id,
      question: q.question,
      answer: answers[q.id]?.answer || (forceFinalize ? '(skipped)' : 'Not sure'),
      notes: answers[q.id]?.notes || ''
    }));
    setQuestions([]);
    try {
      await api.submitAgentAnswersStream(sessionId, payload, forceFinalize, handleStreamEvent);
    } catch (err) {
      setStatus('error');
      showError(err, 'Submitting Answers');
    }
  };

  const handleApproveTool = async (decision: 'allow_once' | 'always_allow' | 'deny') => {
    if (!sessionId) return;
    const toolName = pendingApproval?.tool;
    setPendingApproval(null);
    setStatus('running');
    if (decision === 'always_allow' && toolName) {
      setToolOverrides((prev) => ({ ...prev, [toolName]: 'auto' }));
    }
    try {
      await api.approveAgentToolStream(sessionId, decision, handleStreamEvent);
    } catch (err) {
      setStatus('error');
      showError(err, 'Tool Approval');
    }
  };

  const handleCompact = async () => {
    if (!sessionId) return;
    setCompacting(true);
    try {
      const res = await api.compactAgentSession(sessionId);
      if (res.compacted) {
        pushActiveStep({ kind: 'compacted', title: `Manual /compact (~${res.before_tokens_est} -> ~${res.after_tokens_est} tokens)` }, 'done');
        if (res.context_stats) setContextStats(res.context_stats);
      } else {
        pushActiveStep({ kind: 'compacted', title: res.reason || 'Context already compact' }, 'done');
      }
    } catch (err) {
      showError(err, 'Compacting Context');
    } finally {
      setCompacting(false);
    }
  };

  const handleSummarize = async () => {
    if (!sessionId) return;
    setSummarizing(true);
    try {
      const res = await api.summarizeAgentSession(sessionId);
      setInterimSummary(res.summary_markdown);
    } catch (err) {
      showError(err, 'Summarizing Findings');
    } finally {
      setSummarizing(false);
    }
  };

  const handleSlashCommand = (e: React.FormEvent) => {
    e.preventDefault();
    const cmd = slashInput.trim().toLowerCase();
    setSlashInput('');
    if (cmd === '/compact') handleCompact();
    else if (cmd === '/summarize') handleSummarize();
  };

  const deviceKey = (deviceInfo || '').split('|')[0].trim() || 'Android Device';

  return (
    <div className="rounded-xl border border-indigo-500/30 bg-slate-950/80 p-4 space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Bot className="w-5 h-5 text-indigo-400" />
          <span className="font-semibold text-sm text-slate-100">Interactive Agentic Investigation</span>
          {modelLabel && (
            <span className="text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
              {modelLabel}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {sessionId && (
            <>
              <Button variant="outline" size="sm" onClick={handleCompact} disabled={compacting || status === 'running'}>
                <Minimize2 className="w-3.5 h-3.5 mr-1" />
                {compacting ? 'Compacting...' : '/compact'}
              </Button>
              <Button variant="outline" size="sm" onClick={handleSummarize} disabled={summarizing || status === 'running'}>
                <FileText className="w-3.5 h-3.5 mr-1" />
                {summarizing ? 'Summarizing...' : '/summarize'}
              </Button>
            </>
          )}
          <Button variant="outline" size="sm" onClick={() => setShowToolConfig((v) => !v)}>
            <Sliders className="w-3.5 h-3.5 mr-1" />
            Tools
          </Button>
          {onInspectBrain && (
            <Button variant="outline" size="sm" onClick={() => onInspectBrain(deviceKey)}>
              <Brain className="w-3.5 h-3.5 mr-1 text-amber-400" />
              Brain
            </Button>
          )}
          <button
            onClick={onClose}
            className="p-1 text-slate-400 hover:text-slate-200 rounded"
            title="Close Investigation Panel"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Per-session tool overrides */}
      {showToolConfig && tools.length > 0 && (
        <div className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 space-y-2">
          <div className="text-xs font-medium text-slate-300">Session Tool Policies</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {tools.map((t) => (
              <div key={t.id} className="flex items-center justify-between gap-2 text-xs bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                <span className="text-slate-200 truncate" title={t.description}>{t.name}</span>
                <select
                  value={toolOverrides[t.id] || t.policy}
                  onChange={(e) => setToolOverrides((prev) => ({ ...prev, [t.id]: e.target.value as any }))}
                  className="bg-slate-900 text-slate-200 border border-slate-700 rounded px-1.5 py-0.5 text-[11px]"
                >
                  <option value="auto">Auto</option>
                  <option value="ask">Ask</option>
                  <option value="disabled">Disabled</option>
                </select>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Segmented Context Occupancy Bar */}
      {contextStats && (
        <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800 space-y-1.5">
          <div className="flex items-center justify-between text-[11px] text-slate-400">
            <span>
              Context Occupancy: <strong className="text-slate-200">{contextStats.total_used.toLocaleString()}</strong> / {contextStats.soft_budget.toLocaleString()} soft budget ({contextStats.usage_pct_of_budget}%)
            </span>
            <span>Model Window: {contextStats.model_context_limit.toLocaleString()} ({contextStats.usage_pct_of_model}%)</span>
          </div>
          <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden flex">
            {[
              { key: 'system_tools', color: 'bg-slate-500', label: 'System' },
              { key: 'telemetry_digest', color: 'bg-indigo-500', label: 'Telemetry' },
              { key: 'agent_brain', color: 'bg-amber-500', label: 'Brain' },
              { key: 'working_digest', color: 'bg-emerald-500', label: 'Digest' },
              { key: 'tool_outputs', color: 'bg-cyan-500', label: 'Tools' },
              { key: 'qa_history', color: 'bg-purple-500', label: 'Q&A' }
            ].map((b) => {
              const val = contextStats.buckets[b.key as keyof ContextStats['buckets']] || 0;
              const pct = Math.min(100, (val / Math.max(1, contextStats.soft_budget)) * 100);
              return pct > 0 ? (
                <div key={b.key} style={{ width: `${pct}%` }} className={`${b.color} h-full`} title={`${b.label}: ~${val} tokens`} />
              ) : null;
            })}
          </div>
          <div className="flex flex-wrap gap-3 text-[10px] text-slate-400">
            <span>Sys: {contextStats.buckets.system_tools}t</span>
            <span className="text-indigo-400">Tel: {contextStats.buckets.telemetry_digest}t</span>
            <span className="text-amber-400">Brain: {contextStats.buckets.agent_brain}t</span>
            <span className="text-emerald-400">Digest: {contextStats.buckets.working_digest}t</span>
            <span className="text-cyan-400">Tools: {contextStats.buckets.tool_outputs}t</span>
            <span className="text-purple-400">Q&A: {contextStats.buckets.qa_history}t</span>
          </div>
        </div>
      )}

      {/* Progressive Collapsible Agent Steps */}
      {(() => {
        const activeStep = steps.find((s) => s.status === 'in_progress');
        const doneSteps = steps.filter((s) => s.status === 'done');
        const toolsUsed = Array.from(new Set(doneSteps.filter((s) => s.kind === 'tool' && s.toolName).map((s) => s.toolName!)));
        const summaryLabel = `${doneSteps.length} step${doneSteps.length === 1 ? '' : 's'} completed` +
          (toolsUsed.length > 0 ? ` · ${toolsUsed.length} tool${toolsUsed.length === 1 ? '' : 's'} (${toolsUsed.join(', ')})` : '');

        return (
          <div className="space-y-2">
            {doneSteps.length > 0 && (
              <div className="rounded-lg border border-slate-800/80 bg-slate-900/50">
                <button
                  type="button"
                  onClick={() => setTraceExpanded((v) => !v)}
                  className="w-full flex items-center justify-between px-3 py-1.5 text-xs text-slate-400 hover:text-slate-200 transition"
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    {traceExpanded ? <ChevronDown className="w-3.5 h-3.5 shrink-0" /> : <ChevronRight className="w-3.5 h-3.5 shrink-0" />}
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400/80 shrink-0" />
                    <span className="truncate font-medium">Agent Trace · {summaryLabel}</span>
                  </div>
                  <span className="text-[11px] text-slate-500 shrink-0 ml-2">
                    {traceExpanded ? 'Hide' : 'Details'}
                  </span>
                </button>
                {traceExpanded && (
                  <div className="border-t border-slate-800/80 p-2 space-y-1.5 max-h-56 overflow-y-auto text-xs">
                    {doneSteps.map((item) => (
                      <div key={item.id} className="flex items-start gap-2 text-slate-300 bg-slate-950/60 px-2.5 py-1.5 rounded border border-slate-800/60">
                        <Wrench className="w-3.5 h-3.5 mt-0.5 text-slate-400 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="font-medium text-slate-200">{item.title}</div>
                          {item.detail && <div className="text-slate-400 break-words">{item.detail}</div>}
                          {item.resultPreview && <div className="text-slate-500 text-[11px] mt-0.5 break-words">{item.resultPreview}</div>}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {status === 'running' && (
              activeStep ? (
                <div className="flex items-start gap-2 text-xs bg-indigo-500/10 border border-indigo-500/30 px-3 py-2 rounded-lg text-indigo-200">
                  <Loader2 className="w-4 h-4 mt-0.5 animate-spin text-indigo-400 shrink-0" />
                  <div className="min-w-0">
                    <div className="font-medium">{activeStep.title}</div>
                    {activeStep.detail && <div className="text-indigo-300/80 mt-0.5">{activeStep.detail}</div>}
                  </div>
                </div>
              ) : (
                <div className="flex items-center gap-2 text-xs text-indigo-300 py-1.5 px-1">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Agent is inspecting telemetry, config history, and Brain...</span>
                </div>
              )
            )}
          </div>
        );
      })()}

      {/* Tool Approval Prompt */}
      {status === 'awaiting_approval' && pendingApproval && (
        <div className="p-3.5 rounded-lg border border-amber-500/40 bg-amber-500/10 space-y-2.5">
          <div className="flex items-center gap-2 text-amber-300 font-medium text-sm">
            <ShieldAlert className="w-4 h-4" />
            <span>Permission Required: Run `{pendingApproval.tool}`</span>
          </div>
          {pendingApproval.thought && <p className="text-xs text-slate-300">{pendingApproval.thought}</p>}
          <pre className="text-[11px] bg-slate-950/80 p-2 rounded border border-slate-800 text-slate-300 overflow-x-auto">
            {JSON.stringify(pendingApproval.args, null, 2)}
          </pre>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" size="sm" onClick={() => handleApproveTool('allow_once')}>Allow Once</Button>
            <Button variant="outline" size="sm" onClick={() => handleApproveTool('always_allow')}>Always Allow {pendingApproval.tool}</Button>
            <Button variant="outline" size="sm" onClick={() => handleApproveTool('deny')}>Deny / Skip</Button>
          </div>
        </div>
      )}

      {/* Interim /summarize output */}
      {interimSummary && (
        <div className="p-3 rounded-lg bg-slate-900/70 border border-emerald-500/30 space-y-1">
          <div className="text-xs font-semibold text-emerald-400">Interim Findings Summary</div>
          <div className="prose prose-invert prose-xs max-w-none">
            <MarkdownView content={interimSummary} />
          </div>
        </div>
      )}

      {/* Adaptive Questions */}
      {status === 'awaiting_user' && questions.length > 0 && (
        <div className="space-y-3">
          {findingsSoFar && (
            <div className="p-3 rounded-lg bg-slate-900/70 border border-slate-800 text-xs text-slate-300">
              <strong className="text-indigo-300">Findings so far: </strong>{findingsSoFar}
            </div>
          )}

          {questions.map((q, idx) => (
            <div key={q.id} className="p-3.5 rounded-lg bg-slate-900/80 border border-slate-800 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                  Q{idx + 1}: {q.topic}
                </span>
              </div>
              <p className="text-sm font-medium text-slate-100">{q.question}</p>
              {q.why_asking && <p className="text-xs text-slate-400">{q.why_asking}</p>}

              {q.options && q.options.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {q.options.map((opt) => {
                    const selected = answers[q.id]?.answer === opt;
                    return (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: { ...prev[q.id], answer: opt } }))}
                        className={`text-xs px-2.5 py-1 rounded-full border transition ${
                          selected
                            ? 'bg-indigo-600 text-white border-indigo-500'
                            : 'bg-slate-950 text-slate-300 border-slate-700 hover:border-indigo-500/60'
                        }`}
                      >
                        {opt}
                      </button>
                    );
                  })}
                </div>
              )}

              {(q.allow_free_text !== false) && (
                <input
                  type="text"
                  placeholder="Optional details or custom answer..."
                  value={answers[q.id]?.notes || ''}
                  onChange={(e) => setAnswers((prev) => ({
                    ...prev,
                    [q.id]: { answer: prev[q.id]?.answer || e.target.value, notes: e.target.value }
                  }))}
                  className="w-full mt-1 px-2.5 py-1.5 text-xs rounded bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-indigo-500"
                />
              )}
            </div>
          ))}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <form onSubmit={handleSlashCommand} className="flex items-center gap-1.5">
              <input
                type="text"
                value={slashInput}
                onChange={(e) => setSlashInput(e.target.value)}
                placeholder="/compact or /summarize"
                className="px-2.5 py-1 text-xs rounded bg-slate-950 border border-slate-800 text-slate-300 w-44"
              />
            </form>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => handleSubmitAnswers(true)}>
                <Sparkles className="w-3.5 h-3.5 mr-1" />
                Generate Final Report Now
              </Button>
              <Button variant="primary" size="sm" onClick={() => handleSubmitAnswers(false)}>
                <Send className="w-3.5 h-3.5 mr-1" />
                Submit Answers
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Completed */}
      {status === 'completed' && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 space-y-2">
          <div className="flex items-center gap-2 text-emerald-300 text-sm font-medium">
            <CheckCircle2 className="w-4 h-4" />
            <span>Interactive Investigation Complete — Final Report Saved</span>
          </div>
          {memoryUpdates.length > 0 && (
            <div className="space-y-1">
              <div className="text-xs text-slate-300 font-medium">Autonomous Agent Brain Updates ({memoryUpdates.length}):</div>
              <div className="flex flex-wrap gap-1.5">
                {memoryUpdates.map((m, i) => (
                  <span key={i} className="text-[11px] px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300">
                    [{m.category}] {m.entity_key} ({m.occurrence_count}x)
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
