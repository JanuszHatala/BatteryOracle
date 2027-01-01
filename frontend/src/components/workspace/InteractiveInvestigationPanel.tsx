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
  DeviceBrainCard,
  AgentExperiment,
  AdbStatus,
  ObserverHintsResponse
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
  ChevronUp,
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
  MoreHorizontal,
  FlaskConical,
  Usb,
  Plus,
  Archive,
  Play,
  Terminal,
  Clock,
  Wifi
} from 'lucide-react';

type ActivePanel = null | 'models' | 'artifacts' | 'tools' | 'brain' | 'context' | 'experiments' | 'adb';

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
  list_bugreport_services: {
    label: 'Raw bugreport services',
    running: 'Listing raw bugreport services',
    done: 'Listed raw bugreport services'
  },
  inspect_bugreport_service: {
    label: 'Raw dumpsys section',
    running: 'Inspecting raw dumpsys section',
    done: 'Inspected raw dumpsys section'
  },
  search_bugreport: {
    label: 'Raw bugreport search',
    running: 'Searching raw bugreport archive',
    done: 'Searched raw bugreport archive'
  },
  manage_experiment: {
    label: 'Experiment tracker',
    running: 'Updating experiment tracker',
    done: 'Updated experiment tracker'
  },
  adb_inspect: {
    label: 'Live ADB inspect',
    running: 'Running read-only ADB check',
    done: 'Completed read-only ADB check'
  },
  adb_execute: {
    label: 'Live ADB action',
    running: 'Executing approved ADB command',
    done: 'Executed approved ADB command'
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

const formatUserMessageDisplay = (content: string): { label: string; isPresetPrompt: boolean } => {
  const trimmed = (content || '').trim();
  if (trimmed.startsWith('Run a live interactive forensic investigation for the currently focused bugreport')) {
    return { label: 'Investigate active focus (interactive triage)', isPresetPrompt: true };
  }
  if (trimmed.startsWith('Live ADB probe requested:')) {
    return { label: 'Run Live ADB Probe on connected device', isPresetPrompt: true };
  }
  if (trimmed.startsWith('Review recent multi-night trends (`compare_with_previous_reports`) and existing experiments')) {
    return { label: 'Propose overnight isolation experiment', isPresetPrompt: true };
  }
  if (trimmed.startsWith('Read the latest One-Shot diagnostic report(s)')) {
    return { label: 'Verify One-Shot Report against raw telemetry', isPresetPrompt: true };
  }
  if (trimmed.startsWith('Review all active and proposed experiments for this device')) {
    return { label: 'Evaluate active experiments', isPresetPrompt: true };
  }
  if (trimmed.startsWith('Verify the exact active scope metrics using tools (`compare_with_previous_reports`')) {
    return { label: 'Write formal Canvas Report for active focus', isPresetPrompt: true };
  }
  return { label: content, isPresetPrompt: false };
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
  if (args.service_name) return `Service: ${args.service_name}${args.filter_regex ? ` (${args.filter_regex})` : ''}${repSuffix}`;
  if (args.pattern) return `Pattern: "${args.pattern}"${repSuffix}`;
  if (args.command) return `Command: ${args.command}`;
  if (args.operation) return `${args.operation}${args.title ? `: ${args.title}` : ''}${args.experiment_id ? ` #${args.experiment_id}` : ''}`;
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
  reportName?: string;
  hasArchive?: boolean;
  deviceKey?: string;
  deviceDisplayName?: string;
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
  onReportImported?: (reportId: number) => void;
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

function formatReportShortLabel(id?: number | null, name?: string | null): string {
  const trimmed = (name || '').trim();
  if (trimmed) {
    const dayMatch = trimmed.match(/^(Day\s+\d+)\b/i);
    if (dayMatch) {
      return id ? `${dayMatch[1]} (#${id})` : dayMatch[1];
    }
    const shortName = trimmed.length > 18 ? `${trimmed.slice(0, 17).trimEnd()}...` : trimmed;
    return id ? `${shortName} (#${id})` : shortName;
  }
  return id ? `#${id}` : 'Report';
}

export const InteractiveInvestigationPanel: React.FC<InteractiveInvestigationPanelProps> = ({
  reportId,
  reportName,
  hasArchive = false,
  deviceKey: propDeviceKey,
  deviceDisplayName,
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
  onInspectBrain,
  onReportImported
}) => {
  const { showError, confirm, showNotice } = useDialog();
  const { theme } = useTheme();
  const { formatDateTime, formatTime } = useTimezone();
  const followupTextareaRef = useRef<HTMLTextAreaElement>(null);
  const editTextareaRef = useRef<HTMLTextAreaElement>(null);
  const liveTurnRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const threadContentRef = useRef<HTMLDivElement | null>(null);
  const isNearBottomRef = useRef(true);
  const currentFocusKey = `${reportId}:${scope}`;
  const [optimisticSavedFocus, setOptimisticSavedFocus] = useState<string | null>(null);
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
  const [observerHints, setObserverHints] = useState<ObserverHintsResponse | null>(null);
  const [dismissedHintIds, setDismissedHintIds] = useState<string[]>([]);
  const [experiments, setExperiments] = useState<AgentExperiment[]>([]);
  const [newExpTitle, setNewExpTitle] = useState('');
  const [newExpHypothesis, setNewExpHypothesis] = useState('');
  const [newExpAction, setNewExpAction] = useState('');
  const [creatingExp, setCreatingExp] = useState(false);

  const [adbStatus, setAdbStatus] = useState<AdbStatus | null>(null);
  const [adbHostIp, setAdbHostIp] = useState<string>(() => {
    try {
      return localStorage.getItem('battery_oracle_adb_host_ip') || '';
    } catch {
      return '';
    }
  });
  const [adbPairPort, setAdbPairPort] = useState('');
  const [adbPairCode, setAdbPairCode] = useState('');
  const [adbConnectPort, setAdbConnectPort] = useState('');
  const [adbBusy, setAdbBusy] = useState(false);
  const [adbAction, setAdbAction] = useState<'idle' | 'refresh' | 'discover' | 'pair' | 'connect' | 'disconnect' | 'test' | 'capture_profile' | 'capture_bugreport' | 'config'>('idle');
  const [adbMessage, setAdbMessage] = useState<string | null>(null);
  const [adbSetupOpen, setAdbSetupOpen] = useState<boolean>(false);
  const adbSetupTouchedRef = useRef<boolean>(false);
  const [adbAutoMonitor, setAdbAutoMonitor] = useState<boolean>(() => {
    try {
      return localStorage.getItem('battery_oracle_adb_auto_monitor') !== 'false';
    } catch {
      return true;
    }
  });
  const [adbLastTest, setAdbLastTest] = useState<{
    serial?: string;
    ok: boolean;
    message: string;
    latency_ms?: number;
    backend?: string;
    transport?: string;
    ts: string;
  } | null>(null);
  const [adbToast, setAdbToast] = useState<{ kind: 'connected' | 'restored' | 'lost'; text: string } | null>(null);
  const prevAdbConnectedRef = useRef<boolean | null>(null);
  const hadAdbConnectedRef = useRef<boolean>(false);
  const prevAdbSerialRef = useRef<string>('');
  const adbToastTimerRef = useRef<number | null>(null);
  const handledCaptureJobIdRef = useRef<string | null>(null);
  const sawActiveCaptureJobRef = useRef<boolean>(false);

  const [artifacts, setArtifacts] = useState<ReportArtifact[]>([]);
  const [canvasArtifact, setCanvasArtifact] = useState<ReportArtifact | null>(null);
  const [editingArtifactId, setEditingArtifactId] = useState<number | null>(null);
  const [editingArtifactTitle, setEditingArtifactTitle] = useState('');
  const [savingArtifactTitle, setSavingArtifactTitle] = useState(false);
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

  const handleThreadScroll = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    isNearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  }, []);

  const scrollToBottom = useCallback((force = false) => {
    if (!force && !isNearBottomRef.current) return;
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const el = scrollContainerRef.current;
        if (el) {
          el.scrollTop = el.scrollHeight;
        }
      });
    });
  }, []);

  useEffect(() => {
    scrollToBottom(false);
  }, [messages.length, steps, status, qaHistory.length, scrollToBottom]);

  useEffect(() => {
    const contentEl = threadContentRef.current;
    if (!contentEl || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => {
      if (!isNearBottomRef.current) return;
      requestAnimationFrame(() => {
        const sc = scrollContainerRef.current;
        if (sc) {
          sc.scrollTop = sc.scrollHeight;
        }
      });
    });
    ro.observe(contentEl);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    setOptimisticSavedFocus(null);
  }, [currentFocusKey]);

  useEffect(() => {
    if (status === 'awaiting_approval' || status === 'awaiting_user' || status === 'error') {
      scrollToBottom(true);
    }
  }, [status, scrollToBottom]);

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
      .filter((t) => !t.dedup && (t.type === 'tool_result' || t.type === 'compacted' || t.type === 'reasoning_step' || t.type === 'brain_update'))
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
    } else if (ev.type === 'experiment_update' && ev.experiments) {
      setExperiments(ev.experiments);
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
      scrollToBottom(true);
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
      scrollToBottom(true);
    } else if (ev.type === 'completed') {
      markAllStepsDone();
      setMemoryUpdates(ev.session?.memory_updates || ev.memory_updates || []);
      if (ev.artifact && (ev.artifact.mode || 'interactive') === 'interactive') {
        setOptimisticSavedFocus(`${reportId}:${ev.artifact.scope || scope}`);
      }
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
            focus_report_id: reportId,
            focus_scope: ev.artifact!.scope || scope,
            created_at: ev.artifact!.created_at
          }
        ]);
      }
      setSteps([]);
      setStatus('completed');
      refreshArtifacts();
      onCompleted();
      scrollToBottom(true);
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
    scrollToBottom(true);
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
    scrollToBottom(true);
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

  const deviceKey = (propDeviceKey || '').trim() || (deviceInfo || '').split('|')[0].trim().replace(/\//g, '-') || 'Android Device';

  const showAdbToast = useCallback((kind: 'connected' | 'restored' | 'lost', text: string) => {
    setAdbToast({ kind, text });
    if (adbToastTimerRef.current) {
      window.clearTimeout(adbToastTimerRef.current);
    }
    adbToastTimerRef.current = window.setTimeout(() => {
      setAdbToast(null);
    }, 5000);
  }, []);

  const updateAdbHostIp = useCallback((nextIp: string) => {
    setAdbHostIp(nextIp);
    try {
      localStorage.setItem('battery_oracle_adb_host_ip', nextIp);
    } catch {
      // ignore storage errors
    }
  }, []);

  const sanitizeIpInput = (raw: string): string => {
    const cleaned = raw.replace(/[^0-9.]/g, '').replace(/\.{2,}/g, '.').replace(/^\./, '');
    const parts = cleaned.split('.').slice(0, 4).map((seg) => seg.slice(0, 3));
    return parts.join('.').slice(0, 15);
  };

  const sanitizePortInput = (raw: string): string => {
    const digits = raw.replace(/\D/g, '').slice(0, 5);
    if (!digits) return '';
    const num = parseInt(digits, 10);
    if (num > 65535) return '65535';
    return digits;
  };

  const sanitizeCodeInput = (raw: string): string => raw.replace(/\D/g, '').slice(0, 6);

  const handleAdbFieldChange = (raw: string, field: 'host' | 'pairPort' | 'connectPort') => {
    const val = raw.trim();
    if (val.includes(':') && !val.startsWith('[')) {
      const idx = val.lastIndexOf(':');
      const hostPart = sanitizeIpInput(val.slice(0, idx));
      const portPart = sanitizePortInput(val.slice(idx + 1));
      if (hostPart) updateAdbHostIp(hostPart);
      if (field === 'pairPort') setAdbPairPort(portPart);
      else if (field === 'connectPort') setAdbConnectPort(portPart);
      return;
    }
    if (field === 'host') updateAdbHostIp(sanitizeIpInput(raw));
    else if (field === 'pairPort') setAdbPairPort(sanitizePortInput(raw));
    else setAdbConnectPort(sanitizePortInput(raw));
  };

  const loadAdbStatus = useCallback(async (ping = false, manual = false, logStatus = false) => {
    if (ping) {
      setAdbAction((cur) => (cur === 'idle' ? 'refresh' : cur));
    }
    try {
      const st = await api.getAdbStatus(ping, logStatus);
      setAdbStatus(st);
      if (st?.last_endpoint && st.last_endpoint.includes(':')) {
        const idx = st.last_endpoint.lastIndexOf(':');
        const h = st.last_endpoint.slice(0, idx);
        const p = st.last_endpoint.slice(idx + 1);
        setAdbHostIp((prev) => prev || h);
        setAdbConnectPort((prev) => prev || p);
      }
      const online = (st?.devices || []).filter((d) => d.state === 'device');
      if (!adbSetupTouchedRef.current) {
        const shouldExpandSetup =
          online.length === 0 && st?.connection_mode !== 'host_bridge';
        setAdbSetupOpen(shouldExpandSetup);
      }
      if (manual) {
        if (online.length > 0) {
          setAdbMessage(null);
        } else {
          setAdbMessage(null);
        }
      }
    } catch (err: any) {
      if (manual) {
        setAdbMessage(`✗ Refresh failed: ${err?.message || 'ADB probe error'}`);
      }
    } finally {
      if (ping) {
        setAdbAction((cur) => (cur === 'refresh' ? 'idle' : cur));
      }
    }
  }, []);

  useEffect(() => {
    if (activePanel === 'adb') {
      adbSetupTouchedRef.current = false;
      loadAdbStatus(true, false, (adbStatus?.logs || []).length === 0);
      return;
    }
    loadAdbStatus(false);
  }, [loadAdbStatus, activePanel]);

  useEffect(() => {
    if (!adbStatus) return;
    const online = (adbStatus.devices || []).filter((d) => d.state === 'device');
    const isConnectedNow = online.length > 0;
    const primarySerial = online[0]?.serial || '';

    if (prevAdbConnectedRef.current !== null && prevAdbConnectedRef.current !== isConnectedNow) {
      if (isConnectedNow) {
        showAdbToast(
          hadAdbConnectedRef.current ? 'restored' : 'connected',
          hadAdbConnectedRef.current
            ? `ADB connection restored (${primarySerial})`
            : `ADB connected (${primarySerial})`
        );
      } else {
        const lostLabel = prevAdbSerialRef.current || 'device';
        showAdbToast('lost', `ADB connection lost (${lostLabel}) - reconnect in ADB panel`);
      }
    }
    if (isConnectedNow) {
      hadAdbConnectedRef.current = true;
      prevAdbSerialRef.current = primarySerial;
    }
    prevAdbConnectedRef.current = isConnectedNow;
  }, [adbStatus, showAdbToast]);

  const toggleAdbAutoMonitor = useCallback(() => {
    setAdbAutoMonitor((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('battery_oracle_adb_auto_monitor', next ? 'true' : 'false');
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  useEffect(() => {
    if (!adbAutoMonitor) return;
    const interval = window.setInterval(() => {
      if (document.visibilityState === 'visible' && !adbBusy) {
        loadAdbStatus(true);
      }
    }, 30000);
    return () => window.clearInterval(interval);
  }, [adbAutoMonitor, adbBusy, loadAdbStatus]);

  const handleAdvisorAction = async (opts: {
    message?: string;
    actionPreset?: 'audit_device' | 'save_dossier' | 'investigate' | 'review_one_shot' | 'evaluate_experiments' | 'write_report' | 'live_adb_probe' | 'propose_experiment';
    requestNewReport?: boolean;
  }) => {
    const trimmed = (opts.message ?? '').trim();
    const shortFocus = formatReportShortLabel(reportId, reportName);
    const isHolisticPreset = opts.actionPreset === 'audit_device' || opts.actionPreset === 'save_dossier';
    const effScope = isHolisticPreset ? 'all' : scope;
    const isNewReportReq = Boolean(
      opts.requestNewReport || opts.actionPreset === 'write_report' || opts.actionPreset === 'save_dossier'
    );
    const presetLabels: Record<string, string> = {
      audit_device: `Audit Device: ${shortFocus} · Holistic`,
      save_dossier: `Save Optimization Dossier: ${shortFocus}`,
      investigate: `Investigate current focus (${shortFocus} · ${SCOPE_LABELS[scope] || scope})`,
      live_adb_probe: `Run live ADB state probe against ${shortFocus}`,
      propose_experiment: `Propose next isolation experiment for ${shortFocus}`,
      review_one_shot: `Verify One-Shot report(s) for ${shortFocus} · ${SCOPE_LABELS[scope] || scope}`,
      evaluate_experiments: `Evaluate open experiments against ${shortFocus}`,
      write_report: `Write Canvas report for ${shortFocus} · ${SCOPE_LABELS[scope] || scope}`
    };
    const displayMsg = trimmed || (opts.actionPreset ? presetLabels[opts.actionPreset] : '');
    setSteps([]);
    setLastError(null);
    if (displayMsg) {
      setMessages((prev) => [
        ...prev,
        { role: 'user', type: 'message', content: displayMsg, created_at: new Date().toISOString() }
      ]);
    }
    setStatus('running');
    scrollToBottom(true);
    try {
      await api.sendDeviceAdvisorMessageStream(
        deviceKey,
        {
          report_id: reportId,
          scope: effScope,
          custom_start: effScope === 'custom' ? customStart : undefined,
          custom_end: effScope === 'custom' ? customEnd : undefined,
          message: trimmed || undefined,
          action_preset: opts.actionPreset,
          request_new_report: isNewReportReq,
          tool_policy_overrides: toolOverrides,
          agent_provider: agentProviderOv || undefined,
          agent_model: agentModelOv || undefined,
          compactor_provider: compactorProviderOv || undefined,
          compactor_model: compactorModelOv || undefined
        },
        handleStreamEvent
      );
      if (isNewReportReq) {
        refreshArtifacts();
      }
    } catch (err) {
      setStatus('error');
      showError(err, 'Device Advisor');
    }
  };

  const handleNewAdvisorThread = async () => {
    const ok = await confirm({
      title: 'Start Fresh Advisor Thread?',
      message: `Archive the current continuous conversation for ${deviceDisplayName || deviceKey} and start a fresh thread? All Agent Brain memories and Experiments are preserved.`,
      confirmLabel: 'Start Fresh Thread',
      variant: 'primary'
    });
    if (!ok) return;
    try {
      await api.archiveDeviceAgentThread(deviceKey);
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
    } catch (err) {
      showError(err, 'Archiving Advisor Thread');
    }
  };

  const handleCreateExperiment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newExpTitle.trim() || !newExpHypothesis.trim()) return;
    setCreatingExp(true);
    try {
      const created = await api.createExperiment(deviceKey, {
        title: newExpTitle.trim(),
        hypothesis: newExpHypothesis.trim(),
        action_taken: newExpAction.trim(),
        baseline_report_id: reportId,
        status: 'active'
      });
      setExperiments((prev) => [created, ...prev]);
      setNewExpTitle('');
      setNewExpHypothesis('');
      setNewExpAction('');
    } catch (err) {
      showError(err, 'Creating Experiment');
    } finally {
      setCreatingExp(false);
    }
  };

  const handleUpdateExperimentStatus = async (expId: number, nextStatus: string) => {
    try {
      const updated = await api.updateExperiment(expId, { status: nextStatus });
      setExperiments((prev) => prev.map((ex) => (ex.id === expId ? updated : ex)));
    } catch (err) {
      showError(err, 'Updating Experiment');
    }
  };

  const handleDeleteExperiment = async (expId: number) => {
    try {
      await api.deleteExperiment(expId);
      setExperiments((prev) => prev.filter((ex) => ex.id !== expId));
    } catch (err) {
      showError(err, 'Deleting Experiment');
    }
  };

  const handleAdbPair = async (e: React.FormEvent) => {
    e.preventDefault();
    const host = adbHostIp.trim();
    const port = adbPairPort.trim();
    if (!host || !port || !adbPairCode.trim()) return;
    const ep = `${host}:${port}`;
    setAdbBusy(true);
    setAdbAction('pair');
    setAdbMessage(`Pairing with ${ep}...`);
    try {
      const res = await api.pairAdbDevice(ep, adbPairCode.trim());
      if (res.success) {
        updateAdbHostIp(host);
        setAdbPairPort('');
        setAdbPairCode('');
        setAdbMessage(
          `${res.output}\n\nPaired! Now enter the Connect Port shown on Android's Wireless Debugging screen below and click Connect.`
        );
      } else {
        setAdbMessage(res.output);
      }
      await loadAdbStatus(false);
    } catch (err: any) {
      setAdbMessage(err?.message || 'Pairing failed');
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleAdbConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    const host = adbHostIp.trim();
    const port = adbConnectPort.trim();
    if (!host || !port) return;
    const ep = `${host}:${port}`;
    setAdbBusy(true);
    setAdbAction('connect');
    setAdbMessage(`Connecting to ${ep}...`);
    try {
      updateAdbHostIp(host);
      const res = await api.connectAdbDevice(ep, deviceKey);
      if (res.success) {
        setAdbMessage(null);
        adbSetupTouchedRef.current = false;
        setAdbSetupOpen(false);
      } else {
        setAdbMessage(`✗ ${res.output}`);
      }
      if (res.status) setAdbStatus(res.status);
    } catch (err: any) {
      setAdbMessage(err?.message || 'Connection failed');
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleDiscoverAdb = async () => {
    setAdbBusy(true);
    setAdbAction('discover');
    setAdbMessage('Scanning LAN mDNS for Wireless Debugging...');
    try {
      const res = await api.discoverAdbDevices({ timeout: 2.5, auto_connect: true, device_key: deviceKey });
      if (res.status) setAdbStatus(res.status);
      if (res.connect_services?.length) {
        const first = res.connect_services[0];
        updateAdbHostIp(first.ip);
        setAdbConnectPort(String(first.port));
      } else if (res.pairing_services?.length) {
        const firstPair = res.pairing_services[0];
        updateAdbHostIp(firstPair.ip);
        setAdbPairPort(String(firstPair.port));
        adbSetupTouchedRef.current = true;
        setAdbSetupOpen(true);
      }
      if (res.success) {
        setAdbMessage(null);
        adbSetupTouchedRef.current = false;
        setAdbSetupOpen(false);
      } else if (res.pairing_services?.length) {
        setAdbMessage(`Found pairing endpoint ${res.pairing_services[0].endpoint} - enter the 6-digit code.`);
      } else if (res.connect_services?.length) {
        setAdbMessage(`Found ${res.connect_services[0].endpoint}, but connect failed (check pairing).`);
      } else {
        setAdbMessage('No Wireless Debugging devices discovered via mDNS.');
      }
    } catch (err: any) {
      setAdbMessage(`✗ Scan failed: ${err?.message || 'mDNS scan error'}`);
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleAdbDisconnect = async (endpoint?: string) => {
    setAdbBusy(true);
    setAdbAction('disconnect');
    try {
      const res = await api.disconnectAdbDevice(endpoint);
      setAdbMessage(null);
      if (res.status) setAdbStatus(res.status);
    } catch (err: any) {
      setAdbMessage(`✗ ${err?.message || 'Disconnect failed'}`);
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleCaptureLiveProfile = async () => {
    setAdbBusy(true);
    setAdbAction('capture_profile');
    setAdbMessage('Capturing live device profile over ADB (Settings, AppOps, Doze, Packages)... (~5-15s)');
    try {
      await api.captureLiveAdbProfile({ device_key: deviceKey });
      setAdbMessage(null);
      await loadAdbStatus(false);
    } catch (err: any) {
      setAdbMessage(`✗ ${err?.message || 'Capture failed'}`);
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleChangeAdbMode = async (mode: 'auto' | 'host_bridge' | 'local') => {
    setAdbBusy(true);
    setAdbAction('config');
    setAdbMessage(null);
    adbSetupTouchedRef.current = false;
    try {
      const st = await api.updateAdbConfig({ connection_mode: mode });
      setAdbStatus(st);
      const online = (st?.devices || []).filter((d) => d.state === 'device');
      setAdbSetupOpen(online.length === 0 && mode !== 'host_bridge');
    } catch (err: any) {
      setAdbMessage(`✗ ${err?.message || 'Failed to update ADB mode.'}`);
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleTestAdbConnection = async (serial?: string) => {
    setAdbBusy(true);
    setAdbAction('test');
    setAdbMessage('Testing live ADB connectivity (model, Android version, battery, latency)...');
    const nowTs = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    try {
      const res = await api.testAdbConnection({ device_key: deviceKey, serial });
      if (res.success) {
        setAdbMessage(null);
        setAdbLastTest({
          serial: res.serial,
          ok: true,
          message: res.message || 'ADB connection verified.',
          latency_ms: res.latency_ms,
          backend: res.backend,
          transport: res.transport,
          ts: nowTs
        });
      } else {
        setAdbMessage(`✗ ${res.error || 'ADB test failed.'}`);
        setAdbLastTest({
          serial: res.serial || serial,
          ok: false,
          message: res.error || 'ADB test failed.',
          ts: nowTs
        });
      }
      await loadAdbStatus(false);
    } catch (err: any) {
      setAdbMessage(`✗ ${err?.message || 'ADB test failed.'}`);
      setAdbLastTest({
        serial,
        ok: false,
        message: err?.message || 'ADB test failed.',
        ts: nowTs
      });
    } finally {
      setAdbBusy(false);
      setAdbAction('idle');
    }
  };

  const handleCaptureAdbBugreport = async (serial?: string) => {
    sawActiveCaptureJobRef.current = true;
    setAdbBusy(true);
    setAdbAction('capture_bugreport');
    setAdbMessage('Starting bugreport capture over ADB (0%)...');
    try {
      await api.startAdbBugreportCapture({ device_key: deviceKey, serial });
      await loadAdbStatus(false);
    } catch (err: any) {
      sawActiveCaptureJobRef.current = false;
      setAdbBusy(false);
      setAdbAction('idle');
      setAdbMessage(`✗ ${err?.message || 'Bugreport capture failed.'}`);
    }
  };

  useEffect(() => {
    const job = adbStatus?.capture_job;
    if (!job) return;
    if (job.active) {
      sawActiveCaptureJobRef.current = true;
      setAdbBusy(true);
      setAdbAction('capture_bugreport');
      setAdbMessage(job.stage || `Capturing bugreport (${job.pct || 0}%)...`);
      return;
    }
    if (sawActiveCaptureJobRef.current && job.job_id && job.job_id !== handledCaptureJobIdRef.current) {
      handledCaptureJobIdRef.current = job.job_id;
      sawActiveCaptureJobRef.current = false;
      setAdbBusy(false);
      setAdbAction((cur) => (cur === 'capture_bugreport' ? 'idle' : cur));
      if (job.error) {
        setAdbMessage(`✗ ${job.error}`);
      } else if (job.report_id) {
        setAdbMessage(null);
        onReportImported?.(job.report_id);
      }
    }
  }, [adbStatus?.capture_job, onReportImported]);

  useEffect(() => {
    const isCapturing = Boolean(adbStatus?.capture_job?.active || adbAction === 'capture_bugreport');
    if (!isCapturing) return;
    const timer = window.setInterval(() => {
      loadAdbStatus(false);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [adbStatus?.capture_job?.active, adbAction, loadAdbStatus]);

  // Load continuous Advisor session per deviceKey (preserving conversation across bugreports)
  useEffect(() => {
    let cancelled = false;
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

    const initDeviceAdvisor = async () => {
      const [loadedArtifacts, devResp] = await Promise.all([
        refreshArtifacts(),
        api.getDeviceAgentSession(deviceKey).catch(() => null)
      ]);
      if (cancelled) return;
      if (devResp?.experiments) {
        setExperiments(devResp.experiments);
      } else {
        setExperiments([]);
      }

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

      if (devResp?.session) {
        restoreFromSession(devResp.session, loadedArtifacts);
        // Sync focus if user is currently viewing a different report/scope on this device
        if (devResp.session.report_id !== reportId || devResp.session.scope !== scope) {
          api.updateAgentSessionFocus(devResp.session.id, {
            report_id: reportId,
            scope,
            custom_start: customStart,
            custom_end: customEnd
          }).then((res) => {
            if (!cancelled && res?.session?.messages) {
              setMessages(res.session.messages);
              if (res.session.context_stats && Object.keys(res.session.context_stats).length > 0) {
                setContextStats(res.session.context_stats);
              }
            }
          }).catch(() => {});
        }
      } else if (autoStartAgent && !initialArtifactId) {
        handleAdvisorAction({ actionPreset: 'investigate' });
      } else {
        setStatus('idle');
      }
    };

    initDeviceAdvisor();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deviceKey]);

  // Sync live focus when switching bugreport or scope within the same device
  useEffect(() => {
    refreshArtifacts();
    if (!sessionId || status === 'running') return;
    api.updateAgentSessionFocus(sessionId, {
      report_id: reportId,
      scope,
      custom_start: customStart,
      custom_end: customEnd
    }).then((res) => {
      if (res?.session?.messages) {
        setMessages(res.session.messages);
      }
      if (res?.session?.context_stats && Object.keys(res.session.context_stats).length > 0) {
        setContextStats(res.session.context_stats);
      }
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportId, scope]);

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
    scrollToBottom(true);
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

    if (!text && requestNewReport) {
      await handleAdvisorAction({ actionPreset: 'write_report' });
      return;
    }

    const defaultReportPrompt = hasAgentForScope
      ? `Verify exact metrics for the ${SCOPE_LABELS[scope] || scope} scope first (using tools if not yet fetched for this scope), and generate an updated standalone Canvas report incorporating our investigation and discussion.`
      : `Verify exact metrics for the ${SCOPE_LABELS[scope] || scope} scope first (compare with prior reports and inspect raw dumpsys or live ADB if connected) before generating a complete standalone Canvas report for this exact scope.`;
    const finalMsg = text || defaultReportPrompt;
    if (!explicitMessage) setFollowupInput('');

    // Context-first composer: first free-text note on an unaudited report launches holistic Audit with context
    if (!requestNewReport && !hasAnyAgentForReport && finalMsg) {
      await handleAdvisorAction({ message: finalMsg, actionPreset: 'audit_device' });
      return;
    }

    if (!sessionId) {
      await handleAdvisorAction({ message: finalMsg, requestNewReport });
      return;
    }

    setSteps([]);
    setMessages((prev) => [
      ...prev,
      { role: 'user', type: 'message', content: finalMsg, created_at: new Date().toISOString() }
    ]);
    setStatus('running');
    scrollToBottom(true);
    try {
      await api.sendAgentFollowupStream(
        sessionId,
        { message: finalMsg, request_new_report: requestNewReport, report_id: reportId, scope, custom_start: customStart, custom_end: customEnd },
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

  const handleRenameArtifact = async (artifactId: number, newTitle: string) => {
    const trimmed = newTitle.trim();
    if (!trimmed) return;
    setSavingArtifactTitle(true);
    try {
      const updatedArt = await api.updateReportArtifact(artifactId, { title: trimmed });
      await refreshArtifacts();
      if (canvasArtifact?.id === artifactId) {
        setCanvasArtifact(updatedArt);
      }
      setEditingArtifactId(null);
      setEditingArtifactTitle('');
      onCompleted();
    } catch (err) {
      showError(err, 'Renaming Report Version');
    } finally {
      setSavingArtifactTitle(false);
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
    scrollToBottom(true);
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
  const anyAgentArtifactsForReport = artifacts.filter((a) => a.mode === 'interactive');
  const activeDossierArtifact = agentScopeArtifacts[0] || anyAgentArtifactsForReport[0];
  const oneShotArtifacts = artifacts.filter((a) => a.mode === 'one_shot');
  const oneShotCount = oneShotArtifacts.length;
  const currentScopeOneShot = scopeArtifacts.find((a) => a.mode === 'one_shot') || oneShotArtifacts[0];
  const hasAgentForScope = agentScopeArtifacts.length > 0 || optimisticSavedFocus === currentFocusKey;
  const hasAnyAgentForReport =
    anyAgentArtifactsForReport.length > 0 || Boolean(optimisticSavedFocus?.startsWith(`${reportId}:`));
  useEffect(() => {
    if (anyAgentArtifactsForReport.length > 0 && optimisticSavedFocus?.startsWith(`${reportId}:`)) {
      setOptimisticSavedFocus(null);
    }
  }, [anyAgentArtifactsForReport.length, optimisticSavedFocus, reportId]);
  const latestScopeArtifact = activeDossierArtifact || currentScopeOneShot;
  const visibleLibraryArtifacts = libraryFilter === 'scope' ? scopeArtifacts : artifacts;

  const { hasInvestigatedFocus, hasAuditedReport, hasReportFindings } = React.useMemo(() => {
    let curRid: number | undefined = undefined;
    let curScope: string | undefined = undefined;
    let investigated = hasAgentForScope;
    let auditedReport = hasAnyAgentForReport;
    let reportFindings = hasAnyAgentForReport;
    let lastUserWasInvestigate = false;
    let lastUserWasAudit = false;

    for (let i = 0; i < messages.length; i++) {
      const m = messages[i];
      if (m.type === 'focus_switch') {
        curRid = m.report_id ?? curRid;
        curScope = m.scope ?? curScope;
        lastUserWasInvestigate = false;
        lastUserWasAudit = false;
        continue;
      }

      if (m.role === 'user') {
        if (m.focus_report_id !== undefined) curRid = m.focus_report_id;
        if (m.focus_scope !== undefined) curScope = m.focus_scope;
        const content = (m.content || '').trim();
        const preset = (m.preset || '').toLowerCase();
        lastUserWasAudit =
          preset === 'audit_device' ||
          preset === 'investigate' ||
          content.startsWith('Audit Device:') ||
          content.startsWith('Investigate:');
        lastUserWasInvestigate =
          preset === 'investigate' ||
          content.startsWith('Investigate:') ||
          content.startsWith('Run a live interactive forensic investigation');
        continue;
      }

      if (m.role === 'assistant') {
        const effRid = m.focus_report_id ?? curRid;
        const effScope = m.focus_scope ?? curScope;
        const matchesReport = effRid === reportId;
        const matchesFocus = matchesReport && effScope === scope;
        const isNonEmpty =
          m.type === 'artifact' ||
          (m.type === 'reply' && Boolean((m.content || '').trim()));
        if (matchesReport && isNonEmpty) {
          reportFindings = true;
          if (m.type === 'artifact' || lastUserWasAudit) {
            auditedReport = true;
          }
        }
        if (matchesFocus && isNonEmpty) {
          if (m.type === 'artifact' || lastUserWasInvestigate) {
            investigated = true;
          }
        }
        lastUserWasInvestigate = false;
        lastUserWasAudit = false;
      }
    }
    return {
      hasInvestigatedFocus: investigated,
      hasAuditedReport: auditedReport,
      hasReportFindings: reportFindings,
    };
  }, [messages, reportId, scope, hasAgentForScope, hasAnyAgentForReport]);

  // Reset dismissed observer hints when switching reports
  useEffect(() => {
    setDismissedHintIds([]);
  }, [reportId]);

  // Fetch deterministic Advisor Observer hints (zero LLM cost)
  useEffect(() => {
    let cancelled = false;
    if (!reportId) {
      setObserverHints(null);
      return;
    }
    const timer = window.setTimeout(() => {
      api.getReportObserverHints(reportId)
        .then((res) => {
          if (!cancelled) setObserverHints(res);
        })
        .catch(() => {
          if (!cancelled) setObserverHints(null);
        });
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [reportId, scope, customStart, customEnd, artifacts.length, messages.length]);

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
        onRenameArtifact={handleRenameArtifact}
        onDeleteArtifact={handleDeleteArtifact}
      />
    );
  }

  return (
    <div className="@container h-full flex flex-col overflow-hidden rounded-xl border border-indigo-500/30 bg-slate-950/80 p-2.5 @[420px]:p-3 space-y-2.5">
      {adbToast && (
        <div
          className={`fixed top-16 right-4 z-50 flex items-center gap-2 px-3.5 py-2 rounded-lg border shadow-xl text-xs font-medium backdrop-blur-md transition-all ${
            adbToast.kind === 'lost'
              ? 'bg-rose-950/90 border-rose-500/50 text-rose-200'
              : 'bg-emerald-950/90 border-emerald-500/50 text-emerald-200'
          }`}
        >
          <Usb className={`w-3.5 h-3.5 shrink-0 ${adbToast.kind === 'lost' ? 'text-rose-400' : 'text-emerald-400'}`} />
          <span>{adbToast.text}</span>
          <button
            type="button"
            onClick={() => setAdbToast(null)}
            className="ml-1 text-slate-400 hover:text-slate-100 cursor-pointer"
            title="Dismiss"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {/* Slim Single-Row Header */}
      <div className="shrink-0 flex items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex items-center gap-1.5 @[400px]:gap-2 min-w-0">
          <Bot className="w-4 h-4 text-indigo-400 shrink-0" />
          <span
            title="Device Advisor"
            className="hidden @[320px]:inline font-semibold text-sm text-slate-100 truncate"
          >
            Device Advisor
          </span>
          <span
            title={`Focused on ${reportName || `Report #${reportId}`} (${SCOPE_LABELS[scope] || scope})${hasArchive ? ' · Raw dumpsys archive available' : ' · DB telemetry only'}`}
            className="text-[11px] px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-medium shrink-0 inline-flex items-center gap-1.5"
          >
            <span className={`w-1.5 h-1.5 rounded-full ${hasArchive ? 'bg-emerald-400' : 'bg-slate-400'}`} />
            <span>{formatReportShortLabel(reportId, reportName)} · {SHORT_SCOPE_LABELS[scope] || scope}</span>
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
      <div
        ref={scrollContainerRef}
        onScroll={handleThreadScroll}
        className="flex-1 min-h-0 overflow-y-auto pr-1 pb-5"
      >
      <div ref={threadContentRef} className="space-y-3">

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

      {/* Agent Sequence: Grouped by Report Context with Sticky Dividers */}
      {messages.length > 0 && (() => {
        type ChatSection = {
          key: string;
          header: { msg: AgentMessage; idx: number; title: string } | null;
          items: Array<{ msg: AgentMessage; idx: number }>;
        };
        const sections: ChatSection[] = [];
        let lastReportId: number | undefined = undefined;
        let currentSection: ChatSection | null = null;

        for (let idx = 0; idx < messages.length; idx++) {
          const msg = messages[idx];
          if (msg.type === 'focus_switch') {
            const isReportChange =
              lastReportId === undefined || (msg.report_id !== undefined && msg.report_id !== lastReportId);
            if (msg.report_id !== undefined) lastReportId = msg.report_id;
            const focusTitle = `Focused on ${msg.report_name || `Report #${msg.report_id}`} (${SCOPE_LABELS[msg.scope || ''] || msg.scope})${msg.created_at ? ` · ${formatDateTime(msg.created_at, { includeYear: true, includeSeconds: true })}` : ''}`;
            if (isReportChange) {
              currentSection = {
                key: `sec-${msg.report_id ?? 'x'}-${idx}`,
                header: { msg, idx, title: focusTitle },
                items: []
              };
              sections.push(currentSection);
            } else {
              if (!currentSection) {
                currentSection = { key: `sec-init-${idx}`, header: null, items: [] };
                sections.push(currentSection);
              }
              currentSection.items.push({ msg, idx });
            }
          } else {
            if (msg.focus_report_id !== undefined) lastReportId = msg.focus_report_id;
            if (!currentSection) {
              currentSection = { key: `sec-init-${idx}`, header: null, items: [] };
              sections.push(currentSection);
            }
            currentSection.items.push({ msg, idx });
          }
        }

        return (
          <div className="space-y-4">
            {sections.map((sec) => (
              <section key={sec.key} className="space-y-2.5">
                {sec.header && (
                  <div
                    className={`sticky top-0 z-10 py-2 -mx-1 px-1 flex items-center gap-2.5 backdrop-blur-md ${
                      theme === 'dark' ? 'bg-slate-950/90' : 'bg-white/90'
                    }`}
                  >
                    <div className="flex-1 h-[2px] bg-gradient-to-r from-transparent via-indigo-500/45 to-indigo-500/45" />
                    <span
                      title={sec.header.title}
                      className={`px-3 py-1 rounded-full border font-semibold text-[11px] inline-flex items-center gap-1.5 whitespace-nowrap shadow-xs ${
                        theme === 'dark'
                          ? 'bg-indigo-950/90 border-indigo-500/45 text-indigo-200'
                          : 'bg-indigo-50 border-indigo-300/80 text-indigo-700'
                      }`}
                    >
                      <FileText className="w-3 h-3 text-indigo-400 shrink-0" />
                      <span>
                        {formatReportShortLabel(sec.header.msg.report_id, sec.header.msg.report_name)} · {SCOPE_LABELS[sec.header.msg.scope || ''] || sec.header.msg.scope}
                      </span>
                    </span>
                    <div className="flex-1 h-[2px] bg-gradient-to-l from-transparent via-indigo-500/45 to-indigo-500/45" />
                  </div>
                )}
                {sec.items.map(({ msg, idx }) => {
                  if (msg.type === 'focus_switch') {
                    const focusTitle = `Focused on ${msg.report_name || `Report #${msg.report_id}`} (${SCOPE_LABELS[msg.scope || ''] || msg.scope})${msg.created_at ? ` · ${formatDateTime(msg.created_at, { includeYear: true, includeSeconds: true })}` : ''}`;
                    return (
                      <div key={`focus-${idx}`} className="py-1 flex items-center gap-2 text-[10px] text-slate-500">
                        <div className="flex-1 border-t border-dashed border-slate-700/80" />
                        <span
                          title={focusTitle}
                          className="px-2 py-0.5 rounded-full bg-slate-900 border border-slate-800 text-slate-400 font-medium whitespace-nowrap"
                        >
                          Scope: {SCOPE_LABELS[msg.scope || ''] || msg.scope}
                        </span>
                        <div className="flex-1 border-t border-dashed border-slate-700/80" />
                      </div>
                    );
                  }
            if (msg.type === 'artifact') {
              const artSteps = msg.steps ? mapRawTraceToSteps(msg.steps, `msg-${idx}`) : [];
              return (
                <div key={`art-wrap-${msg.artifact_id || idx}`} className="space-y-1.5">
                  {renderActivityAccordion(`msg-${idx}`, artSteps)}
                  <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 space-y-2">
                    {/* Row 1: Status + Version + Model + Timestamp on left, Open in Canvas + Remove on right */}
                    <div className="flex items-center justify-between gap-2 flex-nowrap min-w-0">
                      <div className="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden">
                        <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                        <span
                          title={`Report Version ${msg.version || 1}`}
                          className="text-xs px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 font-semibold shrink-0"
                        >
                          v{msg.version || 1}
                        </span>
                        {msg.model && (
                          <span
                            title={msg.provider ? `${msg.provider}: ${msg.model}` : msg.model}
                            className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800 min-w-0 truncate max-w-[180px]"
                          >
                            {formatShortModel(msg.model)}
                          </span>
                        )}
                        {msg.created_at && (
                          <span
                            title={`Generated: ${formatDateTime(msg.created_at, { includeYear: true, includeSeconds: true })}`}
                            className="text-[11px] text-slate-400 whitespace-nowrap shrink-0 inline-flex items-center"
                          >
                            <span className="hidden @[330px]:inline">{formatDateTime(msg.created_at)}</span>
                            <Clock className="w-3 h-3 inline @[330px]:hidden" />
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <Button
                          variant="primary"
                          size="sm"
                          onClick={() => handleOpenArtifactById(msg.artifact_id)}
                          title={`Open Report v${msg.version || 1} in Canvas`}
                          className="h-7 px-2 @[380px]:px-2.5 text-xs whitespace-nowrap"
                        >
                          <ExternalLink className="w-3.5 h-3.5 @[320px]:mr-1 shrink-0" />
                          <span className="hidden @[480px]:inline">Open in Canvas</span>
                          <span className="hidden @[320px]:inline @[480px]:hidden">Canvas</span>
                        </Button>
                        <button
                          type="button"
                          onClick={() => handleRevertFromMessage(idx)}
                          disabled={status === 'running'}
                          title="Remove card from thread (report stays in Artifacts)"
                          className="h-7 w-7 inline-flex items-center justify-center rounded text-slate-400 hover:text-rose-400 hover:bg-slate-900/70 transition disabled:opacity-40 cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    {/* Row 2: Full-Width Title */}
                    <div
                      title={msg.title || 'Battery Diagnostic Report'}
                      className="text-sm font-semibold text-slate-100 leading-snug line-clamp-2"
                    >
                      {msg.title || 'Battery Diagnostic Report'}
                    </div>

                    {/* Row 3: Full-Width Snippet */}
                    {msg.summary_snippet && (
                      <p
                        title={msg.summary_snippet}
                        className="text-xs text-slate-300/90 line-clamp-2 leading-relaxed"
                      >
                        {msg.summary_snippet}
                      </p>
                    )}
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
              const displayMsg = formatUserMessageDisplay(msg.content || '');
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
                  <div className="flex flex-col items-end max-w-[85%]">
                    <div
                      title={displayMsg.isPresetPrompt ? msg.content : undefined}
                      className="w-full rounded-lg bg-indigo-600/25 border border-indigo-500/40 px-3 py-2 text-xs text-slate-100 whitespace-pre-wrap"
                    >
                      {displayMsg.label}
                      {msg.edited && (
                        <span className="ml-2 text-[10px] text-indigo-300/80 italic">(edited)</span>
                      )}
                    </div>
                    {msg.created_at && (
                      <span
                        title={`Sent: ${formatDateTime(msg.created_at, { includeYear: true, includeSeconds: true })}`}
                        className="mt-0.5 pr-1 text-[10px] text-slate-500 opacity-60 group-hover:opacity-100 transition tabular-nums select-none"
                      >
                        {formatTime(msg.created_at)}
                      </span>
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
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`text-[10px] font-semibold uppercase tracking-wider ${
                        isSummary ? 'text-emerald-400' : 'text-slate-500'
                      }`}
                    >
                      {isSummary ? 'Thread Summary' : 'Agent'}
                    </span>
                    {msg.created_at && (
                      <span
                        title={`Responded: ${formatDateTime(msg.created_at, { includeYear: true, includeSeconds: true })}`}
                        className="text-[10px] text-slate-500 opacity-65 group-hover:opacity-100 transition tabular-nums"
                      >
                        · {formatTime(msg.created_at)}
                      </span>
                    )}
                  </div>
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
                {(msg.content || '').trim() ? (
                  <div className={`prose ${theme === 'dark' ? 'prose-invert' : ''} prose-xs max-w-none`}>
                    <MarkdownView content={msg.content || ''} />
                  </div>
                ) : (
                  <div className="text-xs italic text-amber-300/90 flex items-center gap-1.5 py-0.5">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                    <span>No response text was returned by the model. Click Investigate below or delete/re-run this turn.</span>
                  </div>
                )}
                </div>
              </div>
            );
                })}
              </section>
            ))}
          </div>
        );
      })()}

      {/* Idle / Empty State with Contextual Advisor Starters */}
      {status === 'idle' && !sessionId && messages.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-700/80 bg-slate-900/40 p-5 text-center space-y-3 my-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400 mx-auto">
            <Bot className="w-5 h-5" />
          </div>
          <div className="space-y-1">
            <div className="text-sm font-semibold text-slate-100">
              Continuous Forensic Advisor · {deviceDisplayName || deviceKey}
            </div>
            <p className="text-xs text-slate-400 max-w-md mx-auto">
              Lives continuously across bugreports for this device. Focused on <strong>{formatReportShortLabel(reportId, reportName)} ({SCOPE_LABELS[scope] || scope})</strong>
              {hasArchive ? ' with raw dumpsys archive access.' : '.'}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            <Button
              variant="primary"
              size="sm"
              onClick={() => handleAdvisorAction({ actionPreset: 'investigate' })}
              title={
                (adbStatus?.devices || []).some((d) => d.state === 'device')
                  ? 'Run deep investigation: compare past bugreports, inspect raw dumpsys, and automatically check Live ADB state'
                  : 'Run deep investigation: compare past bugreports and inspect raw dumpsys'
              }
            >
              <Sparkles className="w-3.5 h-3.5 mr-1.5" />
              Investigate Focus
              {(adbStatus?.devices || []).some((d) => d.state === 'device') && (
                <span className="ml-1.5 px-1.5 py-0.5 rounded bg-white/20 text-white border border-white/25 text-[9px] font-semibold inline-flex items-center gap-1 leading-none">
                  <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: '#34d399' }} />
                  ADB
                </span>
              )}
            </Button>
            <Button variant="outline" size="sm" onClick={() => handleAdvisorAction({ actionPreset: 'propose_experiment' })}>
              <FlaskConical className="w-3.5 h-3.5 mr-1.5 text-amber-400" />
              Propose Experiment
            </Button>
            <Button variant="outline" size="sm" onClick={() => handleAdvisorAction({ actionPreset: 'review_one_shot' })}>
              <FileText className="w-3.5 h-3.5 mr-1.5 text-emerald-400" />
              Verify One-Shot
            </Button>
            {experiments.some((e) => e.status === 'active' || e.status === 'proposed') && (
              <Button variant="outline" size="sm" onClick={() => handleAdvisorAction({ actionPreset: 'evaluate_experiments' })}>
                <FlaskConical className="w-3.5 h-3.5 mr-1.5 text-amber-400" />
                Evaluate Experiments
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={() => handleAdvisorAction({ actionPreset: 'write_report' })}>
              <FolderOpen className="w-3.5 h-3.5 mr-1.5 text-indigo-400" />
              Write Canvas Report
            </Button>
            {artifacts.length > 0 && (
              <Button variant="ghost" size="sm" onClick={() => setActivePanel('artifacts')}>
                <FolderOpen className="w-3.5 h-3.5 mr-1.5 text-slate-400" />
                Artifacts ({artifacts.length})
              </Button>
            )}
          </div>
        </div>
      )}

      {/* Live Turn Area (bottom of thread): Current Turn Completed Accordion, Tool Approval, Error Recovery, Adaptive Questions */}
      <div ref={liveTurnRef} className="space-y-3">
        {renderActivityAccordion('current-turn', steps.filter((s) => s.status === 'done'))}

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
          const isAdbExecute = pendingApproval.tool === 'adb_execute';
          return (
            <div className="p-3.5 rounded-lg border border-amber-500/40 bg-amber-500/10 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-amber-300 font-medium text-sm">
                  <ShieldAlert className="w-4 h-4 shrink-0" />
                  <span>{isAdbExecute ? 'ADB Action Approval Required' : `Permission Required: ${tMeta.label}`}</span>
                </div>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-950/70 text-amber-200/80 border border-amber-500/20">
                  {pendingApproval.tool}
                </span>
              </div>
              {pendingApproval.thought && <p className="text-xs text-slate-300">{pendingApproval.thought}</p>}
              {isAdbExecute && pendingApproval.args?.command ? (
                <pre className="text-xs font-mono bg-slate-950 px-3 py-2 rounded border border-amber-500/40 text-emerald-300 overflow-x-auto">
                  adb shell {String(pendingApproval.args.command)}
                </pre>
              ) : friendlyArgs ? (
                <div className="text-xs bg-slate-950/80 px-2.5 py-1.5 rounded border border-slate-800 text-slate-200">
                  {friendlyArgs}
                </div>
              ) : null}
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" size="sm" onClick={() => handleApproveTool('allow_once')}>
                  {isAdbExecute ? 'Approve & Execute Once' : 'Allow for this request'}
                </Button>
                {!isAdbExecute && (
                  <>
                    <Button variant="outline" size="sm" onClick={() => handleApproveTool('allow_session')}>
                      Allow for this session
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => handleApproveTool('always_allow')}>
                      Always allow
                    </Button>
                  </>
                )}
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
      </div>

      {/* Always-Visible Docked Panel Area (above bottom toolbar, never hidden by scroll) */}
      {activePanel && (
        <div
          className={`relative shrink-0 advisor-drawer-panel rounded-xl p-3 ${
            activePanel === 'adb'
              ? 'h-[470px] max-h-[65vh] flex flex-col overflow-hidden'
              : 'max-h-[48vh] overflow-y-auto space-y-2.5'
          }`}
        >
          <button
            type="button"
            onClick={() => setActivePanel(null)}
            aria-label="Close panel"
            title="Close panel"
            className="advisor-drawer-close-btn absolute top-2.5 right-2.5 z-20 w-6 h-6 rounded-md inline-flex items-center justify-center transition cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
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
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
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
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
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
                </div>
              </div>

              {visibleLibraryArtifacts.length === 0 ? (
                <div className="text-xs text-slate-400 py-2">
                  No saved report artifacts yet.
                </div>
              ) : (
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {visibleLibraryArtifacts.map((art) => {
                    const isEditingThis = editingArtifactId === art.id;
                    return (
                      <div
                        key={art.id}
                        onClick={() => {
                          if (isEditingThis) return;
                          setCanvasArtifact(art);
                          setActivePanel(null);
                        }}
                        className="w-full text-left p-2 rounded-lg bg-slate-950/70 border border-slate-800 hover:border-indigo-500/50 transition flex items-start justify-between gap-2 cursor-pointer group"
                      >
                        <div className="min-w-0 flex-1">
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
                            {isEditingThis ? (
                              <div className="flex items-center gap-1 flex-1 min-w-[160px]" onClick={(e) => e.stopPropagation()}>
                                <input
                                  type="text"
                                  value={editingArtifactTitle}
                                  onChange={(e) => setEditingArtifactTitle(e.target.value)}
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter') handleRenameArtifact(art.id, editingArtifactTitle);
                                    if (e.key === 'Escape') setEditingArtifactId(null);
                                  }}
                                  autoFocus
                                  className="flex-1 min-w-0 bg-slate-900 border border-indigo-500 rounded px-2 py-0.5 text-xs text-slate-100 focus:outline-none"
                                />
                                <button
                                  type="button"
                                  disabled={savingArtifactTitle || !editingArtifactTitle.trim()}
                                  onClick={() => handleRenameArtifact(art.id, editingArtifactTitle)}
                                  className="p-1 rounded bg-emerald-600 text-white disabled:opacity-40"
                                  title="Save title"
                                >
                                  <CheckCircle2 className="w-3 h-3" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setEditingArtifactId(null)}
                                  className="p-1 rounded text-slate-400 hover:text-slate-200"
                                  title="Cancel"
                                >
                                  <X className="w-3 h-3" />
                                </button>
                              </div>
                            ) : (
                              <span title={art.title} className="text-xs font-medium text-slate-100 truncate">{art.title}</span>
                            )}
                          </div>
                          {art.summary_snippet && (
                            <p title={art.summary_snippet} className="text-[11px] text-slate-400 mt-1 line-clamp-1">{art.summary_snippet}</p>
                          )}
                        </div>
                        <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                          <span
                            title={`Generated: ${formatDateTime(art.created_at, { includeYear: true })}`}
                            className="text-[11px] text-slate-500 mr-1 whitespace-nowrap"
                          >
                            {formatDateTime(art.created_at)}
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingArtifactId(art.id);
                              setEditingArtifactTitle(art.title || '');
                            }}
                            title="Rename version title"
                            className="p-1 rounded text-slate-500 hover:text-indigo-300 hover:bg-slate-900 transition"
                          >
                            <Pencil className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              const ok = await confirm({
                                title: `Delete Report v${art.version}?`,
                                message: `Permanently delete v${art.version} (${art.scope})?`,
                                confirmLabel: 'Delete',
                                variant: 'danger'
                              });
                              if (ok) await handleDeleteArtifact(art.id);
                            }}
                            title="Delete version"
                            className="p-1 rounded text-slate-500 hover:text-rose-400 hover:bg-slate-900 transition"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {activePanel === 'tools' && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
                <span className="text-xs font-semibold text-slate-200">Session Tool Policies</span>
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
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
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
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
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

          {activePanel === 'experiments' && (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
                <div className="flex items-center gap-1.5 font-semibold text-slate-200">
                  <FlaskConical className="w-3.5 h-3.5 text-amber-400" />
                  <span>Cross-Day Experiments · {deviceDisplayName || deviceKey}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  {experiments.some((e) => e.status === 'active' || e.status === 'proposed') && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={status === 'running'}
                      onClick={() => { setActivePanel(null); handleAdvisorAction({ actionPreset: 'evaluate_experiments' }); }}
                    >
                      <Play className="w-3 h-3 mr-1 text-emerald-400" />
                      Evaluate on {formatReportShortLabel(reportId, reportName)}
                    </Button>
                  )}
                </div>
              </div>

              <form onSubmit={handleCreateExperiment} className="grid grid-cols-1 sm:grid-cols-3 gap-1.5 bg-slate-950/70 p-2 rounded-lg border border-slate-800">
                <input
                  type="text"
                  value={newExpTitle}
                  onChange={(e) => setNewExpTitle(e.target.value)}
                  placeholder="Experiment title..."
                  className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-xs text-slate-100"
                />
                <input
                  type="text"
                  value={newExpHypothesis}
                  onChange={(e) => setNewExpHypothesis(e.target.value)}
                  placeholder="Hypothesis & target metric..."
                  className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-xs text-slate-100"
                />
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={newExpAction}
                    onChange={(e) => setNewExpAction(e.target.value)}
                    placeholder="Action taken (optional)"
                    className="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-xs text-slate-100"
                  />
                  <Button type="submit" variant="primary" size="sm" disabled={creatingExp || !newExpTitle.trim() || !newExpHypothesis.trim()}>
                    <Plus className="w-3 h-3" />
                  </Button>
                </div>
              </form>

              {experiments.length === 0 ? (
                <div className="text-slate-400 py-2">No experiments tracked yet for this device.</div>
              ) : (
                <div className="space-y-1.5 max-h-52 overflow-y-auto">
                  {experiments.map((exp) => {
                    const badgeColor =
                      exp.status === 'passed' ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40' :
                      exp.status === 'failed' ? 'bg-rose-500/20 text-rose-300 border-rose-500/40' :
                      exp.status === 'active' ? 'bg-indigo-500/20 text-indigo-300 border-indigo-500/40' :
                      exp.status === 'partial' ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' :
                      'bg-slate-800 text-slate-400 border-slate-700';
                    return (
                      <div key={exp.id} className="p-2 rounded-lg bg-slate-950/70 border border-slate-800 flex items-start justify-between gap-2">
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className={`text-[10px] px-1.5 py-0.2 rounded border font-semibold uppercase ${badgeColor}`}>
                              {exp.status}
                            </span>
                            <span className="font-medium text-slate-200">{exp.title}</span>
                            {exp.baseline_report_id && <span className="text-[10px] text-slate-500">Baseline R#{exp.baseline_report_id}</span>}
                          </div>
                          <div className="text-[11px] text-slate-400">{exp.hypothesis}</div>
                          {exp.verdict_summary && (
                            <div className="text-[11px] text-emerald-300/90">Verdict (R#{exp.verdict_report_id || '?'}): {exp.verdict_summary}</div>
                          )}
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {exp.status === 'proposed' && (
                            <button type="button" onClick={() => handleUpdateExperimentStatus(exp.id, 'active')} className="px-1.5 py-0.5 rounded bg-indigo-600/30 text-indigo-200 text-[10px] hover:bg-indigo-600/50">
                              Activate
                            </button>
                          )}
                          {(exp.status === 'active' || exp.status === 'proposed') && (
                            <button type="button" onClick={() => handleUpdateExperimentStatus(exp.id, 'abandoned')} className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 text-[10px] hover:text-slate-200">
                              Abandon
                            </button>
                          )}
                          <button type="button" onClick={() => handleDeleteExperiment(exp.id)} className="p-1 text-slate-500 hover:text-rose-400" title="Delete experiment">
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {activePanel === 'adb' && (() => {
            const onlineDevices = (adbStatus?.devices || []).filter((d) => d.state === 'device');
            const isOnline = onlineDevices.length > 0;
            const adbMode = adbStatus?.connection_mode || 'auto';
            const activeBackend = adbStatus?.active_backend || 'container_local';
            const hb = adbStatus?.host_bridge;
            const localInfo = adbStatus?.local_adb;
            const showStatusBanner = Boolean(adbBusy || (adbMessage && adbMessage.startsWith('✗')));
            const checkedStr = adbStatus?.last_checked_at ? formatDateTime(adbStatus.last_checked_at) : null;
            return (
            <div className="flex flex-col h-full min-h-0 gap-2 text-xs">
              {/* Pinned Top Section */}
              <div className="shrink-0 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 pr-8">
                  <div className="flex items-center gap-1.5 font-semibold text-slate-200 min-w-0">
                    <Terminal className={`w-3.5 h-3.5 shrink-0 ${isOnline ? 'text-emerald-400' : 'text-slate-400'}`} />
                    <span className="truncate">Live & Wireless ADB</span>
                    <span className={`text-[10px] px-1.5 py-0.5 rounded-full border font-medium shrink-0 ${
                      isOnline
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        : 'bg-slate-800/80 text-slate-400 border-slate-700'
                    }`}>
                      {isOnline ? `Connected (${onlineDevices.length})` : 'Not Connected'}
                    </span>
                    <button
                      type="button"
                      onClick={toggleAdbAutoMonitor}
                      title={adbAutoMonitor ? 'Live 30s ADB heartbeat monitor is ON (click to pause)' : 'Live ADB monitor is paused (click to enable)'}
                      className={`text-[10px] px-1.5 py-0.5 rounded-full border font-medium inline-flex items-center gap-1 cursor-pointer transition shrink-0 ${
                        adbAutoMonitor
                          ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30 hover:bg-indigo-500/25'
                          : 'bg-slate-900 text-slate-500 border-slate-700 hover:text-slate-300'
                      }`}
                    >
                      <span className={`w-1.5 h-1.5 rounded-full ${adbAutoMonitor ? 'bg-indigo-400 animate-pulse' : 'bg-slate-600'}`} />
                      <span>Monitor {adbAutoMonitor ? '30s' : 'Off'}</span>
                    </button>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {isOnline && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => handleTestAdbConnection(onlineDevices[0]?.serial)}
                        disabled={adbBusy}
                        title="Run live ADB shell connectivity test (model, battery %, latency)"
                      >
                        {adbAction === 'test' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                        {adbAction === 'test' ? 'Testing...' : 'Test Live'}
                      </Button>
                    )}
                    {adbMode !== 'host_bridge' && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={handleDiscoverAdb}
                        disabled={adbBusy}
                        title="Scan LAN via mDNS (_adb-tls-connect._tcp) and auto-connect to Wireless Debugging"
                      >
                        {adbAction === 'discover' ? (
                          <Loader2 className="w-3 h-3 mr-1 animate-spin" />
                        ) : (
                          <Wifi className="w-3 h-3 mr-1" />
                        )}
                        {adbAction === 'discover' ? 'Scanning...' : 'Scan LAN'}
                      </Button>
                    )}
                    <Button
                      variant={adbSetupOpen ? 'primary' : 'outline'}
                      size="sm"
                      onClick={() => {
                        adbSetupTouchedRef.current = true;
                        setAdbSetupOpen((v) => !v);
                      }}
                      title="Expand or collapse Direct IP Pair & Connect form"
                    >
                      {adbSetupOpen ? <ChevronUp className="w-3 h-3 mr-1" /> : <ChevronDown className="w-3 h-3 mr-1" />}
                      IP Setup
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => loadAdbStatus(true, true, true)}
                      disabled={adbBusy}
                      title="Re-scan Host Bridge & Container ADB, ping devices, and log status"
                    >
                      <RefreshCw className={`w-3 h-3 mr-1 ${adbBusy || adbAction === 'refresh' ? 'animate-spin' : ''}`} />
                      {adbAction === 'refresh' ? 'Refreshing...' : 'Refresh'}
                    </Button>
                  </div>
                </div>

                {/* Hybrid ADB Connection Mode & Dual-Backend Health Strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 px-2 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800/90 text-[11px]">
                  <div className="flex items-center gap-1">
                    {([
                      { id: 'auto', label: 'Auto (Hybrid)', tip: 'Prefer Mac Host ADB Bridge (mDNS) when paired, fall back to Container Direct IP' },
                      { id: 'host_bridge', label: 'Host Bridge', tip: 'Always use Mac / Host ADB server (ADB_SERVER_SOCKET) with mDNS' },
                      { id: 'local', label: 'Direct IP', tip: 'Always use BatteryOracle container ADB daemon with persisted ./data/adb keys & IP:Port' }
                    ] as const).map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        disabled={adbBusy}
                        onClick={() => handleChangeAdbMode(opt.id)}
                        title={opt.tip}
                        className={`px-2 py-0.5 rounded border font-medium transition cursor-pointer disabled:opacity-50 ${
                          adbMode === opt.id
                            ? 'bg-indigo-500/20 text-indigo-300 border-indigo-500/50'
                            : 'bg-slate-900/80 text-slate-400 border-slate-800 hover:text-slate-200'
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[10px]">
                    <span
                      title={hb?.error ? `Host Bridge (${hb.socket}): ${hb.error}` : `Host Bridge: ${hb?.socket || 'tcp:host.docker.internal:5037'}`}
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border ${
                        activeBackend === 'host_bridge'
                          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35 font-medium'
                          : hb?.reachable
                          ? 'bg-slate-900 text-slate-300 border-slate-700'
                          : 'bg-slate-900/60 text-slate-500 border-slate-800'
                      }`}
                    >
                      <span className={`w-1.5 h-1.5 rounded-full ${hb?.reachable ? (hb.online_count > 0 ? 'bg-emerald-400' : 'bg-amber-400') : 'bg-slate-600'}`} />
                      Host Bridge: {hb?.reachable ? `${hb.online_count} online${hb.latency_ms != null ? ` (${hb.latency_ms}ms)` : ''}` : 'Off'}
                    </span>
                    <span
                      title="Container-local ADB daemon using persisted ./data/adb RSA keys"
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border ${
                        activeBackend === 'container_local'
                          ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/35 font-medium'
                          : 'bg-slate-900/60 text-slate-400 border-slate-800'
                      }`}
                    >
                      <span className={`w-1.5 h-1.5 rounded-full ${(localInfo?.online_count || 0) > 0 ? 'bg-emerald-400' : 'bg-slate-600'}`} />
                      Local IP: {localInfo?.online_count || 0} online
                    </span>
                    {checkedStr && (
                      <span className="text-slate-500 hidden @[520px]:inline" title={`Last probed: ${checkedStr}`}>
                        {checkedStr}
                      </span>
                    )}
                  </div>
                </div>

                {adbLastTest && (
                  <div className={`flex items-center justify-between gap-2 px-2.5 py-1 rounded border text-[11px] ${
                    adbLastTest.ok
                      ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                      : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                  }`}>
                    <span className="truncate font-mono">
                      {adbLastTest.ok ? '✓' : '✗'} {adbLastTest.message}
                    </span>
                    <span className="text-[10px] opacity-80 shrink-0">
                      Tested {adbLastTest.ts}
                    </span>
                  </div>
                )}

                {!adbStatus?.available ? (
                  <div className="p-2.5 rounded bg-slate-950/70 border border-slate-800 text-slate-400">
                    ADB binary is not available in this runtime ({adbStatus?.error || 'not installed'}).
                  </div>
                ) : (
                  <>
                    {(adbStatus.devices || []).length === 0 ? (
                      adbMode === 'host_bridge' && (
                        <div className="px-2.5 py-2 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] text-slate-400">
                          {hb?.reachable
                            ? 'Mac Host ADB Bridge is reachable, but no phone is connected on your Mac. Connect via Wireless Debugging on Mac or switch to Auto (Hybrid) / Direct IP.'
                            : 'Mac Host ADB Bridge is unreachable (run "adb start-server" on Mac or switch to Direct IP).'}
                        </div>
                      )
                    ) : (
                      <div className="space-y-1.5">
                        {adbStatus.devices.map((d) => {
                          const transportLabel = d.transport === 'mdns' ? 'mDNS TLS' : d.transport === 'ip' ? 'Direct IP' : 'USB';
                          const backendLabel = d.backend === 'host_bridge' ? 'Host Bridge' : 'Local';
                          return (
                          <div key={d.serial} className="flex flex-wrap items-center justify-between gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className={`w-2 h-2 rounded-full shrink-0 ${d.state === 'device' ? 'bg-emerald-400' : 'bg-amber-400'}`} />
                              <span className="font-mono text-slate-200 truncate" title={d.serial}>{d.serial}</span>
                              {d.model && <span className="text-slate-400 truncate">({d.model})</span>}
                              <span className="text-[10px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-300 shrink-0">{d.state}</span>
                              <span className={`text-[10px] px-1.5 py-0.2 rounded border shrink-0 ${
                                d.backend === 'host_bridge'
                                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                                  : 'bg-indigo-500/10 text-indigo-300 border-indigo-500/30'
                              }`}>
                                {transportLabel} · {backendLabel}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                              {d.state === 'device' && (
                                <>
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => handleTestAdbConnection(d.serial)}
                                    disabled={adbBusy}
                                    title="Verify live ADB shell connectivity, battery level, and latency"
                                  >
                                    {adbAction === 'test' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                    {adbAction === 'test' ? 'Testing...' : 'Test'}
                                  </Button>
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={handleCaptureLiveProfile}
                                    disabled={adbBusy}
                                    title="Capture live Settings, AppOps, and Doze config into Device Profiles"
                                  >
                                    {adbAction === 'capture_profile' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                    {adbAction === 'capture_profile' ? 'Capturing Profile...' : 'Capture Profile'}
                                  </Button>
                                  <Button
                                    variant="primary"
                                    size="sm"
                                    onClick={() => handleCaptureAdbBugreport(d.serial)}
                                    disabled={adbBusy}
                                    title="Capture full Android bugreport zip over Wireless/USB ADB and import it"
                                  >
                                    {adbAction === 'capture_bugreport' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                    {adbAction === 'capture_bugreport' ? 'Capturing Bugreport...' : 'Capture Bugreport'}
                                  </Button>
                                </>
                              )}
                              {d.is_wireless && d.backend !== 'host_bridge' && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => handleAdbDisconnect(d.serial)}
                                  disabled={adbBusy}
                                  className="text-rose-300 border-rose-500/40 hover:bg-rose-500/15 hover:text-rose-200"
                                  title={`Disconnect ${d.serial}`}
                                >
                                  {adbAction === 'disconnect' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                  Disconnect
                                </Button>
                              )}
                            </div>
                          </div>
                          );
                        })}
                      </div>
                    )}

                    {adbSetupOpen && (
                      <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <label className="text-[11px] font-medium text-slate-300 shrink-0">Phone IP (shared):</label>
                          <input
                            type="text"
                            inputMode="decimal"
                            maxLength={15}
                            value={adbHostIp}
                            onChange={(e) => handleAdbFieldChange(e.target.value, 'host')}
                            placeholder="Phone IP (192.168.x.x or IP:Port)"
                            className="flex-1 min-w-[160px] bg-slate-900 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100"
                          />
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                          <form onSubmit={handleAdbPair} className="p-2 rounded-lg bg-slate-900/60 border border-slate-800 space-y-1.5">
                            <div className="text-[11px] font-medium text-slate-300">1. Wireless Pair (one-time)</div>
                            <div className="flex gap-1.5">
                              <input
                                type="text"
                                inputMode="numeric"
                                maxLength={5}
                                value={adbPairPort}
                                onChange={(e) => handleAdbFieldChange(e.target.value, 'pairPort')}
                                placeholder="Pair port"
                                className="w-24 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100"
                              />
                              <input
                                type="text"
                                inputMode="numeric"
                                maxLength={6}
                                value={adbPairCode}
                                onChange={(e) => setAdbPairCode(sanitizeCodeInput(e.target.value))}
                                placeholder="6-digit code"
                                className="flex-1 min-w-0 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100"
                              />
                              <Button type="submit" variant="outline" size="sm" disabled={adbBusy || !adbHostIp.trim() || !adbPairPort.trim() || !adbPairCode.trim()}>
                                {adbAction === 'pair' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                {adbAction === 'pair' ? 'Pairing...' : 'Pair'}
                              </Button>
                            </div>
                          </form>

                          <form onSubmit={handleAdbConnect} className="p-2 rounded-lg bg-slate-900/60 border border-slate-800 space-y-1.5">
                            <div className="text-[11px] font-medium text-slate-300">2. Wireless Connect</div>
                            <div className="flex gap-1.5">
                              <input
                                type="text"
                                inputMode="numeric"
                                maxLength={5}
                                value={adbConnectPort}
                                onChange={(e) => handleAdbFieldChange(e.target.value, 'connectPort')}
                                placeholder="Connect port (e.g. 5555)"
                                className="flex-1 min-w-0 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100"
                              />
                              <Button type="submit" variant="primary" size="sm" disabled={adbBusy || !adbHostIp.trim() || !adbConnectPort.trim()}>
                                {adbAction === 'connect' && <Loader2 className="w-3 h-3 mr-1 animate-spin" />}
                                {adbAction === 'connect' ? 'Connecting...' : 'Connect'}
                              </Button>
                            </div>
                          </form>
                        </div>
                      </div>
                    )}

                    {showStatusBanner && adbMessage && (
                      <div className={`px-2.5 py-1.5 rounded border text-[11px] font-mono flex items-center gap-2 ${
                        adbMessage.startsWith('✗')
                          ? 'bg-rose-950/60 border-rose-500/40 text-rose-300'
                          : 'bg-slate-900 border-slate-700 text-slate-300'
                      }`}>
                        {adbBusy && <Loader2 className="w-3 h-3 animate-spin shrink-0 text-indigo-400" />}
                        <span className="truncate" title={adbMessage}>{adbMessage}</span>
                      </div>
                    )}
                  </>
                )}
              </div>

              {/* Scrollable Bottom Activity Log */}
              {adbStatus?.available && (
                <div className="flex-1 min-h-0 flex flex-col rounded-lg bg-slate-950 border border-slate-800 overflow-hidden">
                  <div className="shrink-0 flex items-center justify-between px-2.5 py-1.5 border-b border-slate-800/80 bg-slate-900/60">
                    <span className="text-[11px] font-medium text-slate-300">
                      Activity Log ({(adbStatus.logs || []).length})
                    </span>
                    {(adbStatus.logs || []).length > 0 && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await api.clearAdbLogs();
                            await loadAdbStatus(false);
                          } catch {
                            // ignore
                          }
                        }}
                        className="text-[10px] text-slate-400 hover:text-slate-200 cursor-pointer"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                  <div className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden p-2 font-mono text-[11px] space-y-1.5">
                    {(adbStatus.logs || []).length === 0 ? (
                      <div className="text-slate-500 py-2">
                        No ADB commands recorded yet. Click Refresh or Connect to view activity.
                      </div>
                    ) : (
                      [...(adbStatus.logs || [])].reverse().map((entry, idx) => (
                        <div key={`${entry.ts}-${idx}`} className="border-b border-slate-800/60 pb-1.5 last:border-b-0 last:pb-0 space-y-0.5 leading-snug">
                          <div className="flex items-baseline gap-1.5 min-w-0">
                            <span className="text-slate-500 shrink-0">[{entry.ts}]</span>
                            <span className="text-indigo-300 break-words min-w-0">$ {entry.command}</span>
                          </div>
                          <div className={`pl-4 break-words ${entry.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                            → {entry.summary}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
            );
          })()}
        </div>
      )}

      {/* Bottom Toolbar / Continuous Advisor Chat Composer */}
      {(() => {
        const showComposer =
          status === 'completed' || status === 'idle' || (latestScopeArtifact && status !== 'awaiting_user' && status !== 'awaiting_approval');
        const shortModelChipLabel = modelLabel
          ? (modelLabel.includes(' · ') ? formatShortModel(modelLabel.split(' · ').slice(1).join(' · ')) : formatShortModel(modelLabel))
          : 'Models';
        const openExperimentsCount = experiments.filter((e) => e.status === 'active' || e.status === 'proposed').length;
        const adbConnected = (adbStatus?.devices || []).some((d) => d.state === 'device');

        const leftToolsCluster = (
          <div className="flex items-center gap-1 min-w-0 flex-nowrap" ref={moreMenuRef}>
            <button
              type="button"
              onClick={() => togglePanel('models')}
              title={modelLabel ? `Session Models: ${modelLabel}` : 'Session Model Overrides'}
              className={`h-7 px-1.5 @[380px]:px-2 rounded-md border text-[11px] font-medium inline-flex items-center gap-1 transition cursor-pointer shrink-0 ${
                activePanel === 'models'
                  ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
              }`}
            >
              <Cpu className="w-3 h-3 text-indigo-400 shrink-0" />
              <span className="hidden @[380px]:inline truncate max-w-[78px] @[520px]:max-w-[115px]">{shortModelChipLabel}</span>
            </button>

            <button
              type="button"
              onClick={() => togglePanel('artifacts')}
              title="Report Artifacts Library"
              className={`hidden @[310px]:inline-flex h-7 px-1.5 @[420px]:px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer shrink-0 ${
                activePanel === 'artifacts'
                  ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
              }`}
            >
              <FolderOpen className="w-3 h-3 text-indigo-400 shrink-0" />
              <span className="hidden @[760px]:inline">Artifacts</span>
              <span className="text-[10px] px-1 rounded bg-slate-800 text-slate-300">{artifacts.length}</span>
            </button>

            <button
              type="button"
              onClick={() => togglePanel('experiments')}
              title={`Cross-Day Experiments (${deviceKey})`}
              className={`hidden @[460px]:inline-flex h-7 px-1.5 @[660px]:px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer shrink-0 ${
                activePanel === 'experiments'
                  ? 'bg-amber-500/20 border-amber-500/60 text-amber-200'
                  : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-amber-500/50 hover:text-slate-100'
              }`}
            >
              <FlaskConical className="w-3 h-3 text-amber-400 shrink-0" />
              <span className="hidden @[660px]:inline">Experiments</span>
              {openExperimentsCount > 0 && (
                <span className="text-[10px] px-1 rounded bg-amber-500/20 text-amber-300">
                  {openExperimentsCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => togglePanel('adb')}
              title={adbConnected ? 'Live & Wireless ADB: Connected' : 'Live & Wireless ADB: Not Connected'}
              className={`hidden @[520px]:inline-flex h-7 px-1.5 @[720px]:px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer shrink-0 ${
                activePanel === 'adb'
                  ? (adbConnected
                      ? 'bg-emerald-500/20 border-emerald-500/60 text-emerald-200'
                      : 'bg-slate-800/80 border-slate-600 text-slate-200')
                  : (adbConnected
                      ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-300 hover:border-emerald-400'
                      : 'bg-slate-950/80 border-slate-700/80 text-slate-400 hover:border-slate-500 hover:text-slate-200')
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${adbConnected ? 'bg-emerald-400' : 'bg-slate-500'}`} />
              <Usb className={`w-3 h-3 shrink-0 ${adbConnected ? 'text-emerald-400' : 'text-slate-400'}`} />
              <span className="hidden @[720px]:inline">ADB</span>
            </button>

            <button
              type="button"
              onClick={() => togglePanel('tools')}
              title="Session Tool Policies"
              className={`hidden @[840px]:inline-flex h-7 px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer shrink-0 ${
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
              className={`hidden @[840px]:inline-flex h-7 px-2 rounded-md border text-[11px] font-medium items-center gap-1 transition cursor-pointer shrink-0 ${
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

            <div className="relative shrink-0">
              <button
                type="button"
                onClick={() => setShowMoreMenu((v) => !v)}
                title="More agent actions"
                className={`h-7 w-7 @[620px]:w-auto @[620px]:px-2 rounded-md border text-[11px] font-medium inline-flex items-center justify-center gap-1 transition cursor-pointer ${
                  showMoreMenu
                    ? 'bg-indigo-600/25 border-indigo-500/60 text-indigo-200'
                    : 'bg-slate-950/80 border-slate-700/80 text-slate-300 hover:border-indigo-500/50 hover:text-slate-100'
                }`}
              >
                <MoreHorizontal className="w-3.5 h-3.5 shrink-0" />
                <span className="hidden @[620px]:inline">More</span>
              </button>

              {showMoreMenu && (
                <div className="absolute bottom-full left-0 mb-1.5 z-40 w-52 rounded-lg advisor-drawer-panel py-1 text-xs">
                  <button
                    type="button"
                    onClick={() => togglePanel('artifacts')}
                    className="@[310px]:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center justify-between gap-2"
                  >
                    <span className="flex items-center gap-2">
                      <FolderOpen className="w-3.5 h-3.5 text-indigo-400" />
                      <span>Artifacts</span>
                    </span>
                    <span className="text-[10px] px-1.5 rounded bg-slate-800 text-slate-300">{artifacts.length}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => togglePanel('experiments')}
                    className="@[460px]:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center justify-between gap-2"
                  >
                    <span className="flex items-center gap-2">
                      <FlaskConical className="w-3.5 h-3.5 text-amber-400" />
                      <span>Experiments</span>
                    </span>
                    {openExperimentsCount > 0 && (
                      <span className="text-[10px] px-1.5 rounded bg-amber-500/20 text-amber-300">{openExperimentsCount}</span>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => togglePanel('adb')}
                    className="@[520px]:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center justify-between gap-2"
                  >
                    <span className="flex items-center gap-2">
                      <Usb className={`w-3.5 h-3.5 ${adbConnected ? 'text-emerald-400' : 'text-slate-400'}`} />
                      <span>ADB Connection</span>
                    </span>
                    <span className={`w-1.5 h-1.5 rounded-full ${adbConnected ? 'bg-emerald-400' : 'bg-slate-500'}`} />
                  </button>
                  <button
                    type="button"
                    onClick={() => togglePanel('tools')}
                    className="@[840px]:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                  >
                    <Sliders className="w-3.5 h-3.5 text-slate-400" />
                    <span>Tools</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => togglePanel('brain')}
                    className="@[840px]:hidden w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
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
                    onClick={() => { setShowMoreMenu(false); handleAdvisorAction({ actionPreset: 'audit_device' }); }}
                    disabled={status === 'running'}
                    title="Run holistic Device Advisor Audit across 24h daytime idle, overnight standby, and multi-day history"
                    className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
                    <span>{hasAuditedReport ? 'Re-run Holistic Audit' : 'Run Holistic Audit'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => { setShowMoreMenu(false); handleAdvisorAction({ actionPreset: 'investigate' }); }}
                    disabled={status === 'running'}
                    className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                    <span>{hasInvestigatedFocus ? 'Re-run Focus Investigation' : 'Investigate Focus'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => { setShowMoreMenu(false); handleNewAdvisorThread(); }}
                    disabled={status === 'running'}
                    className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                  >
                    <Archive className="w-3.5 h-3.5 text-amber-400" />
                    <span>Start Fresh Thread</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => { setShowMoreMenu(false); handleAdvisorAction({ actionPreset: 'propose_experiment' }); }}
                    disabled={status === 'running'}
                    className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                  >
                    <FlaskConical className="w-3.5 h-3.5 text-amber-400" />
                    <span>Propose Experiment</span>
                  </button>
                  {adbConnected && (
                    <button
                      type="button"
                      onClick={() => { setShowMoreMenu(false); handleAdvisorAction({ actionPreset: 'live_adb_probe' }); }}
                      disabled={status === 'running'}
                      title="Live-only check on the connected phone (Wi-Fi, Doze, AppOps) to verify manual tweaks without re-running full triage"
                      className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                    >
                      <Usb className="w-3.5 h-3.5 text-emerald-400" />
                      <span>Check Live Device (ADB)</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => { setShowMoreMenu(false); handleAdvisorAction({ actionPreset: 'review_one_shot' }); }}
                    disabled={status === 'running'}
                    className="w-full text-left px-3 py-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-2"
                  >
                    <FileText className="w-3.5 h-3.5 text-emerald-400" />
                    <span>Verify One-Shot Report</span>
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

              const showQuickAudit = !hasAnyAgentForReport && !hasAuditedReport;
        const showQuickSaveDossier = !hasAnyAgentForReport && hasReportFindings;
        const visibleHints = (observerHints?.hints || []).filter((h) => !dismissedHintIds.includes(h.id));
        const showObserverCards = status !== 'running' && visibleHints.length > 0;
        const showStableLine =
          status !== 'running' &&
          !hasAnyAgentForReport &&
          observerHints?.status === 'stable' &&
          Boolean(observerHints.summary_line);
        const shortReportTitle = formatReportShortLabel(reportId, reportName);
        const activeStep = status === 'running' ? steps.find((s) => s.status === 'in_progress') : undefined;
        const doneStepCount = steps.filter((s) => s.status === 'done').length;
        const runningTitle = activeStep ? activeStep.title : 'Inspecting telemetry, config history, and Brain...';
        const runningTooltip = activeStep?.detail ? `${activeStep.title}: ${activeStep.detail}` : runningTitle;

        return (
          <div className="shrink-0 pt-2 border-t border-slate-800 space-y-1.5">
            {showObserverCards && (
              <div className="space-y-1.5">
                {visibleHints.slice(0, 2).map((hint) => {
                  const toneClass =
                    hint.severity === 'positive'
                      ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
                      : hint.severity === 'warning'
                      ? 'bg-amber-500/10 border-amber-500/30 text-amber-200'
                      : 'bg-cyan-500/10 border-cyan-500/30 text-cyan-200';
                  return (
                    <div
                      key={hint.id}
                      className={`px-2.5 py-2 rounded-lg border text-[11px] space-y-1.5 ${toneClass}`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold leading-snug">{hint.title}</div>
                          <div className="opacity-85 leading-snug">{hint.detail}</div>
                        </div>
                        <button
                          type="button"
                          onClick={() => setDismissedHintIds((prev) => [...prev, hint.id])}
                          title="Dismiss hint"
                          className="p-0.5 rounded opacity-60 hover:opacity-100 hover:bg-white/10 transition shrink-0 cursor-pointer"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                      {hint.action_type === 'context_audit' && (hint.quick_chips || []).length > 0 && (
                        <div className="flex flex-wrap items-center gap-1 pt-0.5">
                          {hint.interactive_prompt && (
                            <span className="text-[10px] opacity-80 mr-1">{hint.interactive_prompt}</span>
                          )}
                          {hint.quick_chips.map((chip) => (
                            <button
                              key={chip}
                              type="button"
                              onClick={() => {
                                setDismissedHintIds((prev) => (prev.includes(hint.id) ? prev : [...prev, hint.id]));
                                handleAdvisorAction({ message: chip, actionPreset: 'audit_device' });
                              }}
                              className="px-2 py-0.5 rounded-full border border-current/30 bg-slate-900/50 hover:bg-slate-900/80 text-[10px] font-medium transition cursor-pointer"
                            >
                              {chip}
                            </button>
                          ))}
                        </div>
                      )}
                      {hint.cta_label && (
                        <div className="pt-0.5">
                          <button
                            type="button"
                            onClick={() => {
                              setDismissedHintIds((prev) => (prev.includes(hint.id) ? prev : [...prev, hint.id]));
                              if (hint.action_type === 'preset' && hint.action_preset) {
                                handleAdvisorAction({
                                  actionPreset: hint.action_preset as 'audit_device' | 'evaluate_experiments'
                                });
                              } else {
                                handleAdvisorAction({
                                  message: hint.cta_message || hint.title,
                                  actionPreset: hint.action_type === 'context_audit' ? 'audit_device' : undefined
                                });
                              }
                            }}
                            className="px-2 py-0.5 rounded-md border border-current/35 bg-slate-900/60 hover:bg-slate-900/90 text-[10px] font-semibold transition cursor-pointer"
                          >
                            {hint.cta_label}
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
            {showStableLine && (
              <div className="px-2.5 py-1 rounded-md bg-slate-900/70 border border-slate-800 text-[11px] text-slate-400">
                {observerHints?.summary_line}
              </div>
            )}
            {status === 'running' ? (
              <div
                title={runningTooltip}
                className="min-h-[42px] flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-indigo-500/10 border border-indigo-500/30 text-[11px] text-indigo-200"
              >
                <div className="min-w-0 flex items-center gap-2 flex-1">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400 shrink-0" />
                  <span className="truncate font-medium shrink-0 max-w-[65%]">{runningTitle}</span>
                  {activeStep?.detail && (
                    <span className="hidden @[520px]:inline truncate text-indigo-300/75 font-normal">
                      · {activeStep.detail}
                    </span>
                  )}
                </div>
                {doneStepCount > 0 && (
                  <span className="shrink-0 px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-200 border border-indigo-500/30 text-[10px] font-medium leading-none">
                    {doneStepCount} {doneStepCount === 1 ? 'step' : 'steps'}
                  </span>
                )}
              </div>
            ) : (
              sessionId && (showQuickAudit || showQuickSaveDossier) && (
                <div className="min-h-[42px] flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-indigo-500/10 border border-indigo-500/30 text-[11px] text-indigo-200">
                  <span
                    className="truncate"
                    title={`Holistic Device Advisor for ${reportName || `Report #${reportId}`}`}
                  >
                    {showQuickSaveDossier ? 'Ready for ' : 'Device Advisor · '}
                    <strong>{shortReportTitle}</strong>
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
                    {showQuickAudit && (
                      <button
                        type="button"
                        onClick={() => handleAdvisorAction({ actionPreset: 'audit_device' })}
                        title={
                          adbConnected
                            ? 'Run holistic Device Advisor Audit (daytime + overnight + multi-day comparison + Live ADB state)'
                            : 'Run holistic Device Advisor Audit (daytime + overnight + multi-day comparison + Opportunity Ledger)'
                        }
                        className={`px-2 py-1 rounded-md font-medium inline-flex items-center gap-1 transition cursor-pointer ${
                          showQuickSaveDossier
                            ? 'bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700'
                            : 'bg-indigo-600 hover:bg-indigo-500 text-white'
                        }`}
                      >
                        <Sparkles className="w-3 h-3" />
                        <span>Audit Report</span>
                        {adbConnected && (
                          <span
                            className={`ml-0.5 px-1.5 py-0.5 rounded text-[9px] font-semibold inline-flex items-center gap-1 leading-none border ${
                              showQuickSaveDossier
                                ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                                : 'bg-white/20 text-white border-white/25'
                            }`}
                          >
                            <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: '#34d399' }} />
                            ADB
                          </span>
                        )}
                      </button>
                    )}
                    {showQuickSaveDossier && (
                      <button
                        type="button"
                        onClick={() => handleAdvisorAction({ actionPreset: 'save_dossier' })}
                        title={`Save these holistic findings as a formal 4-section Device Optimization Dossier for ${shortReportTitle}`}
                        className="px-2.5 py-1 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1 transition cursor-pointer shadow-sm"
                      >
                        <FileText className="w-3 h-3" />
                        <span>Save Dossier</span>
                      </button>
                    )}
                  </div>
                </div>
              )
            )}
            {(activeDossierArtifact || oneShotCount > 0) && (() => {
              const oneShotLabelMap: Record<string, string> = {
                all: 'Full',
                night: 'Night',
                screen_off: 'Screen Off',
                custom: 'Custom',
              };
              const oneShotScopeShort = currentScopeOneShot
                ? (oneShotLabelMap[currentScopeOneShot.scope] || currentScopeOneShot.scope)
                : '';
              return (
                <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400 min-w-0">
                  {activeDossierArtifact ? (
                    <>
                      <span
                        title={`Active Holistic Dossier v${activeDossierArtifact.version} is anchored in Agent context.${oneShotCount > 0 ? ' One-Shot reports are indexed on demand via inspect_saved_diagnoses.' : ''}`}
                        className="truncate min-w-0"
                      >
                        Dossier <strong className="text-indigo-300">v{activeDossierArtifact.version}</strong>
                        {oneShotCount > 0 ? ` · ${oneShotCount} One-Shot${oneShotCount === 1 ? '' : 's'} on demand` : ''}
                      </span>
                      <button
                        type="button"
                        onClick={() => setCanvasArtifact(activeDossierArtifact)}
                        title={`Open Dossier v${activeDossierArtifact.version} in Canvas`}
                        className="text-indigo-400 hover:text-indigo-300 underline whitespace-nowrap shrink-0 cursor-pointer"
                      >
                        Open Dossier
                      </button>
                    </>
                  ) : (
                    <>
                      <span
                        title="One-Shot reports are indexed on demand (not auto-attached to avoid anchoring bias). Ask the Agent to verify or compare any One-Shot anytime."
                        className="truncate min-w-0"
                      >
                        Advisor context · <strong className="text-indigo-300">{oneShotCount} One-Shot{oneShotCount === 1 ? '' : 's'}</strong> on demand
                      </span>
                      {currentScopeOneShot && (
                        <button
                          type="button"
                          onClick={() => setCanvasArtifact(currentScopeOneShot)}
                          title={`View ${oneShotScopeShort} One-Shot v${currentScopeOneShot.version} in Canvas`}
                          className="text-indigo-400 hover:text-indigo-300 underline whitespace-nowrap shrink-0 cursor-pointer"
                        >
                          View {oneShotScopeShort} v{currentScopeOneShot.version}
                        </button>
                      )}
                    </>
                  )}
                </div>
              );
            })()}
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
                placeholder={
                  !hasAnyAgentForReport
                    ? 'Share what changed (apps stopped, settings, test) or ask anything to start the audit...'
                    : 'Ask a follow-up about the report, request tweaks, or type /compact...'
                }
                rows={2}
                disabled={status === 'running'}
                className="w-full bg-transparent px-3 pt-2.5 pb-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none resize-none font-sans"
              />
              <div className="flex items-center justify-between gap-1.5 flex-nowrap px-2 pb-1.5 pt-1.5 border-t border-slate-800/60">
                {leftToolsCluster}
                <div className="flex items-center gap-1 shrink-0">
                  {!showQuickSaveDossier && (
                    <button
                      type="button"
                      onClick={() =>
                        hasAnyAgentForReport
                          ? handleAdvisorAction({ actionPreset: 'save_dossier' })
                          : handleSendFollowup(true)
                      }
                      disabled={status === 'running'}
                      title={
                        hasAnyAgentForReport
                          ? `Synthesize an updated 4-section Holistic Optimization Dossier for ${shortReportTitle}`
                          : `Synthesize a formal 4-section Agent Report for ${SCOPE_LABELS[scope] || scope}`
                      }
                      className="h-7 w-7 @[420px]:w-auto @[420px]:px-2 @[600px]:px-2.5 rounded-md border border-slate-700 bg-slate-950 hover:bg-slate-800 text-slate-200 text-xs font-medium inline-flex items-center justify-center gap-1 transition disabled:opacity-40 cursor-pointer whitespace-nowrap shrink-0"
                    >
                      <Sparkles className="w-3 h-3 text-indigo-400 shrink-0" />
                      <span className="hidden @[600px]:inline">
                        {hasAnyAgentForReport ? 'Update Dossier' : 'Write Report'}
                      </span>
                      <span className="hidden @[420px]:inline @[600px]:hidden">
                        {hasAnyAgentForReport ? 'Dossier' : 'Report'}
                      </span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleSendFollowup(false)}
                    disabled={status === 'running' || !followupInput.trim()}
                    title={!hasAnyAgentForReport && followupInput.trim() ? 'Start holistic audit with your context' : 'Send message'}
                    className="h-7 px-2 @[340px]:px-2.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium inline-flex items-center justify-center gap-1 transition disabled:opacity-40 cursor-pointer whitespace-nowrap shrink-0"
                  >
                    <Send className="w-3 h-3 shrink-0" />
                    <span className="hidden @[280px]:inline">
                      {!hasAnyAgentForReport && followupInput.trim() ? 'Audit' : 'Send'}
                    </span>
                  </button>
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between gap-2 flex-nowrap px-1 text-[11px] text-slate-400 min-w-0">
              <button
                type="button"
                onClick={handleToggleEnterMode}
                title={
                  effectiveEnterMode === 'send'
                    ? 'Enter: Send • Shift+Enter: New Line'
                    : 'Enter: New Line • Ctrl+Enter: Send'
                }
                className="hover:text-slate-200 transition-colors flex items-center gap-1 cursor-pointer min-w-0 truncate"
              >
                <CornerDownLeft className="w-3 h-3 text-slate-500 shrink-0" />
                <span className="hidden @[440px]:inline truncate">
                  {effectiveEnterMode === 'send'
                    ? 'Enter: Send • Shift+Enter: New Line'
                    : 'Enter: New Line • Ctrl+Enter: Send'}
                </span>
                <span className="@[440px]:hidden truncate">
                  {effectiveEnterMode === 'send' ? 'Enter: Send' : 'Ctrl+Enter: Send'}
                </span>
              </button>
              <span
                title="Markdown formatting & /compact command supported"
                className="text-slate-500 whitespace-nowrap shrink-0"
              >
                <span className="hidden @[440px]:inline">Markdown & /compact supported</span>
                <span className="hidden @[280px]:inline @[440px]:hidden">MD · /compact</span>
              </span>
            </div>
          </div>
        );
      })()}
    </div>
  );
};
