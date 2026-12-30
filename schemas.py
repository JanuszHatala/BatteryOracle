from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


# --- Report Schemas ---

class ReportSummary(BaseModel):
    id: int
    filename: str
    custom_name: str
    description: Optional[str] = ""
    timestamp_str: Optional[str] = ""
    device_info: Optional[str] = ""
    device_key: str = ""
    has_archive: bool = False
    rate_per_hr: Optional[float] = None
    status: Optional[str] = None
    created_at: Optional[str] = None


class ScopeAnalysisDetail(BaseModel):
    text: str = ""
    trace: Optional[str] = ""
    updated_at: Optional[str] = ""
    mode: Optional[str] = "one_shot"
    session_id: Optional[int] = None
    qa_rounds: Optional[int] = None
    artifact_id: Optional[int] = None
    version: Optional[int] = None


class ReportDetail(BaseModel):
    id: int
    file_hash: str
    filename: str
    custom_name: str
    description: Optional[str] = ""
    timestamp_str: Optional[str] = ""
    device_info: Optional[str] = ""
    device_key: str = ""
    has_archive: bool = False
    summary_text: str
    initial_analysis: str
    reasoning_trace: Optional[str] = ""
    custom_night_start: Optional[str] = None
    custom_night_end: Optional[str] = None
    analysis_updated_at: Optional[str] = None
    created_at: Optional[str] = None
    analyses: Dict[str, ScopeAnalysisDetail] = Field(default_factory=dict)


class ReportUpdateRequest(BaseModel):
    custom_name: Optional[str] = None
    description: Optional[str] = None
    custom_night_start: Optional[str] = None
    custom_night_end: Optional[str] = None
    reset_night_window: Optional[bool] = False


class ReportArtifactUpdateRequest(BaseModel):
    title: str


# --- Telemetry & KPI Schemas ---

class TimelinePoint(BaseModel):
    timestamp: str
    battery_level: int
    screen_state: str


class PowerComponent(BaseModel):
    component: str
    mah: float
    percentage: Optional[float] = None


class KpiMetrics(BaseModel):
    start_time: str
    end_time: str
    start_level: int
    end_level: int
    drop_pct: int
    duration_hrs: float
    rate_per_hr: float
    status: str
    charging_detected: Optional[bool] = False
    cumulative_discharge_pct: Optional[int] = None
    screen_on_minutes: Optional[float] = None
    screen_off_drop_pct: Optional[int] = None
    screen_off_rate_per_hr: Optional[float] = None
    cpu_awake_pct: Optional[float] = None
    cpu_awake_minutes: Optional[float] = None
    wifi_wakeups_per_hr: Optional[float] = None
    wifi_wakeups_total: Optional[int] = None
    suspend_aborts_total: Optional[int] = None
    cell_high_tx_count: Optional[int] = None
    coulomb_drop_mah: Optional[float] = None


class TelemetryResponse(BaseModel):
    scope: str
    kpis: KpiMetrics
    timeline: List[TimelinePoint]
    components: List[PowerComponent]
    night_bounds: Optional[Dict[str, Any]] = None
    session_bounds: Optional[Dict[str, Optional[str]]] = None
    data_integrity_warning: Optional[str] = None
    window_forensics: Optional[Dict[str, Any]] = None


# --- Diagnosis & Comparative Schemas ---

class DiagnosisRequest(BaseModel):
    scope: str = "night"
    custom_start: Optional[str] = None
    custom_end: Optional[str] = None


class DiagnosisResponse(BaseModel):
    report_id: int
    scope: str
    diagnosis: str
    reasoning_trace: Optional[str] = ""
    updated_at: str
    analyses: Optional[Dict[str, ScopeAnalysisDetail]] = None
    artifact: Optional[Dict[str, Any]] = None


class ComparativeRequest(BaseModel):
    report_ids: List[int]
    scope: str = "night"


class ComparativeResponse(BaseModel):
    report_ids: List[int]
    scope: str
    analysis: str
    reasoning_trace: Optional[str] = ""
    cached: bool = False


# --- Chat & Thread Schemas ---

class ThreadCreateRequest(BaseModel):
    title: str = "New Investigation"


class ThreadRenameRequest(BaseModel):
    title: str


class ThreadResponse(BaseModel):
    id: int
    report_id: Optional[int] = None
    title: str
    message_count: int = 0
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class MessageCreateRequest(BaseModel):
    content: str
    filter_context: Optional[str] = ""


class MessageResponse(BaseModel):
    id: int
    report_id: Optional[int] = None
    thread_id: Optional[int] = None
    role: str
    content: str
    filter_context: Optional[str] = ""
    is_collapsed: bool = False
    created_at: Optional[str] = None


class ThreadForkRequest(BaseModel):
    from_message_id: int
    new_title: Optional[str] = "Forked Investigation"


# --- Settings, Providers, Models & Prompts Schemas ---

class ProviderPresetInfo(BaseModel):
    name: str
    default_model: str
    default_base: Optional[str] = None
    requires_key: bool = True


class SettingsResponse(BaseModel):
    device_timezone: str = "Europe/Warsaw"
    night_start_hour: int = 23
    night_end_hour: int = 7
    chat_enter_mode: str = "newline"
    app_theme: str = "dark"
    auto_diagnose_on_import: bool = False
    auto_start_agent: bool = False
    active_llm_provider: str = "Google Gemini"
    active_llm_model: str = "gemini/gemini-3.8-flash"
    llm_api_key: str = ""
    llm_api_base: str = ""
    gemini_key_set: bool = False
    openrouter_key_set: bool = False
    openai_key_set: bool = False
    anthropic_key_set: bool = False
    groq_key_set: bool = False
    agent_llm_provider: str = ""
    agent_llm_model: str = ""
    compactor_llm_provider: str = ""
    compactor_llm_model: str = ""
    agent_autonomy_mode: str = "balanced"
    agent_tool_policies: Dict[str, str] = Field(default_factory=dict)
    agent_context_soft_budget: int = 16000
    raw_archive_retention_per_device: int = 10
    sidebar_collapsed: bool = False
    sidebar_width: int = 320
    providers: List[ProviderPresetInfo] = Field(default_factory=list)


class SettingsUpdateRequest(BaseModel):
    device_timezone: Optional[str] = None
    night_start_hour: Optional[int] = None
    night_end_hour: Optional[int] = None
    chat_enter_mode: Optional[str] = None
    app_theme: Optional[str] = None
    auto_diagnose_on_import: Optional[bool] = None
    auto_start_agent: Optional[bool] = None
    sidebar_collapsed: Optional[bool] = None
    sidebar_width: Optional[int] = None
    active_llm_provider: Optional[str] = None
    active_llm_model: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_api_base: Optional[str] = None
    gemini_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    agent_llm_provider: Optional[str] = None
    agent_llm_model: Optional[str] = None
    compactor_llm_provider: Optional[str] = None
    compactor_llm_model: Optional[str] = None
    agent_autonomy_mode: Optional[str] = None
    agent_tool_policies: Optional[Dict[str, str]] = None
    agent_context_soft_budget: Optional[int] = None
    raw_archive_retention_per_device: Optional[int] = None


class ModelItemDetail(BaseModel):
    id: str
    pricing: str
    is_custom: bool = False
    status: Optional[str] = None
    status_detail: Optional[str] = None


class ModelsResponse(BaseModel):
    provider: str
    models: List[str]
    model_details: List[ModelItemDetail] = Field(default_factory=list)
    custom_models: List[str] = Field(default_factory=list)
    default_model: str


class CustomModelRequest(BaseModel):
    provider: str
    model_name: str


class FetchLiveModelsRequest(BaseModel):
    provider: str
    api_key: Optional[str] = None
    api_base: Optional[str] = None
    verify_access: bool = False
    force_refresh: bool = False


class FetchLiveModelsResponse(BaseModel):
    provider: str
    models: List[str]
    model_details: List[ModelItemDetail]
    message: str


class ConnectionTestRequest(BaseModel):
    model: str
    api_key: Optional[str] = None
    api_base: Optional[str] = None
    provider: Optional[str] = None


class PromptsUpdateRequest(BaseModel):
    single_diagnosis: Optional[str] = None
    comparison: Optional[str] = None
    chat_assistant: Optional[str] = None
    master_synthesis: Optional[str] = None
    profile_audit: Optional[str] = None
    profile_comparison: Optional[str] = None
    profile_chat: Optional[str] = None


# --- Device Profile & Wi-Fi Router Schemas ---

class DeviceProfileSummary(BaseModel):
    id: int
    profile_name: str
    device_model: Optional[str] = "Unknown Device"
    os_build: Optional[str] = "Unknown OS"
    device_key: Optional[str] = ""
    is_active_context: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class DeviceProfileDetail(BaseModel):
    id: int
    profile_name: str
    device_model: Optional[str] = "Unknown Device"
    os_build: Optional[str] = "Unknown OS"
    device_key: Optional[str] = ""
    is_active_context: bool = False
    raw_content: str
    parsed_data: Dict[str, Any]
    analysis_text: Optional[str] = ""
    reasoning_trace: Optional[str] = ""
    analysis_updated_at: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class DeviceProfileUpdate(BaseModel):
    profile_name: Optional[str] = None
    device_key: Optional[str] = None


class ProfileCompareRequest(BaseModel):
    profile_a_id: int
    profile_b_id: int


class WifiRouterCreate(BaseModel):
    router_name: str
    brand: str
    model: str
    specs_json: Dict[str, Any] = Field(default_factory=dict)
    location_tag: str = "Home"
    is_active: int = 1
    notes: Optional[str] = ""


class WifiRouterUpdate(BaseModel):
    is_active: Optional[int] = None
    router_name: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    location_tag: Optional[str] = None
    notes: Optional[str] = None
    specs_json: Optional[Dict[str, Any]] = None


class RouterDiscoverRequest(BaseModel):
    brand: str
    model: str


class WifiRouterResponse(BaseModel):
    id: int
    router_name: str
    brand: str
    model: str
    specs_json: Dict[str, Any]
    location_tag: str
    is_active: int
    notes: Optional[str] = ""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


# --- Master Experiment Synthesis & Accounting Schemas ---

class ScorecardItem(BaseModel):
    report_id: int
    session_name: str
    recorded_interval: str
    full_drop_rate: str
    night_standby_rate: str
    total_loss: str
    night_drop: str
    notes: str


class MasterSynthesisResponse(BaseModel):
    scorecard: List[ScorecardItem]
    synthesis_text: str = ""
    reasoning_trace: str = ""
    updated_at: Optional[str] = None
    report_count: int = 0
    date_range: str = ""


class AccountingDashboardResponse(BaseModel):
    totals: Dict[str, Any]
    by_report: List[Dict[str, Any]]
    by_thread: List[Dict[str, Any]]
    over_time: List[Dict[str, Any]]


# --- Backfill, Interactive Agent & Agent Brain Schemas ---

class BackfillRequest(BaseModel):
    search_dir: str = "bugreports"
    limit: Optional[int] = None
    backup: bool = True


class AgentStartRequest(BaseModel):
    scope: str = "night"
    custom_start: Optional[str] = None
    custom_end: Optional[str] = None
    tool_policy_overrides: Optional[Dict[str, str]] = None
    agent_provider: Optional[str] = None
    agent_model: Optional[str] = None
    compactor_provider: Optional[str] = None
    compactor_model: Optional[str] = None


class AgentSessionModelsUpdateRequest(BaseModel):
    agent_provider: Optional[str] = None
    agent_model: Optional[str] = None
    compactor_provider: Optional[str] = None
    compactor_model: Optional[str] = None


class AgentRetryRequest(BaseModel):
    agent_provider: Optional[str] = None
    agent_model: Optional[str] = None
    compactor_provider: Optional[str] = None
    compactor_model: Optional[str] = None
    force_finalize: bool = False


class AgentAnswerItem(BaseModel):
    question_id: str
    question: Optional[str] = None
    answer: str
    notes: Optional[str] = ""


class AgentAnswerRequest(BaseModel):
    answers: List[AgentAnswerItem] = Field(default_factory=list)
    force_finalize: bool = False


class AgentApproveToolRequest(BaseModel):
    decision: str  # 'allow_once' | 'allow_session' | 'always_allow' | 'deny'


class AgentFollowupMessageRequest(BaseModel):
    message: str
    request_new_report: bool = False
    report_id: Optional[int] = None
    scope: Optional[str] = None
    custom_start: Optional[str] = None
    custom_end: Optional[str] = None


class AgentEditMessageRequest(BaseModel):
    content: str
    request_new_report: bool = False
    scope: Optional[str] = None
    custom_start: Optional[str] = None
    custom_end: Optional[str] = None


class BrainMemoryCreateRequest(BaseModel):
    device_key: str
    category: str
    entity_key: str
    summary: str
    pinned: bool = False
    confidence: float = 0.9


class BrainMemoryUpdateRequest(BaseModel):
    summary: Optional[str] = None
    status: Optional[str] = None
    pinned: Optional[bool] = None


class BrainCompactRequest(BaseModel):
    device_key: str
    force: bool = False


# --- Multi-Device, Continuous Advisor, Experiments & ADB Schemas ---

class DeviceItem(BaseModel):
    device_key: str
    display_name: str
    manufacturer: Optional[str] = ""
    model: Optional[str] = ""
    os_build: Optional[str] = ""
    capacity_mah: Optional[int] = None
    adb_serial: Optional[str] = ""
    adb_endpoint: Optional[str] = ""
    notes: Optional[str] = ""
    report_count: int = 0
    latest_report_id: Optional[int] = None
    latest_report_at: Optional[str] = None
    active_experiment_count: int = 0
    brain_memory_count: int = 0
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class DeviceUpdateRequest(BaseModel):
    display_name: Optional[str] = None
    adb_serial: Optional[str] = None
    adb_endpoint: Optional[str] = None
    notes: Optional[str] = None


class DeviceAgentMessageRequest(BaseModel):
    report_id: int
    scope: str = "night"
    custom_start: Optional[str] = None
    custom_end: Optional[str] = None
    message: Optional[str] = None
    action_preset: Optional[str] = None
    request_new_report: bool = False
    tool_policy_overrides: Optional[Dict[str, str]] = None
    agent_provider: Optional[str] = None
    agent_model: Optional[str] = None
    compactor_provider: Optional[str] = None
    compactor_model: Optional[str] = None


class AgentFocusUpdateRequest(BaseModel):
    report_id: int
    scope: str = "night"
    custom_start: Optional[str] = None
    custom_end: Optional[str] = None


class ExperimentCreateRequest(BaseModel):
    title: str
    hypothesis: str
    action_taken: Optional[str] = ""
    target_metrics: Optional[Dict[str, Any]] = Field(default_factory=dict)
    baseline_report_id: Optional[int] = None
    status: str = "proposed"


class ExperimentUpdateRequest(BaseModel):
    title: Optional[str] = None
    hypothesis: Optional[str] = None
    action_taken: Optional[str] = None
    target_metrics: Optional[Dict[str, Any]] = None
    status: Optional[str] = None
    verdict_report_id: Optional[int] = None
    verdict_summary: Optional[str] = None


class AdbPairRequest(BaseModel):
    host_port: str
    pairing_code: str


class AdbConnectRequest(BaseModel):
    host_port: str
    device_key: Optional[str] = None


class AdbDiscoverRequest(BaseModel):
    timeout: float = 2.5
    auto_connect: bool = True
    device_key: Optional[str] = None


class AdbDisconnectRequest(BaseModel):
    host_port: Optional[str] = None


class AdbCaptureProfileRequest(BaseModel):
    device_key: Optional[str] = None
    serial: Optional[str] = None
    profile_name: Optional[str] = None


class AdbTestRequest(BaseModel):
    device_key: Optional[str] = None
    serial: Optional[str] = None


class AdbCaptureBugreportRequest(BaseModel):
    device_key: Optional[str] = None
    serial: Optional[str] = None
    custom_name: Optional[str] = None
    description: Optional[str] = None
    auto_diagnose: bool = False


class AdbConfigRequest(BaseModel):
    connection_mode: str = "auto"  # "auto" | "host_bridge" | "local"
    host_socket: Optional[str] = None


# --- Authentication / Cloudflare Access Schemas ---

class AuthMeResponse(BaseModel):
    enabled: bool
    authenticated: bool
    email: Optional[str] = None
    role: str
    auth_source: str
    logout_url: Optional[str] = None


# --- Proactive Advisor Observer Schemas ---

class ObserverHint(BaseModel):
    id: str
    severity: str  # "positive" | "warning" | "info"
    title: str
    detail: str
    interactive_prompt: Optional[str] = None
    quick_chips: List[str] = Field(default_factory=list)
    cta_label: Optional[str] = None
    cta_message: Optional[str] = None
    action_type: str  # "context_audit" | "message" | "preset"
    action_preset: Optional[str] = None


class ObserverHintsResponse(BaseModel):
    report_id: Optional[int] = None
    device_key: str
    status: str  # "attention" | "stable"
    summary_line: str
    needs_user_context: bool = False
    hints: List[ObserverHint] = Field(default_factory=list)
