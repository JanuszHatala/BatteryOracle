export interface ReportSummary {
  id: number;
  filename: string;
  custom_name: string;
  description: string;
  timestamp_str: string;
  device_info: string;
  device_key?: string;
  has_archive?: boolean;
  rate_per_hr: number | null;
  status: string | null;
  created_at?: string;
}

export interface ScopeAnalysisDetail {
  text: string;
  trace?: string;
  updated_at?: string;
  mode?: 'one_shot' | 'interactive';
  session_id?: number | null;
  qa_rounds?: number | null;
  artifact_id?: number | null;
  version?: number | null;
}

export interface ReportArtifact {
  id: number;
  report_id: number;
  scope: string;
  version: number;
  title: string;
  mode: 'one_shot' | 'interactive';
  session_id?: number | null;
  content_md: string;
  summary_snippet?: string;
  metadata?: Record<string, any>;
  created_at: string;
}

export interface AgentMessage {
  role: 'user' | 'assistant' | 'system';
  type: 'message' | 'reply' | 'artifact' | 'summary' | 'focus_switch';
  content?: string;
  artifact_id?: number;
  version?: number;
  title?: string;
  summary_snippet?: string;
  mode?: string;
  provider?: string;
  model?: string;
  steps?: Array<Record<string, any>>;
  created_at?: string;
  edited?: boolean;
  compacted?: boolean;
  report_id?: number;
  report_name?: string;
  scope?: string;
  focus_report_id?: number;
  focus_scope?: string;
  preset?: string;
}

export interface ReportDetail {
  id: number;
  file_hash: string;
  filename: string;
  custom_name: string;
  description: string;
  timestamp_str: string;
  device_info: string;
  device_key?: string;
  has_archive?: boolean;
  summary_text: string;
  initial_analysis: string;
  reasoning_trace: string;
  custom_night_start: string | null;
  custom_night_end: string | null;
  analysis_updated_at: string | null;
  created_at: string | null;
  analyses?: Record<string, ScopeAnalysisDetail>;
}

export interface TimelinePoint {
  timestamp: string;
  battery_level: number;
  screen_state: string;
}

export interface PowerComponent {
  component: string;
  mah: number;
  percentage?: number;
}

export interface KpiMetrics {
  start_time: string;
  end_time: string;
  start_level: number;
  end_level: number;
  drop_pct: number;
  duration_hrs: number;
  rate_per_hr: number;
  status: string;
  charging_detected?: boolean;
  cumulative_discharge_pct?: number;
  screen_on_minutes?: number;
  screen_off_drop_pct?: number;
  screen_off_rate_per_hr?: number;
  cpu_awake_pct?: number | null;
  cpu_awake_minutes?: number | null;
  wifi_wakeups_per_hr?: number | null;
  wifi_wakeups_total?: number | null;
  suspend_aborts_total?: number | null;
  cell_high_tx_count?: number | null;
  coulomb_drop_mah?: number | null;
}

export interface TelemetryResponse {
  scope: string;
  kpis: KpiMetrics;
  timeline: TimelinePoint[];
  components: PowerComponent[];
  night_bounds?: {
    start: string | null;
    end: string | null;
    auto_start?: string | null;
    auto_end?: string | null;
    is_custom?: boolean;
  };
  session_bounds?: {
    min_time: string | null;
    max_time: string | null;
  };
  data_integrity_warning?: string | null;
  window_forensics?: {
    cpu_awake_pct?: number | null;
    cpu_awake_minutes?: number | null;
    screen_off_cpu_awake_pct?: number | null;
    wifi_wakeups_total?: number | null;
    wifi_wakeups_per_hr?: number | null;
    suspend_aborts_total?: number | null;
    cell_high_tx_count?: number | null;
    cell_high_tx_suppressed_count?: number | null;
    cellular_off_pct?: number | null;
    cellular_off_minutes?: number | null;
    wifi_multicast_pct?: number | null;
    wifi_multicast_minutes?: number | null;
    wifi_on_pct?: number | null;
    wifi_on_minutes?: number | null;
    wifi_connected_pct?: number | null;
    wifi_connected_minutes?: number | null;
    coulomb_drop_mah?: number | null;
    top_wake_reasons?: Array<{ reason: string; count: number }>;
    wifi_unattributed_pct?: number | null;
    wifi_unattributed_count?: number | null;
    wifi_total_attributed_events?: number | null;
    wifi_multicast_locks_held?: Array<{
      tag: string;
      uid: string;
      raw_uid?: number;
      package: string;
      friendly: string;
    }>;
    wlan_rx_wake_reasons?: {
      total_rx_data_wake: number;
      rx_unicast: number;
      rx_multicast: number;
      rx_broadcast: number;
      broadcast_multicast_pct: number;
    } | null;
    stats_reset_detected?: boolean;
    components_metric?: 'mah' | 'events';
    in_window_bursts?: Array<{
      uid: string;
      package: string;
      friendly: string;
      start: string;
      end: string;
      count: number;
      median_gap_sec: number;
    }>;
  } | null;
}

export interface AiErrorDetail {
  category: 'rate_limit' | 'quota_exceeded' | 'auth' | 'connection' | 'model_not_found' | 'context_length' | 'unknown';
  title: string;
  icon: string;
  raw_error: string;
  suggestions: string[];
  retry_delay_sec: number | null;
  rate_limit_meta: {
    quota_metric?: string;
    quota_limit?: string;
    model?: string;
    is_free_tier?: boolean;
    is_daily_quota?: boolean;
  };
}

export interface DiagnosisResponse {
  report_id: number;
  scope: string;
  diagnosis: string;
  reasoning_trace: string;
  updated_at: string;
  analyses?: Record<string, ScopeAnalysisDetail>;
}

export interface ComparativeResponse {
  report_ids: number[];
  scope: string;
  analysis: string;
  reasoning_trace: string;
  cached: boolean;
}

export interface Thread {
  id: number;
  report_id: number | null;
  title: string;
  message_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface Message {
  id: number;
  report_id: number | null;
  thread_id: number;
  role: 'user' | 'assistant';
  content: string;
  filter_context: string;
  is_collapsed: boolean;
  created_at: string | null;
}

export interface ProviderPresetInfo {
  name: string;
  default_model: string;
  default_base: string | null;
  requires_key: boolean;
}

export interface Settings {
  device_timezone: string;
  night_start_hour: number;
  night_end_hour: number;
  chat_enter_mode: 'newline' | 'send';
  app_theme?: 'dark' | 'light';
  auto_diagnose_on_import?: boolean;
  auto_start_agent?: boolean;
  active_llm_provider: string;
  active_llm_model: string;
  llm_api_key?: string;
  llm_api_base?: string;
  gemini_key_set: boolean;
  openrouter_key_set: boolean;
  openai_key_set?: boolean;
  anthropic_key_set?: boolean;
  groq_key_set?: boolean;
  agent_llm_provider?: string;
  agent_llm_model?: string;
  compactor_llm_provider?: string;
  compactor_llm_model?: string;
  agent_autonomy_mode?: 'supervised' | 'balanced' | 'full_auto';
  agent_tool_policies?: Record<string, 'auto' | 'ask' | 'disabled'>;
  agent_context_soft_budget?: number;
  raw_archive_retention_per_device?: number;
  sidebar_collapsed?: boolean;
  sidebar_width?: number;
  providers?: ProviderPresetInfo[];
}

export interface ModelItemDetail {
  id: string;
  pricing: string;
  is_custom: boolean;
  status?: 'available' | 'no_quota' | 'rate_limited' | 'unavailable' | null;
  status_detail?: string | null;
}

export interface ModelsResponse {
  provider: string;
  models: string[];
  model_details: ModelItemDetail[];
  custom_models: string[];
  default_model: string;
}

export interface FetchLiveModelsResponse {
  provider: string;
  models: string[];
  model_details: ModelItemDetail[];
  message: string;
}

export interface PromptsMap {
  single_diagnosis: string;
  comparison: string;
  chat_assistant: string;
  master_synthesis: string;
  profile_audit: string;
  profile_comparison: string;
  profile_chat: string;
}

export interface PromptsResponse {
  prompts: PromptsMap;
  defaults: PromptsMap;
}

export interface RouterCustomProperty {
  key: string;
  value: string;
}

export interface WifiRouter {
  id: number;
  router_name: string;
  brand: string;
  model: string;
  specs_json: Record<string, any>;
  location_tag: string;
  is_active: number;
  notes?: string;
  created_at?: string;
  updated_at?: string;
}

export interface DeviceProfile {
  id: number;
  profile_name: string;
  device_model?: string;
  os_build?: string;
  is_active_context?: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface DeviceProfileDetail {
  id: number;
  profile_name: string;
  device_model?: string;
  os_build?: string;
  is_active_context?: boolean;
  raw_content: string;
  parsed_data: Record<string, any>;
  analysis_text: string;
  reasoning_trace: string;
  analysis_updated_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ProfileComparisonResponse {
  profile_a: DeviceProfileDetail;
  profile_b: DeviceProfileDetail;
  diff: Record<string, any>;
  ai_analysis: string;
  updated_at: string;
}

export interface ScorecardItem {
  report_id: number;
  session_name: string;
  recorded_interval: string;
  full_drop_rate: string;
  night_standby_rate: string;
  total_loss: string;
  night_drop: string;
  notes: string;
}

export interface MasterSynthesisResponse {
  scorecard: ScorecardItem[];
  synthesis_text: string;
  reasoning_trace: string;
  updated_at: string | null;
  report_count: number;
  date_range: string;
}

export interface AccountingDashboardResponse {
  totals: {
    request_count: number;
    total_prompt: number;
    total_completion: number;
    total_cached: number;
    total_tokens: number;
    total_cost: number;
  };
  by_report: Array<{
    report_id: number | null;
    report_name: string;
    request_count: number;
    prompt_tokens: number;
    completion_tokens: number;
    cached_tokens: number;
    total_tokens: number;
    total_cost: number;
  }>;
  by_thread: Array<{
    thread_id: number | null;
    thread_title: string;
    report_name: string;
    request_count: number;
    total_tokens: number;
    total_cost: number;
  }>;
  over_time: Array<{
    date: string;
    model: string;
    request_count: number;
    prompt_tokens: number;
    completion_tokens: number;
    cached_tokens: number;
    total_tokens: number;
    total_cost: number;
  }>;
}

export interface UploadProgressEvent {
  type: 'progress' | 'done' | 'error';
  phase?: 'unpacking' | 'telemetry' | 'history' | 'ai_diagnose' | 'saving' | 'completed' | 'error';
  progress?: number;
  message?: string;
  report?: ReportDetail;
}

export interface AgentToolInfo {
  id: string;
  name: string;
  description: string;
  category: string;
  requires_network: boolean;
  default_policy: 'auto' | 'ask' | 'disabled';
  policy: 'auto' | 'ask' | 'disabled';
}

export interface AgentQuestion {
  id: string;
  topic: string;
  question: string;
  why_asking?: string;
  options?: string[];
  allow_free_text?: boolean;
}

export interface AgentAnswerItem {
  question_id: string;
  question?: string;
  answer: string;
  notes?: string;
}

export interface ContextStats {
  buckets: {
    system_tools: number;
    telemetry_digest: number;
    agent_brain: number;
    working_digest: number;
    tool_outputs: number;
    qa_history: number;
  };
  total_used: number;
  soft_budget: number;
  model_context_limit: number;
  usage_pct_of_budget: number;
  usage_pct_of_model: number;
}

export interface AgentSession {
  id: number;
  report_id: number;
  scope: string;
  status: string;
  provider_used?: string;
  model_used?: string;
  compactor_provider_used?: string;
  compactor_model_used?: string;
  last_error?: AiErrorDetail | Record<string, any>;
  tool_policies?: Record<string, 'auto' | 'session_auto' | 'ask' | 'disabled'>;
  trace: Array<Record<string, any>>;
  qa_history: Array<{ round: number; answers: AgentAnswerItem[]; steps?: Array<Record<string, any>>; compacted?: boolean }>;
  pending_questions: AgentQuestion[];
  pending_tool_approval?: { tool?: string; args?: Record<string, any>; thought?: string };
  working_digest?: string;
  findings_summary?: string;
  context_stats?: ContextStats;
  final_report_md?: string;
  memory_updates?: Array<Record<string, any>>;
  messages?: AgentMessage[];
  hypotheses?: string[];
  created_at?: string;
  updated_at?: string;
}

export interface AgentStreamEvent {
  type:
    | 'session_created'
    | 'step'
    | 'tool_start'
    | 'tool_result'
    | 'tool_approval_required'
    | 'questions'
    | 'context_compacted'
    | 'brain_update'
    | 'experiment_update'
    | 'assistant_message'
    | 'completed'
    | 'error';
  session_id?: number;
  provider?: string;
  model?: string;
  compactor_provider?: string;
  compactor_model?: string;
  message?: string | AgentMessage;
  tool?: string;
  args?: Record<string, any>;
  thought?: string;
  preview?: string;
  questions?: AgentQuestion[];
  findings_so_far?: string;
  round?: number;
  before?: number;
  after?: number;
  report_markdown?: string;
  artifact?: ReportArtifact;
  memory?: { id?: number; category: string; entity_key: string; summary: string; occurrence_count?: number };
  memory_updates?: Array<Record<string, any>>;
  experiments?: AgentExperiment[];
  context_stats?: ContextStats;
  session?: AgentSession;
  detail?: any;
}

export interface AgentMemoryItem {
  id: number;
  device_key: string;
  category: string;
  entity_key: string;
  summary: string;
  evidence: Record<string, any>;
  status: 'active' | 'resolved' | 'archived';
  confidence: number;
  occurrence_count: number;
  pinned: number;
  first_seen_report_id?: number | null;
  last_seen_report_id?: number | null;
  created_at?: string;
  updated_at?: string;
}

export interface DeviceBrainCard {
  device_key: string;
  card_markdown: string;
  token_estimate: number;
  active_memory_count: number;
  updated_at?: string;
}

export interface AgentBrainResponse {
  cards: DeviceBrainCard[];
  memories: AgentMemoryItem[];
  total_count: number;
}

export interface BackfillResponse {
  backup_path?: string | null;
  scanned: number;
  updated: number;
  skipped: number;
  failed: number;
  profiles_updated: number;
}

export interface DeviceItem {
  device_key: string;
  display_name: string;
  manufacturer?: string;
  model?: string;
  os_build?: string;
  capacity_mah?: number | null;
  adb_serial?: string;
  adb_endpoint?: string;
  notes?: string;
  report_count: number;
  latest_report_id?: number | null;
  latest_report_at?: string | null;
  active_experiment_count: number;
  brain_memory_count: number;
  created_at?: string;
  updated_at?: string;
}

export interface AgentExperiment {
  id: number;
  device_key: string;
  title: string;
  hypothesis: string;
  action_taken?: string;
  target_metrics: Record<string, any>;
  baseline_report_id?: number | null;
  status: 'proposed' | 'active' | 'passed' | 'partial' | 'failed' | 'abandoned';
  verdict_report_id?: number | null;
  verdict_summary?: string;
  created_at?: string;
  updated_at?: string;
}

export interface DeviceAgentSessionResponse {
  device_key: string;
  session: AgentSession | null;
  archived_sessions: Array<{
    id: number;
    report_id: number;
    scope: string;
    status: string;
    message_count: number;
    updated_at?: string;
    created_at?: string;
  }>;
  experiments: AgentExperiment[];
}

export interface AdbDeviceInfo {
  serial: string;
  state: string;
  model?: string;
  device?: string;
  product?: string;
  transport_id?: string;
  is_wireless: boolean;
  transport?: 'mdns' | 'ip' | 'usb' | string;
  backend?: 'host_bridge' | 'container_local' | string;
}

export interface AdbCaptureJob {
  active: boolean;
  job_id?: string | null;
  serial?: string | null;
  filename?: string | null;
  phase?: string | null;
  pct: number;
  stage: string;
  report_id?: number | null;
  custom_name?: string | null;
  size_mb?: number | null;
  saved_path?: string | null;
  error?: string | null;
}

export interface AdbStatus {
  available: boolean;
  adb_path?: string | null;
  version?: string | null;
  connection_mode?: 'auto' | 'host_bridge' | 'local';
  host_socket?: string;
  active_backend?: 'host_bridge' | 'container_local';
  host_bridge?: {
    reachable: boolean;
    socket: string;
    latency_ms?: number | null;
    device_count: number;
    online_count: number;
    error?: string | null;
  };
  local_adb?: {
    device_count: number;
    online_count: number;
  };
  devices: AdbDeviceInfo[];
  last_endpoint?: string | null;
  logs?: Array<{ ts: string; command: string; ok: boolean; summary: string }>;
  capture_job?: AdbCaptureJob | null;
  last_checked_at?: string | null;
  error?: string | null;
}

export interface AdbMdnsService {
  endpoint: string;
  ip: string;
  port: number;
  service_name: string;
  service_type: string;
  device_name?: string | null;
  serial?: string | null;
  source?: string;
}

export interface AdbDiscoverResponse {
  success: boolean;
  connected_endpoints: string[];
  connect_services: AdbMdnsService[];
  pairing_services: AdbMdnsService[];
  status: AdbStatus;
  error?: string | null;
}

export interface AuthMeResponse {
  enabled: boolean;
  authenticated: boolean;
  email: string | null;
  role: 'admin' | 'user' | string;
  auth_source: 'cloudflare_jwt' | 'lan_bypass' | 'disabled' | string;
  logout_url: string | null;
}

export interface ObserverHint {
  id: string;
  severity: 'positive' | 'warning' | 'info' | string;
  title: string;
  detail: string;
  interactive_prompt?: string | null;
  quick_chips: string[];
  cta_label?: string | null;
  cta_message?: string | null;
  action_type: 'context_audit' | 'message' | 'preset' | string;
  action_preset?: string | null;
}

export interface ObserverHintsResponse {
  report_id?: number | null;
  device_key: string;
  status: 'attention' | 'stable' | string;
  summary_line: string;
  needs_user_context: boolean;
  hints: ObserverHint[];
}
