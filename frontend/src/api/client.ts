import {
  ReportSummary,
  ReportDetail,
  TelemetryResponse,
  DiagnosisResponse,
  ComparativeResponse,
  Thread,
  Message,
  Settings,
  ModelsResponse,
  FetchLiveModelsResponse,
  PromptsResponse,
  PromptsMap,
  WifiRouter,
  DeviceProfile,
  DeviceProfileDetail,
  ProfileComparisonResponse,
  MasterSynthesisResponse,
  AccountingDashboardResponse,
  AiErrorDetail,
  UploadProgressEvent,
  AgentToolInfo,
  AgentAnswerItem,
  AgentSession,
  AgentStreamEvent,
  AgentBrainResponse,
  AgentMemoryItem,
  BackfillResponse,
  ReportArtifact,
  AgentMessage,
  DeviceItem,
  AgentExperiment,
  DeviceAgentSessionResponse,
  AdbStatus,
  AdbDiscoverResponse,
  AuthMeResponse
} from '../types/api';

const BASE_URL = '/api/v1';

export class ApiClientError extends Error {
  status: number;
  aiError?: AiErrorDetail;

  constructor(message: string, status: number, aiError?: AiErrorDetail) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.aiError = aiError;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {};
  if (!(options?.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  const res = await fetch(`${BASE_URL}${path}`, {
    ...options,
    credentials: 'same-origin',
    headers: {
      ...headers,
      ...options?.headers
    }
  });

  if (!res.ok) {
    if (res.status === 401) {
      throw new ApiClientError(
        'Authentication required or Cloudflare Access session expired. Reload the page to sign in again.',
        401
      );
    }
    let errorMsg = `HTTP ${res.status}: ${res.statusText}`;
    let aiError: AiErrorDetail | undefined;
    try {
      const errData = await res.json();
      if (errData.detail) {
        if (typeof errData.detail === 'object' && errData.detail.title) {
          aiError = errData.detail as AiErrorDetail;
          errorMsg = `${aiError.title}: ${aiError.raw_error || ''}`;
        } else if (typeof errData.detail === 'string') {
          errorMsg = errData.detail;
        } else {
          errorMsg = JSON.stringify(errData.detail);
        }
      }
    } catch {
      // ignore json parse failure
    }
    throw new ApiClientError(errorMsg, res.status, aiError);
  }

  return res.json();
}

export const api = {
  // Reports
  getReports: (deviceKey?: string) =>
    request<ReportSummary[]>(deviceKey ? `/reports?device_key=${encodeURIComponent(deviceKey)}` : '/reports'),

  getReport: (id: number) => request<ReportDetail>(`/reports/${id}`),

  uploadReport: (file: File, autoDiagnose = false, timezone?: string, customName?: string) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('auto_diagnose', String(autoDiagnose));
    if (timezone) {
      formData.append('timezone', timezone);
    }
    if (customName && customName.trim()) {
      formData.append('custom_name', customName.trim());
    }
    return request<ReportDetail>('/reports/upload', {
      method: 'POST',
      body: formData
    });
  },

  uploadReportStream: async (
    file: File,
    autoDiagnose = false,
    timezone?: string,
    onProgress?: (event: UploadProgressEvent) => void,
    signal?: AbortSignal,
    customName?: string
  ): Promise<ReportDetail> => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('auto_diagnose', String(autoDiagnose));
    if (timezone) {
      formData.append('timezone', timezone);
    }
    if (customName && customName.trim()) {
      formData.append('custom_name', customName.trim());
    }

    const res = await fetch(`${BASE_URL}/reports/upload-stream`, {
      method: 'POST',
      credentials: 'same-origin',
      body: formData,
      signal
    });

    if (!res.ok) {
      let errorMsg = `HTTP ${res.status}: ${res.statusText}`;
      try {
        const errData = await res.json();
        if (errData.detail) {
          errorMsg = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail);
        }
      } catch {
        // ignore
      }
      throw new ApiClientError(errorMsg, res.status);
    }

    if (!res.body) {
      throw new ApiClientError('Response body is null', res.status);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let finalReport: ReportDetail | null = null;

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n\n');
        buffer = lines.pop() || '';

        for (const block of lines) {
          const trimmed = block.trim();
          if (!trimmed.startsWith('data:')) continue;
          const jsonStr = trimmed.slice(5).trim();
          if (!jsonStr) continue;

          try {
            const parsed = JSON.parse(jsonStr) as UploadProgressEvent;
            if (onProgress) {
              onProgress(parsed);
            }
            if (parsed.type === 'error') {
              throw new ApiClientError(parsed.message || 'Upload processing failed', res.status);
            }
            if (parsed.type === 'done' && parsed.report) {
              finalReport = parsed.report;
            }
          } catch (err) {
            if (err instanceof ApiClientError) throw err;
            console.error('Error parsing SSE event:', err);
          }
        }
      }
    } finally {
      reader.releaseLock();
    }

    if (!finalReport) {
      throw new ApiClientError('Report processing completed without report detail.', res.status);
    }

    return finalReport;
  },

  updateReport: (id: number, data: { custom_name?: string; description?: string; custom_night_start?: string | null; custom_night_end?: string | null; reset_night_window?: boolean }) =>
    request<ReportDetail>(`/reports/${id}`, {
      method: 'PUT',
      body: JSON.stringify(data)
    }),

  deleteReport: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/reports/${id}`, {
      method: 'DELETE'
    }),

  getExportReportUrl: (id: number, scope = 'night') => `${BASE_URL}/reports/${id}/export-md?scope=${scope}`,

  // Telemetry
  getTelemetry: (id: number, scope = 'night', start?: string, end?: string) => {
    const params = new URLSearchParams({ scope });
    if (start) params.append('start', start);
    if (end) params.append('end', end);
    return request<TelemetryResponse>(`/reports/${id}/telemetry?${params.toString()}`);
  },

  diagnoseReport: (id: number, scope = 'night', custom_start?: string, custom_end?: string) =>
    request<DiagnosisResponse>(`/reports/${id}/diagnose`, {
      method: 'POST',
      body: JSON.stringify({ scope, custom_start, custom_end })
    }),

  // Comparative
  analyzeComparative: (report_ids: number[], scope = 'night') =>
    request<ComparativeResponse>('/comparative/analyze', {
      method: 'POST',
      body: JSON.stringify({ report_ids, scope })
    }),

  getExportComparativeUrl: (reportIds: number[], scope = 'night') =>
    `${BASE_URL}/comparative/export-md?report_ids=${reportIds.join(',')}&scope=${scope}`,

  // Chat Threads
  getThreads: (reportId: number) => request<Thread[]>(`/reports/${reportId}/threads`),

  createThread: (reportId: number, title = 'New Investigation') =>
    request<Thread>(`/reports/${reportId}/threads`, {
      method: 'POST',
      body: JSON.stringify({ title })
    }),

  renameThread: (threadId: number, title: string) =>
    request<Thread>(`/threads/${threadId}`, {
      method: 'PUT',
      body: JSON.stringify({ title })
    }),

  deleteThread: (threadId: number) =>
    request<{ deleted: boolean; id: number }>(`/threads/${threadId}`, {
      method: 'DELETE'
    }),

  clearThread: (threadId: number) =>
    request<{ cleared: boolean; id: number }>(`/threads/${threadId}/clear`, {
      method: 'POST'
    }),

  getThreadMessages: (threadId: number) => request<Message[]>(`/threads/${threadId}/messages`),

  sendMessage: (threadId: number, content: string, filter_context = '', signal?: AbortSignal) =>
    request<Message>(`/threads/${threadId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content, filter_context }),
      signal
    }),

  toggleMessageCollapse: (messageId: number) =>
    request<Message>(`/messages/${messageId}/collapse`, {
      method: 'PUT'
    }),

  deleteMessage: (messageId: number) =>
    request<{ deleted: boolean; id: number }>(`/messages/${messageId}`, {
      method: 'DELETE'
    }),

  forkThread: (threadId: number, from_message_id: number, new_title = 'Forked Branch') =>
    request<Thread>(`/threads/${threadId}/fork`, {
      method: 'POST',
      body: JSON.stringify({ from_message_id, new_title })
    }),

  getExportThreadUrl: (threadId: number) => `${BASE_URL}/threads/${threadId}/export-md`,

  // Settings, Models & Prompts
  getSettings: () => request<Settings>('/settings'),

  updateSettings: (
    data: Partial<Settings> & {
      gemini_api_key?: string;
      openrouter_api_key?: string;
      openai_api_key?: string;
      anthropic_api_key?: string;
      groq_api_key?: string;
    }
  ) =>
    request<Settings>('/settings', {
      method: 'POST',
      body: JSON.stringify(data)
    }),

  getModels: (provider = 'Google Gemini') => request<ModelsResponse>(`/models?provider=${encodeURIComponent(provider)}`),

  fetchLiveModels: (
    provider: string,
    api_key?: string,
    api_base?: string,
    verify_access = false,
    force_refresh = false
  ) =>
    request<FetchLiveModelsResponse>('/models/fetch-live', {
      method: 'POST',
      body: JSON.stringify({ provider, api_key, api_base, verify_access, force_refresh })
    }),

  addCustomModel: (provider: string, model_name: string) =>
    request<ModelsResponse>('/models/custom', {
      method: 'POST',
      body: JSON.stringify({ provider, model_name })
    }),

  deleteCustomModel: (provider: string, model_name: string) =>
    request<ModelsResponse>(`/models/custom?provider=${encodeURIComponent(provider)}&model_name=${encodeURIComponent(model_name)}`, {
      method: 'DELETE'
    }),

  testConnection: (model: string, provider?: string, api_key?: string, api_base?: string, signal?: AbortSignal) =>
    request<{ success: boolean; message: string }>('/settings/test-connection', {
      method: 'POST',
      body: JSON.stringify({ model, provider, api_key, api_base }),
      signal
    }),

  getPrompts: () => request<PromptsResponse>('/prompts'),

  updatePrompts: (prompts: Partial<PromptsMap>) =>
    request<PromptsResponse>('/prompts', {
      method: 'PUT',
      body: JSON.stringify(prompts)
    }),

  resetPrompts: () =>
    request<PromptsResponse>('/prompts/reset', {
      method: 'POST'
    }),

  // Wi-Fi Routers
  getRouters: () => request<WifiRouter[]>('/wifi-routers'),

  discoverRouterSpecs: (brand: string, model: string) =>
    request<{ specs: Record<string, any>; error: string | null }>('/wifi-routers/discover', {
      method: 'POST',
      body: JSON.stringify({ brand, model })
    }),

  createRouter: (data: Omit<WifiRouter, 'id'>) =>
    request<WifiRouter>('/wifi-routers', {
      method: 'POST',
      body: JSON.stringify(data)
    }),

  updateRouter: (id: number, data: Partial<WifiRouter>) =>
    request<WifiRouter>(`/wifi-routers/${id}`, {
      method: 'PUT',
      body: JSON.stringify(data)
    }),

  updateRouterStatus: (id: number, is_active: number) =>
    request<WifiRouter>(`/wifi-routers/${id}`, {
      method: 'PUT',
      body: JSON.stringify({ is_active })
    }),

  deleteRouter: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/wifi-routers/${id}`, {
      method: 'DELETE'
    }),

  // Device Profiles
  getProfiles: () => request<DeviceProfile[]>('/device-profiles'),

  getProfile: (id: number) => request<DeviceProfileDetail>(`/device-profiles/${id}`),

  uploadProfile: (file: File, profileName?: string, profileId?: number) => {
    const formData = new FormData();
    formData.append('file', file);
    if (profileName) formData.append('profile_name', profileName);
    if (profileId) formData.append('profile_id', String(profileId));
    return request<DeviceProfileDetail>('/device-profiles/upload', {
      method: 'POST',
      body: formData
    });
  },

  setActiveProfile: (id: number) =>
    request<DeviceProfileDetail>(`/device-profiles/${id}/set-active`, {
      method: 'PUT'
    }),

  renameProfile: (id: number, profile_name: string) =>
    request<DeviceProfileDetail>(`/device-profiles/${id}`, {
      method: 'PUT',
      body: JSON.stringify({ profile_name })
    }),

  auditProfile: (id: number) =>
    request<DeviceProfileDetail>(`/device-profiles/${id}/audit`, {
      method: 'POST'
    }),

  compareProfiles: (profile_a: number, profile_b: number) =>
    request<ProfileComparisonResponse>(`/device-profiles/compare?profile_a=${profile_a}&profile_b=${profile_b}`),

  auditProfileComparison: (profile_a_id: number, profile_b_id: number) =>
    request<{ ai_analysis: string; updated_at: string; diff: Record<string, any> }>('/device-profiles/compare/audit', {
      method: 'POST',
      body: JSON.stringify({ profile_a_id, profile_b_id })
    }),

  deleteProfile: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/device-profiles/${id}`, {
      method: 'DELETE'
    }),

  // Master Experiment Synthesis
  getMasterSynthesis: () => request<MasterSynthesisResponse>('/master-synthesis'),

  generateMasterSynthesis: () =>
    request<MasterSynthesisResponse>('/master-synthesis/generate', {
      method: 'POST'
    }),

  // Token & Cost Accounting
  getAccounting: () => request<AccountingDashboardResponse>('/accounting'),

  // Backfill
  backfillReports: (search_dir = '.', limit?: number, backup = true) =>
    request<BackfillResponse>('/reports/backfill', {
      method: 'POST',
      body: JSON.stringify({ search_dir, limit, backup })
    }),

  // Interactive Agentic Investigation & Agent Brain
  getAgentTools: () =>
    request<{ autonomy_mode: string; tools: AgentToolInfo[] }>('/agent/tools'),

  getReportAgentSessions: (reportId: number) =>
    request<AgentSession[]>(`/reports/${reportId}/agent/sessions`),

  getAgentSession: (sessionId: number) =>
    request<AgentSession>(`/agent/sessions/${sessionId}`),

  deleteAgentSession: (sessionId: number) =>
    request<{ deleted: boolean; id: number }>(`/agent/sessions/${sessionId}`, {
      method: 'DELETE'
    }),

  compactAgentSession: (sessionId: number) =>
    request<{
      compacted: boolean;
      before_tokens_est?: number;
      after_tokens_est?: number;
      before_total_tokens?: number;
      after_total_tokens?: number;
      compacted_counts?: { tools: number; qa_rounds: number; messages: number };
      provider?: string;
      model?: string;
      working_digest?: string;
      context_stats?: any;
      reason?: string;
    }>(
      `/agent/sessions/${sessionId}/compact`,
      { method: 'POST' }
    ),

  summarizeAgentSession: (sessionId: number) =>
    request<{
      session_id: number;
      summary_markdown: string;
      message?: AgentMessage;
      provider?: string;
      model?: string;
      context_stats?: any;
      session?: AgentSession;
    }>(
      `/agent/sessions/${sessionId}/summarize`,
      { method: 'POST' }
    ),

  startAgentInvestigationStream: async (
    reportId: number,
    payload: {
      scope: string;
      custom_start?: string;
      custom_end?: string;
      tool_policy_overrides?: Record<string, string>;
      agent_provider?: string;
      agent_model?: string;
      compactor_provider?: string;
      compactor_model?: string;
    },
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/reports/${reportId}/agent/start`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Agent start failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  submitAgentAnswersStream: async (
    sessionId: number,
    answers: AgentAnswerItem[],
    force_finalize: boolean,
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/agent/sessions/${sessionId}/answer`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ answers, force_finalize })
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Agent answer failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  approveAgentToolStream: async (
    sessionId: number,
    decision: 'allow_once' | 'allow_session' | 'always_allow' | 'deny',
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/agent/sessions/${sessionId}/approve-tool`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision })
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Tool approval failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  getAgentBrain: (params?: { device_key?: string; category?: string; status?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.device_key) qs.set('device_key', params.device_key);
    if (params?.category) qs.set('category', params.category);
    if (params?.status) qs.set('status', params.status);
    if (params?.q) qs.set('q', params.q);
    return request<AgentBrainResponse>(`/agent/brain?${qs.toString()}`);
  },

  createBrainMemory: (data: { device_key: string; category: string; entity_key: string; summary: string; pinned?: boolean }) =>
    request<AgentMemoryItem>('/agent/brain', {
      method: 'POST',
      body: JSON.stringify(data)
    }),

  updateBrainMemory: (memoryId: number, data: { summary?: string; status?: string; pinned?: boolean }) =>
    request<AgentMemoryItem>(`/agent/brain/${memoryId}`, {
      method: 'PUT',
      body: JSON.stringify(data)
    }),

  deleteBrainMemory: (memoryId: number) =>
    request<{ deleted: boolean; id: number }>(`/agent/brain/${memoryId}`, {
      method: 'DELETE'
    }),

  compactAgentBrain: (device_key: string, force = false) =>
    request<{ device_key: string; before_count: number; after_count: number; archived_count: number; consolidated_count: number; card: any }>(
      '/agent/brain/compact',
      {
        method: 'POST',
        body: JSON.stringify({ device_key, force })
      }
    ),

  sendAgentFollowupStream: async (
    sessionId: number,
    payload: { message: string; request_new_report?: boolean; report_id?: number; scope?: string; custom_start?: string; custom_end?: string },
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/agent/sessions/${sessionId}/message`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Follow-up message failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  listReportArtifacts: (reportId: number, scope?: string) => {
    const qs = scope ? `?scope=${encodeURIComponent(scope)}` : '';
    return request<{ artifacts: ReportArtifact[] }>(`/reports/${reportId}/artifacts${qs}`);
  },

  getReportArtifact: (artifactId: number) =>
    request<ReportArtifact>(`/artifacts/${artifactId}`),

  updateReportArtifact: (artifactId: number, payload: { title: string }) =>
    request<ReportArtifact>(`/artifacts/${artifactId}`, {
      method: 'PUT',
      body: JSON.stringify(payload)
    }),

  deleteReportArtifact: (artifactId: number) =>
    request<{ status: string; artifact_id: number }>(`/artifacts/${artifactId}`, {
      method: 'DELETE'
    }),

  getArtifactExportUrl: (artifactId: number, format: 'md' | 'html' | 'json') =>
    `${BASE_URL}/artifacts/${artifactId}/export?format=${format}`,

  updateAgentSessionModels: (
    sessionId: number,
    payload: {
      agent_provider?: string;
      agent_model?: string;
      compactor_provider?: string;
      compactor_model?: string;
    }
  ) =>
    request<{
      session: AgentSession;
      resolved_agent: { provider: string; model: string };
      resolved_compactor: { provider: string; model: string };
    }>(`/agent/sessions/${sessionId}/models`, {
      method: 'PUT',
      body: JSON.stringify(payload)
    }),

  retryAgentSessionStream: async (
    sessionId: number,
    payload: {
      agent_provider?: string;
      agent_model?: string;
      compactor_provider?: string;
      compactor_model?: string;
      force_finalize?: boolean;
    },
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/agent/sessions/${sessionId}/retry`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Agent retry failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  truncateAgentSessionMessages: (sessionId: number, fromIndex: number) =>
    request<{
      session: AgentSession;
      removed_count: number;
      remaining_count: number;
      context_stats?: any;
    }>(`/agent/sessions/${sessionId}/messages?from_index=${fromIndex}`, {
      method: 'DELETE'
    }),

  editAgentMessageAndRerunStream: async (
    sessionId: number,
    messageIndex: number,
    payload: { content: string; request_new_report?: boolean; scope?: string; custom_start?: string; custom_end?: string },
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/agent/sessions/${sessionId}/messages/${messageIndex}`, {
      method: 'PUT',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Edit message failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  // --- Multi-Device Registry, Continuous Device Advisor, Experiments & ADB ---

  getDevices: () => request<DeviceItem[]>('/devices'),

  updateDevice: (
    deviceKey: string,
    payload: { display_name?: string; adb_serial?: string; adb_endpoint?: string; notes?: string }
  ) =>
    request<DeviceItem>(`/devices/${encodeURIComponent(deviceKey)}`, {
      method: 'PUT',
      body: JSON.stringify(payload)
    }),

  getDeviceAgentSession: (deviceKey: string) =>
    request<DeviceAgentSessionResponse>(`/devices/${encodeURIComponent(deviceKey)}/agent/session`),

  archiveDeviceAgentThread: (deviceKey: string) =>
    request<{ device_key: string; archived_count: number }>(
      `/devices/${encodeURIComponent(deviceKey)}/agent/new-thread`,
      { method: 'POST' }
    ),

  updateAgentSessionFocus: (
    sessionId: number,
    payload: { report_id: number; scope: string; custom_start?: string; custom_end?: string }
  ) =>
    request<{ session: AgentSession; compacted: boolean }>(`/agent/sessions/${sessionId}/focus`, {
      method: 'PUT',
      body: JSON.stringify(payload)
    }),

  sendDeviceAdvisorMessageStream: async (
    deviceKey: string,
    payload: {
      report_id: number;
      scope: string;
      custom_start?: string;
      custom_end?: string;
      message?: string;
      action_preset?: string;
      request_new_report?: boolean;
      tool_policy_overrides?: Record<string, string>;
      agent_provider?: string;
      agent_model?: string;
      compactor_provider?: string;
      compactor_model?: string;
    },
    onEvent: (event: AgentStreamEvent) => void
  ): Promise<void> => {
    const res = await fetch(`${BASE_URL}/devices/${encodeURIComponent(deviceKey)}/agent/message`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok || !res.body) {
      throw new ApiClientError(`Device advisor message failed (${res.status})`, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const line = part.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const ev = JSON.parse(line.slice(6)) as AgentStreamEvent;
          onEvent(ev);
        }
      }
    } finally {
      reader.releaseLock();
    }
  },

  listExperiments: (deviceKey: string, status?: string) => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    return request<{ device_key: string; experiments: AgentExperiment[] }>(
      `/devices/${encodeURIComponent(deviceKey)}/experiments${qs}`
    );
  },

  createExperiment: (
    deviceKey: string,
    payload: {
      title: string;
      hypothesis: string;
      action_taken?: string;
      target_metrics?: Record<string, any>;
      baseline_report_id?: number | null;
      status?: string;
    }
  ) =>
    request<AgentExperiment>(`/devices/${encodeURIComponent(deviceKey)}/experiments`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  updateExperiment: (
    experimentId: number,
    payload: {
      title?: string;
      hypothesis?: string;
      action_taken?: string;
      target_metrics?: Record<string, any>;
      status?: string;
      verdict_report_id?: number | null;
      verdict_summary?: string;
    }
  ) =>
    request<AgentExperiment>(`/experiments/${experimentId}`, {
      method: 'PUT',
      body: JSON.stringify(payload)
    }),

  deleteExperiment: (experimentId: number) =>
    request<{ deleted: boolean; id: number }>(`/experiments/${experimentId}`, {
      method: 'DELETE'
    }),

  getAdbStatus: (ping = false, logStatus = false) => {
    const params = new URLSearchParams();
    if (ping) params.set('ping', 'true');
    if (logStatus) params.set('log_status', 'true');
    const qs = params.toString();
    return request<AdbStatus>(qs ? `/adb/status?${qs}` : '/adb/status');
  },

  updateAdbConfig: (payload: { connection_mode: 'auto' | 'host_bridge' | 'local'; host_socket?: string }) =>
    request<AdbStatus>('/adb/config', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  clearAdbLogs: () =>
    request<{ cleared: boolean }>('/adb/logs/clear', {
      method: 'POST'
    }),

  pairAdbDevice: (host_port: string, pairing_code: string) =>
    request<{ success: boolean; endpoint: string; output: string }>('/adb/pair', {
      method: 'POST',
      body: JSON.stringify({ host_port, pairing_code })
    }),

  connectAdbDevice: (host_port: string, device_key?: string) =>
    request<{ success: boolean; endpoint: string; output: string; status: AdbStatus }>('/adb/connect', {
      method: 'POST',
      body: JSON.stringify({ host_port, device_key })
    }),

  discoverAdbDevices: (payload?: { timeout?: number; auto_connect?: boolean; device_key?: string }) =>
    request<AdbDiscoverResponse>('/adb/discover', {
      method: 'POST',
      body: JSON.stringify(payload || {})
    }),

  disconnectAdbDevice: (host_port?: string) =>
    request<{ success: boolean; output: string; status: AdbStatus }>('/adb/disconnect', {
      method: 'POST',
      body: JSON.stringify({ host_port })
    }),

  captureLiveAdbProfile: (payload?: { device_key?: string; serial?: string; profile_name?: string }) =>
    request<DeviceProfileDetail>('/adb/capture-profile', {
      method: 'POST',
      body: JSON.stringify(payload || {})
    }),

  testAdbConnection: (payload?: { device_key?: string; serial?: string }) =>
    request<{
      success: boolean;
      serial?: string;
      backend?: string;
      transport?: string;
      model?: string | null;
      android_version?: string | null;
      battery_level?: number | null;
      powered?: boolean;
      latency_ms?: number;
      checked_at?: string;
      message?: string;
      error?: string;
    }>('/adb/test', {
      method: 'POST',
      body: JSON.stringify(payload || {})
    }),

  captureAdbBugreport: (payload?: { device_key?: string; serial?: string; custom_name?: string; description?: string; auto_diagnose?: boolean }) =>
    request<{
      success: boolean;
      duplicate?: boolean;
      report_id: number;
      filename: string;
      custom_name: string;
      size_mb: number;
      serial: string;
    }>('/adb/capture-bugreport', {
      method: 'POST',
      body: JSON.stringify(payload || {})
    }),

  startAdbBugreportCapture: (payload?: { device_key?: string; serial?: string; custom_name?: string; description?: string; auto_diagnose?: boolean }) =>
    request<{
      active: boolean;
      job_id?: string | null;
      serial?: string | null;
      phase?: string | null;
      pct: number;
      stage: string;
    }>('/adb/capture-bugreport/start', {
      method: 'POST',
      body: JSON.stringify(payload || {})
    }),

  getDeviceKnownPackages: (deviceKey: string) =>
    request<{
      device_key: string;
      packages: Array<{ package: string; friendly: string; is_protected: boolean }>;
    }>(`/devices/${encodeURIComponent(deviceKey)}/known-packages`),

  // Authentication / Cloudflare Access
  getAuthMe: () => request<AuthMeResponse>('/auth/me'),

  // Proactive Advisor Observer
  getReportObserverHints: (reportId: number) =>
    request<import('../types/api').ObserverHintsResponse>(`/reports/${reportId}/observer-hints`)
};
