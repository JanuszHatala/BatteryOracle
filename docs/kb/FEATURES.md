# Implemented Features

## 1. Bugreport Ingestion & Telemetry Parsing
- **What it does:** Accepts Android bugreport `.zip` archives or `.txt` dumps, extracts protected system UID mappings, exact 1x `Estimated Power Use` (`global_hardware`, `screen_off_hardware`, per-app `fg`/`bg`/`fgs`/`cached` breakdowns), `Partial Wakelocks`, `All wakeup reasons`, point-in-time device configuration (`appops`, `deviceidle`, `usagestats` standby buckets, `settings`, `netpolicy`), compact `Battery History` timeline events, and charging-aware KPIs.
- **Key files:** [`telemetry_service.py`](../../telemetry_service.py), [`parser.py`](../../parser.py), [`backfill_reports.py`](../../backfill_reports.py), [`api_server.py`](../../api_server.py), [`frontend/src/components/reports/UploadModal.tsx`](../../frontend/src/components/reports/UploadModal.tsx)
- **Behavior / Edge cases:**
  - Supports standard upload (`/api/v1/reports/upload`), streaming progress upload (`/api/v1/reports/upload-stream`), and idempotent local archive backfill (`POST /api/v1/reports/backfill` / `backfill_reports.py`).
  - System shared UIDs (`0`, `1000`, `1001`, etc.) are protected from being overwritten by shared packages like `com.android.location.fused`.
  - Streaming 15-minute `Battery History` rollups (`extract_timeline_rollups`, `summarize_rollups_in_window`) cover 100% of rows without tail-truncation (`+running` is excluded from `compact_timeline_events`), computing CPU awake %, Wi-Fi kernel wakeups & suspend aborts, cellular high-TX transitions, coulomb `charge=` drops, in-window app activity, and `wakeupap=` periodic bursts.
  - `extract_batterystats_extras` and `evaluate_stats_coverage` detect post-window `Statistics since last charge` resets / mAh accounting gaps, extract `All kernel wake locks:`, and compute `CPU wakeup stats` (`Wifi []` unattributed vs app-attributed ratio).
  - Bugreport-native `config_snapshot` is primary ground truth for AppOps/Doze/Settings; manual Device Profiles serve as fallback with staleness warning when >7 days apart.
  - Deduplicates/identifies files by SHA-256 hash (`file_hash` in `reports`); empty files or zip archives without `.txt` dumps fail cleanly instead of crashing.

## 2. Multi-Scope Telemetry Workspace & Charts
- **What it does:** Displays interactive discharge curves, top consumer bar charts, KPI cards (`rate_per_hr`, `drop_pct`, `duration_hrs`, status), and scoped telemetry views across four analysis scopes.
- **Key files:** [`frontend/src/components/workspace/ReportWorkspace.tsx`](../../frontend/src/components/workspace/ReportWorkspace.tsx), [`ScopeSelector.tsx`](../../frontend/src/components/workspace/ScopeSelector.tsx), [`DischargeChart.tsx`](../../frontend/src/components/workspace/DischargeChart.tsx), [`TopConsumersChart.tsx`](../../frontend/src/components/workspace/TopConsumersChart.tsx), [`KpiGrid.tsx`](../../frontend/src/components/workspace/KpiGrid.tsx), [`EditReportModal.tsx`](../../frontend/src/components/workspace/EditReportModal.tsx)
- **Behavior / Edge cases:**
  - Four scopes: Full Timeline (`all`), Night Standby (with Bedtime/Wake-up pickers and chart night-window shading), Screen-Off Only, and Custom Time Window clamped to recorded session bounds.
  - Report sidebar (`Sidebar.tsx`) supports resizing (`220px-600px`), collapsing, hover-peek drawer, and persisting layout width/collapsed state to `localStorage` and DB settings.

## 3. Scoped AI Diagnostics & Markdown Presentation
- **What it does:** Generates and caches independent AI diagnostic reports per analysis scope with reasoning traces, explicit bugreport generation timestamps, and Markdown export.
- **Key files:** [`llm_manager.py`](../../llm_manager.py), [`api_server.py`](../../api_server.py), [`frontend/src/components/workspace/DiagnosisCard.tsx`](../../frontend/src/components/workspace/DiagnosisCard.tsx), [`frontend/src/components/ui/MarkdownView.tsx`](../../frontend/src/components/ui/MarkdownView.tsx), [`frontend/src/components/ui/CodeBlock.tsx`](../../frontend/src/components/ui/CodeBlock.tsx)
- **Behavior / Edge cases:**
  - Scoped diagnoses ground claims in verified timeline activity within the selected window (`aggregate_timeline_events_in_window`, `format_timeline_activity_for_llm`).
  - Prompts forbid bare UID codes and generic app placeholders, and require cross-referencing active device profile settings and active Wi-Fi router specs.
  - `MarkdownView` renders GFM tables in scrollable containers and turns fenced/inline commands into one-click copyable blocks/chips while `/export-md` preserves raw Markdown.

## 4. 3-State Hierarchical AI Chat & Thread Branching
- **What it does:** Provides multi-thread AI consultation anchored to the active report, scope telemetry, device profile, and Wi-Fi router context, with thread rename, clear, delete, fork, message collapse/delete, and `.md` export.
- **Key files:** [`frontend/src/components/chat/ChatWorkspace.tsx`](../../frontend/src/components/chat/ChatWorkspace.tsx), [`FloatingWindow.tsx`](../../frontend/src/components/chat/FloatingWindow.tsx), [`ThreadManager.tsx`](../../frontend/src/components/chat/ThreadManager.tsx), [`ChatInput.tsx`](../../frontend/src/components/chat/ChatInput.tsx), [`ChatMessageCard.tsx`](../../frontend/src/components/chat/ChatMessageCard.tsx)
- **Behavior / Edge cases:**
  - Three active layouts (`split`, `stacked`, `floating`) plus `hidden`, persisted in `localStorage`.
  - Floating mode supports drag/resize with geometry persisted in `localStorage`.

## 5. Comparative Regression Analysis & Master Synthesis
- **What it does:** Compares multiple selected battery reports side by side (`compare` tab) and synthesizes a longitudinal retrospective across sessions (`master` tab).
- **Key files:** [`frontend/src/components/reports/ComparativeView.tsx`](../../frontend/src/components/reports/ComparativeView.tsx), [`frontend/src/components/synthesis/MasterSynthesisView.tsx`](../../frontend/src/components/synthesis/MasterSynthesisView.tsx), [`api_server.py`](../../api_server.py)
- **Behavior / Edge cases:**
  - Comparative analyses are cached by `report_ids_key` in `combined_analyses` and support `.md` export.
  - Master Synthesis persists generated synthesis text and reasoning trace and supports consultation threads.

## 6. Device Profile Audit & Wi-Fi Router Environment Profiling
- **What it does:** Parses Android `getprop`, `batterystats --checkin`, and `settings list system/global/secure` dumps to audit power hardening, compare profiles, and cross-check drain against configured Wi-Fi router profiles.
- **Key files:** [`frontend/src/components/profiles/DeviceProfileView.tsx`](../../frontend/src/components/profiles/DeviceProfileView.tsx), [`parser.py`](../../parser.py), [`api_server.py`](../../api_server.py), [`db.py`](../../db.py)
- **Behavior / Edge cases:**
  - Supports multiple saved profiles with one active profile (`set-active`), single-profile AI audit, and two-profile AI diff audit (`/api/v1/device-profiles/compare/audit`).
  - Wi-Fi routers support AI specification discovery (`/api/v1/wifi-routers/discover` with 503 retry diagnostics), location tags, active toggles, and fast roaming / transmit power controls injected into LLM context.

## 7. LLM Provider Studio, Live Probing & Token/Cost Accounting
- **What it does:** Configures LLM providers (`OpenRouter`, `Google Gemini`, `OpenAI`, `Anthropic`, `Groq`, `Ollama / Local`, `LM Studio`, `Custom (LiteLLM)`), custom model IDs, live model availability probing, editable prompt templates, and token/USD accounting.
- **Key files:** [`frontend/src/components/settings/SettingsModal.tsx`](../../frontend/src/components/settings/SettingsModal.tsx), [`frontend/src/components/ui/Select.tsx`](../../frontend/src/components/ui/Select.tsx), [`frontend/src/components/accounting/AccountingView.tsx`](../../frontend/src/components/accounting/AccountingView.tsx), [`llm_manager.py`](../../llm_manager.py), [`db.py`](../../db.py)
- **Behavior / Edge cases:**
  - `/api/v1/models/fetch-live` probes live provider access; `Select.tsx` renders searchable, auto-sized dropdown popovers.
  - Every `call_llm_tracked` call logs prompt, completion, cached, total tokens, and estimated USD cost to `token_ledger`.
  - Accounting breakdown and activity-over-time tables sort by latest report/activity timestamp first.

## 8. Packaging, Launchers & Legacy Archive
- **What it does:** Packages the FastAPI backend and compiled React SPA in a single multi-stage Docker container (`linux/amd64`, `linux/arm64`) and provides local launcher scripts.
- **Key files:** [`Dockerfile`](../../Dockerfile), [`docker-compose.yml`](../../docker-compose.yml), [`docker-compose.synology.yml`](../../docker-compose.synology.yml), [`run.sh`](../../run.sh), [`run.command`](../../run.command), [`run.bat`](../../run.bat), [`legacy/`](../../legacy/)
- **Behavior / Edge cases:**
  - Exposes port `8088` with healthcheck on `/api/v1/health` and SQLite persistence at `/app/data/battery_oracle.db`.
  - `.github/workflows/docker-publish.yml` publishes images to `ghcr.io/januszhatala/batteryoracle` on `main` pushes and `v*.*.*` tags.

## 9. Interactive Agentic Investigation, Report Canvas & Two-Tier Agent Brain
- **What it does:** Adds an adaptive multi-round Interactive Investigation workflow inside `DiagnosisCard` alongside One-Shot Diagnosis, powered by temporal awareness, progressive-disclosure telemetry, a configurable DB/Web tool registry (including `inspect_saved_diagnoses`) with 3-level autonomy (`supervised` / `balanced` / `full_auto`), live context occupancy tracking (`/compact`, `/summarize`, auto-compaction), 3-role multi-provider routing (`Primary`, `Agent`, `Compactor`), a full-pane **Report Canvas** with versioned `report_artifacts` (`v1`, `v2`, ...), a top-bar **Artifacts Library**, continuous post-report conversation (`reply_user` + `Revise Report`), and a self-optimizing two-tier Agent Brain that detects Android OS setting reverts across bugreports.
- **Key files:** [`agent_service.py`](../../agent_service.py), [`agent_tools.py`](../../agent_tools.py), [`agent_brain.py`](../../agent_brain.py), [`web_search.py`](../../web_search.py), [`frontend/src/components/workspace/InteractiveInvestigationPanel.tsx`](../../frontend/src/components/workspace/InteractiveInvestigationPanel.tsx), [`frontend/src/components/workspace/ReportCanvas.tsx`](../../frontend/src/components/workspace/ReportCanvas.tsx), [`frontend/src/components/profiles/AgentBrainPanel.tsx`](../../frontend/src/components/profiles/AgentBrainPanel.tsx)
- **Behavior / Edge cases:**
  - Tier-1 Core Device Card is capped at `<= 450` estimated tokens; Tier-2 `agent_memory` is queried lazily via `search_brain` and auto-compacts when active rows exceed 40.
  - Both One-Shot and Interactive reports create sequential versioned rows in `report_artifacts` per `(report_id, scope)` (auto-seeding legacy `analyses_json` as `v1`), synced with `reports.analyses_json[scope]`.
  - Report Canvas supports version switching, Copy Markdown, Share deep-links (`?report=...&scope=...&artifact=...`), Print/PDF, `.md`/`.html`/`.json` export, and version deletion.
  - Post-report chat stays anchored to the latest report version (`vN`) via `reply_user` until the user requests or the agent initiates a new report revision (`vN+1`).
  - Adaptive inquiry tracks `open_hypotheses` across turns and dynamically chooses 0, 1, or multiple questions based on evidence gaps.
  - Per-session **Models** drawer allows overriding the global Agent Reasoning and Compactor/Summarizer models per report, and **Retry / Resume Step** recovers from upstream 429/503 errors without losing gathered tool context; per-step and per-message model attribution is persisted in `trace`, `messages`, and `token_ledger`.

## 10. Multi-Device Isolation, Continuous Device Advisor, Raw Archive Forensics, Experiments & Live ADB
- **What it does:** Isolates reports, Agent Brain memory, cross-day Experiments, raw bugreport archive quotas, and continuous Forensic Advisor threads per auto-detected Android `device_key` while keeping Wi-Fi Router profiles shared across all devices. Adds streaming raw `dumpsys` inspection (`list_bugreport_services`, `inspect_bugreport_service`, `search_bugreport`), One-Shot cross-verification (`inspect_saved_diagnoses`), stateful cross-day Experiments (`agent_experiments`, `manage_experiment`), and container-ready Wireless/USB ADB (`adb_service.py`, `adb_inspect`, `adb_execute`).
- **Key files:** [`bugreport_archive.py`](../../bugreport_archive.py), [`adb_service.py`](../../adb_service.py), [`agent_service.py`](../../agent_service.py), [`agent_tools.py`](../../agent_tools.py), [`db.py`](../../db.py), [`frontend/src/App.tsx`](../../frontend/src/App.tsx), [`frontend/src/components/layout/Header.tsx`](../../frontend/src/components/layout/Header.tsx), [`frontend/src/components/workspace/InteractiveInvestigationPanel.tsx`](../../frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)
- **Behavior / Edge cases:**
  - `devices` table is auto-populated and backfilled on startup from `reports.device_info` (`device_key`), with a global `<Select>` Device Selector in `Header.tsx`.
  - Raw bugreports are persisted in `data/archives/` with configurable per-device retention (`raw_archive_retention_per_device`, default `10`), pruning oldest raw archives while keeping all parsed SQLite telemetry intact.
  - Switching focus (`switch_session_focus`) inserts a `focus_switch` divider and auto-compacts stale prior-report tool outputs; cross-device tool access is blocked in `_resolve_target_report`.
  - `adb_execute` strictly requires explicit per-command approval (`always_require_approval: True`, cannot be bypassed even under `full_auto`), forbids shell metacharacters, and blocks `com.google.android.gms` or pinned `[monitoring_rule]` restrictions.

## 11. Deterministic Forensic Opportunity Engine & Global Device Advisor
- **What it does:** Cross-joins parsed app energy, partial wakelocks, active Wi-Fi multicast locks, and 15-minute wakeup bursts against point-in-time `config_snapshot` (AppOps, Doze whitelist, standby buckets) and pinned Brain rules before LLM inference, and provides a holistic per-report **Audit Report** -> **Save Dossier** workflow across daytime idle and overnight standby.
- **Key files:** [`forensic_engine.py`](../../forensic_engine.py), [`telemetry_service.py`](../../telemetry_service.py), [`agent_service.py`](../../agent_service.py), [`llm_manager.py`](../../llm_manager.py), [`frontend/src/components/workspace/InteractiveInvestigationPanel.tsx`](../../frontend/src/components/workspace/InteractiveInvestigationPanel.tsx), [`frontend/src/components/workspace/DiagnosisCard.tsx`](../../frontend/src/components/workspace/DiagnosisCard.tsx)
- **Behavior / Edge cases:**
  - `build_actionable_opportunity_ledger` classifies candidates into `ACTIONABLE_ADB`, `ACTIONABLE_SETTINGS_ONLY`, `ALREADY_RESTRICTED`, `PINNED_PROTECTED`, and `FOREGROUND_ONLY`, emits temporal burst segmentation (`segment_temporal_bursts`), diminishing-returns LAN broadcast verdicts (`LOW_YIELD`), and physical standby floor estimates (`NEAR_PHYSICAL_FLOOR`).
  - `build_executive_digest_for_agent` injects a companion Night/24h snapshot alongside the Opportunity Ledger so the Global Device Advisor evaluates both daytime idle and overnight standby in one pass.

## 12. Cloudflare Access Authentication, Fail-Closed LAN Bypass & Phase 1 RBAC
- **What it does:** Verifies RS256 Cloudflare Access JWTs (`Cf-Access-Jwt-Assertion` header or `CF_Authorization` cookie) against Cloudflare JWKS (`aud`, `iss`, `exp`, optional email allowlist), supports fail-closed direct LAN bypass, enforces `admin` vs `user` RBAC on Settings and ADB endpoints, and surfaces identity/role/logout controls in the UI header.
- **Key files:** [`auth.py`](../../auth.py), [`api_server.py`](../../api_server.py), [`schemas.py`](../../schemas.py), [`frontend/src/api/client.ts`](../../frontend/src/api/client.ts), [`frontend/src/App.tsx`](../../frontend/src/App.tsx), [`frontend/src/components/layout/Header.tsx`](../../frontend/src/components/layout/Header.tsx), [`docker-compose.synology.yml`](../../docker-compose.synology.yml), [`docs/SYNOLOGY_CLOUDFLARE_MIGRATION.md`](../../docs/SYNOLOGY_CLOUDFLARE_MIGRATION.md)
- **Behavior / Edge cases:**
  - Disabled by default (`CF_ACCESS_ENABLED=false`) for backward compatibility in local development and existing tests.
  - `/api/v1/health` and `OPTIONS` preflights are always exempt for Docker/Watchtower healthchecks and CORS.
  - LAN bypass requires `CF_ACCESS_BYPASS_LAN=true`, non-empty `CF_ACCESS_BYPASS_CIDRS`, absence of `Cf-Ray` / `Cf-Connecting-IP` / `Cf-Access-Jwt-Assertion`, non-public `Host`, and client IP membership in `CF_ACCESS_BYPASS_CIDRS`.
  - Non-admin users (`role="user"`) receive `403` on `/api/v1/settings*` and `/api/v1/adb/*` and do not see the Settings button in `Header.tsx`.
