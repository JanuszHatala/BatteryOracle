# Engineering Changelog

For plain-language user release notes, see [RELEASE_NOTES.md](../../RELEASE_NOTES.md).

## [Unreleased]

## [2.0.41] - 2026-12-10
- **Unicode Bullet List Normalization (`parser.py`, `MarkdownView.tsx`, `agent_service.py`, `test_markdown_audit.py`):** Normalized line-leading and punctuation-delimited Unicode bullets (`•`, `●`, `◦`, `▪`, `▫`) to standard Markdown `- ` list items (outside fenced code blocks and Markdown pipe tables) both at backend sanitization time and dynamically on render in `MarkdownView` so previously saved reports render cleanly on separate lines.

## [2.0.40] - 2026-12-10
- **Post-Investigation Save Agent Report CTA & DiagnosisCard Auto-Switch (`InteractiveInvestigationPanel.tsx`, `DiagnosisCard.tsx`):** Separated `hasFocusFindings` from `hasInvestigatedFocus` and `hasProbedAdbFocus` so running `ADB Probe` hides `ADB Probe` while keeping `Investigate` available; promoted `Save Agent Report` into the `Next for <Scope>` strip whenever chat findings exist without a saved Agent report (`!hasAgentForScope && hasFocusFindings`) while hiding the composer's duplicate `Write Report` button; routed empty-composer `Write Report` clicks through `actionPreset: 'write_report'`; and added `latestAgentId` tracking in `DiagnosisCard.tsx` to switch to the `Agent` tab right beside `One-Shot` when a new Agent report finishes.

## [2.0.39] - 2026-12-10
- **Focus-Aware Quick Action Deduplication & `index.html` No-Cache Header (`InteractiveInvestigationPanel.tsx`, `agent_service.py`, `api_server.py`, `types/api.ts`):** Tagged `focus_report_id` / `focus_scope` on all `reply`, `artifact`, and follow-up messages; computed `hasInvestigatedFocus` and `hasProbedAdbFocus` per `(reportId, scope)` in the Advisor UI so `Investigate` and `ADB Probe` hide once executed for the active focus (moving manual re-run to `... More`); added `Cache-Control: no-store, no-cache, must-revalidate` to the SPA `index.html` response in `serve_spa`.

## [2.0.38] - 2026-12-10
- **Advisor Empty-Reply Guard, Tool Enforcement & Clean Prompt Display (`agent_service.py`, `InteractiveInvestigationPanel.tsx`, `test_agent_service.py`):** Prevented `agent_step_repair` from synthesizing hollow `reply_user` payloads on empty LLM responses, added up to 2 retries on empty `raw_resp` / `message_markdown` before raising a retryable error, enforced fresh focus tool execution for `investigate`/`live_adb_probe` presets, fixed `compact_session_context` trace `turn_attached` leakage (`not exclude_current_turn`), separated `_ADVISOR_PRESET_LABELS` display strings from internal LLM directives, removed duplicate bubble/focus-strip action pills (`Save as Canvas Report` / duplicate `Write Report`), and added graceful fallback notice if legacy empty messages exist.

## [2.0.37] - 2026-12-10
- **Import Modal Completion & Dismissal Fix (`UploadModal.tsx`):** Resolved an effect-cleanup race inside `pollOnce` where calling `setModalState('completed')` before `await api.getReport(job.report_id)` triggered the polling `useEffect` cleanup (`cancelled = true`), skipping the auto-open callback while `preventClose` locked the modal. Moved report fetching ahead of `setModalState('completed')`, decoupled the 600ms auto-open timer into its own `useEffect`, allowed modal closing when completed, and turned `Ready! Open Report` into an interactive primary `<Button>`.

## [2.0.36] - 2026-12-10
- **Container `/root/.android` Key Persistence (`docker-compose.yml`):** Mounted `./data/adb:/root/.android` alongside `ANDROID_USER_HOME=/app/data/adb` so Debian `adb` retains RSA pairing keys across container rebuilds.
- **Hybrid Host-Bridge + Container-Local ADB (`adb_service.py`, `schemas.py`, `api_server.py`, `types/api.ts`, `client.ts`, `InteractiveInvestigationPanel.tsx`, `SettingsModal.tsx`, `test_multi_device_advisor_adb.py`):** Added `adb_connection_mode` (`auto` | `host_bridge` | `local`) + `adb_host_socket` (`tcp:host.docker.internal:5037`) via `POST /api/v1/adb/config`, thread-local `_adb_socket_context` routing, dual-backend status reporting (`host_bridge` mDNS vs `local_adb` IP), always-active toggleable 30s ADB monitor (`Monitor 30s`), live test status readout, and Settings UI controls.

## [2.0.35] - 2026-12-10
- **Import Modal ADB Poll Race Condition Fix (`UploadModal.tsx`):** Gated ADB status polling on `activeCaptureJobId` state (populated once `POST /api/v1/adb/capture-bugreport/start` resolves) and stabilized `onUploadSuccess`/`onClose` refs so an initial `active: false` poll never clears `setInterval` prematurely.

## [2.0.34] - 2026-12-09
- **Startup Wireless ADB Auto-Reconnect (`adb_service.py`, `api_server.py`, `test_multi_device_advisor_adb.py`):** Added `adb_should_reconnect` persistence (`1` on `connect_device`, `0` on `disconnect_device` while preserving `adb_last_endpoint`), `auto_reconnect_last_device` / `start_background_auto_reconnect`, and non-blocking invocation inside FastAPI's `lifespan` startup hook.

## [2.0.33] - 2026-12-09
- **Interactive Advisor Separation & Fresh-Scope Guardrail (`agent_service.py`, `InteractiveInvestigationPanel.tsx`, `test_agent_service.py`):** Upgraded `_ADVISOR_PRESETS` (`investigate` now runs conversational triage without forcing `synthesize_report`; added `live_adb_probe` and `propose_experiment`), tagged `tool_result` trace entries with `focus_report_id` + `focus_scope`, enforced a one-time retry when `synthesize_report` is attempted with 0 fresh focus tools on multi-report devices, replaced the `"Run Agent"` strip with `Investigate` / `ADB Probe` / `Write Report`, renamed the composer button to `Write Report` / `Update Report`, and added contextual follow-up chips under the latest reply.
- **UID 1051 & ADB Sanitizer Fixes (`parser.py`, `test_parser.py`):** Mapped `1051` / `uid 1051` to `Network Daemon / netd (UID 1051)`, corrected `adb shell dumpsys deviceidle deep` to `force-idle deep`, and annotated `dumpsys batterystats --reset` with a caution comment.

## [2.0.32] - 2026-12-09
- **Import Modal Direct ADB Capture & Pipeline Progress (`UploadModal.tsx`, `App.tsx`, `adb_service.py`, `schemas.py`, `api_server.py`, `client.ts`, `types/api.ts`):** Added `auto_diagnose` and `phase` tracking (`capturing`, `pulling`, `unpacking`, `telemetry`, `history`, `ai_diagnose`, `saving`, `completed`) to `start_bugreport_capture_job` and `capture_bugreport_from_device`, and updated `UploadModal.tsx` to detect connected ADB devices, offer **Capture via ADB** vs **Upload ZIP / TXT**, and render the same unified progress bar and Import Pipeline checklist.

## [2.0.31] - 2026-12-06
- **Direct `bugreportz -p` + `adb pull` Progress Pipeline (`adb_service.py`, `test_multi_device_advisor_adb.py`):** Updated `capture_bugreport_from_device` to run `adb shell bugreportz -p` (parsing `PROGRESS:cur/max` for `0%-95%`) and `adb pull` (`95%-99%`) with remote `rm -f` cleanup and legacy `adb bugreport` fallback, fixing `adb 34.0.5-debian` silently hiding progress until completion.

## [2.0.30] - 2026-12-06
- **PTY-Backed ADB Bugreport Progress Streaming (`adb_service.py`, `InteractiveInvestigationPanel.tsx`, `test_multi_device_advisor_adb.py`):** Switched `_run_adb_bugreport_with_progress` from `subprocess.PIPE` (`read(256)`) to `pty.openpty()` + `select.select` + `os.read(master_fd, 4096)` with ANSI stripping so `adb bugreport` emits live `[XX%]` progress immediately without stdio buffering, and guarded frontend completion handling with `sawActiveCaptureJobRef`.

## [2.0.29] - 2026-12-06
- **Bugreports Volume Mapping & Local-TZ Naming (`docker-compose.yml`, `adb_service.py`):** Mounted `./bugreports:/app/bugreports` (`BATTERY_ORACLE_BUGREPORTS_DIR=/app/bugreports`) so `capture_bugreport_from_device` writes and preserves `<YYYYMMDDHHMM>_bugreport.zip` (using `device_timezone` via `ZoneInfo`) directly in the project `bugreports/` folder.
- **Live Streaming ADB Capture Job & Auto-Select (`adb_service.py`, `api_server.py`, `types/api.ts`, `client.ts`, `InteractiveInvestigationPanel.tsx`, `App.tsx`):** Added `_run_adb_bugreport_with_progress` (`subprocess.Popen` parsing `[XX%]`), `start_bugreport_capture_job` (`POST /api/v1/adb/capture-bugreport/start`), and `capture_job` status polling every 1.5s updating the Activity Log in place and awaiting `loadData()` before `setSelectedReportId(newReportId)`.

## [2.0.28] - 2026-12-06
- **TopConsumersChart Bar List & Pie Sizing (`TopConsumersChart.tsx`):** Replaced the Recharts `BarChart` SVG axis (which dropped alternating Y-axis ticks and truncated labels) with a full-width responsive horizontal bar list showing full component names, values, and percentages on every row, and removed the `max-h-[84px]` legend cap while expanding the `PieChart` container (`outerRadius="92%"`) and using `min-h-[340px]` on the card.
- **ADB Refresh Repeat Logging (`adb_service.py`, `test_multi_device_advisor_adb.py`):** Disabled consecutive deduplication when `log_status=True` in `get_adb_status` so every manual `Refresh` click logs a fresh entry.

## [2.0.27] - 2026-12-06
- **Elevated Advisor Overlay Drawers (`index.css`, `InteractiveInvestigationPanel.tsx`):** Added `.advisor-drawer-panel` styling with distinct elevated surface, 1.5px indigo accent border, and outer ring/shadow in both Dark and `html[data-theme="light"]` modes across `activePanel` drawers and the `showMoreMenu` popover.
- **ADB Panel Layout, Collapsible Setup & Input Masks (`InteractiveInvestigationPanel.tsx`, `adb_service.py`, `api_server.py`, `client.ts`):** Converted the ADB drawer to a fixed-height (`h-[440px] max-h-[60vh]`) flex column with pinned header + inline responsive device actions, collapsible `Pair / Connect` form (auto-collapsed on connect), `log_status=True` support on `GET /api/v1/adb/status` to record `"Connected:"` in Activity Log, and strict IPv4/port/6-digit-code input sanitizers (`sanitizeIpInput`, `sanitizePortInput`, `sanitizeCodeInput`).

## [2.0.26] - 2026-12-06
- **ADB Activity Log Layout (`InteractiveInvestigationPanel.tsx`):** Switched Activity Log rows to two-line terminal blocks with `overflow-x-hidden` and `break-words` so long commands never collapse into character columns or spawn horizontal scrollbars.
- **TopConsumersChart Proportions & Y-Axis Tooltips (`TopConsumersChart.tsx`):** Added custom SVG `renderYAxisTick` with `<title>` tooltips and single-line `width={165}` labels on `BarChart`, and replaced Recharts' internal `<Legend>` with a responsive `@container` side/bottom HTML legend so the `PieChart` renders at full proportional size (`outerRadius="88%"`) with hover tooltips on every slice/legend item.

## [2.0.25] - 2026-12-06
- **ADB Activity Log (`adb_service.py`, `api_server.py`, `api.ts`, `client.ts`, `InteractiveInvestigationPanel.tsx`):** Added an in-memory 40-entry `_ADB_ACTIVITY_LOG` ring buffer recording ADB commands and outcomes (excluding background `devices -l` / `get-state` pings), exposed `POST /api/v1/adb/logs/clear`, and rendered a terminal-style Activity Log console in the ADB drawer.
- **TopConsumersChart Layout Fixes (`TopConsumersChart.tsx`):** Tightened `BarChart` margins (`left: 4`) and widened `YAxis` (`width={155}`, 22-char formatter) to prevent premature ellipsis truncation, and shifted `PieChart` upward (`cy="40%"`, `innerRadius="40%"`, `outerRadius="66%"`) with compact legend styling so bottom legends never overlap the donut.

## [2.0.24] - 2026-12-06
- **Stats-Reset Fallback Chart (`telemetry_service.py`, `api.ts`, `TopConsumersChart.tsx`, `KpiGrid.tsx`, `ReportWorkspace.tsx`):** Added `components_metric` (`"mah"` | `"events"`) fallback in `build_telemetry_payload` ranking in-window Battery History `app_activity` events when post-charge stats resets wipe mAh tables, rendered with a `Stats Reset Fallback` badge and `events` units.
- **One-Shot Protected-App Guardrail (`telemetry_service.py`):** Injected `STRICT PROTECTED-APP & GMS SETTINGS RULE` into `run_single_diagnosis` alongside the Core Device Card.
- **ADB Panel Redesign (`InteractiveInvestigationPanel.tsx`):** Split Wireless Pair/Connect into a shared `localStorage`-persisted `adbHostIp`, `adbPairPort` + `adbPairCode`, and `adbConnectPort` with `IP:Port` paste splitting, added timestamped feedback on manual `Refresh`, and styled `Disconnect` visibly for wireless devices.

## [2.0.23] - 2026-12-06
- **ADB Ping Probe, Progress Indicators & Status Toasts (`adb_service.py`, `api_server.py`, `client.ts`, `InteractiveInvestigationPanel.tsx`):** Added `ping=True` (`adb -s <serial> get-state`) to `GET /api/v1/adb/status` to detect dropped wireless TCP sockets, added per-action spinners/status messages (`adbAction`) on ADB buttons, and added a 30s visibility-aware ping monitor with connected/restored/lost toasts.
- **Persistent Custom Time Window (`ReportWorkspace.tsx`):** Saved per-report `customStart`/`customEnd` bounds in `localStorage` (`battery_oracle_custom_window_<id>`).
- **Agent Tool-Dedup UI Cleanup (`agent_service.py`, `InteractiveInvestigationPanel.tsx`):** Tagged deduped trace entries with `"dedup": True` and filtered them out of `mapRawTraceToSteps`.

## [2.0.22] - 2026-12-06
- **Live/Wireless ADB Test & Bugreport Capture (`adb_service.py`, `schemas.py`, `api_server.py`, `client.ts`, `InteractiveInvestigationPanel.tsx`, `App.tsx`):** Added `test_device_connection` (`POST /api/v1/adb/test`) and `capture_bugreport_from_device` (`POST /api/v1/adb/capture-bugreport`) with auto-import + sidebar selection, fixed ADB toolbar/header status colors so disconnected state is neutral slate, and pre-filled host IP + Step 2 guidance after Wireless Pairing.
- **Device Profile Protected Apps Whitelist (`api_server.py`, `client.ts`, `AgentBrainPanel.tsx`):** Added `GET /api/v1/devices/{device_key}/known-packages` aggregating unique packages from device reports and profiles, and added a searchable Protected / Whitelisted Apps card in `AgentBrainPanel.tsx` managing pinned `monitoring_rule` entries.

## [2.0.21] - 2026-12-06
- **Night Drainers & Charging Filter (`parser.py`, `telemetry_service.py`, `TopConsumersChart.tsx`, `ReportWorkspace.tsx`):** Added missing system UIDs (`1019`, `1028`, `1036`, `1041`, `1047`, `1068`, `1070`, `1082`, `1086`) to `STANDARD_COMPONENTS`, restricted `extract_screen_off_chart_data` fallback to `(on battery, screen off/doze)` lines, and omitted trivial post-reset `<15 mAh` / `<5m` power tables in `build_telemetry_payload` with an explanatory UI empty state.
- **Full-Timeline Night Discharge Chart (`telemetry_service.py`, `ReportWorkspace.tsx`):** Returned full `history_data` timeline on `scope="night"` (while clamping KPIs/forensics to `[s_dt, e_dt]`) and enabled the Night shading band + toggle.
- **Radio Overlap & Post-Reset Prompt Fixes (`parser.py`, `telemetry_service.py`, `agent_service.py`):** Computed per-bucket `cell_off_and_wifi_on_pct` and `both_radios_off_pct` in `summarize_rollups_in_window`, fixed `_format_forensics_for_llm` to avoid false Wi-Fi-during-Airplane-Mode claims, omitted post-reset fragments from `get_filtered_telemetry_for_llm` and `build_executive_digest_for_agent`, and tightened `agent_service.py` rules to investigate (`compare_with_previous_reports` / `adb_inspect` / `ask_user` on >35% swings) before synthesizing.
- **Advisor Auto-Scroll, Human Report Labels & ADB Endpoint Persistence (`InteractiveInvestigationPanel.tsx`, `Sidebar.tsx`, `ReportWorkspace.tsx`, `adb_service.py`):** Replaced `scrollIntoView` with near-bottom-aware `scrollContainerRef` auto-scrolling, added `formatReportShortLabel` + `#ID` badges, and persisted `adb_last_endpoint` in settings.

## [2.0.20] - 2026-12-05
- **Stable Artifact Card Row 1 & Responsive Tooltips (`InteractiveInvestigationPanel.tsx`, `Header.tsx`, `KpiGrid.tsx`, `ReportWorkspace.tsx`, `ScopeSelector.tsx`, `DiagnosisCard.tsx`, `DischargeChart.tsx`, `TopConsumersChart.tsx`):** Enforced `flex-nowrap` on inline Canvas artifact card Row 1 with `min-w-0 truncate` on the model badge, a `@[330px]` clock icon fallback for timestamps, and `@[480px]` `Open in Canvas` expansion so the timestamp never wraps underneath. Added comprehensive `title` hover tooltips across all truncated, shortened, or icon-only responsive controls.

## [2.0.19] - 2026-12-05
- **Single-Line Composer Footer Hints (`InteractiveInvestigationPanel.tsx`):** Enforced `flex-nowrap` and responsive `@[280px]` / `@[440px]` compact labels on the Enter-mode toggle and `/compact` hint so the footer stays on one line at narrow panel widths.

## [2.0.18] - 2026-12-05
- **Artifact Card & Single-Row Bottom Toolbar (`InteractiveInvestigationPanel.tsx`):** Moved the model pill into Row 1 of inline Canvas report cards with full-width Row 2 title, and enforced a single-row `flex-nowrap` bottom composer toolbar using progressive `@container` disclosure (`@[310px]`..`@[840px]`) into the `More` menu so `Re-run` and `Send` stay aligned at all widths.

## [2.0.17] - 2026-12-05
- **Report & Artifact Management (`db.py`, `schemas.py`, `api_server.py`, `client.ts`, `Sidebar.tsx`, `EditReportModal.tsx`, `App.tsx`, `DiagnosisCard.tsx`, `ReportWorkspace.tsx`, `InteractiveInvestigationPanel.tsx`, `ReportCanvas.tsx`):** Added `PUT /api/v1/artifacts/{artifact_id}` (`update_report_artifact_title`), inline bugreport Edit (`Pencil`) button in `Sidebar.tsx`, and inline version title Rename + Delete controls in `DiagnosisCard.tsx`, the Artifacts Library drawer, and `ReportCanvas.tsx` (without altering read-only AI report content).

## [2.0.16] - 2026-12-05
- **Responsive Header & App Shell (`Header.tsx`, `App.tsx`):** Removed `overflow-hidden` on `<header>`, added responsive two-row tab wrapping below `xl`, added a compact-viewport sidebar drawer toggle (`< 1024px`) with backdrop + auto-collapse on select, capped desktop docked sidebar width to 25% of viewport, and auto-coerced `split` -> `stacked` Advisor layout below `1024px`.
- **Container-Query Workspace (`ReportWorkspace.tsx`, `KpiGrid.tsx`, `ScopeSelector.tsx`, `DischargeChart.tsx`, `TopConsumersChart.tsx`):** Migrated grids and headers to `@container` / `@[...px]` queries so KPI cards, Standby Forensics strip, scope pills, and charts adapt to their own resizable pane width.
- **Artifact Card & Bottom Toolbar (`InteractiveInvestigationPanel.tsx`):** Redesigned inline `Open in Canvas` artifact cards into a clean 3-row layout with non-wrapping model badges, added `@container` rules to the Advisor panel header and bottom toolbar (`flex-wrap`, `@[600px]`/`@[680px]`/`@[760px]` labels, `ml-auto` action cluster) to eliminate button overlap.

## [2.0.15] - 2026-12-05
- **Multi-Device Registry & Isolation (`db.py`, `agent_brain.py`, `agent_tools.py`, `api_server.py`, `Header.tsx`, `App.tsx`, `DeviceProfileView.tsx`):** Added `devices` table with startup backfill, `reports.device_key` / `device_profiles.device_key` / `agent_sessions.device_key`, global `<Select>` Device Selector in `Header.tsx`, per-device report/profile filtering, cross-device tool guard in `_resolve_target_report`, and `Shared` badge on Wi-Fi Router Environment.
- **Continuous Device Forensic Advisor (`agent_service.py`, `InteractiveInvestigationPanel.tsx`):** Shifted Advisor sessions to device-scoped persistence (`get_active_device_agent_session`, `archive_device_agent_sessions`), added dynamic `ACTIVE DEVICE FOCUS` injection, `switch_session_focus` with `focus_switch` dividers and auto-compaction on report switch, `inspect_saved_diagnoses(mode="one_shot")` cross-verification, Advisor-first prompting, quick-action starter chips, and `Start Fresh Thread` archiving.
- **Raw Bugreport Archive Forensics (`bugreport_archive.py`, `agent_tools.py`, `SettingsModal.tsx`):** Persisted uploaded `.zip`/`.txt` bugreports in `data/archives/` with configurable per-device retention (`raw_archive_retention_per_device`, default `10`) and added streaming `list_bugreport_services`, `inspect_bugreport_service`, and `search_bugreport` tools.
- **Stateful Cross-Day Experiments (`db.py`, `agent_tools.py`, `agent_service.py`, `InteractiveInvestigationPanel.tsx`):** Added `agent_experiments` table, `/api/v1/devices/{device_key}/experiments` & `/api/v1/experiments/{id}` endpoints, `manage_experiment` tool, SSE `experiment_update` events, and collapsible Experiments drawer.
- **Live & Wireless ADB (`adb_service.py`, `Dockerfile`, `docker-compose.yml`, `agent_tools.py`, `api_server.py`, `InteractiveInvestigationPanel.tsx`):** Installed `android-tools-adb` + `ANDROID_USER_HOME=/app/data/adb` in Docker, added Wireless Pair/Connect/Disconnect + 1-click live profile capture (`parser.parse_device_inventory`), `adb_inspect`, and `adb_execute` locked behind `always_require_approval` with GMS and pinned monitoring rule blocks.

## [2.0.14] - 2026-12-05
- **Explicit Latest Version Marker (`DiagnosisCard.tsx`, `ReportCanvas.tsx`):** Appended `· Latest` to the newest version option in both version dropdowns.
- **Full Discharge Curve on Custom Scope (`telemetry_service.py`, `ReportWorkspace.tsx`, `DischargeChart.tsx`, `tests/test_telemetry_service.py`):** Kept `timeline` full-session in `build_telemetry_payload(..., scope="custom")` while clamping KPIs/forensics to `[s_dt, e_dt]`, and rendered an emerald `Custom (HH:MM-HH:MM)` shaded `ReferenceArea` with toggle and tooltip marker.
- **Completeness Retry & Sanitizer (`agent_service.py`, `parser.py`):** Tightened `synthesize_report` retry threshold to `heading_count < 3` and normalized `dumpsys wifi multicalists` -> `dumpsys wifi` in `sanitize_ai_output`.

## [2.0.13] - 2026-12-05
- **Separated Summary Views & Inline Version Picker (`App.tsx`, `ReportWorkspace.tsx`, `DiagnosisCard.tsx`):** Passed `artifactRefreshNonce` and `artifacts` into `ReportWorkspace` / `DiagnosisCard`, added a `One-Shot | Agent` segmented switcher (defaulting strictly to `One-Shot` on load and scope/report switches), and added an inline `<Select>` version picker for browsing all versions in the active mode and scope.
- **Scope-Aware Agent Actions (`InteractiveInvestigationPanel.tsx`):** Added an inline `Run Agent (<Scope>)` banner when no `interactive` artifact exists for the active scope, and replaced the `Revise` button label with context-aware `Run (<Scope>)` / `Re-run Report`.
- **Leaked Multicast-Lock Remediation (`telemetry_service.py`, `tests/test_telemetry_service.py`):** Added `am force-stop` / LAN-discovery guidance in `_format_forensics_for_llm` when `wifi_multicast_pct >= 25` and active `locks_held` are present.

## [2.0.12] - 2026-12-05
- **Wi-Fi Multicast Lock & WLAN RX Forensics (`parser.py`, `telemetry_service.py`, `backfill_reports.py`, `ReportWorkspace.tsx`):** Extended `extract_batterystats_extras(..., uid_map=...)` to parse `Dump of WifiMulticastLockManager` (`locks_held`, `recent_acquisitions`) and `Wlan Wake Reasons` (`total_rx_data_wake`, `rx_broadcast`, `rx_multicast`, `rx_unicast`, `broadcast_multicast_pct`) in `DUMP OF SERVICE wifi`, surfacing them in `window_forensics`, LLM prompts, and Standby Forensics tooltips.
- **Universal Protected & Unknown Package ADB Guards (`agent_brain.py`, `parser.py`, `telemetry_service.py`, `agent_service.py`):** Added `agent_brain.get_protected_packages` and extended `sanitize_ai_output` to block `RUN_IN_BACKGROUND`/`RUN_ANY_IN_BACKGROUND`/`WAKE_LOCK`/`suspend`/`disable-user` on pinned `monitoring_rule` packages and skip commands targeting packages absent from the report's `uid_map`/`config_snapshot`.
- **Interactive Completeness Retry & De-Hardcoding (`agent_service.py`, `llm_manager.py`, `agent_brain.py`, `web_search.py`, `AgentBrainPanel.tsx`):** Added a 1-shot retry when `synthesize_report` emits a truncated single-section output, and removed all bugreport/device-specific examples and keyword workarounds across prompts, Brain deduplication, web search mappings, and UI placeholders.

## [2.0.11] - 2026-12-05
- **Stats Reset Warning Date (`parser.py`, `tests/test_parser.py`):** Formatted `stats_start_dt` as `Mon D, HH:MM` (e.g. `Dec 4, 13:40`) in `evaluate_stats_coverage` `ui_warning` so the Post-Charge Stats Reset banner displays both date and time.

## [2.0.10] - 2026-12-04
- **Compact Responsive Summary Header (`DiagnosisCard.tsx`):** Added `@container` query layout and collapsed the AI Diagnostic Summary header into a single non-wrapping row with responsive `@[480px]` / `@[520px]` / `@[640px]` / `@[740px]` labels.
- **Prompt & Memory Tightening (`llm_manager.py`, `agent_service.py`):** Reinforced skipping UI/ADB restrictions for already-restricted or absent apps in `single_diagnosis`, and required `synthesize_report` / `memory_updates` to cross-check `Radio & Multicast States` before recording user-claimed radio states.

## [2.0.9] - 2026-12-04
- **One-Shot Prompt & Sanitizer Hardening (`llm_manager.py`, `parser.py`):** Added a mandatory `Pinned Monitoring Rules Compliance` slot to `DEFAULT_PROMPTS["single_diagnosis"]`, discouraged `cmd package suspend` in favor of `RUN_IN_BACKGROUND ignore`, added cumulative-vs-window `mobile_radio` and router web-admin grounding guards, and added `cmd package unsuspended` -> `cmd package unsuspend` normalization in `sanitize_ai_output`.
- **Interactive Anchoring & Standby Calibration (`agent_service.py`):** Updated `_build_conversation_context` to anchor to the latest `interactive` artifact in scope before falling back to `one_shot`, and added `< 0.8` / `0.8-1.3` / `>= 1.5%/hr` standby rate calibration and `wifi_multicast_pct` comparison guidance in `_build_system_prompt`.

## [2.0.8] - 2026-12-04
- **Wi-Fi ON/Connected Rollups (`parser.py`, `telemetry_service.py`, `agent_tools.py`, `ReportWorkspace.tsx`):** Added `wifi_on_ms` (`+wifi`/`-wifi`) and `wifi_connected_ms` (`wifi_suppl=completed`/`disconnected`) to `extract_timeline_rollups` / `summarize_rollups_in_window`, surfaced `wifi_on_pct` and `wifi_connected_pct` in `window_forensics`, LLM forensics (explicitly flagging when Wi-Fi remains connected during `phone_state=off`), `compare_with_previous_reports`, and Standby Forensics tooltips.
- **Deterministic AppOps Guard (`parser.py`, `telemetry_service.py`, `agent_service.py`):** Extended `sanitize_ai_output(..., config_snapshot=...)` to block `com.google.android.gms` `RUN_IN_BACKGROUND`/`RUN_ANY_IN_BACKGROUND ignore` commands and skip commands for packages already restricted in `config_snapshot`.
- **Agent Premise Verification & Brain Deduplication (`agent_service.py`, `agent_brain.py`):** Added prompt rules to verify user premises against telemetry, emit `synthesize_report` when clarifications overturn the latest artifact's root cause, and avoid unverified router toggle claims; added word-overlap deduplication for unpinned `environment_fact` entries in `agent_brain.upsert_memory`.

## [2.0.7] - 2026-12-04
- **Radio & Multicast Forensics (`parser.py`, `telemetry_service.py`, `agent_tools.py`, `ReportWorkspace.tsx`):** Added `cellular_off_ms` (`phone_state=off` -> `cellular_off_pct`), `wifi_multicast_ms` (`+wifi_multicast`/`-wifi_multicast` -> `wifi_multicast_pct`), and `cell_high_tx_suppressed_count` to `extract_timeline_rollups` / `summarize_rollups_in_window`, surfaced them in `_build_window_forensics_dict`, `_format_forensics_for_llm`, `compare_with_previous_reports`, and the Standby Forensics UI strip.
- **One-Shot Brain Alignment & Prompt Guardrails (`telemetry_service.py`, `agent_service.py`, `llm_manager.py`, `parser.py`):** Injected `agent_brain.get_core_device_card` into `run_single_diagnosis`, forbade `RUN_ANY_IN_BACKGROUND ignore` on `com.google.android.gms`, added `>40%` swing `ask_user` enforcement, hardware IRQ glossary, and non-pinned `environment_fact` rules for one-time experiments, and fixed `\r ightarrow` / `ightarrow` arrow corruption in `clean_latex_math` and `sanitize_ai_output`.
- **Full-Height Report Canvas & Styled `Select` Everywhere (`ReportCanvas.tsx`, `InteractiveInvestigationPanel.tsx`, `AgentBrainPanel.tsx`, `SettingsModal.tsx`):** Made `ReportCanvas` fill `h-full` (`flex-1 min-h-0`), redesigned its header into a non-wrapping 2-row toolbar with full readable title, and replaced all 12 remaining native `<select>` elements across the frontend with `Select.tsx`.

## [2.0.6] - 2026-12-04
- **UI Hover & Tooltip Fixes:** Fixed `ScopeSelector.tsx` Night Sleep/Wake expander title disappearing on hover in Light Mode (`hover:text-slate-100` instead of `hover:text-white`), and updated the Context Occupancy tooltip in `InteractiveInvestigationPanel.tsx` with a zero-gap hover bridge and click-to-open action.

## [2.0.5] - 2026-12-03
- **Unified Date & Time Formatting:** Added `parseLocalTimestamp`, `formatLocalDateTime`, `formatLocalDate`, `formatLocalTime`, and `formatLocalDateRange` to `frontend/src/utils/datetime.ts`, and unified all date/time displays and tooltips across `Sidebar.tsx`, `ComparativeView.tsx`, `ScopeSelector.tsx`, `KpiGrid.tsx`, `AccountingView.tsx`, `MasterSynthesisView.tsx`, `InteractiveInvestigationPanel.tsx`, `AgentBrainPanel.tsx`, and `ReportWorkspace.tsx` (`Dec 3, 2026, 10:46` / `Dec 3, 22:00` / `24h` clock).

## [2.0.4] - 2026-12-03
- **Compact Report Header Card & Timestamp Formatting:** Redesigned `ReportWorkspace.tsx` report header card to reduce vertical height, scale down the report title (`text-base`), separate device model chip from build/capacity metadata, display user-friendly local capture timestamps (`formatBugreportTimestamp` in `datetime.ts`) and full import date+time (`formatDateTime` with `includeYear`), and replace the empty notes footer and bulky `Edit Details` button with compact top-right `+ Note` / pencil icon actions.

## [2.0.3] - 2026-12-03
- **Agent UI/UX & Docked Panels:** Slimmed `InteractiveInvestigationPanel.tsx` header to a single row with a compact clickable Context Occupancy ring pill + hover breakdown tooltip, moved action buttons (`Models`, `Artifacts`, `Tools`, `Brain`, `More...` overflow menu) into a compact bottom toolbar on the left of `Revise` and `Send` right beneath the composer, and docked all 5 expandable panels (`models`, `artifacts`, `tools`, `brain`, `context`) directly above the bottom bar so they are always visible regardless of conversation scroll position.
- **User-Friendly Stats Reset Banner:** Separated `warning_message` (concise user-facing post-charge reset copy) from `llm_warning_message` in `parser.py` (`evaluate_stats_coverage`) and `telemetry_service.py`, and updated the alert prefix in `ReportWorkspace.tsx`.

## [2.0.2] - 2026-12-03
- **Battery History Forensics & Stats-Reset Guard:** Added streaming 15-minute `Battery History` rollups in `parser.py` (`extract_timeline_rollups`, `summarize_rollups_in_window`) covering 100% of rows without truncation, computing CPU awake %, screen-off awake %, Wi-Fi kernel wakeups + quoted suspend aborts, cellular high-TX transitions, hardware `charge=` coulomb drops, per-app in-window activity, and `wakeupap=` periodic burst detection.
- **Stats Cycle, Kernel Wakelocks & Wakeup Attribution:** Added `extract_batterystats_extras` + `evaluate_stats_coverage` in `parser.py` to detect when `Statistics since last charge` reset after an audited window or under-accounts battery drop, extract `All kernel wake locks:`, `CPU wakeup stats` (`Wifi []` vs app-attributed ratio), and `Daily from ...` fallbacks.
- **Pipeline, Agent Tools & UI Surfacing:** Wired forensics and reset warnings into `telemetry_service.py`, `backfill_reports.py`, `schemas.py`, `agent_tools.py` (`compare_with_previous_reports`, `compare_package_history`, `query_timeline_window`), `agent_service.py`, and `ReportWorkspace.tsx` (Stats Reset warning banner + 4-tile Standby Forensics strip).

## [2.0.1] - 2026-12-03
- **3-Segment Version & Sync Rule:** Extended backend (`APP_VERSION` in `api_server.py`) and frontend (`frontend/package.json` injected via `__APP_VERSION__` in `vite.config.ts` and shown in `Header.tsx`) to `2.0.1`, and codified patch-increment on every completed implementation with a successful build in `.agents/rules/knowledge-base.md` and `AGENTS.md`.
- **UTC Storage + Configured Timezone Display:** Standardized backend timestamps in `db.py` (`utc_now_str`, `utc_now_iso`), `agent_service.py`, and `api_server.py` to UTC; added `frontend/src/utils/datetime.ts` and `TimezoneContext.tsx` so UI timestamps convert into the user's configured `device_timezone` (`Europe/Warsaw` default).
- **Agent UX Scroll:** Added one-shot scroll to `liveTurnRef` in `InteractiveInvestigationPanel.tsx` when sending a follow-up, saving an edited prompt, submitting Q&A answers, or starting an investigation, without forcing auto-scroll during streaming.
- **Unified Single-Report Agent, Brain Protection & Explanatory Titles:** Retired duplicate legacy `ChatWorkspace` on Single Report view in favor of one unified `InteractiveInvestigationPanel` per bugreport (with Focus Scope badge, `get_scope_telemetry`, `compare_package_history`, manual start by default + `auto_start_agent` setting, and unified Canvas/Artifacts Library). Added `monitoring_rule` Brain category with pinned summary protection and 5-report stale analytical decay, fixed mid-turn compaction + duplicate tool-call loops for `flash-lite`, added descriptive artifact titles (`<Scope> (<Rate>/hr, -<Drop>%) · <Focus>`), and fixed duplicate `v1` artifact seeding.
- **Historical Comparison & Cross-Report Tools:** Enriched `compare_with_previous_reports` in `agent_tools.py` with per-report charging status, top draining apps, top kernel wakeups, and automatic config diffs (Doze whitelist, Global/Secure settings, AppOps, Standby Buckets); added optional `report_id` targeting to `inspect_package_details`, `inspect_system_settings`, and `query_timeline_window`; and added historical causality verification rules in `agent_service.py`.
- **Agentic UX, Brain & Theme:** Emitted Autonomous Agent Brain updates as individual chronological steps in Agent Activity, added an expandable Agent Brain drawer beneath Context Occupancy with direct link to the Brain Manager, pinned the investigation close button (`X`) to the top-right corner, and added an app-wide Dark/Light theme switcher (`ThemeContext` + `Header` + `SettingsModal`).
- **Workspace & Performance:** Moved root bugreport archives into `bugreports/` (with profiles in `bugreports/profiles/`), cleaned up obsolete root scratch files, added `--only-missing` and progress logging to `backfill_reports.py`, and optimized `parser.py` (`extract_battery_history` + `replace_uids_safely`) for ~20x faster bugreport parsing and backfill (~3.3s/report vs ~69s/report).
- **CI / Governance:** Optimized GitHub Actions storage, triggers, and local-first rules (`3e57632`, PR #3).
- **Knowledge Base:** Initialized `docs/kb/` (`INDEX.md`, `FEATURES.md`, `BACKLOG.md`, `DECISIONS.md`, `CHANGELOG.md`), root `RELEASE_NOTES.md`, and `.agents/rules/knowledge-base.md`.

## [2.0.0] - 2026-11-28
- **Architecture / Migration (PR #2, `e76ea51`):** Migrated from Streamlit to FastAPI (`api_server.py`, `schemas.py`, `telemetry_service.py`) + React 19 TypeScript SPA (`frontend/`), retiring Streamlit 1.0 to `legacy/` (`ADR-001`, `ADR-002`).
- **Deployment:** Added multi-stage `Dockerfile`, `docker-compose.yml`, `docker-compose.synology.yml` (`ghcr.io/januszhatala/batteryoracle:latest`), and port `8088` default (`ADR-003`).
- **UI / Chat / Reports:** Built 5-mode workspace (`single`, `compare`, `profile`, `master`, `accounting`), 3-state chat (`split`, `stacked`, `floating`), resizable/hover-peek sidebar, upload name editing, and `MarkdownView.tsx` + `CodeBlock.tsx` (`ADR-005`).
- **AI / Telemetry / Routers:** Added live model access probing (`/api/v1/models/fetch-live`), custom `Select.tsx`, grounded scoped timeline diagnostics (`ADR-004`), defensive ADB prompt enforcement, and Wi-Fi router fast roaming / power controls.
- **Fixes:** Fixed `DeviceProfileView.tsx` conditional hook error, export endpoint, chart tooltip dark-theme legibility, responsive header/chat overlap, and `AccountingView.tsx` sorting by latest timestamp.

## [1.0.0] - 2026-10-07
- **Baseline (`48d1590` .. `8fc425b`, PR #1):** Initial Streamlit implementation (`legacy/app.py`) with `parser.py`, `db.py`, `llm_manager.py`, `web_search.py`, multi-scope diagnostics, Night Standby Bedtime/Wake-up pickers, Wi-Fi router profiling, device profile audits, Master Synthesis, token ledger, custom LLM model IDs, `run.sh`/`run.command`/`run.bat` launchers, `pytest` suite, and CI/git governance rules (`ADR-006`).
