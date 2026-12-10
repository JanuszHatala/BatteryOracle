import React, { useState, useEffect } from 'react';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Badge } from '../ui/Badge';
import { useDialog } from '../ui/DialogContext';
import { useTheme } from '../ui/ThemeContext';
import { api } from '../../api/client';
import {
  Settings,
  ModelsResponse,
  ModelItemDetail,
  ProviderPresetInfo,
  PromptsMap,
  AgentToolInfo,
  AdbStatus
} from '../../types/api';
import {
  Sliders,
  Key,
  Check,
  CheckCircle2,
  AlertCircle,
  Loader2,
  RefreshCw,
  Plus,
  Trash2,
  FileCode,
  RotateCcw,
  ChevronDown,
  ChevronRight,
  Usb
} from 'lucide-react';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentSettings: Settings | null;
  onSettingsUpdated: (newSettings: Settings) => void;
}

const DEFAULT_PROVIDERS: ProviderPresetInfo[] = [
  { name: 'Google Gemini', default_model: 'gemini/gemini-3.8-flash', default_base: null, requires_key: true },
  { name: 'OpenAI', default_model: 'openai/gpt-4o', default_base: null, requires_key: true },
  { name: 'Anthropic', default_model: 'anthropic/claude-3-7-sonnet-latest', default_base: null, requires_key: true },
  { name: 'Groq', default_model: 'groq/llama-3.3-70b-versatile', default_base: null, requires_key: true },
  { name: 'Mistral AI', default_model: 'mistral/mistral-large-latest', default_base: null, requires_key: true },
  { name: 'OpenRouter', default_model: 'openrouter/google/gemini-2.5-pro', default_base: 'https://openrouter.ai/api/v1', requires_key: true },
  { name: 'DeepSeek', default_model: 'deepseek/deepseek-chat', default_base: 'https://api.deepseek.com/v1', requires_key: true },
  { name: 'Ollama (Local)', default_model: 'ollama/llama3.2', default_base: 'http://localhost:11434', requires_key: false }
];

const COMMON_TIMEZONES = [
  'Europe/Warsaw',
  'UTC',
  'Europe/London',
  'Europe/Berlin',
  'Europe/Paris',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'Asia/Tokyo',
  'Asia/Seoul',
  'Asia/Shanghai',
  'Asia/Singapore',
  'Asia/Kolkata',
  'Australia/Sydney'
];

const PROMPT_LABELS: { key: keyof PromptsMap; label: string; desc: string }[] = [
  { key: 'single_diagnosis', label: '1. Single Report Diagnosis', desc: 'System prompt for single bugreport diagnostic telemetry analysis.' },
  { key: 'comparison', label: '2. Multi-Report Comparison', desc: 'System prompt for comparative & merged timeline regression analysis.' },
  { key: 'chat_assistant', label: '3. Interactive Chat Assistant', desc: 'System prompt for interactive investigation chat threads.' },
  { key: 'master_synthesis', label: '4. Master Synthesis & Blueprint', desc: 'System prompt for cross-report Master Synthesis & Action Plan.' },
  { key: 'profile_audit', label: '5. Device Profile Audit', desc: 'System prompt for auditing live ADB device configuration & Doze parameters.' },
  { key: 'profile_comparison', label: '6. Device Profile Comparison', desc: 'System prompt for diffing two device configuration snapshots.' },
  { key: 'profile_chat', label: '7. Profile Consultation Chat', desc: 'System prompt for interactive Device Profile & WiFi Router consultation.' }
];

const CUSTOM_MODEL_SENTINEL = '__TYPE_CUSTOM_MODEL__';

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  currentSettings,
  onSettingsUpdated
}) => {
  const { showError, confirm } = useDialog();
  const { theme, setTheme } = useTheme();
  const [activeTab, setActiveTab] = useState<'llm' | 'agent' | 'prompts' | 'preferences'>('llm');

  // Tab 1: LLM Provider & Credentials state
  const [provider, setProvider] = useState('Google Gemini');
  const [selectedModelOption, setSelectedModelOption] = useState('gemini/gemini-3.8-flash');
  const [customTypedModel, setCustomTypedModel] = useState('');
  const [modelDetails, setModelDetails] = useState<ModelItemDetail[]>([]);
  const [apiKey, setApiKey] = useState('');
  const [apiBase, setApiBase] = useState('');

  // Live models & custom model registration state
  const [fetchingLive, setFetchingLive] = useState(false);
  const [verifyingAccess, setVerifyingAccess] = useState(false);
  const [hideUnavailable, setHideUnavailable] = useState(false);
  const [liveFetchMsg, setLiveFetchMsg] = useState<string | null>(null);
  const [showCustomManager, setShowCustomManager] = useState(false);
  const [newCustomModelId, setNewCustomModelId] = useState('');
  const [customSaving, setCustomSaving] = useState(false);

  // Tab 2: Prompts state
  const [prompts, setPrompts] = useState<PromptsMap | null>(null);
  const [activePromptKey, setActivePromptKey] = useState<keyof PromptsMap>('single_diagnosis');
  const [savingPrompts, setSavingPrompts] = useState(false);
  const [promptsMsg, setPromptsMsg] = useState<string | null>(null);

  // Tab 3: Regional & Night Standby state
  const [timezone, setTimezone] = useState('Europe/Warsaw');
  const [nightStart, setNightStart] = useState(23);
  const [nightEnd, setNightEnd] = useState(7);
  const [enterMode, setEnterMode] = useState<'newline' | 'send'>('newline');
  const [appTheme, setAppTheme] = useState<'dark' | 'light'>(theme);
  const [autoStartAgent, setAutoStartAgent] = useState<boolean>(false);

  // Tab 4: Agentic Routing, Autonomy, Tools & Backfill state
  const [agentProvider, setAgentProvider] = useState('');
  const [agentModel, setAgentModel] = useState('');
  const [compactorProvider, setCompactorProvider] = useState('');
  const [compactorModel, setCompactorModel] = useState('');
  const [openrouterKey, setOpenrouterKey] = useState('');
  const [openaiKey, setOpenaiKey] = useState('');
  const [anthropicKey, setAnthropicKey] = useState('');
  const [groqKey, setGroqKey] = useState('');
  const [autonomyMode, setAutonomyMode] = useState<'supervised' | 'balanced' | 'full_auto'>('balanced');
  const [toolPolicies, setToolPolicies] = useState<Record<string, 'auto' | 'ask' | 'disabled'>>({});
  const [agentToolsList, setAgentToolsList] = useState<AgentToolInfo[]>([]);
  const [softBudget, setSoftBudget] = useState(16000);
  const [archiveRetention, setArchiveRetention] = useState(10);
  const [backfilling, setBackfilling] = useState(false);
  const [backfillMsg, setBackfillMsg] = useState<string | null>(null);
  const [adbSettingsStatus, setAdbSettingsStatus] = useState<AdbStatus | null>(null);
  const [adbModeInput, setAdbModeInput] = useState<'auto' | 'host_bridge' | 'local'>('auto');
  const [adbSocketInput, setAdbSocketInput] = useState('tcp:host.docker.internal:5037');
  const [adbSaving, setAdbSaving] = useState(false);
  const [adbTestingSettings, setAdbTestingSettings] = useState(false);
  const [adbSettingsMsg, setAdbSettingsMsg] = useState<string | null>(null);

  // Action states
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; message: string } | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const testAbortControllerRef = React.useRef<AbortController | null>(null);

  const providersList =
    currentSettings?.providers && currentSettings.providers.length > 0
      ? currentSettings.providers
      : DEFAULT_PROVIDERS;

  const activeFinalModel =
    selectedModelOption === CUSTOM_MODEL_SENTINEL
      ? customTypedModel.trim()
      : selectedModelOption;

  // Sync settings into modal state on open
  useEffect(() => {
    if (currentSettings && isOpen) {
      const prov = currentSettings.active_llm_provider || 'Google Gemini';
      const mod = currentSettings.active_llm_model || 'gemini/gemini-3.8-flash';
      setProvider(prov);
      setSelectedModelOption(mod);
      setApiBase(currentSettings.llm_api_base || '');
      setTimezone(currentSettings.device_timezone || 'Europe/Warsaw');
      setNightStart(currentSettings.night_start_hour ?? 23);
      setNightEnd(currentSettings.night_end_hour ?? 7);
      setEnterMode(currentSettings.chat_enter_mode || 'newline');
      setAppTheme(currentSettings.app_theme || theme || 'dark');
      setAutoStartAgent(Boolean(currentSettings.auto_start_agent));
      setAgentProvider(currentSettings.agent_llm_provider || '');
      setAgentModel(currentSettings.agent_llm_model || '');
      setCompactorProvider(currentSettings.compactor_llm_provider || '');
      setCompactorModel(currentSettings.compactor_llm_model || '');
      setAutonomyMode(currentSettings.agent_autonomy_mode || 'balanced');
      setToolPolicies(currentSettings.agent_tool_policies || {});
      setSoftBudget(currentSettings.agent_context_soft_budget ?? 16000);
      setArchiveRetention(currentSettings.raw_archive_retention_per_device ?? 10);
      setOpenrouterKey('');
      setOpenaiKey('');
      setAnthropicKey('');
      setGroqKey('');
      setBackfillMsg(null);
      setApiKey('');
      setTestResult(null);
      setLiveFetchMsg(null);
    }
  }, [currentSettings, isOpen]);

  useEffect(() => {
    if (isOpen && activeTab === 'agent' && agentToolsList.length === 0) {
      api.getAgentTools()
        .then((res) => setAgentToolsList(res.tools || []))
        .catch(() => {});
    }
    if (isOpen && activeTab === 'agent') {
      api.getAdbStatus(false)
        .then((st) => {
          setAdbSettingsStatus(st);
          if (st.connection_mode) setAdbModeInput(st.connection_mode);
          if (st.host_socket) setAdbSocketInput(st.host_socket);
        })
        .catch(() => {});
    }
  }, [isOpen, activeTab, agentToolsList.length]);

  // Load models when provider changes or modal opens
  const loadProviderModels = async (prov: string, preferredModel?: string) => {
    try {
      const res: ModelsResponse = await api.getModels(prov);
      const details = res.model_details || [];
      setModelDetails(details);

      const targetModel = preferredModel ?? selectedModelOption;
      const existsInDetails = details.some((d) => d.id === targetModel);
      if (existsInDetails) {
        setSelectedModelOption(targetModel);
      } else if (
        targetModel &&
        targetModel !== CUSTOM_MODEL_SENTINEL &&
        prov === currentSettings?.active_llm_provider
      ) {
        setModelDetails([
          { id: targetModel, pricing: 'Custom / Saved', is_custom: true },
          ...details
        ]);
        setSelectedModelOption(targetModel);
      } else if (details.length > 0) {
        setSelectedModelOption(res.default_model || details[0].id);
      }
    } catch (err) {
      console.error('Failed to load models for provider:', err);
    }
  };

  useEffect(() => {
    if (isOpen) {
      loadProviderModels(
        provider,
        provider === currentSettings?.active_llm_provider
          ? currentSettings?.active_llm_model
          : undefined
      );
    }
  }, [provider, isOpen]);

  // Load prompts when Prompt Studio tab is opened
  useEffect(() => {
    if (isOpen && activeTab === 'prompts' && !prompts) {
      api
        .getPrompts()
        .then((res) => setPrompts(res.prompts))
        .catch((err) => console.error('Failed to load prompts:', err));
    }
  }, [isOpen, activeTab, prompts]);

  const handleProviderChange = (newProv: string) => {
    setProvider(newProv);
    const preset = providersList.find((p) => p.name === newProv);
    if (preset) {
      setApiBase(preset.default_base || '');
      setSelectedModelOption(preset.default_model);
    }
    setLiveFetchMsg(null);
  };

  const formatModelLabel = (m: ModelItemDetail): string => {
    const statusPrefix =
      m.status === 'available'
        ? '✅ '
        : m.status === 'rate_limited'
        ? '⚠️ '
        : m.status === 'no_quota'
        ? '🔒 '
        : m.status === 'unavailable'
        ? '❌ '
        : '';
    return `${statusPrefix}${m.id}  [${m.pricing || 'Pricing N/A'}]${m.is_custom ? ' ★' : ''}`;
  };

  const handleFetchLiveModels = async (verifyAccess = false) => {
    if (verifyAccess) {
      setVerifyingAccess(true);
    } else {
      setFetchingLive(true);
    }
    setLiveFetchMsg(null);
    try {
      const res = await api.fetchLiveModels(
        provider,
        apiKey.trim() || undefined,
        apiBase.trim() || undefined,
        verifyAccess,
        verifyAccess
      );
      if (res.model_details && res.model_details.length > 0) {
        setModelDetails(res.model_details);
        if (verifyAccess) {
          setHideUnavailable(true);
        }
      }
      setLiveFetchMsg(res.message || `Fetched ${res.models.length} models.`);
    } catch (err: any) {
      setLiveFetchMsg(`Error: ${err.message || 'Failed to fetch live models'}`);
    } finally {
      setFetchingLive(false);
      setVerifyingAccess(false);
    }
  };

  const hasProbedStatuses = modelDetails.some((m) => Boolean(m.status));
  const visibleModelDetails = hideUnavailable
    ? modelDetails.filter(
        (m) =>
          m.id === selectedModelOption ||
          (m.status !== 'no_quota' && m.status !== 'unavailable')
      )
    : modelDetails;

  const handleAddCustomModel = async () => {
    if (!newCustomModelId.trim()) return;
    setCustomSaving(true);
    try {
      const addedId = newCustomModelId.trim();
      const res = await api.addCustomModel(provider, addedId);
      setNewCustomModelId('');
      setModelDetails(res.model_details || []);
      setSelectedModelOption(addedId);
    } catch (err: any) {
      showError(err, 'Adding Custom Model');
    } finally {
      setCustomSaving(false);
    }
  };

  const handleDeleteCustomModel = async (modelId: string) => {
    try {
      const res = await api.deleteCustomModel(provider, modelId);
      setModelDetails(res.model_details || []);
    } catch (err: any) {
      showError(err, 'Deleting Custom Model');
    }
  };

  const handleTestConnection = async () => {
    if (!activeFinalModel) {
      setTestResult({ success: false, message: 'Please select or enter a Model ID.' });
      return;
    }
    setTesting(true);
    setTestResult(null);

    const controller = new AbortController();
    testAbortControllerRef.current = controller;

    try {
      const res = await api.testConnection(
        activeFinalModel,
        provider,
        apiKey.trim() || undefined,
        apiBase.trim() || undefined,
        controller.signal
      );
      setTestResult(res);
    } catch (err: any) {
      if (err.name === 'AbortError' || err.message?.includes('aborted')) {
        setTestResult({ success: false, message: 'Connection test cancelled by user.' });
        return;
      }
      setTestResult({ success: false, message: err.message || 'Connection test failed.' });
    } finally {
      setTesting(false);
      testAbortControllerRef.current = null;
    }
  };

  const handleCancelTestConnection = () => {
    if (testAbortControllerRef.current) {
      testAbortControllerRef.current.abort();
      testAbortControllerRef.current = null;
      setTesting(false);
      setTestResult({ success: false, message: 'Connection test cancelled by user.' });
    }
  };

  const handleSavePrompts = async () => {
    if (!prompts) return;
    setSavingPrompts(true);
    setPromptsMsg(null);
    try {
      const updated = await api.updatePrompts(prompts);
      setPrompts(updated.prompts);
      setPromptsMsg('All 7 system prompts saved to database.');
    } catch (err: any) {
      setPromptsMsg(`Error saving prompts: ${err.message}`);
    } finally {
      setSavingPrompts(false);
    }
  };

  const handleResetPrompts = async () => {
    const ok = await confirm({
      title: 'Reset System Prompts to Factory Defaults',
      message: 'Reset all 7 system prompts to factory defaults? Custom prompt edits will be overwritten.',
      confirmLabel: 'Reset Prompts',
      variant: 'warning'
    });
    if (!ok) return;

    setSavingPrompts(true);
    setPromptsMsg(null);
    try {
      const res = await api.resetPrompts();
      setPrompts(res.prompts);
      setPromptsMsg('Prompts restored to factory defaults.');
    } catch (err: any) {
      setPromptsMsg(`Error resetting prompts: ${err.message}`);
    } finally {
      setSavingPrompts(false);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeFinalModel) {
      showError(new Error('Please specify a valid Model ID.'), 'Saving Settings');
      return;
    }
    setSaving(true);
    setSaveSuccess(false);
    try {
      const payload: any = {
        active_llm_provider: provider,
        active_llm_model: activeFinalModel,
        llm_api_base: apiBase.trim(),
        device_timezone: timezone.trim() || 'Europe/Warsaw',
        night_start_hour: Number(nightStart),
        night_end_hour: Number(nightEnd),
        chat_enter_mode: enterMode,
        app_theme: appTheme,
        auto_start_agent: autoStartAgent,
        agent_llm_provider: agentProvider,
        agent_llm_model: agentModel.trim(),
        compactor_llm_provider: compactorProvider,
        compactor_llm_model: compactorModel.trim(),
        agent_autonomy_mode: autonomyMode,
        agent_tool_policies: toolPolicies,
        agent_context_soft_budget: Number(softBudget) || 16000,
        raw_archive_retention_per_device: Math.max(0, Math.min(100, Number(archiveRetention) || 0))
      };
      if (apiKey.trim()) {
        payload.llm_api_key = apiKey.trim();
      }
      if (openrouterKey.trim()) payload.openrouter_api_key = openrouterKey.trim();
      if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();
      if (anthropicKey.trim()) payload.anthropic_api_key = anthropicKey.trim();
      if (groqKey.trim()) payload.groq_api_key = groqKey.trim();

      const updated = await api.updateSettings(payload);
      onSettingsUpdated(updated);
      setSaveSuccess(true);
      setTimeout(() => {
        setSaveSuccess(false);
        onClose();
      }, 800);
    } catch (err: any) {
      showError(err, 'Saving Settings');
    } finally {
      setSaving(false);
    }
  };

  const customModelsForProvider = modelDetails.filter((m) => m.is_custom);
  const selectedModelDetail = modelDetails.find((m) => m.id === activeFinalModel);
  const hasStoredKey =
    Boolean(currentSettings?.llm_api_key) ||
    Boolean(currentSettings?.gemini_key_set) ||
    Boolean(currentSettings?.openrouter_key_set);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="⚙️ LLM, Prompt Studio & Regional Configuration"
      maxWidth="2xl"
    >
      <form onSubmit={handleSaveSettings} className="space-y-5">
        {/* 3-Tab Navigation Header */}
        <div className="flex items-center gap-2 border-b border-slate-800 pb-2.5">
          <button
            type="button"
            onClick={() => setActiveTab('llm')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'llm'
                ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/40'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
            }`}
          >
            <Key className="w-3.5 h-3.5" />
            <span>🤖 LLM Provider & Credentials</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('agent')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'agent'
                ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/40'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>🧠 Agentic & Routing</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('prompts')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'prompts'
                ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/40'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
            }`}
          >
            <FileCode className="w-3.5 h-3.5" />
            <span>✍️ Prompt Studio (7)</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('preferences')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              activeTab === 'preferences'
                ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/40'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>🌙 Night Standby & Regional</span>
          </button>
        </div>

        {/* TAB 1: LLM Provider & Credentials */}
        {activeTab === 'llm' && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-start">
              <div>
                <div className="h-6 flex items-center justify-between mb-1.5">
                  <label className="text-xs font-medium text-slate-300 whitespace-nowrap">
                    LLM Provider
                  </label>
                </div>
                <Select
                  value={provider}
                  onChange={handleProviderChange}
                  searchable={false}
                  options={providersList.map((p) => ({
                    value: p.name,
                    label: p.name,
                  }))}
                />
              </div>

              <div>
                <div className="h-6 flex items-center justify-between gap-2 mb-1.5">
                  <label className="text-xs font-medium text-slate-300 whitespace-nowrap">
                    Model Selection
                  </label>
                  <div className="flex items-center gap-2.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleFetchLiveModels(false)}
                      disabled={fetchingLive || verifyingAccess}
                      className="flex items-center gap-1 text-[11px] text-indigo-400 hover:text-indigo-300 disabled:opacity-50 whitespace-nowrap"
                      title="Query provider API for live available models"
                    >
                      <RefreshCw className={`w-3 h-3 ${fetchingLive ? 'animate-spin' : ''}`} />
                      <span>Fetch Live</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleFetchLiveModels(true)}
                      disabled={fetchingLive || verifyingAccess}
                      className="flex items-center gap-1 text-[11px] text-emerald-400 hover:text-emerald-300 disabled:opacity-50 whitespace-nowrap"
                      title="Concurrently probe models with a 1-token ping to detect usable vs locked/quota-0 models"
                    >
                      <CheckCircle2 className={`w-3 h-3 ${verifyingAccess ? 'animate-pulse' : ''}`} />
                      <span>{verifyingAccess ? 'Probing...' : 'Verify Access'}</span>
                    </button>
                  </div>
                </div>
                <Select
                  value={selectedModelOption}
                  onChange={setSelectedModelOption}
                  className="font-mono"
                  searchable
                  options={[
                    ...visibleModelDetails.map((m) => {
                      const statusPrefix =
                        m.status === 'available'
                          ? '✅ '
                          : m.status === 'rate_limited'
                          ? '⚠️ '
                          : m.status === 'no_quota'
                          ? '🔒 '
                          : m.status === 'unavailable'
                          ? '❌ '
                          : '';
                      return {
                        value: m.id,
                        label: `${statusPrefix}${m.id}${m.is_custom ? ' ★' : ''}`,
                        badge: m.pricing || 'Pricing N/A',
                      };
                    }),
                    {
                      value: CUSTOM_MODEL_SENTINEL,
                      label: '➕ Type Custom Model ID...',
                    },
                  ]}
                />
                {hasProbedStatuses && (
                  <label className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={hideUnavailable}
                      onChange={(e) => setHideUnavailable(e.target.checked)}
                      className="rounded border-slate-700 bg-slate-950 text-indigo-500 focus:ring-0"
                    />
                    <span>Hide locked / unavailable models ({modelDetails.filter((m) => m.status === 'no_quota' || m.status === 'unavailable').length} hidden)</span>
                  </label>
                )}
              </div>
            </div>

            {/* Selected Model Pricing Summary Pill */}
            {selectedModelDetail && selectedModelOption !== CUSTOM_MODEL_SENTINEL && (
              <div className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 text-xs">
                <span className="text-slate-400">
                  Active Model Pricing (<span className="font-mono text-slate-200">{selectedModelDetail.id}</span>):
                </span>
                <span className="font-mono text-emerald-400 font-semibold">
                  {selectedModelDetail.pricing}
                </span>
              </div>
            )}

            {/* Inline Custom Model ID Input when sentinel is selected */}
            {selectedModelOption === CUSTOM_MODEL_SENTINEL && (
              <div className="p-3 rounded-lg bg-slate-900/60 border border-indigo-500/30 space-y-1.5">
                <label className="text-xs font-medium text-indigo-300 block">
                  Custom Model ID (LiteLLM format)
                </label>
                <Input
                  value={customTypedModel}
                  onChange={(e) => setCustomTypedModel(e.target.value)}
                  placeholder="e.g. gemini/gemini-2.5-pro-exp-03-25 or openrouter/anthropic/claude-3.7-sonnet"
                  className="text-xs font-mono"
                />
                <p className="text-[11px] text-slate-400">
                  Include the provider prefix (e.g. <code className="text-slate-300">gemini/</code>, <code className="text-slate-300">openai/</code>, <code className="text-slate-300">openrouter/</code>, <code className="text-slate-300">ollama/</code>).
                </p>
              </div>
            )}

            {liveFetchMsg && (
              <div className="text-xs px-3 py-1.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
                {liveFetchMsg}
              </div>
            )}

            {/* API Key & API Base URL */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
              <div>
                <div className="h-6 flex items-center justify-between mb-1.5">
                  <label className="text-xs font-medium text-slate-300 whitespace-nowrap">
                    API Key ({provider})
                  </label>
                  {hasStoredKey && (
                    <Badge variant="optimal" className="text-[10px]">
                      Stored in DB / Env
                    </Badge>
                  )}
                </div>
                <Input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={
                    hasStoredKey
                      ? '•••••••••••••••• (Leave blank to keep stored key)'
                      : 'Paste provider API key...'
                  }
                  className="text-xs font-mono"
                />
              </div>

              <div>
                <div className="h-6 flex items-center justify-between mb-1.5">
                  <label className="text-xs font-medium text-slate-300 whitespace-nowrap">
                    API Base URL (Optional / Local / Proxy)
                  </label>
                </div>
                <Input
                  value={apiBase}
                  onChange={(e) => setApiBase(e.target.value)}
                  placeholder="Default provider endpoint (or http://localhost:11434)"
                  className="text-xs font-mono"
                />
              </div>
            </div>

            {/* Collapsible Custom Models Registry */}
            <div className="border border-slate-800 rounded-lg bg-slate-950/60 overflow-hidden">
              <button
                type="button"
                onClick={() => setShowCustomManager(!showCustomManager)}
                className="w-full flex items-center justify-between px-3.5 py-2.5 text-xs font-semibold text-slate-300 hover:bg-slate-900/60 transition-colors"
              >
                <span className="flex items-center gap-2">
                  {showCustomManager ? (
                    <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                  )}
                  <span>🛠️ Manage & Register Custom Models ({customModelsForProvider.length})</span>
                </span>
                <span className="text-[11px] font-normal text-slate-500">
                  Persist custom models to provider dropdown
                </span>
              </button>

              {showCustomManager && (
                <div className="p-3.5 border-t border-slate-800 space-y-3 bg-slate-900/30">
                  <div className="flex items-end gap-2">
                    <div className="flex-1">
                      <label className="text-[11px] text-slate-400 block mb-1">
                        Custom Model ID (e.g. gemini/gemini-2.5-flash)
                      </label>
                      <Input
                        value={newCustomModelId}
                        onChange={(e) => setNewCustomModelId(e.target.value)}
                        placeholder="provider/model-name"
                        className="text-xs font-mono"
                      />
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={handleAddCustomModel}
                      disabled={customSaving || !newCustomModelId.trim()}
                      className="h-[34px]"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Save to List</span>
                    </Button>
                  </div>

                  {customModelsForProvider.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <div className="text-[11px] text-slate-400 font-medium">
                        Saved Custom Models for {provider}:
                      </div>
                      <div className="max-h-28 overflow-y-auto divide-y divide-slate-800/60 border border-slate-800 rounded bg-slate-950">
                        {customModelsForProvider.map((cm) => (
                          <div
                            key={cm.id}
                            className="flex items-center justify-between px-2.5 py-1.5 text-xs font-mono"
                          >
                            <span className="text-slate-200">{cm.id}</span>
                            <div className="flex items-center gap-3">
                              <span className="text-[11px] text-slate-400">{cm.pricing}</span>
                              <button
                                type="button"
                                onClick={() => handleDeleteCustomModel(cm.id)}
                                className="text-rose-400 hover:text-rose-300 p-0.5"
                                title="Remove custom model"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Test Connection Row */}
            <div className="pt-1 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={handleTestConnection}
                  disabled={testing}
                  className="text-xs"
                >
                  {testing ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Key className="w-3.5 h-3.5" />
                  )}
                  <span>🧪 Test API Connection</span>
                </Button>

                {testing && (
                  <button
                    type="button"
                    onClick={handleCancelTestConnection}
                    className="px-2.5 py-1 rounded-md text-xs font-medium bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 border border-rose-500/30 transition-colors"
                  >
                    Cancel
                  </button>
                )}
              </div>

              {testResult && (
                <div
                  className={`text-xs flex items-center gap-1.5 ${
                    testResult.success ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {testResult.success ? (
                    <Check className="w-4 h-4 shrink-0" />
                  ) : (
                    <AlertCircle className="w-4 h-4 shrink-0" />
                  )}
                  <span className="truncate max-w-md">{testResult.message}</span>
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === 'agent' && (
          <div className="space-y-4">
            <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-800 space-y-3">
              <div className="text-xs font-semibold text-slate-200">Multi-Provider Role Routing (Optional Overrides)</div>
              <p className="text-[11px] text-slate-400">
                Leave blank to inherit the Primary LLM Provider & Model. You can route Agent Reasoning to a frontier model (e.g. OpenRouter/Claude) and Context Compaction to a cheap fast model (e.g. Gemini Flash-Lite or Ollama).
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <label className="text-[11px] font-medium text-slate-300 block">Agent Reasoning Provider</label>
                  <Select
                    size="sm"
                    searchable={false}
                    value={agentProvider}
                    onChange={(val) => setAgentProvider(val)}
                    options={[
                      { value: '', label: `Inherit Primary (${provider})` },
                      ...providersList.map((p) => ({ value: p.name, label: p.name })),
                    ]}
                    aria-label="Agent Reasoning Provider"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-[11px] font-medium text-slate-300 block">Agent Reasoning Model ID</label>
                  <Input
                    value={agentModel}
                    onChange={(e) => setAgentModel(e.target.value)}
                    placeholder="Inherit Primary model"
                    className="text-xs font-mono"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-[11px] font-medium text-slate-300 block">Compactor / Summary Provider</label>
                  <Select
                    size="sm"
                    searchable={false}
                    value={compactorProvider}
                    onChange={(val) => setCompactorProvider(val)}
                    options={[
                      { value: '', label: `Inherit Primary (${provider})` },
                      ...providersList.map((p) => ({ value: p.name, label: p.name })),
                    ]}
                    aria-label="Compactor / Summary Provider"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-[11px] font-medium text-slate-300 block">Compactor Model ID</label>
                  <Input
                    value={compactorModel}
                    onChange={(e) => setCompactorModel(e.target.value)}
                    placeholder="e.g. gemini/gemini-3.5-flash-lite"
                    className="text-xs font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-2 border-t border-slate-800">
                <Input
                  type="password"
                  value={openrouterKey}
                  onChange={(e) => setOpenrouterKey(e.target.value)}
                  placeholder={currentSettings?.openrouter_key_set ? 'OpenRouter Key (Saved — leave blank to keep)' : 'OpenRouter API Key (sk-or-...)'}
                  className="text-xs"
                />
                <Input
                  type="password"
                  value={openaiKey}
                  onChange={(e) => setOpenaiKey(e.target.value)}
                  placeholder={currentSettings?.openai_key_set ? 'OpenAI Key (Saved — leave blank to keep)' : 'OpenAI API Key'}
                  className="text-xs"
                />
                <Input
                  type="password"
                  value={anthropicKey}
                  onChange={(e) => setAnthropicKey(e.target.value)}
                  placeholder={currentSettings?.anthropic_key_set ? 'Anthropic Key (Saved — leave blank to keep)' : 'Anthropic API Key'}
                  className="text-xs"
                />
                <Input
                  type="password"
                  value={groqKey}
                  onChange={(e) => setGroqKey(e.target.value)}
                  placeholder={currentSettings?.groq_key_set ? 'Groq Key (Saved — leave blank to keep)' : 'Groq API Key'}
                  className="text-xs"
                />
              </div>
            </div>

            <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-800 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-semibold text-slate-200">Agent Autonomy & Tool Policies</div>
                <div className="flex flex-wrap items-center gap-3">
                  <div className="flex items-center gap-1.5">
                    <span className="text-[11px] text-slate-400">Raw Archives / Device (0=unlimited):</span>
                    <Input
                      type="number"
                      min={0}
                      max={100}
                      step={1}
                      value={archiveRetention}
                      onChange={(e) => setArchiveRetention(Number(e.target.value))}
                      className="w-18 text-xs"
                    />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-[11px] text-slate-400">Soft Context Budget (tokens):</span>
                    <Input
                      type="number"
                      min={4000}
                      max={200000}
                      step={1000}
                      value={softBudget}
                      onChange={(e) => setSoftBudget(Number(e.target.value))}
                      className="w-24 text-xs"
                    />
                  </div>
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                {[
                  { id: 'supervised', label: 'Supervised', desc: 'Confirm every tool' },
                  { id: 'balanced', label: 'Balanced', desc: 'Per-tool policy' },
                  { id: 'full_auto', label: 'Full Autonomy', desc: 'Run all enabled' }
                ].map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setAutonomyMode(m.id as any)}
                    className={`p-2 rounded-lg border text-left transition ${
                      autonomyMode === m.id
                        ? 'bg-indigo-600/20 border-indigo-500 text-indigo-200'
                        : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:border-slate-700'
                    }`}
                  >
                    <div className="text-xs font-semibold">{m.label}</div>
                    <div className="text-[10px] opacity-80">{m.desc}</div>
                  </button>
                ))}
              </div>

              {agentToolsList.length > 0 && (
                <div className="space-y-1.5">
                  {agentToolsList.map((t) => (
                    <div key={t.id} className="flex items-center justify-between gap-2 text-xs bg-slate-950/70 px-2.5 py-1.5 rounded border border-slate-800">
                      <div className="min-w-0">
                        <div className="text-slate-200 font-medium">{t.name}</div>
                        <div className="text-[10px] text-slate-500 truncate">{t.description}</div>
                      </div>
                      <Select
                        size="sm"
                        searchable={false}
                        value={t.id === 'adb_execute' && (toolPolicies[t.id] || t.policy) === 'auto' ? 'ask' : (toolPolicies[t.id] || t.policy)}
                        onChange={(val) => setToolPolicies((prev) => ({ ...prev, [t.id]: val as any }))}
                        options={
                          t.id === 'adb_execute'
                            ? [
                                { value: 'ask', label: 'Ask (Locked)' },
                                { value: 'disabled', label: 'Disabled' },
                              ]
                            : [
                                { value: 'auto', label: 'Auto' },
                                { value: 'ask', label: 'Ask' },
                                { value: 'disabled', label: 'Disabled' },
                              ]
                        }
                        className="w-32 shrink-0"
                        aria-label={`Tool policy for ${t.name}`}
                      />
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-800 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                  <Usb className="w-3.5 h-3.5 text-emerald-400" />
                  <span>ADB Connection & Bridge Mode</span>
                </div>
                {adbSettingsStatus && (
                  <span className={`text-[10px] px-2 py-0.5 rounded-full border font-medium ${
                    (adbSettingsStatus.devices || []).some((d) => d.state === 'device')
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                      : 'bg-slate-800 text-slate-400 border-slate-700'
                  }`}>
                    Active: {adbSettingsStatus.active_backend === 'host_bridge' ? 'Mac / Host Bridge' : 'Direct IP (Container)'} · {(adbSettingsStatus.devices || []).filter((d) => d.state === 'device').length} online
                  </span>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                {([
                  { id: 'auto', label: 'Auto (Hybrid)', desc: 'Use Mac Host Bridge (mDNS) if paired, else Container Direct IP' },
                  { id: 'host_bridge', label: 'Mac / Host Bridge', desc: 'Use host ADB daemon via ADB_SERVER_SOCKET (survives DHCP)' },
                  { id: 'local', label: 'Direct IP (Container)', desc: 'Self-contained container ADB with persisted ./data/adb keys' }
                ] as const).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setAdbModeInput(m.id)}
                    className={`p-2 rounded-lg border text-left transition cursor-pointer ${
                      adbModeInput === m.id
                        ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200'
                        : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:border-slate-700'
                    }`}
                  >
                    <div className="text-xs font-semibold">{m.label}</div>
                    <div className="text-[10px] opacity-80 mt-0.5">{m.desc}</div>
                  </button>
                ))}
              </div>

              {adbModeInput !== 'local' && (
                <div className="flex flex-wrap items-center gap-2">
                  <label className="text-[11px] text-slate-400 shrink-0">Host ADB Socket:</label>
                  <Input
                    value={adbSocketInput}
                    onChange={(e) => setAdbSocketInput(e.target.value)}
                    placeholder="tcp:host.docker.internal:5037"
                    className="flex-1 min-w-[200px] text-xs font-mono"
                  />
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <div className="text-[11px] text-slate-400 truncate">
                  {adbSettingsMsg || (
                    adbSettingsStatus?.host_bridge
                      ? `Host Bridge: ${adbSettingsStatus.host_bridge.reachable ? `Reachable (${adbSettingsStatus.host_bridge.online_count} online${adbSettingsStatus.host_bridge.latency_ms != null ? `, ${adbSettingsStatus.host_bridge.latency_ms}ms` : ''})` : 'Not reachable'} · Container Local: ${adbSettingsStatus.local_adb?.online_count || 0} online`
                      : 'Checking ADB backend status...'
                  )}
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={adbSaving || adbTestingSettings}
                    onClick={async () => {
                      setAdbSaving(true);
                      setAdbSettingsMsg(null);
                      try {
                        const st = await api.updateAdbConfig({
                          connection_mode: adbModeInput,
                          host_socket: adbSocketInput.trim() || undefined
                        });
                        setAdbSettingsStatus(st);
                        const onlineCount = (st.devices || []).filter((d) => d.state === 'device').length;
                        setAdbSettingsMsg(`Applied ${adbModeInput} mode (${st.active_backend === 'host_bridge' ? 'Host Bridge' : 'Direct IP'}, ${onlineCount} online).`);
                      } catch (err: any) {
                        setAdbSettingsMsg(`Error: ${err?.message || 'Failed to update ADB config'}`);
                      } finally {
                        setAdbSaving(false);
                      }
                    }}
                  >
                    {adbSaving && <Loader2 className="w-3 h-3 animate-spin" />}
                    <span>Apply ADB Mode</span>
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={adbSaving || adbTestingSettings}
                    onClick={async () => {
                      setAdbTestingSettings(true);
                      setAdbSettingsMsg('Probing live ADB connection...');
                      try {
                        const res = await api.testAdbConnection({});
                        setAdbSettingsMsg(res.success ? `✓ ${res.message}` : `✗ ${res.error || 'No live device responding'}`);
                        const st = await api.getAdbStatus(true);
                        setAdbSettingsStatus(st);
                      } catch (err: any) {
                        setAdbSettingsMsg(`✗ ${err?.message || 'ADB live test failed'}`);
                      } finally {
                        setAdbTestingSettings(false);
                      }
                    }}
                  >
                    {adbTestingSettings ? <Loader2 className="w-3 h-3 animate-spin" /> : <RefreshCw className="w-3 h-3" />}
                    <span>Test Live ADB</span>
                  </Button>
                </div>
              </div>
            </div>

            <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-800 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-semibold text-slate-200">Database Maintenance: Bugreport Backfill</div>
                <div className="text-[11px] text-slate-400">
                  Re-parse existing DB reports from local .zip archives (1x charts, UID 1000 fix, point-in-time config & timeline events).
                </div>
                {backfillMsg && <div className="text-[11px] text-emerald-400 mt-1">{backfillMsg}</div>}
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={backfilling}
                onClick={async () => {
                  setBackfilling(true);
                  setBackfillMsg(null);
                  try {
                    const res = await api.backfillReports('.', undefined, true);
                    setBackfillMsg(`Scanned ${res.scanned}: updated ${res.updated}, skipped ${res.skipped}, profiles fixed ${res.profiles_updated}.`);
                  } catch (err) {
                    showError(err, 'Backfilling Bugreports');
                  } finally {
                    setBackfilling(false);
                  }
                }}
              >
                {backfilling ? 'Backfilling...' : 'Backfill Local Bugreports'}
              </Button>
            </div>
          </div>
        )}

        {/* TAB 2: Prompt Studio */}
        {activeTab === 'prompts' && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-1.5">
              {PROMPT_LABELS.map((item) => (
                <button
                  key={String(item.key)}
                  type="button"
                  onClick={() => setActivePromptKey(item.key)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors ${
                    activePromptKey === item.key
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-900 text-slate-400 hover:text-slate-200 border border-slate-800'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>

            {prompts ? (
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <p className="text-xs text-slate-400">
                    {PROMPT_LABELS.find((p) => p.key === activePromptKey)?.desc}
                  </p>
                  <span className="text-[11px] font-mono text-slate-500">
                    Key: prompt_{String(activePromptKey)}
                  </span>
                </div>
                <textarea
                  rows={12}
                  value={prompts[activePromptKey] || ''}
                  onChange={(e) =>
                    setPrompts({
                      ...prompts,
                      [activePromptKey]: e.target.value
                    })
                  }
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs font-mono text-slate-200 focus:outline-none focus:border-indigo-500 leading-relaxed"
                />

                <div className="flex items-center justify-between pt-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={handleResetPrompts}
                    disabled={savingPrompts}
                    className="text-xs text-amber-300 hover:text-amber-200"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>🔄 Reset Prompts to Factory Defaults</span>
                  </Button>

                  <div className="flex items-center gap-3">
                    {promptsMsg && (
                      <span className="text-xs text-emerald-400">{promptsMsg}</span>
                    )}
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      onClick={handleSavePrompts}
                      disabled={savingPrompts}
                      className="text-xs"
                    >
                      {savingPrompts ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Check className="w-3.5 h-3.5" />
                      )}
                      <span>💾 Save All Prompts</span>
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="py-12 text-center text-xs text-slate-500 flex items-center justify-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Loading system prompts...</span>
              </div>
            )}
          </div>
        )}

        {/* TAB 3: Night Standby & Regional Settings */}
        {activeTab === 'preferences' && (
          <div className="space-y-4">
            <div>
              <label className="text-xs font-medium text-slate-300 block mb-1">
                Preferred Device Timezone
              </label>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2 items-center">
                <Select
                  value={COMMON_TIMEZONES.includes(timezone) ? timezone : '__custom__'}
                  onChange={(val) => {
                    if (val !== '__custom__') {
                      setTimezone(val);
                    }
                  }}
                  searchable
                  options={[
                    ...COMMON_TIMEZONES.map((tz) => ({ value: tz, label: tz })),
                    { value: '__custom__', label: 'Custom IANA Timezone...' },
                  ]}
                />
                <Input
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  placeholder="e.g. Europe/Warsaw"
                  className="text-xs font-mono"
                />
              </div>
              <p className="text-[11px] text-slate-500 mt-1">
                Used automatically when importing bugreports and aligning Night Standby windows.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  🌙 Night Standby Start Hour (0-23)
                </label>
                <Input
                  type="number"
                  min="0"
                  max="23"
                  value={nightStart}
                  onChange={(e) => setNightStart(Number(e.target.value))}
                  className="text-xs"
                />
                <p className="text-[11px] text-slate-500 mt-1">Default: 23 (23:00)</p>
              </div>

              <div>
                <label className="text-xs font-medium text-slate-300 block mb-1">
                  ☀️ Night Standby End Hour (0-23)
                </label>
                <Input
                  type="number"
                  min="0"
                  max="23"
                  value={nightEnd}
                  onChange={(e) => setNightEnd(Number(e.target.value))}
                  className="text-xs"
                />
                <p className="text-[11px] text-slate-500 mt-1">Default: 7 (07:00)</p>
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-slate-300 block mb-2">
                Investigation Chat Submit Shortcut
              </label>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                <label className="flex items-start gap-2.5 p-3 rounded-lg border border-slate-800 bg-slate-950/60 cursor-pointer hover:border-slate-700">
                  <input
                    type="radio"
                    name="enterMode"
                    value="newline"
                    checked={enterMode === 'newline'}
                    onChange={() => setEnterMode('newline')}
                    className="mt-0.5 text-indigo-500 focus:ring-indigo-500"
                  />
                  <div>
                    <span className="text-xs font-semibold text-slate-200 block">
                      Enter: New Line • Ctrl/⌘+Enter: Send
                    </span>
                    <span className="text-[11px] text-slate-400">
                      Best for multiline technical questions.
                    </span>
                  </div>
                </label>

                <label className="flex items-start gap-2.5 p-3 rounded-lg border border-slate-800 bg-slate-950/60 cursor-pointer hover:border-slate-700">
                  <input
                    type="radio"
                    name="enterMode"
                    value="send"
                    checked={enterMode === 'send'}
                    onChange={() => setEnterMode('send')}
                    className="mt-0.5 text-indigo-500 focus:ring-indigo-500"
                  />
                  <div>
                    <span className="text-xs font-semibold text-slate-200 block">
                      Enter: Send • Shift+Enter: New Line
                    </span>
                    <span className="text-[11px] text-slate-400">
                      Instant messaging style for quick prompts.
                    </span>
                  </div>
                </label>
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-slate-300 block mb-2">
                App Theme
              </label>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                <label className="flex items-start gap-2.5 p-3 rounded-lg border border-slate-800 bg-slate-950/60 cursor-pointer hover:border-slate-700">
                  <input
                    type="radio"
                    name="appTheme"
                    value="dark"
                    checked={appTheme === 'dark'}
                    onChange={() => {
                      setAppTheme('dark');
                      setTheme('dark', false);
                    }}
                    className="mt-0.5 text-indigo-500 focus:ring-indigo-500"
                  />
                  <div>
                    <span className="text-xs font-semibold text-slate-200 block">Dark Mode</span>
                    <span className="text-[11px] text-slate-400">Deep slate workspace for low-light environments.</span>
                  </div>
                </label>

                <label className="flex items-start gap-2.5 p-3 rounded-lg border border-slate-800 bg-slate-950/60 cursor-pointer hover:border-slate-700">
                  <input
                    type="radio"
                    name="appTheme"
                    value="light"
                    checked={appTheme === 'light'}
                    onChange={() => {
                      setAppTheme('light');
                      setTheme('light', false);
                    }}
                    className="mt-0.5 text-indigo-500 focus:ring-indigo-500"
                  />
                  <div>
                    <span className="text-xs font-semibold text-slate-200 block">Light Mode</span>
                    <span className="text-[11px] text-slate-400">Bright high-contrast surfaces for daytime reading.</span>
                  </div>
                </label>
              </div>
            </div>

            <div>
              <label className="flex items-start gap-2.5 p-3 rounded-lg border border-slate-800 bg-slate-950/60 cursor-pointer hover:border-slate-700">
                <input
                  type="checkbox"
                  checked={autoStartAgent}
                  onChange={(e) => setAutoStartAgent(e.target.checked)}
                  className="mt-0.5 rounded text-indigo-500 focus:ring-indigo-500"
                />
                <div>
                  <span className="text-xs font-semibold text-slate-200 block">
                    Auto-start Interactive Agent on Report Open
                  </span>
                  <span className="text-[11px] text-slate-400">
                    When disabled (recommended), investigations start only when you click "Start Investigation" so browsing reports and scopes never consumes tokens automatically.
                  </span>
                </div>
              </label>
            </div>
          </div>
        )}

        {/* Footer Save Bar */}
        <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-800">
          <Button type="button" variant="ghost" size="sm" onClick={onClose} disabled={saving}>
            Close
          </Button>
          <Button type="submit" variant="primary" size="sm" disabled={saving}>
            {saving ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Saving...</span>
              </>
            ) : saveSuccess ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span>Saved & Applied!</span>
              </>
            ) : (
              <span>💾 Save & Apply Configuration</span>
            )}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
