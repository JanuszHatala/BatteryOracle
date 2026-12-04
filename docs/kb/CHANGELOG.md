# Engineering Changelog

For plain-language user release notes, see [RELEASE_NOTES.md](../../RELEASE_NOTES.md).

## [Unreleased]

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
