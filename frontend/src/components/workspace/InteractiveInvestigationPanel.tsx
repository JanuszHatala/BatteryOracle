import React, { useState, useEffect, useCallback, useRef } from 'react';
import { api } from '../../api/client';
import {
  AgentQuestion,
  AgentAnswerItem,
  AgentToolInfo,
  ContextStats,
  AgentStreamEvent,
  AgentMessage,
  ReportArtifact,
  AgentSession,
  AiErrorDetail,
  Settings,
  ModelItemDetail,
  AgentMemoryItem,
  DeviceBrainCard
} from '../../types/api';
import { Button } from '../ui/Button';
import { Select } from '../ui/Select';
import { MarkdownView } from '../ui/MarkdownView';
import { useDialog } from '../ui/DialogContext';
import { useTheme } from '../ui/ThemeContext';
import { useTimezone } from '../ui/TimezoneContext';
import { ReportCanvas } from './ReportCanvas';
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
  FolderOpen,
  ExternalLink,
  RefreshCw,
  AlertTriangle,
  Cpu,
  RotateCcw,
  Search,
  CornerDownLeft,
  Trash2,
  Pencil,
  Pin,
  X,
  MoreHorizontal
} from 'lucide-react';

type ActivePanel = null | 'models' | 'artifacts' | 'tools' | 'brain' | 'context';

const SHORT_SCOPE_LABELS: Record<string, string> = {
  all: 'Full',
  night: 'Night',
  screen_off: 'Screen Off',
  custom: 'Custom',
};

const SESSION_PROVIDERS = [
  'Google Gemini',
  'OpenRouter',
  'OpenAI',
  'Anthropic',
  'Groq',
  'Mistral AI',
  'DeepSeek',
  'Ollama (Local)'
];

function formatShortModel(model?: string): string {
  if (!model) return '';
  return model.replace(/^gemini\//, '').replace(/^openrouter\//, '');
}

const TOOL_FRIENDLY_META: Record<string, { label: string; running: string; done: string }> = {
  inspect_package_details: {
    label: 'App power & restrictions',
    running: 'Inspecting app power & restrictions',
    done: 'Inspected app power & restrictions'
  },
  inspect_system_settings: {
    label: 'System settings & Doze',
    running: 'Checking system settings & Doze',
    done: 'Checked system settings & Doze'
  },
  query_timeline_window: {
    label: 'Battery timeline',
    running: 'Scanning battery timeline events',
    done: 'Scanned battery timeline events'
  },
  compare_with_previous_reports: {
    label: 'Previous reports',
    running: 'Comparing with previous reports',
    done: 'Compared with previous reports'
  },
  compare_package_history: {
    label: 'App history',
    running: 'Comparing app drain history',
    done: 'Compared app drain history'
  },
  get_scope_telemetry: {
    label: 'Scope telemetry',
    running: 'Checking scope telemetry',
    done: 'Checked scope telemetry'
  },
  search_brain: {
    label: 'Agent Brain memory',
    running: 'Searching Agent Brain memory',
    done: 'Searched Agent Brain memory'
  },
  inspect_saved_diagnoses: {
    label: 'Saved AI reports',
    running: 'Reviewing saved AI reports',
    done: 'Reviewed saved AI reports'
  },
  web_search: {
    label: 'Web knowledge',
    running: 'Searching web knowledge',
    done: 'Searched web knowledge'
  }
};

const ACTION_FRIENDLY_LABEL: Record<string, string> = {
  tool_call: 'Investigating further',
  ask_user: 'Prepared clarifying questions',
  reply_user: 'Answered follow-up question',
  synthesize_report: 'Drafted diagnostic report'
};

const BRAIN_CATEGORY_LABELS: Record<string, string> = {
  monitoring_rule: 'Standing Monitoring Rule',
  os_revert_indicator: 'OS Revert Indicator',
  executed_adb: 'Executed ADB Command',
  ineffective_mitigation: 'Ineffective Mitigation',
  user_preference: 'User Preference',
  environment_fact: 'Environment Fact',
  recurring_culprit: 'Recurring Culprit'
};

const SCOPE_LABELS: Record<string, string> = {
  all: 'Full Timeline',
  night: 'Night Drain',
  screen_off: 'Screen Off',
  custom: 'Custom Window'
};

function getToolMeta(toolName?: string) {
  if (!toolName) {
    return { label: 'Diagnostic check', running: 'Running diagnostic check', done: 'Completed diagnostic check' };
  }
  return TOOL_FRIENDLY_META[toolName] || {
    label: toolName.replace(/_/g, ' '),
    running: `Running ${toolName.replace(/_/g, ' ')}`,
    done: `Completed ${toolName.replace(/_/g, ' ')}`
  };
}

function formatToolArgsFriendly(_toolName?: string, args?: Record<string, any>): string {
  if (!args || Object.keys(args).length === 0) return '';
  const repSuffix = args.report_id ? ` (Report #${args.report_id})` : '';
  if (args.package_or_uid) return `Target: ${args.package_or_uid}${repSuffix}`;
  if (Array.isArray(args.keys)) {
    return (args.keys.length > 0 ? `Settings: ${args.keys.join(', ')}` : 'Key power settings') + repSuffix;
  }
  if (args.filter_text) {
    return `Filter: "${args.filter_text}"${args.limit ? ` (up to ${args.limit} events)` : ''}${repSuffix}`;
  }
  if (args.count !== undefined) return `Last ${args.count} reports`;
  if (args.query) return `Query: "${args.query}"`;
  if (args.report_id || args.scope || args.version) {
    const parts = [];
    if (args.report_id) parts.push(`Report #${args.report_id}`);
    if (args.scope) parts.push(String(args.scope));
    if (args.version) parts.push(`v${args.version}`);
    return parts.join(' · ');
  }
  return Object.entries(args)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.join(', ') : String(v)}`)
    .join(' · ');
}

function summarizeToolOutputFriendly(rawOutput?: string): string {
  if (!rawOutput) return '';
  let text = rawOutput.trim();
  // Strip leading [Bracketed Header] prefix
  text = text.replace(/^\[[^\]]+\]\s*/g, '');
  text = text.replace(/\s*\|\s*/g, ' · ').replace(/\s+/g, ' ').trim();
  if (text.length <= 180) return text;
  const cut = text.slice(0, 180);
  const lastSpace = cut.lastIndexOf(' ');
  return (lastSpace > 100 ? cut.slice(0, lastSpace) : cut).trim() + '...';
}

function summarizeErrorFriendly(errDetail?: AiErrorDetail | null, rawMsg?: string): string {
  if (errDetail?.title) {
    if (errDetail.retry_delay_sec) {
      return `${errDetail.title} - retry in ~${Math.ceil(errDetail.retry_delay_sec)}s or switch model.`;
    }
    return errDetail.suggestions?.[0] ? `${errDetail.title} - ${errDetail.suggestions[0]}` : errDetail.title;
  }
  const firstLine = (rawMsg || 'An error occurred during reasoning.').split('\n')[0].trim();
  const withoutJson = firstLine.replace(/\{.*$/, '').trim();
  return withoutJson.length > 160 ? `${withoutJson.slice(0, 157)}...` : (withoutJson || 'Upstream model error.');
}

interface InteractiveInvestigationPanelProps {
  reportId: number;
  deviceInfo?: string;
  scope: string;
  customStart?: string;
  customEnd?: string;
  initialArtifactId?: number | null;
  onClearInitialArtifact?: () => void;
  artifactRefreshNonce?: number;
  autoStartAgent?: boolean;
  chatEnterMode?: 'newline' | 'send';
  onChangeEnterMode?: (mode: 'newline' | 'send') => void;
  onCompleted: () => void;
  onClose: () => void;
  onInspectBrain?: (deviceKey?: string) => void;
}

interface InvestigationStep {
  id: string;
  kind: 'init' | 'reasoning' | 'tool' | 'compacted' | 'brain' | 'error';
  title: string;
  detail?: string;
  resultPreview?: string;
  rawArgs?: Record<string, any>;
  rawOutput?: string;
  toolName?: string;
  provider?: string;
  model?: string;
  status: 'in_progress' | 'done';
}

export const InteractiveInvestigationPanel: React.FC<InteractiveInvestigationPanelProps> = ({
  reportId,
  deviceInfo,
  scope,
  customStart,
  customEnd,
  initialArtifactId,
  onClearInitialArtifact,
  artifactRefreshNonce,
  autoStartAgent = false,
  chatEnterMode,
  onChangeEnterMode,
  onCompleted,
  onClose,
  onInspectBrain
}) => {
  const { showError, confirm, showNotice } = useDialog();
  const { theme } = useTheme();
  const { formatDateTime } = useTimezone();
  const followupTextareaRef = useRef<HTMLTextAreaElement>(null);
  const editTextareaRef = useRef<HTMLTextAreaElement>(null);
  const liveTurnRef = useRef<HTMLDivElement>(null);
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [status, setStatus] = useState<'idle' | 'running' | 'awaiting_user' | 'awaiting_approval' | 'completed' | 'error'>('idle');
  const [modelLabel, setModelLabel] = useState<string>('');
  const [steps, setSteps] = useState<InvestigationStep[]>([]);
  const [expandedAccordions, setExpandedAccordions] = useState<Record<string, boolean>>({});
  const [expandedRawSteps, setExpandedRawSteps] = useState<Record<string, boolean>>({});
  const [questions, setQuestions] = useState<AgentQuestion[]>([]);
  const [findingsSoFar, setFindingsSoFar] = useState<string>('');
  const [answers, setAnswers] = useState<Record<string, { selectedOption?: string; freeText?: string }>>({});
  const [pendingApproval, setPendingApproval] = useState<{ tool: string; args: Record<string, any>; thought?: string } | null>(null);
  const [contextStats, setContextStats] = useState<ContextStats | null>(null);
  const [memoryUpdates, setMemoryUpdates] = useState<Array<Record<string, any>>>([]);
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [qaHistory, setQaHistory] = useState<Array<{ round: number; answers: AgentAnswerItem[]; steps?: Array<Record<string, any>>; uiSteps?: InvestigationStep[]; compacted?: boolean }>>([]);

  const [artifacts, setArtifacts] = useState<ReportArtifact[]>([]);
  const [canvasArtifact, setCanvasArtifact] = useState<ReportArtifact | null>(null);
  const [libraryFilter, setLibraryFilter] = useState<'scope' | 'all'>('scope');
  const [activePanel, setActivePanel] = useState<ActivePanel>(null);
  const [showMoreMenu, setShowMoreMenu] = useState(false);
  const moreMenuRef = useRef<HTMLDivElement>(null);

  const togglePanel = useCallback((panel: Exclude<ActivePanel, null>) => {
    setShowMoreMenu(false);
    setActivePanel((prev) => (prev === panel ? null : panel));
  }, []);

  useEffect(() => {
    const handleDocClick = (e: MouseEvent) => {
      if (moreMenuRef.current && !moreMenuRef.current.contains(e.target as Node)) {
        setShowMoreMenu(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setShowMoreMenu(false);
        setActivePanel(null);
      }
    };
    document.addEventListener('mousedown', handleDocClick);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleDocClick);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  const [followupInput, setFollowupInput] = useState('');
  const [editingMsgIdx, setEditingMsgIdx] = useState<number | null>(null);
  const [editingMsgText, setEditingMsgText] = useState('');
  const [localEnterMode, setLocalEnterMode] = useState<'newline' | 'send'>(chatEnterMode || 'newline');

  useEffect(() => {
    if (chatEnterMode) setLocalEnterMode(chatEnterMode);
  }, [chatEnterMode]);

  useEffect(() => {
    if (followupTextareaRef.current) {
      followupTextareaRef.current.style.height = 'auto';
      const maxHeight = window.innerHeight * 0.35;
      const scrollHeight = followupTextareaRef.current.scrollHeight;
      followupTextareaRef.current.style.height = `${Math.min(scrollHeight, maxHeight)}px`;
    }
  }, [followupInput]);

  useEffect(() => {
    const el = editTextareaRef.current;
    if (el && editingMsgIdx !== null) {
      el.style.height = 'auto';
      const maxHeight = window.innerHeight * 0.45;
      el.style.height = `${Math.min(el.scrollHeight + 4, maxHeight)}px`;
    }
  }, [editingMsgIdx, editingMsgText]);

  useEffect(() => {
    if (status === 'awaiting_approval' || status === 'awaiting_user' || status === 'error') {
      liveTurnRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [status]);

  const scrollToLiveTurn = useCallback(() => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        liveTurnRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
      });
    });
  }, []);

  const effectiveEnterMode = chatEnterMode || localEnterMode;

  const handleToggleEnterMode = async () => {
    const nextMode: 'newline' | 'send' = effectiveEnterMode === 'send' ? 'newline' : 'send';
    setLocalEnterMode(nextMode);
    if (onChangeEnterMode) {
      onChangeEnterMode(nextMode);
    } else {
      try {
        await api.updateSettings({ chat_enter_mode: nextMode });
      } catch {
        // ignore persistence error
      }
    }
  };
  const [tools, setTools] = useState<AgentToolInfo[]>([]);
  const [toolOverrides, setToolOverrides] = useState<Record<string, 'auto' | 'ask' | 'disabled'>>({});
  const [compacting, setCompacting] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [slashInput, setSlashInput] = useState('');
  const [lastError, setLastError] = useState<AiErrorDetail | null>(null);

  const [showRawBrainCard, setShowRawBrainCard] = useState(false);
  const [brainCard, setBrainCard] = useState<DeviceBrainCard | null>(null);
  const [brainMemories, setBrainMemories] = useState<AgentMemoryItem[]>([]);
  const [loadingBrain, setLoadingBrain] = useState(false);
  const [globalSettings, setGlobalSettings] = useState<Settings | null>(null);
  const [modelsCache, setModelsCache] = useState<Record<string, ModelItemDetail[]>>({});
  const [loadingModelsFor, setLoadingModelsFor] = useState<string | null>(null);
  const [agentProviderOv, setAgentProviderOv] = useState<string>('');
  const [agentModelOv, setAgentModelOv] = useState<string>('');
  const [compactorProviderOv, setCompactorProviderOv] = useState<string>('');
  const [compactorModelOv, setCompactorModelOv] = useState<string>('');
  const [savingModels, setSavingModels] = useState(false);

  const loadProviderModels = useCallback(async (provider: string) => {
    if (!provider || modelsCache[provider]) return;
    setLoadingModelsFor(provider);
    try {
      const res = await api.getModels(provider);
      setModelsCache((prev) => ({ ...prev, [provider]: res.model_details || [] }));
    } catch {
      // ignore
    } finally {
      setLoadingModelsFor((cur) => (cur === provider ? null : cur));
    }
  }, [modelsCache]);

  const refreshArtifacts = useCallback(async () => {
    try {
      const res = await api.listReportArtifacts(reportId);
      setArtifacts(res.artifacts || []);
      return res.artifacts || [];
    } catch {
      return [];
    }
  }, [reportId]);

  useEffect(() => {
    api.getAgentTools()
      .then((res) => {
        setTools(res.tools || []);
        const map: Record<string, 'auto' | 'ask' | 'disabled'> = {};
        (res.tools || []).forEach((t) => { map[t.id] = t.policy; });
        setToolOverrides(map);
      })
      .catch(() => {});
    api.getSettings()
      .then((s) => {
        setGlobalSettings(s);
        if (!chatEnterMode && (s.chat_enter_mode === 'send' || s.chat_enter_mode === 'newline')) {
          setLocalEnterMode(s.chat_enter_mode);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (activePanel !== 'models') return;
    const effAgentProv = agentProviderOv || globalSettings?.agent_llm_provider || globalSettings?.active_llm_provider || 'Google Gemini';
    const effCompProv = compactorProviderOv || globalSettings?.compactor_llm_provider || globalSettings?.active_llm_provider || 'Google Gemini';
    loadProviderModels(effAgentProv);
    loadProviderModels(effCompProv);
  }, [activePanel, agentProviderOv, compactorProviderOv, globalSettings, loadProviderModels]);

  const markAllStepsDone = () => {
    setSteps((prev) =>
      prev
        .filter((s) => !(s.status === 'in_progress' && s.kind === 'reasoning' && !s.detail))
        .map((s) => (s.status === 'in_progress' ? { ...s, status: 'done' as const } : s))
    );
  };

  const pushActiveStep = (step: Omit<InvestigationStep, 'id' | 'status'>, initialStatus: 'in_progress' | 'done' = 'in_progress') => {
    setSteps((prev) => [
      ...prev
        .filter((s) => !(s.status === 'in_progress' && s.kind === 'reasoning' && !s.detail))
        .map((s) => (s.status === 'in_progress' ? { ...s, status: 'done' as const } : s)),
      { ...step, id: `${Date.now()}-${Math.random()}`, status: initialStatus }
    ]);
  };

  const mapRawTraceToSteps = (rawTrace: Array<Record<string, any>>, idPrefix: string): InvestigationStep[] => {
    return (rawTrace || [])
      .filter((t) => t.type === 'tool_result' || t.type === 'compacted' || t.type === 'reasoning_step' || t.type === 'brain_update')
      .map((t, i) => {
        if (t.type === 'brain_update') {
          const catLabel = BRAIN_CATEGORY_LABELS[t.category] || String(t.category || 'memory').replace(/_/g, ' ');
          return {
            id: `${idPrefix}-${i}`,
            kind: 'brain' as const,
            title: `Updated Agent Brain · ${catLabel}: ${t.entity_key || 'entry'}`,
            detail: t.summary || undefined,
            resultPreview: t.occurrence_count ? `Observed ${t.occurrence_count}x` : undefined,
            provider: t.provider,
            model: t.model,
            status: 'done' as const
          };
        }
        if (t.type === 'compacted') {
          return {
            id: `${idPrefix}-${i}`,
            kind: 'compacted' as const,
            title: `Compacted context (~${t.before || '?'} -> ~${t.after || '?'} tokens)`,
            provider: t.provider,
            model: t.model,
            status: 'done' as const
          };
        }
        if (t.type === 'reasoning_step') {
          return {
            id: `${idPrefix}-${i}`,
            kind: 'reasoning' as const,
            title: ACTION_FRIENDLY_LABEL[t.action] || 'Analyzed evidence',
            detail: t.thought || undefined,
            provider: t.provider,
            model: t.model,
            status: 'done' as const
          };
        }
        const tMeta = getToolMeta(t.tool);
        const rawOut = typeof t.output === 'string' ? t.output : undefined;
        return {
          id: `${idPrefix}-${i}`,
          kind: 'tool' as const,
          toolName: t.tool,
          title: tMeta.done,
          detail: formatToolArgsFriendly(t.tool, t.args) || undefined,
          resultPreview: summarizeToolOutputFriendly(rawOut) || undefined,
          rawArgs: t.args,
          rawOutput: rawOut,
          provider: t.provider,
          model: t.model,
          status: 'done' as const
        };
      });
  };

  const restoreFromSession = (sess: AgentSession, loadedArtifacts: ReportArtifact[]) => {
    setSessionId(sess.id);
    if (sess.model_used) {
      setModelLabel(`${sess.provider_used ? sess.provider_used + ' · ' : ''}${sess.model_used}`);
    }
    setAgentProviderOv(sess.provider_used || '');
    setAgentModelOv(sess.model_used || '');
    setCompactorProviderOv(sess.compactor_provider_used || '');
    setCompactorModelOv(sess.compactor_model_used || '');
    const restoredErr = (sess.last_error && typeof sess.last_error === 'object' && 'title' in sess.last_error)
      ? (sess.last_error as AiErrorDetail)
      : null;
    setLastError(restoredErr);
    if (sess.context_stats && Object.keys(sess.context_stats).length > 0) {
      setContextStats(sess.context_stats);
    }
    setMemoryUpdates(sess.memory_updates || []);
    setQaHistory(sess.qa_history || []);
    setFindingsSoFar(sess.findings_summary || '');

    const rawTrace = sess.trace || [];
    const hasTurnAttached = rawTrace.some((t) => Boolean(t.turn_attached));
    const unattachedTrace = rawTrace.filter((t) => !t.turn_attached);

    let restoredMsgs: AgentMessage[] = [...(sess.messages || [])];
    // Backward compatibility: if legacy completed session has no messages, synthesize artifact card
    if (restoredMsgs.length === 0 && sess.status === 'completed' && sess.final_report_md) {
      const matchingArt = loadedArtifacts.find((a) => a.session_id === sess.id)
        || loadedArtifacts.find((a) => a.scope === sess.scope);
      if (matchingArt) {
        restoredMsgs = [{
          role: 'assistant',
          type: 'artifact',
          artifact_id: matchingArt.id,
          version: matchingArt.version,
          title: matchingArt.title,
          summary_snippet: matchingArt.summary_snippet,
          mode: matchingArt.mode,
          created_at: matchingArt.created_at
        }];
      }
    }

    // Legacy fallback: attach unattached trace to first artifact/reply if session already completed before turn_attached existed
    let currentTurnSteps: InvestigationStep[] = [];
    if (!hasTurnAttached && sess.status === 'completed' && restoredMsgs.length > 0 && rawTrace.length > 0) {
      const firstAgentIdx = restoredMsgs.findIndex((m) => m.type === 'artifact' || m.type === 'reply');
      if (firstAgentIdx !== -1 && !(restoredMsgs[firstAgentIdx].steps && restoredMsgs[firstAgentIdx].steps!.length > 0)) {
        restoredMsgs[firstAgentIdx] = { ...restoredMsgs[firstAgentIdx], steps: rawTrace };
      }
    } else {
      currentTurnSteps = mapRawTraceToSteps(unattachedTrace, `restored-${sess.id}`);
    }

    if (sess.status === 'error' && restoredErr) {
      currentTurnSteps.push({
        id: `restored-${sess.id}-err`,
        kind: 'error',
        title: restoredErr.title || 'Investigation paused',
        detail: summarizeErrorFriendly(restoredErr),
        rawOutput: restoredErr.raw_error,
        status: 'done'
      });
    }
    setSteps(currentTurnSteps);
    setExpandedAccordions({});
    setMessages(restoredMsgs);

    if (sess.status === 'awaiting_user' && (sess.pending_questions || []).length > 0) {
      setQuestions(sess.pending_questions);
      const initAns: Record<string, { selectedOption?: string; freeText?: string }> = {};
      sess.pending_questions.forEach((q) => { initAns[q.id] = {}; });
      setAnswers(initAns);
      setStatus('awaiting_user');
    } else if (sess.status === 'awaiting_approval' && sess.pending_tool_approval?.tool) {
      setPendingApproval({
        tool: sess.pending_tool_approval.tool,
        args: sess.pending_tool_approval.args || {},
        thought: sess.pending_tool_approval.thought
      });
      setStatus('awaiting_approval');
    } else if (sess.status === 'completed') {
      setStatus('completed');
    } else if (sess.status === 'error') {
      setStatus('error');
    } else {
      setStatus('completed');
    }
  };

  const handleStreamEvent = (ev: AgentStreamEvent) => {
    if (ev.context_stats) {
      setContextStats(ev.context_stats);
    }
    if (ev.type === 'session_created') {
      if (ev.session_id) setSessionId(ev.session_id);
      if (ev.model) setModelLabel(`${ev.provider ? ev.provider + ' · ' : ''}${ev.model}`);
      setLastError(null);
      pushActiveStep(
        {
          kind: 'init',
          title: 'Investigation initialized',
          detail: ev.model ? `Model: ${ev.model}` : undefined,
          provider: ev.provider,
          model: ev.model
        },
        'done'
      );
    } else if (ev.type === 'step') {
      if (ev.model) setModelLabel(`${ev.provider ? ev.provider + ' · ' : ''}${ev.model}`);
      setLastError(null);
      pushActiveStep(
        {
          kind: 'reasoning',
          title: (typeof ev.message === 'string' ? ev.message : '') || 'Agent reasoning...',
          provider: ev.provider,
          model: ev.model
        },
        'in_progress'
      );
    } else if (ev.type === 'tool_start') {
      const tMeta = getToolMeta(ev.tool);
      pushActiveStep(
        {
          kind: 'tool',
          toolName: ev.tool,
          title: tMeta.running,
          detail: ev.thought || formatToolArgsFriendly(ev.tool, ev.args) || undefined,
          rawArgs: ev.args,
          provider: ev.provider,
          model: ev.model
        },
        'in_progress'
      );
    } else if (ev.type === 'tool_result') {
      const tMeta = getToolMeta(ev.tool);
      const friendlyPreview = summarizeToolOutputFriendly(ev.preview);
      setSteps((prev) => {
        const idx = [...prev].reverse().findIndex((s) => s.kind === 'tool' && s.toolName === ev.tool && s.status === 'in_progress');
        if (idx === -1) {
          return [
            ...prev
              .filter((s) => !(s.status === 'in_progress' && s.kind === 'reasoning' && !s.detail))
              .map((s) => (s.status === 'in_progress' ? { ...s, status: 'done' as const } : s)),
            {
              id: `${Date.now()}-${Math.random()}`,
              kind: 'tool',
              toolName: ev.tool,
              title: tMeta.done,
              resultPreview: friendlyPreview || undefined,
              rawOutput: ev.preview,
              provider: ev.provider,
              model: ev.model,
              status: 'done'
            }
          ];
        }
        const realIdx = prev.length - 1 - idx;
        return prev.map((s, i) =>
          i === realIdx
            ? {
                ...s,
                title: tMeta.done,
                resultPreview: friendlyPreview || undefined,
                rawOutput: ev.preview,
                provider: ev.provider || s.provider,
                model: ev.model || s.model,
                status: 'done' as const
              }
            : s
        );
      });
    } else if (ev.type === 'context_compacted') {
      pushActiveStep(
        {
          kind: 'compacted',
          title: `Context compacted (~${ev.before} -> ~${ev.after} tokens)`,
          provider: ev.provider,
          model: ev.model
        },
        'done'
      );
    } else if (ev.type === 'brain_update' && ev.memory) {
      const m = ev.memory;
      const catLabel = BRAIN_CATEGORY_LABELS[m.category] || String(m.category || 'memory').replace(/_/g, ' ');
      pushActiveStep(
        {
          kind: 'brain',
          title: `Updated Agent Brain · ${catLabel}: ${m.entity_key}`,
          detail: m.summary,
          resultPreview: m.occurrence_count ? `Observed ${m.occurrence_count}x` : undefined,
          provider: ev.provider,
          model: ev.model
        },
        'done'
      );
    } else if (ev.type === 'tool_approval_required') {
      markAllStepsDone();
      setPendingApproval({ tool: ev.tool || '', args: ev.args || {}, thought: ev.thought });
      setStatus('awaiting_approval');
    } else if (ev.type === 'questions') {
      markAllStepsDone();
      setQuestions(ev.questions || []);
      setFindingsSoFar(ev.findings_so_far || '');
      const initAns: Record<string, { selectedOption?: string; freeText?: string }> = {};
      (ev.questions || []).forEach((q) => {
        initAns[q.id] = {};
      });
      setAnswers(initAns);
      setStatus('awaiting_user');
    } else if (ev.type === 'assistant_message') {
      markAllStepsDone();
      if (ev.session?.messages) {
        setMessages(ev.session.messages);
      } else if (ev.message && typeof ev.message === 'object') {
        setMessages((prev) => [...prev, ev.message as AgentMessage]);
      }
      setSteps([]);
      if (ev.memory_updates) {
        setMemoryUpdates(ev.session?.memory_updates || ev.memory_updates);
      }
      setStatus('completed');
    } else if (ev.type === 'completed') {
      markAllStepsDone();
      setMemoryUpdates(ev.session?.memory_updates || ev.memory_updates || []);
      if (ev.session?.messages) {
        setMessages(ev.session.messages);
      } else if (ev.artifact) {
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            type: 'artifact',
            artifact_id: ev.artifact!.id,
            version: ev.artifact!.version,
            title: ev.artifact!.title,
            summary_snippet: ev.artifact!.summary_snippet,
            mode: ev.artifact!.mode,
            created_at: ev.artifact!.created_at
          }
        ]);
      }
      setSteps([]);
      setStatus('completed');
      refreshArtifacts();
      onCompleted();
    } else if (ev.type === 'error') {
      const errText = typeof ev.message === 'string' ? ev.message : 'Unknown error';
      const detailObj: AiErrorDetail = (ev.detail && typeof ev.detail === 'object' && 'title' in ev.detail)
        ? (ev.detail as AiErrorDetail)
        : {
            category: 'unknown' as const,
            title: 'Investigation Failed',
            icon: '⚠️',
            raw_error: errText,
            suggestions: ['Click Retry / Resume Step below or switch to another model.'],
            retry_delay_sec: null,
            rate_limit_meta: {}
          };
      pushActiveStep(
        {
          kind: 'error',
          title: detailObj.title || 'Investigation Error',
          detail: summarizeErrorFriendly(detailObj, errText),
          rawOutput: detailObj.raw_error || errText
        },
        'done'
      );
      setStatus('error');
      setLastError(detailObj);
      showError(ev.detail || errText || 'Interactive investigation failed', 'Interactive Agent');
    }
  };

  const handleStart = async () => {
    setStatus('running');
    scrollToLiveTurn();
    setSteps([]);
    setExpandedAccordions({});
    setQuestions([]);
    setPendingApproval(null);
    setMemoryUpdates([]);
    setMessages([]);
    setQaHistory([]);
    setCanvasArtifact(null);
    setLastError(null);
    try {
      await api.startAgentInvestigationStream(
        reportId,
        {
          scope,
          custom_start: customStart,
          custom_end: customEnd,
          tool_policy_overrides: toolOverrides,
          agent_provider: agentProviderOv || undefined,
          agent_model: agentModelOv || undefined,
          compactor_provider: compactorProviderOv || undefined,
          compactor_model: compactorModelOv || undefined
        },
        handleStreamEvent
      );
    } catch (err) {
      setStatus('error');
      showError(err, 'Starting Interactive Investigation');
    }
  };

  const handleRetry = async (forceFinalize = false) => {
    if (!sessionId) {
      handleStart();
      return;
    }
    setStatus('running');
    setLastError(null);
    try {
      await api.retryAgentSessionStream(
        sessionId,
        {
          agent_provider: agentProviderOv || undefined,
          agent_model: agentModelOv || undefined,
          compactor_provider: compactorProviderOv || undefined,
          compactor_model: compactorModelOv || undefined,
          force_finalize: forceFinalize
        },
        handleStreamEvent
      );
    } catch (err) {
      setStatus('error');
      showError(err, 'Retrying Investigation');
    }
  };

  const handleApplySessionModels = async (resetToDefaults = false) => {
    const nextAgentProv = resetToDefaults ? '' : agentProviderOv;
    const nextAgentMod = resetToDefaults ? '' : agentModelOv;
    const nextCompProv = resetToDefaults ? '' : compactorProviderOv;
    const nextCompMod = resetToDefaults ? '' : compactorModelOv;

    if (resetToDefaults) {
      setAgentProviderOv('');
      setAgentModelOv('');
      setCompactorProviderOv('');
      setCompactorModelOv('');
    }

    if (!sessionId) {
      setActivePanel(null);
      return;
    }
    setSavingModels(true);
    try {
      const res = await api.updateAgentSessionModels(sessionId, {
        agent_provider: nextAgentProv,
        agent_model: nextAgentMod,
        compactor_provider: nextCompProv,
        compactor_model: nextCompMod
      });
      if (res.resolved_agent?.model) {
        setModelLabel(`${res.resolved_agent.provider ? res.resolved_agent.provider + ' · ' : ''}${res.resolved_agent.model}`);
      }
      if (res.session?.context_stats && Object.keys(res.session.context_stats).length > 0) {
        setContextStats(res.session.context_stats);
      }
      setActivePanel(null);
    } catch (err) {
      showError(err, 'Updating Session Models');
    } finally {
      setSavingModels(false);
    }
  };

  useEffect(() => {
    if (artifactRefreshNonce) {
      refreshArtifacts();
    }
  }, [artifactRefreshNonce, refreshArtifacts]);

  useEffect(() => {
    let cancelled = false;
    // Reset local state cleanly when switching bugreports
    setSessionId(null);
    setStatus('idle');
    setSteps([]);
    setQuestions([]);
    setPendingApproval(null);
    setMemoryUpdates([]);
    setMessages([]);
    setQaHistory([]);
    setContextStats(null);
    setLastError(null);
    setCanvasArtifact(null);

    const initPanel = async () => {
      const [loadedArtifacts, sessions] = await Promise.all([
        refreshArtifacts(),
        api.getReportAgentSessions(reportId).catch(() => [] as AgentSession[])
      ]);
      if (cancelled) return;

      if (initialArtifactId) {
        const target = loadedArtifacts.find((a) => a.id === initialArtifactId);
        if (target) {
          setCanvasArtifact(target);
        } else {
          try {
            const fetched = await api.getReportArtifact(initialArtifactId);
            if (!cancelled) setCanvasArtifact(fetched);
          } catch {
            // ignore missing artifact
          }
        }
        onClearInitialArtifact?.();
      }

      const unifiedSess = (sessions || [])[0];
      if (unifiedSess) {
        restoreFromSession(unifiedSess, loadedArtifacts);
      } else if (autoStartAgent && !initialArtifactId) {
        handleStart();
      } else {
        setStatus('idle');
      }
    };

    initPanel();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportId]);

  useEffect(() => {
    if (!initialArtifactId) return;
    const found = artifacts.find((a) => a.id === initialArtifactId);
    if (found) {
      setCanvasArtifact(found);
      onClearInitialArtifact?.();
    } else {
      api.getReportArtifact(initialArtifactId)
        .then((art) => {
          setCanvasArtifact(art);
          onClearInitialArtifact?.();
        })
        .catch(() => {});
    }
  }, [initialArtifactId, artifacts, onClearInitialArtifact]);

  const handleSubmitAnswers = async (forceFinalize = false) => {
    if (!sessionId) return;
    setStatus('running');
    scrollToLiveTurn();
    const payload: AgentAnswerItem[] = questions.map((q) => {
      const entry = answers[q.id] || {};
      const chosen = (entry.selectedOption || '').trim();
      const typed = (entry.freeText || '').trim();
      return {
        question_id: q.id,
        question: q.question,
        answer: chosen || typed || (forceFinalize ? '(skipped)' : 'Not sure'),
        notes: chosen ? typed : ''
      };
    });
    const finishedTurnSteps = steps.filter((s) => s.status === 'done');
    setQaHistory((prev) => [...prev, { round: prev.length + 1, answers: payload, uiSteps: finishedTurnSteps }]);
    setSteps([]);
    setQuestions([]);
    try {
      await api.submitAgentAnswersStream(sessionId, payload, forceFinalize, handleStreamEvent);
    } catch (err) {
      setStatus('error');
      showError(err, 'Submitting Answers');
    }
  };

  const handleApproveTool = async (decision: 'allow_once' | 'allow_session' | 'always_allow' | 'deny') => {
    if (!sessionId) return;
    const toolName = pendingApproval?.tool;
    setPendingApproval(null);
    setStatus('running');
    if ((decision === 'allow_session' || decision === 'always_allow') && toolName) {
      setToolOverrides((prev) => ({ ...prev, [toolName]: 'auto' }));
    }
    try {
      await api.approveAgentToolStream(sessionId, decision, handleStreamEvent);
    } catch (err) {
      setStatus('error');
      showError(err, 'Tool Approval');
    }
  };

  const handleSendFollowup = async (requestNewReport = false, explicitMessage?: string) => {
    if (!sessionId) return;
    const text = (explicitMessage ?? followupInput).trim();
    if (!text && !requestNewReport) return;

    const cmd = text.toLowerCase();
    if (cmd === '/compact') {
      setFollowupInput('');
      await handleCompact();
      return;
    }
    if (cmd === '/summarize') {
      setFollowupInput('');
      await handleSummarize();
      return;
    }

    const defaultReportPrompt = hasAgentForScope
      ? `Generate an updated, revised diagnostic report version for the ${SCOPE_LABELS[scope] || scope} scope incorporating our discussion.`
      : `Generate a complete, standalone diagnostic report specifically for the ${SCOPE_LABELS[scope] || scope} scope based on this scope's telemetry and history.`;
    const finalMsg = text || defaultReportPrompt;
    if (!explicitMessage) setFollowupInput('');
    setSteps([]);
    setMessages((prev) => [
      ...prev,
      { role: 'user', type: 'message', content: finalMsg, created_at: new Date().toISOString() }
    ]);
    setStatus('running');
    scrollToLiveTurn();
    try {
      await api.sendAgentFollowupStream(
        sessionId,
        { message: finalMsg, request_new_report: requestNewReport, scope, custom_start: customStart, custom_end: customEnd },
        handleStreamEvent
      );
    } catch (err) {
      setStatus('error');
      showError(err, 'Follow-up Message');
    }
  };

  const handleCompact = async () => {
    if (!sessionId) return;
    setCompacting(true);
    try {
      const res = await api.compactAgentSession(sessionId);
      if (res.context_stats && Object.keys(res.context_stats).length > 0) {
        setContextStats(res.context_stats);
      }
      if (res.compacted) {
        const counts = res.compacted_counts || { tools: 0, qa_rounds: 0, messages: 0 };
        const beforeTot = res.before_total_tokens ?? 0;
        const afterTot = res.after_total_tokens ?? res.context_stats?.total_used ?? beforeTot;
        const pctAfter = res.context_stats?.usage_pct_of_budget ?? '';
        showNotice({
          title: 'Context Compacted',
          variant: 'success',
          message:
            `Compressed ${counts.tools} tool output(s), ${counts.qa_rounds} Q&A round(s), and ${counts.messages} conversation message(s) into Working Digest.\n\n` +
            `Compacted items: ~${res.before_tokens_est} -> ~${res.after_tokens_est} tokens\n` +
            `Total context: ${beforeTot.toLocaleString()} -> ${afterTot.toLocaleString()} tokens` +
            (pctAfter !== '' ? ` (${pctAfter}% of soft budget)` : '') +
            (res.model ? `\nCompactor model: ${formatShortModel(res.model)}` : '')
        });
      } else {
        showNotice({
          title: 'Context Already Compact',
          variant: 'info',
          message:
            res.reason ||
            'There are no uncompacted tool outputs, Q&A rounds, or conversation messages left to shrink. System instructions and Telemetry Digest stay fixed.'
        });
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
      if (res.context_stats && Object.keys(res.context_stats).length > 0) {
        setContextStats(res.context_stats);
      }
      if (res.session?.messages) {
        setMessages(res.session.messages);
      } else if (res.message) {
        setMessages((prev) => [...prev, res.message!]);
      } else if (res.summary_markdown) {
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            type: 'summary',
            content: res.summary_markdown,
            provider: res.provider,
            model: res.model,
            created_at: new Date().toISOString()
          }
        ]);
      }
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

  const handleOpenArtifactById = async (artifactId?: number) => {
    if (!artifactId) return;
    const local = artifacts.find((a) => a.id === artifactId);
    if (local) {
      setCanvasArtifact(local);
      setActivePanel(null);
      return;
    }
    try {
      const fetched = await api.getReportArtifact(artifactId);
      setCanvasArtifact(fetched);
      setActivePanel(null);
    } catch (err) {
      showError(err, 'Opening Report Artifact');
    }
  };

  const handleDeleteArtifact = async (artifactId: number) => {
    try {
      await api.deleteReportArtifact(artifactId);
      const updated = await refreshArtifacts();
      const sameScope = updated.filter((a) => a.scope === scope);
      if (canvasArtifact?.id === artifactId) {
        setCanvasArtifact(sameScope[0] || null);
      }
      onCompleted();
    } catch (err) {
      showError(err, 'Deleting Report Artifact');
    }
  };

  const handleRevertFromMessage = async (fromIndex: number) => {
    if (!sessionId || status === 'running') return;
    const countToRemove = messages.length - fromIndex;
    const includesArtifact = messages.slice(fromIndex).some((m) => m.type === 'artifact');
    const ok = await confirm({
      title: 'Revert Conversation?',
      message:
        `Remove this message and ${countToRemove > 1 ? `all ${countToRemove - 1} following message(s)` : 'no following messages'} (${countToRemove} total)?` +
        (includesArtifact ? ' Any saved report versions will remain available in the Artifacts Library.' : ''),
      confirmLabel: 'Revert & Remove',
      variant: 'danger'
    });
    if (!ok) return;
    try {
      const res = await api.truncateAgentSessionMessages(sessionId, fromIndex);
      setMessages(res.session?.messages || messages.slice(0, fromIndex));
      if (res.context_stats && Object.keys(res.context_stats).length > 0) {
        setContextStats(res.context_stats);
      }
      setLastError(null);
      if (status === 'error') setStatus('completed');
    } catch (err) {
      showError(err, 'Reverting Conversation');
    }
  };

  const handleSaveEditedMessage = async (idx: number, requestNewReport = false) => {
    if (!sessionId || status === 'running') return;
    const trimmed = editingMsgText.trim();
    if (!trimmed) return;
    setEditingMsgIdx(null);
    setEditingMsgText('');
    setLastError(null);
    setSteps([]);
    setMessages((prev) => [
      ...prev.slice(0, idx),
      {
        role: 'user',
        type: 'message',
        content: trimmed,
        edited: true,
        created_at: new Date().toISOString()
      }
    ]);
    setStatus('running');
    scrollToLiveTurn();
    try {
      await api.editAgentMessageAndRerunStream(
        sessionId,
        idx,
        { content: trimmed, request_new_report: requestNewReport, scope, custom_start: customStart, custom_end: customEnd },
        handleStreamEvent
      );
    } catch (err) {
      setStatus('error');
      showError(err, 'Editing & Re-Running Message');
    }
  };

  const deviceKey = (deviceInfo || '').split('|')[0].trim() || 'Android Device';

  const loadBrainSummary = useCallback(async () => {
    setLoadingBrain(true);
    try {
      const res = await api.getAgentBrain({ device_key: deviceKey, status: 'active' });
      setBrainCard((res.cards || [])[0] || null);
      setBrainMemories(res.memories || []);
    } catch {
      // ignore non-fatal brain load error
    } finally {
      setLoadingBrain(false);
    }
  }, [deviceKey]);

  useEffect(() => {
    if (activePanel === 'brain') {
      loadBrainSummary();
    }
  }, [activePanel, loadBrainSummary, memoryUpdates.length]);

  const scopeArtifacts = artifacts.filter((a) => a.scope === scope);
  const agentScopeArtifacts = scopeArtifacts.filter((a) => a.mode === 'interactive');
  const hasAgentForScope = agentScopeArtifacts.length > 0;
  const latestScopeArtifact = agentScopeArtifacts[0] || scopeArtifacts[0];
  const visibleLibraryArtifacts = libraryFilter === 'scope' ? scopeArtifacts : artifacts;

  const renderStepIcon = (kind: InvestigationStep['kind']) => {
    if (kind === 'reasoning') return <Sparkles className="w-3.5 h-3.5 mt-0.5 text-indigo-400 shrink-0" />;
    if (kind === 'tool') return <Search className="w-3.5 h-3.5 mt-0.5 text-cyan-400 shrink-0" />;
    if (kind === 'compacted') return <Minimize2 className="w-3.5 h-3.5 mt-0.5 text-emerald-400 shrink-0" />;
    if (kind === 'brain') return <Brain className="w-3.5 h-3.5 mt-0.5 text-amber-400 shrink-0" />;
    if (kind === 'error') return <AlertTriangle className="w-3.5 h-3.5 mt-0.5 text-rose-400 shrink-0" />;
    return <Bot className="w-3.5 h-3.5 mt-0.5 text-slate-400 shrink-0" />;
  };

  const renderActivityAccordion = (accordionKey: string, stepList: InvestigationStep[]) => {
    if (!stepList || stepList.length === 0) return null;
    const isExpanded = Boolean(expandedAccordions[accordionKey]);
    const toolLabels = Array.from(
      new Set(stepList.filter((s) => s.kind === 'tool' && s.toolName).map((s) => getToolMeta(s.toolName).label))
    );
    const brainCount = stepList.filter((s) => s.kind === 'brain').length;
    const summaryLabel = `${stepList.length} step${stepList.length === 1 ? '' : 's'} completed` +
      (toolLabels.length > 0 ? ` · Checked ${toolLabels.join(', ')}` : '') +
      (brainCount > 0 ? ` · ${brainCount} Brain update${brainCount === 1 ? '' : 's'}` : '');

    return (
      <div className="rounded-lg border border-slate-800/80 bg-slate-900/50">
        <button
          type="button"
          onClick={() => setExpandedAccordions((prev) => ({ ...prev, [accordionKey]: !prev[accordionKey] }))}
          className="w-full flex items-center justify-between px-3 py-1.5 text-xs text-slate-400 hover:text-slate-200 transition"
        >
          <div className="flex items-center gap-1.5 min-w-0">
            {isExpanded ? <ChevronDown className="w-3.5 h-3.5 shrink-0" /> : <ChevronRight className="w-3.5 h-3.5 shrink-0" />}
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400/80 shrink-0" />
            <span className="truncate font-medium">Agent Activity · {summaryLabel}</span>
          </div>
          <span className="text-[11px] text-slate-500 shrink-0 ml-2">
            {isExpanded ? 'Hide' : 'Details'}
          </span>
        </button>
        {isExpanded && (
          <div className="border-t border-slate-800/80 p-2 space-y-1.5 max-h-72 overflow-y-auto text-xs">
            {stepList.map((item) => {
              const hasRaw = Boolean(item.rawArgs || item.rawOutput);
              const isRawOpen = Boolean(expandedRawSteps[item.id]);
              return (
                <div key={item.id} className="flex items-start gap-2 text-slate-300 bg-slate-950/60 px-2.5 py-2 rounded border border-slate-800/60">
                  {renderStepIcon(item.kind)}
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                        <span className={`font-medium ${item.kind === 'error' ? 'text-rose-300' : 'text-slate-200'}`}>
                          {item.title}
                        </span>
                        {item.model && (
                          <span
                            title={item.provider ? `${item.provider}: ${item.model}` : item.model}
                            className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-900 text-slate-400 border border-slate-800"
                          >
                            {formatShortModel(item.model)}
                          </span>
                        )}
                      </div>
                      {hasRaw && (
                        <button
                          type="button"
                          onClick={() => setExpandedRawSteps((prev) => ({ ...prev, [item.id]: !prev[item.id] }))}
                          className="text-[10px] text-slate-500 hover:text-slate-300 underline shrink-0"
                        >
                          {isRawOpen ? 'Hide raw' : 'Technical'}
                        </button>
                      )}
                    </div>
                    {item.detail && <div className="text-slate-400 break-words">{item.detail}</div>}
                    {item.resultPreview && <div className="text-slate-400/90 text-[11px] break-words">{item.resultPreview}</div>}
                    {hasRaw && isRawOpen && (
                      <pre className="mt-1.5 p-2 rounded bg-slate-900/90 border border-slate-800 text-[10px] text-slate-400 overflow-x-auto max-h-40 whitespace-pre-wrap break-words">
                        {item.rawArgs ? `Args: ${JSON.stringify(item.rawArgs, null, 2)}\n` : ''}
                        {item.rawOutput ? item.rawOutput : ''}
                      </pre>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    );
  };

  if (canvasArtifact) {
    const versionsForCanvasScope = artifacts.filter((a) => a.scope === canvasArtifact.scope);
    return (
      <ReportCanvas
        artifact={canvasArtifact}
        versionsInScope={versionsForCanvasScope.length > 0 ? versionsForCanvasScope : [canvasArtifact]}
        onSelectVersion={(art) => setCanvasArtifact(art)}
        onBack={() => setCanvasArtifact(null)}
        onDeleteArtifact={handleDeleteArtifact}
      />
    );
  }

  return (
    <div className="h-full flex flex-col overflow-hidden rounded-xl border border-indigo-500/30 bg-slate-950/80 p-3 space-y-2.5">
      {/* Slim Single-Row Header */}
      <div className="shrink-0 flex items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex items-center gap-2 min-w-0">
          <Bot className="w-4 h-4 text-indigo-400 shrink-0" />
          <span className="font-semibold text-sm text-slate-100 truncate">Interactive Agent</span>
          <span className="text-[11px] px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-medium shrink-0">
            {SCOPE_LABELS[scope] || scope}
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {/* Compact Clickable Context Occupancy Pill with Hover Tooltip */}
          {contextStats && (() => {
            const pct = Math.min(100, Math.max(0, contextStats.usage_pct_of_budget || 0));
            const ringColor = pct >= 85 ? 'text-rose-400' : pct >= 60 ? 'text-amber-400' : 'text-emerald-400';
            const r = 6;
            const circ = 2 * Math.PI * r;
            const dashOffset = circ - (pct / 100) * circ;
            const bucketItems = [
              { key: 'system_tools', dot: 'bg-slate-400', bar: 'bg-slate-500', label: 'System' },
              { key: 'telemetry_digest', dot: 'bg-indigo-400', bar: 'bg-indigo-500', label: 'Telemetry' },
              { key: 'agent_brain', dot: 'bg-amber-400', bar: 'bg-amber-500', label: 'Brain' },
              { key: 'working_digest', dot: 'bg-emerald-400', bar: 'bg-emerald-500', label: 'Digest' },
              { key: 'tool_outputs', dot: 'bg-cyan-400', bar: 'bg-cyan-500', label: 'Tools' },
              { key: 'qa_history', dot: 'bg-purple-400', bar: 'bg-purple-500', label: 'Chat/Q&A' }
            ];
            return (
              <div className="relative group">
                <button
                  type="button"
                  onClick={() => togglePanel('context')}
                  className={`flex items-center gap-1.5 px-2 py-1 rounded-md border text-[11px] font-medium transition cursor-pointer ${
                    activePanel === 'context'
                      ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                      : 'bg-slate-900/90 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
                  }`}
                  aria-label="Context Occupancy Details"
                >
                  <svg className="w-3.5 h-3.5 -rotate-90 shrink-0" viewBox="0 0 16 16">
                    <circle cx="8" cy="8" r={r} fill="none" stroke="currentColor" strokeWidth="2" className="text-slate-800" />
                    <circle
                      cx="8"
                      cy="8"
                      r={r}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeDasharray={circ}
                      strokeDashoffset={dashOffset}
                      strokeLinecap="round"
                      className={ringColor}
                    />
                  </svg>
                  <span className="tabular-nums">{Math.round(pct)}%</span>
                  <span className="text-slate-400 hidden sm:inline tabular-nums">
                    {(contextStats.total_used / 1000).toFixed(1)}k
                  </span>
                </button>

                {/* Hover Tooltip Breakdown (hoverable & clickable with zero-gap bridge) */}
                <div className="invisible opacity-0 pointer-events-none group-hover:visible group-hover:opacity-100 group-hover:pointer-events-auto transition-all duration-150 absolute right-0 top-full pt-1.5 z-40">
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => togglePanel('context')}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        togglePanel('context');
                      }
                    }}
                    className="w-64 p-2.5 rounded-lg bg-slate-900 border border-slate-700 hover:border-indigo-500/60 shadow-xl text-[11px] space-y-2 cursor-pointer transition-colors"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-100">Context Occupancy</span>
                      <span className="text-slate-300 font-mono">
                        {contextStats.total_used.toLocaleString()} / {contextStats.soft_budget.toLocaleString()}t
                      </span>
                    </div>
                    <div className="text-[10px] text-slate-400">
                      Budget: {contextStats.usage_pct_of_budget}% · Model Window: {contextStats.model_context_limit.toLocaleString()}t ({contextStats.usage_pct_of_model}%)
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden flex">
                      {bucketItems.map((b) => {
                        const val = contextStats.buckets[b.key as keyof ContextStats['buckets']] || 0;
                        const segPct = Math.min(100, (val / Math.max(1, contextStats.soft_budget)) * 100);
                        return segPct > 0 ? <div key={b.key} style={{ width: `${segPct}%` }} className={`${b.bar} h-full`} /> : null;
                      })}
                    </div>
                    <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-[10px] text-slate-300">
                      {bucketItems.map((b) => {
                        const val = contextStats.buckets[b.key as keyof ContextStats['buckets']] || 0;
                        return (
                          <div key={b.key} className="flex items-center justify-between gap-1">
                            <span className="flex items-center gap-1 text-slate-400 truncate">
                              <span className={`w-1.5 h-1.5 rounded-full ${b.dot} shrink-0`} />
                              {b.label}
                            </span>
                            <span className="font-mono text-slate-200">{val.toLocaleString()}t</span>
                          </div>
                        );
                      })}
                    </div>
                    <div className="text-[10px] text-indigo-400 pt-0.5 border-t border-slate-800">
                      Click to open full panel & actions
                    </div>
                  </div>
                </div>
              </div>
            );
          })()}

          <button
            type="button"
            onClick={onClose}
            className="shrink-0 p-1 text-slate-400 hover:text-slate-200 hover:bg-slate-800 rounded-md transition"
            title="Close Investigation Panel"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Scrollable Investigation Body */}
      <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">

      {/* Chronological Q&A Rounds */}
      {qaHistory.length > 0 && (
        <div className="space-y-2">
          {qaHistory.map((rnd) => {
            const rndSteps = rnd.uiSteps || (rnd.steps ? mapRawTraceToSteps(rnd.steps, `qa-${rnd.round}`) : []);
            return (
              <div key={`qa-rnd-${rnd.round}`} className="space-y-1.5">
                {renderActivityAccordion(`qa-${rnd.round}`, rndSteps)}
                <div className="p-2.5 rounded-lg bg-slate-900/50 border border-slate-800/80 space-y-1 text-xs">
                  <div className="text-[11px] font-medium text-slate-400">Clarifications (Round {rnd.round}):</div>
                  {rnd.answers.map((a, idx) => (
                    <div key={idx} className="text-slate-300">
                      <span className="text-indigo-300 font-medium">Q:</span> {a.question}{' '}
                      <span className="text-emerald-300 font-medium">A:</span> {a.answer}{a.notes ? ` (${a.notes})` : ''}
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Agent Sequence: Inline Clickable Artifact Cards & Continuous Post-Report Chat */}
      {messages.length > 0 && (
        <div className="space-y-2.5">
          {messages.map((msg, idx) => {
            if (msg.type === 'artifact') {
              const artSteps = msg.steps ? mapRawTraceToSteps(msg.steps, `msg-${idx}`) : [];
              return (
                <div key={`art-wrap-${msg.artifact_id || idx}`} className="space-y-1.5">
                  {renderActivityAccordion(`msg-${idx}`, artSteps)}
                  <div
                    className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex flex-wrap items-center justify-between gap-3"
                  >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                      <span className="text-xs px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 font-semibold">
                        v{msg.version || 1}
                      </span>
                      <span className="text-sm font-semibold text-slate-100 truncate">
                        {msg.title || 'Battery Diagnostic Report'}
                      </span>
                      {msg.model && (
                        <span
                          title={msg.provider ? `${msg.provider}: ${msg.model}` : msg.model}
                          className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800"
                        >
                          {formatShortModel(msg.model)}
                        </span>
                      )}
                      {msg.created_at && (
                        <span className="text-[11px] text-slate-400">{formatDateTime(msg.created_at)}</span>
                      )}
                    </div>
                    {msg.summary_snippet && (
                      <p className="text-xs text-slate-300/90 line-clamp-2 pl-6">
                        {msg.summary_snippet}
                      </p>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => handleOpenArtifactById(msg.artifact_id)}
                    >
                      <ExternalLink className="w-3.5 h-3.5 mr-1.5" />
                      Open in Canvas
                    </Button>
                    <button
                      type="button"
                      onClick={() => handleRevertFromMessage(idx)}
                      disabled={status === 'running'}
                      title="Remove this item and all following messages"
                      className="p-1.5 rounded text-slate-400 hover:text-rose-400 hover:bg-slate-900/70 transition disabled:opacity-40"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                </div>
              );
            }

            if (msg.role === 'user') {
              const isEditing = editingMsgIdx === idx;
              const followingCount = messages.length - 1 - idx;
              if (isEditing) {
                return (
                  <div key={`u-edit-${idx}`} className="flex justify-end">
                    <div className="w-full max-w-[90%] rounded-xl bg-slate-900 border border-indigo-500/60 p-3 space-y-2 shadow-lg">
                      <textarea
                        ref={editTextareaRef}
                        value={editingMsgText}
                        onChange={(e) => setEditingMsgText(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Escape') {
                            setEditingMsgIdx(null);
                            setEditingMsgText('');
                            return;
                          }
                          if (effectiveEnterMode === 'send') {
                            if (e.key === 'Enter' && !e.shiftKey) {
                              e.preventDefault();
                              handleSaveEditedMessage(idx, false);
                            }
                          } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                            e.preventDefault();
                            handleSaveEditedMessage(idx, false);
                          }
                        }}
                        rows={3}
                        autoFocus
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-xs leading-relaxed text-slate-100 focus:outline-none focus:border-indigo-500 resize-y"
                      />
                      {followingCount > 0 && (
                        <div className="text-[11px] text-amber-300/90">
                          Applying will remove {followingCount} following message{followingCount === 1 ? '' : 's'} and re-run the agent from this message.
                        </div>
                      )}
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setEditingMsgIdx(null);
                            setEditingMsgText('');
                          }}
                        >
                          Cancel
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => handleSaveEditedMessage(idx, true)}
                          disabled={!editingMsgText.trim()}
                        >
                          <Sparkles className="w-3.5 h-3.5 mr-1 text-indigo-400" />
                          Apply & Revise
                        </Button>
                        <Button
                          variant="primary"
                          size="sm"
                          onClick={() => handleSaveEditedMessage(idx, false)}
                          disabled={!editingMsgText.trim()}
                        >
                          <Send className="w-3.5 h-3.5 mr-1" />
                          Apply & Re-run
                        </Button>
                      </div>
                    </div>
                  </div>
                );
              }
              return (
                <div key={`u-${idx}`} className="flex items-start justify-end gap-1 group">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingMsgIdx(idx);
                      setEditingMsgText(msg.content || '');
                    }}
                    disabled={status === 'running'}
                    title="Edit this message and re-run from here"
                    className="mt-1.5 p-1 rounded text-slate-500 opacity-60 group-hover:opacity-100 hover:text-indigo-400 hover:bg-slate-900/70 transition disabled:opacity-30"
                  >
                    <Pencil className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleRevertFromMessage(idx)}
                    disabled={status === 'running'}
                    title="Remove this message and all following messages"
                    className="mt-1.5 p-1 rounded text-slate-500 opacity-60 group-hover:opacity-100 hover:text-rose-400 hover:bg-slate-900/70 transition disabled:opacity-30"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                  <div className="max-w-[85%] rounded-lg bg-indigo-600/25 border border-indigo-500/40 px-3 py-2 text-xs text-slate-100 whitespace-pre-wrap">
                    {msg.content}
                    {msg.edited && (
                      <span className="ml-2 text-[10px] text-indigo-300/80 italic">(edited)</span>
                    )}
                  </div>
                </div>
              );
            }

            const isSummary = msg.type === 'summary';
            const msgSteps = !isSummary && msg.steps ? mapRawTraceToSteps(msg.steps, `msg-${idx}`) : [];
            return (
              <div key={`a-wrap-${idx}`} className="space-y-1.5">
                {renderActivityAccordion(`msg-${idx}`, msgSteps)}
                <div
                  className={`p-3 rounded-lg text-xs text-slate-200 space-y-1.5 group border ${
                    isSummary
                      ? 'bg-emerald-950/20 border-emerald-500/35'
                      : 'bg-slate-900/75 border-slate-800'
                  }`}
                >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`text-[10px] font-semibold uppercase tracking-wider ${
                      isSummary ? 'text-emerald-400' : 'text-slate-500'
                    }`}
                  >
                    {isSummary ? 'Thread Summary' : 'Agent'}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {msg.model && (
                      <span
                        title={msg.provider ? `${msg.provider}: ${msg.model}` : msg.model}
                        className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-950 text-slate-400 border border-slate-800"
                      >
                        {formatShortModel(msg.model)}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => handleRevertFromMessage(idx)}
                      disabled={status === 'running'}
                      title="Remove this message and all following messages"
                      className="p-1 rounded text-slate-500 opacity-60 group-hover:opacity-100 hover:text-rose-400 hover:bg-slate-950/70 transition disabled:opacity-30"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                <div className={`prose ${theme === 'dark' ? 'prose-invert' : ''} prose-xs max-w-none`}>
                  <MarkdownView content={msg.content || ''} />
                </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Idle / Manual Start Empty State */}
      {status === 'idle' && !sessionId && messages.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-700/80 bg-slate-900/40 p-6 text-center space-y-3 my-4">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400 mx-auto">
            <Bot className="w-5 h-5" />
          </div>
          <div className="space-y-1">
            <div className="text-sm font-semibold text-slate-100">
              Ready to Investigate ({SCOPE_LABELS[scope] || scope})
            </div>
            <p className="text-xs text-slate-400 max-w-md mx-auto">
              Start an interactive agent investigation for this bugreport. The agent can inspect AppOps, historical nights, Agent Brain memory, and ask targeted questions before writing a versioned report.
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            <Button variant="primary" size="sm" onClick={handleStart}>
              <Sparkles className="w-3.5 h-3.5 mr-1.5" />
              Start Investigation ({SCOPE_LABELS[scope] || scope})
            </Button>
            {artifacts.length > 0 && (
              <Button variant="outline" size="sm" onClick={() => setActivePanel('artifacts')}>
                <FolderOpen className="w-3.5 h-3.5 mr-1.5 text-indigo-400" />
                View Saved Reports ({artifacts.length})
              </Button>
            )}
          </div>
        </div>
      )}

      {/* Live Turn Area (bottom of thread): Current Turn Activity, Active Step, Tool Approval, Error Recovery, Adaptive Questions */}
      <div ref={liveTurnRef} className="space-y-3">
        {renderActivityAccordion('current-turn', steps.filter((s) => s.status === 'done'))}
        {status === 'running' && (() => {
          const activeStep = steps.find((s) => s.status === 'in_progress');
          return activeStep ? (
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
          );
        })()}

        {/* Error Recovery Banner */}
        {status === 'error' && (
          <div className="p-3.5 rounded-xl border border-rose-500/40 bg-rose-950/25 space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-rose-400 mt-0.5 shrink-0" />
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-rose-200">
                      {lastError?.title || 'Investigation Paused Due to Error'}
                    </span>
                    {lastError?.category && (
                      <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 border border-rose-500/30">
                        {lastError.category.replace('_', ' ')}
                      </span>
                    )}
                  </div>
                  {lastError?.retry_delay_sec ? (
                    <p className="text-xs text-amber-300">
                      Upstream provider suggested waiting ~{Math.ceil(lastError.retry_delay_sec)}s before retrying, or switch to another model.
                    </p>
                  ) : (
                    <p className="text-xs text-slate-300">
                      {lastError?.suggestions?.[0] || 'Your gathered tool results and Q&A context are preserved. You can retry from this exact step or switch models.'}
                    </p>
                  )}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 pt-0.5">
              <Button variant="primary" size="sm" onClick={() => handleRetry(false)}>
                <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
                Retry / Resume Step
              </Button>
              <Button variant="outline" size="sm" onClick={() => setActivePanel('models')}>
                <Cpu className="w-3.5 h-3.5 mr-1.5 text-indigo-400" />
                Switch Model
              </Button>
              <Button variant="outline" size="sm" onClick={handleStart}>
                <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
                Start Over (New Run)
              </Button>
            </div>
          </div>
        )}

        {/* Tool Approval Prompt */}
        {status === 'awaiting_approval' && pendingApproval && (() => {
          const tMeta = getToolMeta(pendingApproval.tool);
          const friendlyArgs = formatToolArgsFriendly(pendingApproval.tool, pendingApproval.args);
          return (
            <div className="p-3.5 rounded-lg border border-amber-500/40 bg-amber-500/10 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-amber-300 font-medium text-sm">
                  <ShieldAlert className="w-4 h-4 shrink-0" />
                  <span>Permission Required: {tMeta.label}</span>
                </div>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-950/70 text-amber-200/80 border border-amber-500/20">
                  {pendingApproval.tool}
                </span>
              </div>
              {pendingApproval.thought && <p className="text-xs text-slate-300">{pendingApproval.thought}</p>}
              {friendlyArgs && (
                <div className="text-xs bg-slate-950/80 px-2.5 py-1.5 rounded border border-slate-800 text-slate-200">
                  {friendlyArgs}
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" size="sm" onClick={() => handleApproveTool('allow_once')}>
                  Allow for this request
                </Button>
                <Button variant="outline" size="sm" onClick={() => handleApproveTool('allow_session')}>
                  Allow for this session
                </Button>
                <Button variant="outline" size="sm" onClick={() => handleApproveTool('always_allow')}>
                  Always allow
                </Button>
                <Button variant="ghost" size="sm" onClick={() => handleApproveTool('deny')}>
                  Deny / Skip
                </Button>
              </div>
            </div>
          );
        })()}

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
                      const selected = answers[q.id]?.selectedOption === opt;
                      return (
                        <button
                          key={opt}
                          type="button"
                          onClick={() => setAnswers((prev) => ({
                            ...prev,
                            [q.id]: {
                              ...prev[q.id],
                              selectedOption: prev[q.id]?.selectedOption === opt ? '' : opt
                            }
                          }))}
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
                    value={answers[q.id]?.freeText || ''}
                    onChange={(e) => setAnswers((prev) => ({
                      ...prev,
                      [q.id]: { ...prev[q.id], freeText: e.target.value }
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
      </div>
      </div>

      {/* Always-Visible Docked Panel Area (above bottom toolbar, never hidden by scroll) */}
      {activePanel && (
        <div className="shrink-0 max-h-[45vh] overflow-y-auto rounded-lg bg-slate-900/95 border border-indigo-500/35 p-3 space-y-2.5 shadow-lg">
          {activePanel === 'models' && (() => {
            const defaultAgentProv = globalSettings?.agent_llm_provider || globalSettings?.active_llm_provider || 'Google Gemini';
            const defaultAgentMod = globalSettings?.agent_llm_model || globalSettings?.active_llm_model || '';
            const defaultCompProv = globalSettings?.compactor_llm_provider || globalSettings?.active_llm_provider || 'Google Gemini';
            const defaultCompMod = globalSettings?.compactor_llm_model || globalSettings?.active_llm_model || '';

            const activeAgentProv = agentProviderOv || defaultAgentProv;
            const activeCompProv = compactorProviderOv || defaultCompProv;
            const agentModelList = modelsCache[activeAgentProv] || [];
            const compModelList = modelsCache[activeCompProv] || [];

            return (
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                  <div>
                    <div className="text-xs font-semibold text-slate-100">Session Model Overrides</div>
                    <div className="text-[11px] text-slate-400">
                      Override global defaults for this report session.
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button variant="ghost" size="sm" onClick={() => handleApplySessionModels(true)} disabled={savingModels}>
                      Reset
                    </Button>
                    <Button variant="primary" size="sm" onClick={() => handleApplySessionModels(false)} disabled={savingModels}>
                      {savingModels ? 'Saving...' : 'Apply'}
                    </Button>
                    <button
                      type="button"
                      onClick={() => setActivePanel(null)}
                      className="p-1 text-slate-400 hover:text-slate-200 rounded"
                      title="Close panel"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
                  <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 space-y-1.5">
                    <div className="font-medium text-indigo-300">Agent Reasoning Model</div>
                    <div className="text-[11px] text-slate-500">Default: {defaultAgentProv} · {defaultAgentMod || 'Primary'}</div>
                    <Select
                      size="sm"
                      searchable={false}
                      value={agentProviderOv}
                      onChange={(p) => {
                        setAgentProviderOv(p);
                        setAgentModelOv('');
                        if (p) loadProviderModels(p);
                      }}
                      options={[
                        { value: '', label: `Use Global Default (${defaultAgentProv})` },
                        ...SESSION_PROVIDERS.map((p) => ({ value: p, label: p })),
                      ]}
                      aria-label="Agent Reasoning Provider"
                    />
                    <Select
                      size="sm"
                      searchable={agentModelList.length > 8}
                      value={agentModelList.some((m) => m.id === agentModelOv) ? agentModelOv : ''}
                      onChange={(val) => setAgentModelOv(val)}
                      options={[
                        {
                          value: '',
                          label:
                            loadingModelsFor === activeAgentProv
                              ? 'Loading models...'
                              : `Use Provider / Default (${defaultAgentMod || 'auto'})`,
                        },
                        ...agentModelList.map((m) => ({
                          value: m.id,
                          label: m.id,
                          badge: m.status && m.status !== 'available' ? m.status : undefined,
                        })),
                      ]}
                      aria-label="Agent Reasoning Model"
                    />
                    <input
                      type="text"
                      value={agentModelOv}
                      onChange={(e) => setAgentModelOv(e.target.value)}
                      placeholder="Or type exact model ID..."
                      className="w-full bg-slate-900 text-slate-200 border border-slate-700 rounded px-2 py-1 text-xs"
                    />
                  </div>

                  <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 space-y-1.5">
                    <div className="font-medium text-emerald-300">Compactor / Summarizer Model</div>
                    <div className="text-[11px] text-slate-500">Default: {defaultCompProv} · {defaultCompMod || 'Primary'}</div>
                    <Select
                      size="sm"
                      searchable={false}
                      value={compactorProviderOv}
                      onChange={(p) => {
                        setCompactorProviderOv(p);
                        setCompactorModelOv('');
                        if (p) loadProviderModels(p);
                      }}
                      options={[
                        { value: '', label: `Use Global Default (${defaultCompProv})` },
                        ...SESSION_PROVIDERS.map((p) => ({ value: p, label: p })),
                      ]}
                      aria-label="Compactor Provider"
                    />
                    <Select
                      size="sm"
                      searchable={compModelList.length > 8}
                      value={compModelList.some((m) => m.id === compactorModelOv) ? compactorModelOv : ''}
                      onChange={(val) => setCompactorModelOv(val)}
                      options={[
                        {
                          value: '',
                          label:
                            loadingModelsFor === activeCompProv
                              ? 'Loading models...'
                              : `Use Provider / Default (${defaultCompMod || 'auto'})`,
                        },
                        ...compModelList.map((m) => ({
                          value: m.id,
                          label: m.id,
                          badge: m.status && m.status !== 'available' ? m.status : undefined,
                        })),
                      ]}
                      aria-label="Compactor Model"
                    />
                    <input
                      type="text"
                      value={compactorModelOv}
                      onChange={(e) => setCompactorModelOv(e.target.value)}
                      placeholder="Or type exact model ID..."
                      className="w-full bg-slate-900 text-slate-200 border border-slate-700 rounded px-2 py-1 text-xs"
                    />
                  </div>
                </div>
              </div>
            );
          })()}

          {activePanel === 'artifacts' && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                <span className="text-xs font-semibold text-slate-200">
                  Report Artifacts Library ({artifacts.length})
                </span>
                <div className="flex items-center gap-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setLibraryFilter('scope')}
                    className={`px-2 py-0.5 rounded border ${
                      libraryFilter === 'scope'
                        ? 'bg-indigo-600 text-white border-indigo-500'
                        : 'bg-slate-950 text-slate-400 border-slate-700'
                    }`}
                  >
                    Current Scope ({scopeArtifacts.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setLibraryFilter('all')}
                    className={`px-2 py-0.5 rounded border ${
                      libraryFilter === 'all'
                        ? 'bg-indigo-600 text-white border-indigo-500'
                        : 'bg-slate-950 text-slate-400 border-slate-700'
                    }`}
                  >
                    All Scopes ({artifacts.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setActivePanel(null)}
                    className="p-1 text-slate-400 hover:text-slate-200 rounded"
                    title="Close panel"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              {visibleLibraryArtifacts.length === 0 ? (
                <div className="text-xs text-slate-400 py-2">
                  No saved report artifacts yet.
                </div>
              ) : (
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {visibleLibraryArtifacts.map((art) => (
                    <button
                      key={art.id}
                      type="button"
                      onClick={() => {
                        setCanvasArtifact(art);
                        setActivePanel(null);
                      }}
                      className="w-full text-left p-2 rounded-lg bg-slate-950/70 border border-slate-800 hover:border-indigo-500/50 transition flex items-start justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-medium">
                            v{art.version}
                          </span>
                          <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                            {art.scope}
                          </span>
                          <span className={`text-[11px] px-1.5 py-0.5 rounded ${
                            art.mode === 'interactive'
                              ? 'bg-emerald-500/10 text-emerald-300'
                              : 'bg-slate-800 text-slate-400'
                          }`}>
                            {art.mode === 'interactive' ? 'Interactive' : 'One-Shot'}
                          </span>
                          <span className="text-xs font-medium text-slate-100 truncate">{art.title}</span>
                        </div>
                        {art.summary_snippet && (
                          <p className="text-[11px] text-slate-400 mt-1 line-clamp-1">{art.summary_snippet}</p>
                        )}
                      </div>
                      <span className="text-[11px] text-slate-500 shrink-0">{formatDateTime(art.created_at)}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {activePanel === 'tools' && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-2">
                <span className="text-xs font-semibold text-slate-200">Session Tool Policies</span>
                <button
                  type="button"
                  onClick={() => setActivePanel(null)}
                  className="p-1 text-slate-400 hover:text-slate-200 rounded"
                  title="Close panel"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              {tools.length === 0 ? (
                <div className="text-xs text-slate-400">No tools registered.</div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {tools.map((t) => (
                    <div key={t.id} className="flex items-center justify-between gap-2 text-xs bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                      <span className="text-slate-200 truncate" title={t.description}>{t.name}</span>
                      <Select
                        size="sm"
                        searchable={false}
                        value={toolOverrides[t.id] || t.policy}
                        onChange={(val) => setToolOverrides((prev) => ({ ...prev, [t.id]: val as any }))}
                        options={[
                          { value: 'auto', label: 'Auto' },
                          { value: 'ask', label: 'Ask' },
                          { value: 'disabled', label: 'Disabled' },
                        ]}
                        className="w-28 shrink-0"
                        aria-label={`Policy for ${t.name}`}
                      />
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activePanel === 'brain' && (
            <div className="space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                <div className="flex items-center gap-1.5">
                  <Brain className="w-3.5 h-3.5 text-amber-400" />
                  <span className="font-semibold text-slate-100">Agent Brain · {deviceKey}</span>
                  {memoryUpdates.length > 0 && (
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                      {memoryUpdates.length} update{memoryUpdates.length === 1 ? '' : 's'}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1.5">
                  {brainCard?.card_markdown && (
                    <Button variant="ghost" size="sm" onClick={() => setShowRawBrainCard((v) => !v)}>
                      {showRawBrainCard ? 'Hide Raw' : 'Raw Card'}
                    </Button>
                  )}
                  {onInspectBrain && (
                    <Button variant="outline" size="sm" onClick={() => onInspectBrain(deviceKey)}>
                      <ExternalLink className="w-3 h-3 mr-1 text-amber-400" />
                      Full Brain Manager
                    </Button>
                  )}
                  <button
                    type="button"
                    onClick={() => setActivePanel(null)}
                    className="p-1 text-slate-400 hover:text-slate-200 rounded"
                    title="Close panel"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <div className="text-[11px] text-slate-400">
                {brainCard
                  ? `Tier-1 Core Card: ${brainCard.token_estimate} / 450 tokens · ${brainCard.active_memory_count} active memories${brainCard.updated_at ? ` · Updated ${formatDateTime(brainCard.updated_at)}` : ''}`
                  : loadingBrain
                  ? 'Loading device memory...'
                  : 'No persistent memories recorded for this device yet.'}
              </div>

              {showRawBrainCard && brainCard?.card_markdown && (
                <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 max-h-40 overflow-y-auto">
                  <MarkdownView compact content={brainCard.card_markdown} />
                </div>
              )}

              {brainMemories.length > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 max-h-52 overflow-y-auto pr-0.5">
                  {[...brainMemories]
                    .sort((a, b) => Number(b.pinned) - Number(a.pinned) || (b.last_seen_report_id || 0) - (a.last_seen_report_id || 0))
                    .map((m) => {
                      const rawTs = m.updated_at || m.created_at;
                      const friendlyTs = formatDateTime(rawTs);
                      return (
                        <div key={m.id} className="p-2 rounded bg-slate-950/60 border border-slate-800/80 space-y-1">
                          <div className="flex items-center justify-between gap-1">
                            <div className="flex items-center gap-1 min-w-0">
                              {Boolean(m.pinned) && (
                                <span title="Pinned to Tier-1 Core Card">
                                  <Pin className="w-3 h-3 text-amber-400 shrink-0" />
                                </span>
                              )}
                              <span className="text-[10px] px-1.5 py-0.2 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20 truncate">
                                {BRAIN_CATEGORY_LABELS[m.category] || m.category}
                              </span>
                            </div>
                            <span className="text-[10px] text-slate-400 shrink-0">
                              {m.occurrence_count}x{m.last_seen_report_id ? ` · R#${m.last_seen_report_id}` : ''}
                            </span>
                          </div>
                          <div className="font-medium text-slate-200 truncate" title={m.entity_key}>{m.entity_key}</div>
                          <div className="text-[11px] text-slate-400 line-clamp-2">{m.summary}</div>
                          {friendlyTs && (
                            <div
                              className="text-[10px] text-slate-500"
                              title={`Created: ${m.created_at ? formatDateTime(m.created_at, { includeYear: true }) : '?'} | Updated: ${m.updated_at ? formatDateTime(m.updated_at, { includeYear: true }) : '?'}`}
                            >
                              Updated {friendlyTs}
                            </div>
                          )}
                        </div>
                      );
                    })}
                </div>
              )}
            </div>
          )}

          {activePanel === 'context' && contextStats && (() => {
            const ctxBuckets = [
              { key: 'system_tools', color: 'bg-slate-500', text: 'text-slate-300', label: 'System & Tools' },
              { key: 'telemetry_digest', color: 'bg-indigo-500', text: 'text-indigo-400', label: 'Telemetry Digest' },
              { key: 'agent_brain', color: 'bg-amber-500', text: 'text-amber-400', label: 'Agent Brain' },
              { key: 'working_digest', color: 'bg-emerald-500', text: 'text-emerald-400', label: 'Working Digest' },
              { key: 'tool_outputs', color: 'bg-cyan-500', text: 'text-cyan-400', label: 'Tool Outputs' },
              { key: 'qa_history', color: 'bg-purple-500', text: 'text-purple-400', label: 'Chat & Q&A' }
            ];
            return (
              <div className="space-y-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                  <div>
                    <div className="font-semibold text-slate-100">Context Window Occupancy</div>
                    <div className="text-[11px] text-slate-400">
                      {contextStats.total_used.toLocaleString()} / {contextStats.soft_budget.toLocaleString()} soft budget ({contextStats.usage_pct_of_budget}%) · Model Limit: {contextStats.model_context_limit.toLocaleString()} ({contextStats.usage_pct_of_model}%)
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {sessionId && (
                      <Button variant="outline" size="sm" onClick={handleCompact} disabled={compacting || status === 'running'}>
                        <Minimize2 className="w-3 h-3 mr-1" />
                        {compacting ? 'Compacting...' : 'Compact Now'}
                      </Button>
                    )}
                    <Button variant="ghost" size="sm" onClick={() => setActivePanel('brain')}>
                      <Brain className="w-3 h-3 mr-1 text-amber-400" />
                      Brain
                    </Button>
                    <button
                      type="button"
                      onClick={() => setActivePanel(null)}
                      className="p-1 text-slate-400 hover:text-slate-200 rounded"
                      title="Close panel"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div className="w-full h-2.5 rounded-full bg-slate-800 overflow-hidden flex">
                  {ctxBuckets.map((b) => {
                    const val = contextStats.buckets[b.key as keyof ContextStats['buckets']] || 0;
                    const pct = Math.min(100, (val / Math.max(1, contextStats.soft_budget)) * 100);
                    return pct > 0 ? (
                      <div key={b.key} style={{ width: `${pct}%` }} className={`${b.color} h-full`} title={`${b.label}: ~${val.toLocaleString()} tokens`} />
                    ) : null;
                  })}
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {ctxBuckets.map((b) => {
                    const val = contextStats.buckets[b.key as keyof ContextStats['buckets']] || 0;
                    const pct = contextStats.soft_budget ? ((val / contextStats.soft_budget) * 100).toFixed(1) : '0.0';
                    return (
                      <div key={b.key} className="p-2 rounded bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2">
                        <span className={`text-[11px] font-medium ${b.text}`}>{b.label}</span>
                        <span className="text-[11px] font-mono text-slate-200">
                          {val.toLocaleString()}t <span className="text-slate-500">({pct}%)</span>
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })()}
        </div>
      )}

      {/* Bottom Toolbar / Continuous Post-Report Chat Composer */}
      {(() => {
        const showComposer =
          (status === 'completed' || (latestScopeArtifact && status !== 'awaiting_user' && status !== 'awaiting_approval')) &&
          Boolean(sessionId);

        const leftToolsCluster = (
          <div className="flex items-center gap-1 min-w-0" ref={moreMenuRef}>
            <button
              type="button"
              onClick={() => togglePanel('models')}
              title="Session Model Overrides"
              className={`h-7 px-2 rounded-md border text-[11px] font-medium inline-flex items-center gap-1 transition cursor-pointer ${
                activePanel === 'models'
                  ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
              }`}
            >
              <Cpu className="w-3 h-3 text-indigo-400 shrink-0" />
              <span className="truncate max-w-[115px]">{modelLabel || 'Models'}</span>
            </button>

            <button
              type="button"
              onClick={() => togglePanel('artifacts')}
              title="Report Artifacts Library"
              className={`h-7 px-2 rounded-md border text-[11px] font-medium inline-flex items-center gap-1 transition cursor-pointer ${
                activePanel === 'artifacts'
                  ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
              }`}
            >
              <FolderOpen className="w-3 h-3 text-indigo-400 shrink-0" />
              <span className="hidden xs:inline">Artifacts</span>
              <span className="text-[10px] px-1 rounded bg-slate-800 text-slate-300">{artifacts.length}</span>
            </button>

            <button
              type="button"
              onClick={() => togglePanel('tools')}
              title="Session Tool Policies"
              className={`hidden sm:inline-flex h-7 px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer ${
                activePanel === 'tools'
                  ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
              }`}
            >
              <Sliders className="w-3 h-3 text-slate-400 shrink-0" />
              <span>Tools</span>
            </button>

            <button
              type="button"
              onClick={() => togglePanel('brain')}
              title={`Agent Brain · ${deviceKey}`}
              className={`hidden md:inline-flex h-7 px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer ${
                activePanel === 'brain'
                  ? 'bg-amber-500/20 border-amber-500/60 text-amber-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-amber-500/50 hover:text-slate-100'
              }`}
            >
              <Brain className="w-3 h-3 text-amber-400 shrink-0" />
              <span>Brain</span>
              {memoryUpdates.length > 0 && (
                <span className="text-[10px] px-1 rounded bg-amber-500/20 text-amber-300">{memoryUpdates.length}</span>
              )}
            </button>

            <div className="relative">
              <button
                type="button"
                onClick={() => setShowMoreMenu((v) => !v)}
                title="More agent actions"
                className={`h-7 px-2 rounded-md border text-[11px] font-medium inline-flex items-center gap-1 transition cursor-pointer ${
                  showMoreMenu
                    ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                    : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
                }`}
              >
                <MoreHorizontal className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">More</span>
              </button>

              {showMoreMenu && (
                <div className="absolute bottom-full left-0 mb-1.5 z-40 w-48 rounded-lg bg-slate-900 border border-slate-700 shadow-xl py-1 text-xs">
                  <button
                    type="button"
                    onClick={() => togglePanel('tools')}
                    className="sm:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                  >
                    <Sliders className="w-3.5 h-3.5 text-slate-400" />
                    <span>Tools</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => togglePanel('brain')}
                    className="md:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                  >
                    <Brain className="w-3.5 h-3.5 text-amber-400" />
                    <span>Agent Brain</span>
                  </button>
                  {contextStats && (
                    <button
                      type="button"
                      onClick={() => togglePanel('context')}
                      className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                    >
                      <Minimize2 className="w-3.5 h-3.5 text-indigo-400" />
                      <span>Context Details ({Math.round(contextStats.usage_pct_of_budget)}%)</span>
                    </button>
                  )}
                  {sessionId && (
                    <>
                      <button
                        type="button"
                        onClick={() => { setShowMoreMenu(false); handleCompact(); }}
                        disabled={compacting || status === 'running'}
                        className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                      >
                        <Minimize2 className="w-3.5 h-3.5 text-emerald-400" />
                        <span>{compacting ? 'Compacting...' : 'Compact (/compact)'}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => { setShowMoreMenu(false); handleSummarize(); }}
                        disabled={summarizing || status === 'running'}
                        className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                      >
                        <FileText className="w-3.5 h-3.5 text-cyan-400" />
                        <span>{summarizing ? 'Summarizing...' : 'Summarize (/summarize)'}</span>
                      </button>
                    </>
                  )}
                  <div className="my-1 border-t border-slate-800" />
                  <button
                    type="button"
                    onClick={() => { setShowMoreMenu(false); handleStart(); }}
                    disabled={status === 'running'}
                    className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                  >
                    <RefreshCw className="w-3.5 h-3.5 text-indigo-400" />
                    <span>New Investigation Run</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        );

        if (!showComposer) {
          return (
            <div className="shrink-0 pt-2 border-t border-slate-800 flex items-center justify-between gap-2">
              {leftToolsCluster}
              {status === 'running' && (
                <span className="text-[11px] text-indigo-300 flex items-center gap-1 shrink-0">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Running...
                </span>
              )}
            </div>
          );
        }

        return (
          <div className="shrink-0 pt-2 border-t border-slate-800 space-y-1.5">
            {sessionId && status !== 'running' && !hasAgentForScope && (
              <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-indigo-500/10 border border-indigo-500/30 text-[11px] text-indigo-200">
                <span className="truncate">
                  No Interactive Agent report for <strong>{SCOPE_LABELS[scope] || scope}</strong> yet.
                </span>
                <button
                  type="button"
                  onClick={() => handleSendFollowup(true)}
                  className="shrink-0 px-2.5 py-1 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1 transition cursor-pointer"
                >
                  <Sparkles className="w-3 h-3" />
                  <span>Run Agent ({SHORT_SCOPE_LABELS[scope] || scope})</span>
                </button>
              </div>
            )}
            {latestScopeArtifact && (
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span>
                  Conversing about latest report: <strong className="text-indigo-300">v{latestScopeArtifact.version}</strong> ({latestScopeArtifact.mode === 'interactive' ? 'Interactive' : 'One-Shot'})
                </span>
                <button
                  type="button"
                  onClick={() => setCanvasArtifact(latestScopeArtifact)}
                  className="text-indigo-400 hover:text-indigo-300 underline"
                >
                  Open v{latestScopeArtifact.version} in Canvas
                </button>
              </div>
            )}
            <div className="bg-slate-900 border border-slate-700/80 rounded-xl focus-within:border-indigo-500 transition-colors shadow-inner flex flex-col">
              <textarea
                ref={followupTextareaRef}
                value={followupInput}
                onChange={(e) => setFollowupInput(e.target.value)}
                onKeyDown={(e) => {
                  if (effectiveEnterMode === 'send') {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      if (followupInput.trim() && status !== 'running') {
                        handleSendFollowup(false);
                      }
                    }
                  } else {
                    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                      e.preventDefault();
                      if (followupInput.trim() && status !== 'running') {
                        handleSendFollowup(false);
                      }
                    }
                  }
                }}
                placeholder="Ask a follow-up about the report, request tweaks, or type /compact..."
                rows={2}
                disabled={status === 'running'}
                className="w-full bg-transparent px-3 pt-2.5 pb-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none resize-none font-sans"
              />
              <div className="flex items-center justify-between gap-2 px-2 pb-1.5 pt-1 border-t border-slate-800/60">
                {leftToolsCluster}
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleSendFollowup(true)}
                    disabled={status === 'running'}
                    title={
                      hasAgentForScope
                        ? `Generate a new Interactive Agent report version for ${SCOPE_LABELS[scope] || scope}`
                        : `Generate an Interactive Agent report for ${SCOPE_LABELS[scope] || scope}`
                    }
                    className="h-7 px-2.5 rounded-md border border-slate-700 bg-slate-950 hover:bg-slate-800 text-slate-200 text-xs font-medium inline-flex items-center gap-1 transition disabled:opacity-40 cursor-pointer"
                  >
                    <Sparkles className="w-3 h-3 text-indigo-400" />
                    <span>{hasAgentForScope ? 'Re-run Report' : `Run (${SHORT_SCOPE_LABELS[scope] || scope})`}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSendFollowup(false)}
                    disabled={status === 'running' || !followupInput.trim()}
                    className="h-7 px-2.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium inline-flex items-center gap-1 transition disabled:opacity-40 cursor-pointer"
                  >
                    <Send className="w-3 h-3" />
                    <span>Send</span>
                  </button>
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between px-1 text-[11px] text-slate-400">
              <button
                type="button"
                onClick={handleToggleEnterMode}
                className="hover:text-slate-200 transition-colors flex items-center gap-1 cursor-pointer"
              >
                <CornerDownLeft className="w-3 h-3 text-slate-500" />
                <span>
                  {effectiveEnterMode === 'send'
                    ? 'Enter: Send • Shift+Enter: New Line'
                    : 'Enter: New Line • Ctrl+Enter: Send'}
                </span>
              </button>
              <span className="text-slate-500">Markdown & /compact supported</span>
            </div>
          </div>
        );
      })()}
    </div>
  );
};
