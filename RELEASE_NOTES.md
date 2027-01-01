# Battery Oracle Release Notes

User-facing summary of each published Battery Oracle version. For technical engineering changes, see [docs/kb/CHANGELOG.md](docs/kb/CHANGELOG.md).

---

## Version 2.0.70 - 2027-01-01

### UI & UX Improvements
- **Sticky Bugreport Context Dividers ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - The `Day XX (#ID)` divider lines in the Agent chat now stick to the top of the scroll area as you read through a report's conversation and smoothly hand off to the next or previous bugreport divider as you scroll between contexts (with a subtle frosted backdrop in both light and dark modes).

## Version 2.0.69 - 2027-01-01

### Bug Fixes & Improvements
- **Responsive Discharge Chart Zoom Controls ([DischargeChart.tsx](frontend/src/components/workspace/DischargeChart.tsx)):**
  - Zoom, pan, and reset icons now wrap cleanly inside narrow chart panels instead of getting clipped off the right edge.
- **Smarter Advisor Observer Dismissal ([forensic_engine.py](forensic_engine.py), [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Clicking any Observer hint chip or action button immediately dismisses that card so it never stays stuck asking for the same action, and One-Shot vs. Brain conflict banners automatically clear once an interactive Dossier reconciles the report.
- **Better Timeline Analysis & Guardrails ([agent_tools.py](agent_tools.py), [agent_service.py](agent_service.py), [agent_brain.py](agent_brain.py), [llm_manager.py](llm_manager.py)):**
  - `query_timeline_window` now summarizes the top active packages across the entire window instead of only the first few events, prevents repeated loop calls that only vary `limit`, and clarifies that `#TikTokWorker#` inside `com.google.*` packages is Google's internal WorkManager library rather than the TikTok app.
  - Stopped saving meta-status `dossier_saved`/`report_saved` entries into Agent Brain memory.
  - Strengthened One-Shot Section 3 safety rules to forbid changing Google Play Services Location permissions to "Ask every time" and to keep pinned apps untouched under `BASELINE_OPTIMAL_STOP`.

## Version 2.0.68 - 2027-01-01

### Bug Fixes
- **New Year's Eve Date Rollover Fix ([parser.py](parser.py), [telemetry_service.py](telemetry_service.py), [backfill_reports.py](backfill_reports.py)):**
  - Fixed a year-boundary bug where bugreports captured on January 1 stamped December 31 Battery History lines with the new year (`2027-12-31` instead of `2026-12-31`), inverting the timeline into an 8,760-hour window, skewing awake/wakeup rates, and pushing auto-detected Night bounds to `Dec 30-31, 2027`.
  - All three Battery History extractors (`history`, `events`, and `rollups`) now resolve the true starting year backward from the capture timestamp and roll forward across `Dec -> Jan` boundaries cleanly.

## Version 2.0.67 - 2026-12-30

### New Features
- **Proactive Advisor Observer ([forensic_engine.py](forensic_engine.py), [api_server.py](api_server.py), [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Added a fast, zero-LLM-cost Observer strip above the Agent composer that watches new bugreports, One-Shots, and Brain rules and surfaces compact cards only when something meaningful needs attention: unexplained overnight swings (`>= 30%`, with 1-click context chips like *Force-stopped apps* or *Toggled Wireless ADB*), daytime-only multicast locks that cleared overnight, One-Shot suggestions that conflict with pinned apps, or open experiments ready to score.
- **Context-First Interactive Audits ([agent_service.py](agent_service.py), [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - On unaudited reports, you can now type what you changed (apps stopped, settings, test notes) directly in the composer and click **Audit** to pass your context into Turn 1.
  - When you run a 1-click **Audit Report** on an unexplained `>= 30%` overnight swing without prior context, the Agent now pauses after running its tools and asks one crisp clarifying question before finalizing the brief. On quiet, stable days (or once you provide context), it skips questioning and goes straight to the findings.

### Improvements & Fixes
- **Self-ADB & Empty Multicast Lock Precision ([parser.py](parser.py), [telemetry_service.py](telemetry_service.py), [llm_manager.py](llm_manager.py)):**
  - Recognizes Battery Oracle's own LAN Wireless ADB capture sessions (`dst_port >= 30000`) so reports stop misdiagnosing them as NAS SMB/SSDP/media traffic.
  - Prevents guessing a multicast lock holder when `wifi_multicast_locks_held` is empty at capture time.
  - Strengthened One-Shot Section 3 guardrails so pinned `[monitoring_rule]` apps are never flagged for Location permission or polling downgrades.

## Version 2.0.66 - 2026-12-28

### Improvements & Fixes
- **Clearer Multicast Storm vs. Unicast Wake Attribution ([telemetry_service.py](telemetry_service.py)):**
  - When a Wi-Fi multicast lock is actively held (`>= 50%` of the window) alongside a high since-boot broadcast/multicast wake share (`>= 70%`) and sustained Wi-Fi wake rate (`>= 200/hr`), recent pre-capture unicast wake deltas (for example, from Wireless ADB testing right before capture) are now explicitly labeled as capture-time context instead of overshadowing the sustained overnight broadcast/multicast storm.
- **Sharper Regression Framing & Cleaner Report Formatting ([agent_service.py](agent_service.py), [llm_manager.py](llm_manager.py)):**
  - Interactive Dossiers now report both Full-Timeline and Companion Night drain rates in the Executive Summary and clearly call out elevated standby regressions (`>= 1.5%/hr` or `>= 1.5x` baseline) instead of softening them.
  - One-Shot reports no longer append raw `u0aXXX` UID tokens next to known package names and avoid padding Section 3 with generic `"Verify <Router> Wi-Fi Environment"` filler items.

## Version 2.0.65 - 2026-12-28

### Improvements & Fixes
- **Multi-Homed mDNS Interface Fix & Bridge-Mode Diagnostic ([adb_service.py](adb_service.py)):**
  - Bound `zeroconf` mDNS discovery to `InterfaceChoice.All` (with a safe fallback) and raised `get_service_info` timeout to `1500ms` so discovery works reliably on multi-homed hosts like Synology NAS (multiple bridges/LAN/VLAN interfaces) and macOS.
  - Added a Docker bridge-mode diagnostic hint when a **Scan LAN** returns no services and the container only sees `172.16-31.x.x` addresses instead of host LAN interfaces.

## Version 2.0.64 - 2026-12-28

### Improvements & Fixes
- **Zero-Touch LAN mDNS Wireless ADB Auto-Discovery ([adb_service.py](adb_service.py), [api_server.py](api_server.py), [schemas.py](schemas.py), [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx), [docker-compose.synology.yml](docker-compose.synology.yml)):**
  - Added pure-Python `zeroconf` mDNS discovery for Android `_adb-tls-connect._tcp` and `_adb-tls-pairing._tcp` services (merged with native `adb mdns services` when available) so Wireless ADB survives DHCP IP changes and randomized Android debugging ports.
  - Updated startup auto-reconnect and the background ADB monitor to discover and reconnect over LAN mDNS automatically (respecting manual Disconnect and cooldown-throttled to avoid log noise).
  - Added `POST /api/v1/adb/discover` and a **Scan LAN** button in the Live & Wireless ADB panel that auto-connects or pre-fills discovered connect/pairing endpoints.
  - Updated `docker-compose.synology.yml` to use `network_mode: host` so Synology NAS deployments receive LAN mDNS broadcasts directly while continuing to serve port `8088` on the NAS LAN IP.

## Version 2.0.63 - 2026-12-23

### Performance & Infrastructure
- **Fast Bugreport Loading ([parser.py](parser.py), [api_server.py](api_server.py), [db.py](db.py)):**
  - Pre-compiled static regexes in `sanitize_ai_output` and added a fast substring guard so dynamic UID regexes run only for UIDs actually present in the text, cutting `GET /api/v1/reports/{id}` formatting latency from ~2.5s to tens of milliseconds (especially noticeable on NAS CPUs).
  - Extracted `uid_map` once per report in `_format_report_detail` instead of re-parsing `summary_text` for every analysis scope.
  - Added SSE-safe GZip compression middleware for JSON and static assets (bypassing streaming endpoints).
  - Enabled SQLite WAL mode, `synchronous=NORMAL`, `busy_timeout=5000`, and `temp_store=MEMORY` for faster concurrent reads on Synology storage.
- **Synology Migration Guide ([docs/SYNOLOGY_CLOUDFLARE_MIGRATION.md](docs/SYNOLOGY_CLOUDFLARE_MIGRATION.md)):**
  - Updated with ZIP upload workflow, CLI `docker compose up -d` option, and `192.168.2.0/24` CIDR guidance.

## Version 2.0.62 - 2026-12-23

### Improvements & Fixes
- **Cloudflare Access JWT Auth & Fail-Closed LAN Bypass ([auth.py](auth.py), [api_server.py](api_server.py), [Header.tsx](frontend/src/components/layout/Header.tsx)):**
  - Added cryptographic RS256 Cloudflare Access JWT verification (`Cf-Access-Jwt-Assertion` / `CF_Authorization`) against Cloudflare JWKS with optional email allowlist and Phase 1 RBAC (`admin` vs `user`, protecting `/api/v1/settings*` and `/api/v1/adb/*` as admin-only).
  - Implemented strict fail-closed LAN bypass: direct requests inside `CF_ACCESS_BYPASS_CIDRS` bypass auth only when no Cloudflare proxy headers (`Cf-Ray`, `Cf-Connecting-IP`, `Cf-Access-Jwt-Assertion`) and no public hostnames are present; `/api/v1/health` remains open for container healthchecks.
  - Added `/api/v1/auth/me`, `credentials: 'same-origin'` across all API/SSE calls, a compact header identity pill with role badge + Sign Out link (`/cdn-cgi/access/logout`), and a subtle `LAN` badge on direct LAN sessions.
- **Synology NAS, Watchtower & GHCR Storage Cleanup ([docker-compose.synology.yml](docker-compose.synology.yml), [docs/SYNOLOGY_CLOUDFLARE_MIGRATION.md](docs/SYNOLOGY_CLOUDFLARE_MIGRATION.md), [.github/workflows/cleanup-storage.yml](.github/workflows/cleanup-storage.yml)):**
  - Updated Synology Compose template with `com.centurylinklabs.watchtower.enable=true`, `.env` loading, persistent `./data`, `./data/adb`, and `./bugreports` mounts, and `ADB_CONNECTION_MODE=local`.
  - Added a complete step-by-step Synology + Cloudflare Tunnel/Access + Watchtower migration runbook.
  - Extended daily GitHub storage cleanup to prune old untagged GHCR package versions (keeping the newest 5).

## Version 2.0.61 - 2026-12-17

### Improvements & Fixes
- **Overnight Historical Focus & Cleaner Advisor Sign-Off ([agent_service.py](agent_service.py)):**
  - Automatically directs historical/causality follow-ups about overnight, sleep, or standby drain to inspect `scope='night'` comparisons (even when asked from the `Full Timeline` view) so daytime bursts never mask overnight inflection points.
  - Restricted **Save Dossier** next-step prompts strictly to fresh audits where no Interactive Dossier exists yet, keeping conversational Q&A sign-offs clean.

## Version 2.0.60 - 2026-12-17

### Improvements & Fixes
- **Grounded Historical Causality Audits ([agent_service.py](agent_service.py), [agent_tools.py](agent_tools.py)):**
  - Enforced automatic multi-report tool verification (`compare_with_previous_reports`) when asking free-text historical or "what changed over time" questions so the Device Advisor cannot guess timelines from memory.
  - Enriched `compare_with_previous_reports` (up to 20 reports) with OS build IDs, active multicast lock holders, `mobile_data_always_on` / AppOps ignore counts, and a chronological `[Historical Config & Build Transitions]` timeline showing the exact report boundary where any OS update or setting changed.
- **Doze Whitelist, Email & `LOW_YIELD` Accuracy ([forensic_engine.py](forensic_engine.py), [llm_manager.py](llm_manager.py)):**
  - Fixed `DozeWL` lookup to read `config_snapshot["doze"]["whitelist_user_apps"]`, calibrated `cached_radio_tail` and protected core push-email clients (e.g., Gmail, Outlook) from aggressive `RUN_IN_BACKGROUND ignore` ADB recommendations, and made `LOW_YIELD` Guest Wi-Fi omission unconditional across all Section 3 subsections.

## Version 2.0.59 - 2026-12-17

### Improvements & Fixes
- **Interactive Discharge Curve & Timeline Zoom ([DischargeChart.tsx](frontend/src/components/workspace/DischargeChart.tsx)):**
  - Added mouse drag-to-zoom directly on the Discharge Curve & Timeline chart, plus 1-click **Zoom Night** / **Zoom Custom** focus buttons and **Zoom In / Zoom Out / Pan / Reset** controls (with double-click to reset).
  - Automatically fits the Y-axis to the zoomed battery percentage range (expanding small overnight drops for clear step-by-step inspection) and shows a live summary strip with the zoomed window's start/end timestamps, `%` delta, and discharge rate (`%/hr`).

## Version 2.0.58 - 2026-12-16

### Improvements & Fixes
- **Hybrid Device Advisor Context & Transparent UI Strip ([agent_service.py](agent_service.py), [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Stopped auto-attaching One-Shot report prose into the Device Advisor prompt so the Agent reasons independently without anchoring bias, while indexing all available One-Shot reports on demand (`inspect_saved_diagnoses`) and anchoring any saved Holistic Interactive Dossier across scopes.
  - Replaced the `"Conversing about v1 (One-Shot)"` composer strip with a clear status line (`Dossier vN · K One-Shots on demand` / `Advisor context · K One-Shots on demand`) and direct Canvas link (`Open Dossier` / `View <Scope> vN`).
- **Brain-Aware GMS Settings & Scoped Wakeup Clarity ([forensic_engine.py](forensic_engine.py), [telemetry_service.py](telemetry_service.py), [llm_manager.py](llm_manager.py), [parser.py](parser.py), [db.py](db.py)):**
  - Gated Google Play Services (`com.google.android.gms`) settings levers on genuine elevation (`gnss_mah >= 1.0`, `screen_off_mah >= 45.0`, or active multicast lock) and omitted Find My Device suggestions once confirmed set to `Without network` in Agent Brain memory.
  - Instructed both One-Shot and Device Advisor prompts not to re-recommend already-applied Brain settings as new action items, labeled cumulative `TOP KERNEL WAKEUP REASONS` explicitly as non-window-clamped in targeted scopes, and normalized lowercase leading characters in auto-extracted artifact titles.

## Version 2.0.57 - 2026-12-15

### Improvements & Fixes
- **Full JSON Repair Buffer & Night Sleep-Edge Trimming ([agent_service.py](agent_service.py), [parser.py](parser.py), [telemetry_service.py](telemetry_service.py)):**
  - Increased `agent_step_repair` input buffer from 4,000 to 16,000 characters so full 4-section synthesized Device Advisor Dossiers are never truncated during format repair.
  - Added generic sleep-edge trimming to `get_latest_night_window` when `history_df` is available, trimming active evening screen-on/charging tails and morning wake-up clusters while preserving a minimum 4-hour overnight window.
- **Carry-Over Camera & Pinned Wakelock Clarity ([forensic_engine.py](forensic_engine.py), [llm_manager.py](llm_manager.py)):**
  - Flagged low-growth cumulative camera carry-over, surfaced `gms_scr_off_delta_mah` and pinned app wakelock deltas (`+... wl`) in the Opportunity Ledger, and tightened `single_diagnosis` to omit Router/Guest Wi-Fi actions when `LOW_YIELD` + `BASELINE_OPTIMAL_STOP` apply.
- **Consistent Top-Right `X` Close Buttons ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx), [DeviceProfileView.tsx](frontend/src/components/profiles/DeviceProfileView.tsx), [AgentBrainPanel.tsx](frontend/src/components/profiles/AgentBrainPanel.tsx), [index.css](frontend/src/index.css)):**
  - Pinned a consistent top-right `X` close button across the ADB panel and all Device Advisor drawer panels, plus the collapsible ADB Capture Command and Add Agent Memory panels.

## Version 2.0.56 - 2026-12-14

### Improvements & Fixes
- **Same-Cycle Carry-Over Delta Analyzer & Noise-Floor Stop Verdict ([forensic_engine.py](forensic_engine.py), [telemetry_service.py](telemetry_service.py)):**
  - Automatically detects when consecutive bugreports share the same unreset `Statistics since last charge` start timestamp (after partial charging) and subtracts the earlier report's cumulative counters before scoring, preventing yesterday's wakelocks or active media sessions from being misattributed to today and giving smaller LLMs exact zero-growth vs. new-delta numbers.
  - Added a `BASELINE_OPTIMAL_STOP` diminishing-returns verdict when overnight standby is already near the realistic physical floor and no high-yield unrestricted culprits remain, and refined physical-floor pinned-app adjustments to measure actual active screen-off load rather than unconditionally adding overhead.
- **Stronger Ledger Grounding & Auto-Diagnose Title Fix ([llm_manager.py](llm_manager.py), [agent_service.py](agent_service.py), [db.py](db.py)):**
  - Tightened One-Shot and Holistic Advisor directives to respect `Same-Cycle Carry-Over Check`, `BASELINE_OPTIMAL_STOP`, and `LOW_YIELD` LAN verdicts, and updated legacy/auto-diagnose artifact seeding to use descriptive titles instead of bare section headers.

## Version 2.0.55 - 2026-12-14

### Improvements & Fixes
- **Upload Modal Backdrop Lock ([Modal.tsx](frontend/src/components/ui/Modal.tsx), [UploadModal.tsx](frontend/src/components/reports/UploadModal.tsx)):**
  - Disabled backdrop-click dismissal on the Import Android Bugreport modal (and Escape/close while an upload or ADB capture is in progress) so clicking outside never hides an active import.
- **Exact Night Window Shading on Discharge Curve ([DischargeChart.tsx](frontend/src/components/workspace/DischargeChart.tsx)):**
  - Fixed a fallthrough bug where points outside an adjusted night range still matched the hourly check (causing shading to start earlier than the adjusted start time), and clamped band end indices so shaded regions stop cleanly at the last in-window sample.
- **Mainline APEX System Module Exclusion ([forensic_engine.py](forensic_engine.py)):**
  - Excluded Android Mainline APEX packages (e.g. `com.google.android.appsearch.apk`) from `Verified Actionable ADB Targets`.

## Version 2.0.54 - 2026-12-13

### Improvements & Fixes
- **Holistic Re-Audit & Dossier Update Controls ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Added **Re-run Holistic Audit** (or **Run Holistic Audit**) to the Device Advisor's `⋯ More` dropdown so you can trigger a fresh global brief at any time even after a Dossier is saved, and updated the bottom composer button to **Update Dossier** whenever a Holistic Dossier already exists for the bugreport.

## Version 2.0.53 - 2026-12-13

### Improvements & Fixes
- **System Dialer & AppOps Restriction Alignment ([forensic_engine.py](forensic_engine.py)):**
  - Excluded system dialer packages (`com.google.android.dialer`, `com.android.dialer`, `com.samsung.android.dialer`) from `Verified Actionable ADB Targets` so proximity-sensor call screen-off energy is not flagged as a background leak.
  - Aligned `already_restricted` classification with `RUN_ANY_IN_BACKGROUND ignore` (`parser.py` sanitizer semantics), preventing already-restricted apps like Android Auto (`com.google.android.projection.gearhead`) from generating `# SKIPPED` ADB commands.

## Version 2.0.52 - 2026-12-13

### Improvements & Fixes
- **Sharper Opportunity Ledger Filtering ([forensic_engine.py](forensic_engine.py)):**
  - Subtracts hardware camera power (`camera_mah`) from idle drain scoring, filters out core system speech utility `com.google.android.tts`, demotes passive `cached_mah`-dominated mobile radio tail apps (`>= 85%` cached with minimal CPU/wakelock) into a low-priority `Cached-Only Radio Tail` tier below real wakelock/multicast culprits, and expands ledger formatting (`max_chars=3800`) so Non-ADB Settings levers, Already Restricted, and Pinned Protected apps are never truncated.
- **Tighter One-Shot & Holistic Advisor Grounding ([llm_manager.py](llm_manager.py), [agent_service.py](agent_service.py)):**
  - Added explicit `NEVER force-stop com.google.android.gms` and `LOW_YIELD` broadcast/burst-window rules in `single_diagnosis`, aligned Device Advisor `Save Dossier` button copy, and required concrete multi-day comparison metrics plus honest Live ADB verification notes when logging executed ADB commands.

## Version 2.0.51 - 2026-12-13

### Improvements & Fixes
- **Deterministic Forensic Opportunity Engine ([forensic_engine.py](forensic_engine.py), [telemetry_service.py](telemetry_service.py)):**
  - Pre-joins apps, partial wakelocks, active Wi-Fi multicast locks, and 15-minute wakeup bursts against point-in-time AppOps/Doze/bucket config and pinned Brain rules before AI generation, surfacing hidden idle culprits (such as long background wakelocks on low-mAh apps), time-clustered Wi-Fi bursts, diminishing-returns LAN broadcast verdicts, and physical standby floor estimates.
  - Injects a companion Night/24h snapshot into the Agent digest so the Advisor sees both daytime idle and overnight standby in one pass.
- **Global Holistic Device Advisor ([agent_service.py](agent_service.py), [llm_manager.py](llm_manager.py), [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx), [DiagnosisCard.tsx](frontend/src/components/workspace/DiagnosisCard.tsx)):**
  - Consolidated the Agent's primary workflow into a single global **Audit Report** -> **Save Dossier** flow per bugreport (eliminating repetitive 4-scope prompting while keeping `Investigate Focus` available in `⋯ More`), and made holistic Device Advisor Dossiers viewable from the `Agent` tab across all scopes.

## Version 2.0.50 - 2026-12-13

### Improvements & Fixes
- **Clearer Report Tabs ([DiagnosisCard.tsx](frontend/src/components/workspace/DiagnosisCard.tsx)):**
  - Restyled the `One-Shot` and `Agent` mode switchers as classic bottom-border underline tabs so they no longer resemble primary action buttons.
- **Report Boundary Dividers & Message Timestamps ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Added prominent indigo chapter dividers when switching between bugreports in the continuous Device Advisor thread, lighter dashed dividers for same-report scope changes, and subtle per-message timestamps (with exact date and seconds on hover).

## Version 2.0.49 - 2026-12-13

### Improvements & Fixes
- **Stabilized Agent Activity & Auto-Scroll ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Replaced the jumping in-thread live reasoning banner with a fixed-height pinned status/action dock above the composer (showing full step details on hover), eliminated the 1-frame `Save Agent Report` flash after saving a Canvas report, and added `ResizeObserver` scroll pinning so active content is never clipped at the bottom.
- **Custom Window Re-Run & Rebooted Unicast Accuracy ([agent_service.py](agent_service.py), [telemetry_service.py](telemetry_service.py), [llm_manager.py](llm_manager.py), [agent_tools.py](agent_tools.py)):**
  - Invalidated stale custom-window tool results and enforced `ACTIVE CUSTOM WINDOW OVERRIDE` when custom start/end bounds are adjusted on the same report.
  - Enabled the `PRIMARY RECENT WAKE DRIVER IS UNICAST` guard even when since-boot broadcast totals are low (such as after an OS update reboot), resolved numeric UIDs (e.g. `uid=10504` -> `eWeLink Smart Home`) in live ADB Wi-Fi multicast inspections, and forbade recommending Google Play Services force-stops or `dumpsys batterystats --reset` filler commands.

## Version 2.0.48 - 2026-12-12

### Improvements & Fixes
- **Quiet-Window Wi-Fi Wake Scope Guard ([telemetry_service.py](telemetry_service.py), [llm_manager.py](llm_manager.py)):**
  - When a focused window (such as `night` or `custom`) had quiet Wi-Fi activity (`< 50` wakes/hr or `< 15%` of the wider kernel `dhd` RX wake delta), reports now receive a `SCOPE MISMATCH / QUIET WINDOW` note instead of blaming daytime Wireless ADB / LAN keepalive traffic as active during the quiet window.
- **CLI & Agent Grounding Hygiene ([llm_manager.py](llm_manager.py), [agent_service.py](agent_service.py)):**
  - Excluded read-only diagnostic commands (`netstat`, `ss`, `dumpsys`, `logcat`) from One-Shot fallback CLI blocks.
  - Instructed the Interactive Agent to cite the current report's decoded LAN source IP/port and exact in-window wakeup counts rather than reusing older DHCP IPs from Brain memory.

## Version 2.0.47 - 2026-12-11

### Improvements & Fixes
- **Complete 4-Section Agent Reports ([agent_service.py](agent_service.py)):**
  - Enforced Section 4 (`Prioritized Action Plan & Trade-Offs`) in the Interactive Agent synthesis completeness guard so reports cannot finish after Section 3.
- **Packet Direction & Screen-Off Charging Clarity ([telemetry_service.py](telemetry_service.py), [parser.py](parser.py)):**
  - Labeled decoded wake packets explicitly as `src <ip> -> device :<port>` so reports never confuse the remote LAN sender IP with the phone's IP.
  - Updated `screen_off` KPI calculation to detect and exclude mid-window charging intervals and annotate `Start -> End` battery deltas when charging occurred.
- **One-Shot Action Ranking & Sanitizer Polish ([llm_manager.py](llm_manager.py), [parser.py](parser.py)):**
  - Instructed One-Shot reports to cite the charging-adjusted `Avg Rate` verbatim, promote the dominant decoded unicast wake source to Action #1, and avoid AppOps restrictions on banking/2FA apps, low-impact Google/OEM system utilities, and foreground-dominant apps (`< 1 mAh` screen-off).
  - Collapsed all-`# SKIPPED` fenced ADB blocks cleanly into a single italicized note while preserving `# BLOCKED` safety audit lines.

## Version 2.0.46 - 2026-12-11

### Improvements & Fixes
- **Initial One-Shot Upload Parity ([telemetry_service.py](telemetry_service.py)):**
  - Unified initial upload diagnosis (`auto_diagnose=True`) with `run_single_diagnosis` so the auto-generated Full Timeline One-Shot report receives Brain monitoring rules (`STRICT PROTECTED-APP & GMS SETTINGS RULE`), `Recent WLAN RX Wake Delta`, and `protected_packages` sanitization.
- **Unicast vs. Broadcast Priority & Prompt Hygiene ([telemetry_service.py](telemetry_service.py), [llm_manager.py](llm_manager.py), [agent_service.py](agent_service.py)):**
  - Placed `Recent WLAN RX Wake Delta` ahead of `(since-boot cumulative, dumpsys wifi)` and added an explicit `PRIMARY RECENT WAKE DRIVER IS UNICAST` warning when recent wakes are >= 80% unicast so reports prioritize decoded unicast sources (such as Wireless ADB TCP keepalives) over historical broadcast totals.
  - Marked `FastRoaming=disabled (ALREADY OFF - do not recommend disabling)` in the Agent router digest, made the `Advanced CLI / ADB Fallbacks` section optional (forbidding filler `pm path` / `cmd appops get` / `deviceidle` commands), and made `Investigate` explicitly invoke `adb_inspect` when Live ADB is connected.
- **Light Mode `+ ADB` Badge Contrast ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Fixed Light Mode contrast on the `Investigate` button's `ADB` pill (`bg-white/20 text-white` with `#34d399` dot) so it remains crisp on indigo backgrounds in both Light and Dark themes.

## Version 2.0.45 - 2026-12-11

### Improvements & Fixes
- **UI Polish ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Replaced the concrete example IP in the Wireless ADB host input placeholder with a universal pattern (`Phone IP (192.168.x.x or IP:Port)`).

## Version 2.0.44 - 2026-12-11

### Improvements & Fixes
- **WLAN RX Wake Delta & Packet-Source Decoder ([parser.py](parser.py), [telemetry_service.py](telemetry_service.py), [agent_tools.py](agent_tools.py)):**
  - Labeled `dumpsys wifi` RX wake counters explicitly as `(since-boot cumulative)` and added an in-log kernel driver wake delta + generic Ethernet/IPv4/TCP/UDP packet-source decoder (detecting mDNS, SSDP, NetBIOS, IoT UDP broadcasts, and persistent LAN TCP keepalives such as Wireless ADB).
  - Added inter-report `Wlan Wake Reasons` delta calculation and proper `custom` time-window support in `compare_with_previous_reports`.
- **Accurate Live Multicast Lock Parsing & Safety Guards ([agent_tools.py](agent_tools.py), [agent_service.py](agent_service.py), [adb_service.py](adb_service.py), [parser.py](parser.py)):**
  - Separated `CURRENTLY ACTIVE Multicast Locks` (`Active lock owners` / `Multicaster{...}`) from the historical ring-buffer log (`lockTag=... durationMs=...`) in `dumpsys wifi` output so released locks are never reported as active.
  - Added a per-command `adb_inspect` cap (max 2 calls per command per turn) to stop `filter_regex` retry loops, and blocked `am force-stop` on `com.google.android.gms` / core system packages in both `adb_service.py` and `sanitize_ai_output`.
- **Simplified Agent Investigate UX ([InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx)):**
  - Consolidated the primary quick-action strip onto a single **Investigate** CTA (displaying a `+ ADB` badge when Live ADB is connected) and moved **Check Live Device (ADB)** into the `⋯` overflow menu.
- **Codebase-Wide Generalization ([agent_brain.py](agent_brain.py), [parser.py](parser.py), [llm_manager.py](llm_manager.py), [agent_service.py](agent_service.py), frontend components):**
  - Replaced device-, vendor-, and environment-specific strings/fallbacks (hardcoded Pixel/Deco/Broadcom/LAN IP placeholders) with generic Android telemetry patterns and heuristics.

## Version 2.0.43 - 2026-12-10

### Improvements & Fixes
- **Wi-Fi Router Context & UI (`DeviceProfileView.tsx`, `telemetry_service.py`, `parser.py`):**
  - Forwarded router `custom_properties`, `notes`, `band_steering`, `twt_support`, and `wifi_standard` into the Agent's executive digest (previously only sent to One-Shot reports), and removed fallback `"Wi-Fi 6"` defaults when router specs omit them.
  - Added automatic height adjustment (96px-360px) to the Router Profile `Custom Configuration Notes & Standby Observations` textarea so longer multi-line notes are visible without manual resizing.
- **Diagnostic & Agent Guardrails (`parser.py`, `agent_service.py`, `llm_manager.py`):**
  - Repaired malformed `cmd appops set <package> allow|ignore` commands missing the op name (inserting `RUN_IN_BACKGROUND`) before running the GMS/protected-app safety guard.
  - Added a 2-hit consecutive `[Dedup]` retry cap in `agent_service.py` so duplicate tool calls force immediate finalization instead of burning the remaining tool budget.
  - Clarified `(% battery drop)` in screen-off digest KPIs and instructed One-Shot reports to compare `screen_off` mAh vs `total` mAh before classifying foreground apps as standby drainers.
- **Test Isolation (`tests/test_telemetry_service.py`):**
  - Added an `autouse` temporary DB fixture so telemetry tests never write to the live `data/battery_oracle.db`.

## Version 2.0.42 - 2026-12-10

### Improvements & Fixes
- **Telemetry Digest & Safety Accuracy ([telemetry_service.py](telemetry_service.py), [parser.py](parser.py)):**
  - Removed the 45-character truncation on Wi-Fi router DTIM/firmware notes so full TP-Link Deco specifications reach every One-Shot and Agent report.
  - Added automatic `⚠️ CONFIG SAFETY ALERT` (flags active `com.google.android.gms` background restrictions instead of praising them) and `⚠️ CONFIG MISMATCH` (flags restricted companion packages like `com.garmin.android.apps.connectmobile` when a pinned monitoring rule covers the app family).
  - Clarified `CPU Awake (In-Window)` vs `Screen-Off Awake ONLY`, `Cellular Radio ON` vs `Cellular Radio OFF`, and `Cumulative Cycle Top 6 Wakeup Reasons` vs in-window wakeup counts, and aligned the optimal standby band to `< 0.8%/hr` across One-Shot and Agent reports.
- **One-Shot & Agent Prompt Guardrails ([llm_manager.py](llm_manager.py), [agent_service.py](agent_service.py)):**
  - Added explicit guardrails forbidding SoC vendor guesses from router hardware (e.g. Qualcomm vs Google Tensor), forbidding background restrictions on primary encrypted messengers (Signal/WhatsApp/Messages) for trivial `< 10 mAh` drain, forbidding filler/no-op ADB commands, and clarifying that Guest/isolated SSID separation should isolate noisy IoT devices rather than your phone.
- **ADB Tooling & Brain Hygiene ([agent_tools.py](agent_tools.py), [agent_service.py](agent_service.py), [agent_brain.py](agent_brain.py)):**
  - Auto-rewrote invalid `adb_inspect` `dumpsys wifi multicast` calls to filtered `dumpsys wifi` and deduplicated `adb_inspect` calls ignoring `max_lines` bumps.
  - Ensured `Investigate` always verifies `compare_with_previous_reports` even if `ADB Probe` already ran in an earlier turn.
  - Tightened Brain deduplication for repetitive `wifi:multicast*` `environment_fact` entries and demoted misclassified `%/hr` telemetry stats from `user_preference` to unpinned `environment_fact`.

---

## Version 2.0.41 - 2026-12-10

### Improvements & Fixes
- **Agent & One-Shot Report List Formatting Fix:** Fixed Unicode bullet glyphs (`•`, `●`, `◦`, `▪`, `▫`) in AI-generated reports collapsing into single inline paragraphs because CommonMark only treats `-` / `*` as bullet list markers:
  - Updated [parser.py](parser.py) (`clean_markdown_breaks` / `sanitize_ai_output`) and [MarkdownView.tsx](frontend/src/components/ui/MarkdownView.tsx) (`normalizeMarkdownLists`) to convert line-leading and accidental inline Unicode bullets into proper multi-line Markdown `- ` list items (fixing both future reports and previously saved reports in your library automatically), while preserving fenced code blocks and pipe tables.
  - Instructed `synthesize_report` in [agent_service.py](agent_service.py) to use standard Markdown `- ` list items directly.

---

## Version 2.0.40 - 2026-12-10

### Improvements & Fixes
- **Adaptive Next-Step Save CTA & Auto-Switch to Agent Report:**
  - Updated [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx) so after **Investigate** or **ADB Probe** finishes on a focus without a saved Agent report yet, the action strip promotes a single clear **`Save Agent Report`** button (and hides the composer's duplicate `Write Report` button so the action never appears twice).
  - Running **ADB Probe** alone no longer marks `Investigate` as already done, keeping `Investigate` available when you still want a full multi-night archive comparison.
  - Clicking **`Write Report`** with an empty composer now uses the clean **`write_report`** preset label instead of inserting verbose prompt instructions into the chat bubble.
  - Updated [DiagnosisCard.tsx](frontend/src/components/workspace/DiagnosisCard.tsx) to automatically switch from the `One-Shot` tab to the `Agent` tab as soon as a newly generated interactive Agent report arrives for the active report and scope.

---

## Version 2.0.39 - 2026-12-10

### Improvements & Fixes
- **Context-Aware Quick Actions (No Repeat Prompts):** Updated the Device Advisor focus strip in [InteractiveInvestigationPanel.tsx](frontend/src/components/workspace/InteractiveInvestigationPanel.tsx) to track which checks have already completed for the active `(report, scope)`:
  - **Investigate** now automatically hides once the active focus has been investigated (avoiding accidental duplicate runs), while **Re-run Investigation** remains accessible in the **`... More`** menu if ever needed.
  - **ADB Probe** also hides automatically if live ADB (`adb_inspect` / `adb_execute` / `Live ADB Probe`) already ran for that focus, leaving only un-run checks or just the clean chat + composer **Write Report** button.
- **SPA Fresh-Asset Cache Header:** Added `Cache-Control: no-store, no-cache, must-revalidate` to the `index.html` SPA entrypoint in [api_server.py](api_server.py) so browsers immediately pick up newly rebuilt frontend bundles after Docker upgrades instead of holding onto stale UI assets.

---

## Version 2.0.38 - 2026-12-10

### Improvements & Fixes
- **Advisor Empty-Reply Guard & Clean Interactive Flow:**
  - Fixed a bug where clicking **Investigate** could store and render an empty Agent bubble if the model returned blank output or an empty `reply_user` payload; the agent now skips hollow JSON repair on empty output, retries up to twice to gather tools/grounded findings, enforces tool verification on `investigate` and `live_adb_probe`, and surfaces a retryable error instead of a blank card.
  - Replaced verbose internal tool instructions shown inside user chat bubbles with concise human action labels (e.g., `Investigate: Day 82 (#90) · Full Timeline`) while sending full tool instructions to the LLM behind the scenes (plus clean display mapping for existing thread history).
  - Removed duplicate action buttons (`Save as Canvas Report` / `Write Report` appearing multiple times) from assistant reply footers and the focus bar so the workflow stays unmistakable: **Investigate** / **ADB Probe** for live chat triage, **Write Report** (composer) for saving/updating a Canvas report, and explicit **Next Step** guidance inside Advisor replies.

---

## Version 2.0.37 - 2026-12-10

### Improvements & Fixes
- **Import Modal Completion & Clickable Open Action:** Fixed a React effect-cleanup race condition in [UploadModal.tsx](frontend/src/components/reports/UploadModal.tsx) after ADB bugreport capture where `modalState` changed to `completed` while fetching the newly imported report, cancelling the auto-open transition and leaving the dialog locked on `Ready! Opening report...`. The modal now fetches the report before entering `completed`, automatically opens the report after 600ms via a decoupled effect, makes the bottom-right **`Ready! Open Report`** button directly clickable, and always allows dismissing via backdrop click, `Escape`, or the close button.

---

## Version 2.0.36 - 2026-12-10

### Improvements & Fixes
- **True Container ADB Key Persistence (`./data/adb:/root/.android`):** Fixed [docker-compose.yml](docker-compose.yml) so Debian's `adb` inside Docker persists its RSA pairing keys (`adbkey`, `adbkey.pub`, `adb_known_hosts.pb`) across rebuilds and restarts instead of regenerating them in an ephemeral `/root/.android/` layer.
- **Hybrid ADB Architecture (Mac Host Bridge mDNS + Container Direct IP):** Added configurable ADB modes (`Auto (Hybrid)`, `Mac / Host Bridge`, and `Direct IP (Container)`):
  - **Auto (Hybrid):** Automatically routes through your Mac's ADB server (`ADB_SERVER_SOCKET=tcp:host.docker.internal:5037`) when a paired device is available over mDNS (`_adb-tls-connect._tcp`, surviving DHCP IP & port changes), and falls back seamlessly to container-local IP pairing/connecting when Host Bridge has no devices.
  - Configured and switchable both inside the **Live & Wireless ADB** drawer and **Settings -> Agent & Tools -> ADB Connection & Bridge Mode** (`POST /api/v1/adb/config`).
- **Continuous ADB Health Monitor & Live Test:** Enabled continuous 30-second visibility-aware ADB probing (even while disconnected, with a toggleable `Monitor 30s` badge and toast notifications when devices come online or drop) plus a dedicated **Test Live** check showing verified latency, battery %, backend, and transport (`mDNS TLS` / `Direct IP` / `USB`).

---

## Version 2.0.35 - 2026-12-10

### Improvements & Fixes
- **Import Modal Live ADB Progress Polling Fix:** Fixed a race condition in [UploadModal.tsx](frontend/src/components/reports/UploadModal.tsx) where initial ADB status polling fired before `startAdbBugreportCapture` returned the new `job_id`, saw the previous idle `capture_job` (`active: false`), and stopped the polling timer immediately. Polling now waits cleanly for the active `job_id` and updates the progress bar, percentage, and **Import Pipeline** steps every second.

---

## Version 2.0.34 - 2026-12-09

### Improvements & Fixes
- **Automatic Wireless ADB Reconnect on Startup:** BatteryOracle now remembers whether your last Wireless ADB session was active (`adb_should_reconnect`) and automatically runs `adb connect` in the background to your saved endpoint (`adb_last_endpoint`) when the Docker container boots. Manually clicking **Disconnect** pauses auto-reconnect until you connect again, while keeping your saved IP and port pre-filled.

---

## Version 2.0.33 - 2026-12-09

### Improvements & Fixes
- **Interactive Live Forensic Advisor:** Separated live investigation, ADB state probing, and experiment tracking from formal Canvas report writing. Clicking **Investigate** now runs an interactive triage loop (cross-report comparison, live ADB inspection, clarifying questions, and experiment proposals) instead of immediately generating a report, while **Write Report / Update Report** explicitly synthesizes a Canvas document.
- **Fresh-Scope Verification Guardrail:** Before synthesizing a Canvas report for a new report or scope, the Advisor now enforces at least one fresh verification tool call for that exact `(report, scope)` focus so it cannot recycle stale memory or mix metrics across scopes.
- **Contextual Follow-Up Chips & Parser Hygiene:** Added one-click **Save as Canvas Report**, **Log Experiment**, and **Live ADB Probe** action chips under the latest Advisor reply, added `UID 1051` (`Network Daemon / netd`) mapping, and updated the ADB command sanitizer to fix `deviceidle deep` -> `deviceidle force-idle deep` and flag `batterystats --reset` with a caution comment.

---

## Version 2.0.32 - 2026-12-09

### Improvements & Fixes
- **Direct ADB Capture in Import Modal:** When an ADB device is connected, the **Import Android Bugreport** modal now offers a **Capture via ADB** source alongside **Upload ZIP / TXT** (supporting custom report naming, device selection, and the optional immediate AI diagnostic plan toggle) with the same live progress bar and step-by-step **Import Pipeline** checklist (`Capturing bugreport on device` -> `Pulling archive` -> `Unpacking` -> `Telemetry` -> `History` -> `Saving`).

---

## Version 2.0.31 - 2026-12-06

### Improvements & Fixes
- **Real-Time `bugreportz -p` Progress Streaming:** Switched ADB bugreport capture to invoke `adb shell bugreportz -p` directly (streaming Android's native `PROGRESS:cur/max` events from `0%` to `95%`), followed by `adb pull` (`95%` to `99%`) and remote temp cleanup, with automatic fallback to `adb bugreport` on legacy devices.

---

## Version 2.0.30 - 2026-12-06

### Improvements & Fixes
- **Real-Time ADB Bugreport Percentage Streaming:** Updated the backend `adb bugreport` runner to allocate a pseudo-terminal (PTY) with non-blocking `select` reads so `adb` flushes `[XX%]` progress immediately instead of buffering until completion, updating the Activity Log and progress bar live from `0%` to `100%`.

---

## Version 2.0.29 - 2026-12-06

### Improvements & Fixes
- **Save ADB Bugreport ZIPs to `bugreports/` Folder:** Mapped the project's `bugreports/` directory into the Docker container (`/app/bugreports`) so bugreports captured via Wireless/USB ADB are saved directly in `bugreports/` using your configured device timezone (`YYYYMMDDHHMM_bugreport.zip`).
- **Live Percentage Progress in ADB Activity Log:** Added a background capture job (`POST /api/v1/adb/capture-bugreport/start`) that streams `adb bugreport` percentage progress (`0%` -> `100%` -> `Parsing & importing...`) live into the ADB Activity Log and progress bar.
- **Automatic Sidebar Refresh on Capture Complete:** Fixed the frontend import callback so newly captured bugreports immediately appear and open in the left sidebar without requiring a manual browser refresh.

---

## Version 2.0.28 - 2026-12-06

### Improvements & Fixes
- **Bar & Pie Chart Readability:** Replaced the cramped SVG Bar Chart in **Top Energy Drainers / Top Active Wakeup Drivers** with a full-width horizontal bar list so every app/subsystem displays its full name, exact value, and percentage without skipped or clipped labels. Updated the Pie Chart container and legend sizing so the donut fills the available space and every legend item stays unclipped.
- **ADB Refresh Activity Log:** Fixed manual **Refresh** clicks in the ADB panel so every click appends a fresh timestamped status entry to the Activity Log even when the connection state has not changed.

---

## Version 2.0.27 - 2026-12-06

### Improvements & Fixes
- **Redesigned ADB Panel Layout:** Increased the Live & Wireless ADB drawer height with a fixed top header and inline responsive device toolbar (`Test`, `Capture Profile`, `Capture Bugreport`, `Disconnect`), while keeping only the bottom **Activity Log** scrollable. Made the **Wireless Pair / Connect** form an expandable/collapsible section (automatically collapsed once connected) and added live `"Connected"` status entries inside the Activity Log.
- **Input Masks for Wireless ADB Fields:** Restricted **Phone IP** to valid IPv4 characters (`0-9` and `.`, max 15 chars, keeping smart `IP:Port` paste support), **Pair/Connect Ports** to digits `1-65535`, and **6-digit Pairing Code** to numeric digits only.
- **Focused Overlay Drawer Contrast (Light & Dark Modes):** Added an elevated surface, stronger indigo accent border, and soft outer ring/shadow to all dismissible Device Advisor overlay panels (`ADB`, `Artifacts`, `Experiments`, `Models`, `Tools`, `Brain`, `Context`, and `More` menu) so they clearly stand out as temporary overlays on top of the conversation in both Light and Dark themes.

---

## Version 2.0.26 - 2026-12-06

### Improvements & Fixes
- **ADB Activity Log Layout:** Redesigned each Activity Log entry as a clean two-line block (`$ command` on line 1, `-> result` on line 2) with zero horizontal scrollbar or wrapped command fragments.
- **Bar & Pie Chart Proportions & Tooltips:** Added single-line Y-axis labels with full hover tooltips on the Bar Chart, and replaced the cramped Pie Chart legend with a responsive side/bottom legend so the donut stays large and every label shows its full name and value on hover.

---

## Version 2.0.25 - 2026-12-06

### Improvements & Fixes
- **ADB Activity Log Console:** Added a terminal-style **Activity Log** inside the Live & Wireless ADB drawer showing timestamped ADB commands (pairing, connecting, testing, profile/bugreport capture, and agent ADB inspections) and their results, with a **Clear** button.
- **Top Active Wakeup Chart Polish:** Widened the horizontal bar chart labels and tightened left margins so app names don't prematurely truncate with `...`, and adjusted the Pie/Donut chart positioning so the bottom legend never overlaps the chart.

---

## Version 2.0.24 - 2026-12-06

### Improvements & Fixes
- **Wakeup Drivers Fallback Chart on Stats Reset:** When Android resets `batterystats` mAh counters after charging, the **Top Energy Drainers** chart now automatically switches to **Top Active Wakeup Drivers (Events)** using 100%-coverage Battery History activity (wakeups, wakelocks, jobs, syncs) with a clear **Stats Reset Fallback** badge instead of showing an empty card.
- **ADB Panel Redesign & Visible Controls:** Added a shared **Phone IP** field (saved across sessions) with separate **Pair Port + Code** and **Connect Port** inputs (with smart `IP:Port` paste splitting), timestamped confirmation messages when clicking **Refresh**, and a clear **Disconnect** button on wireless device rows.
- **Protected Apps Guardrail in One-Shot Reports:** Strengthened One-Shot diagnostic prompts so they never recommend restricting background data or battery usage for your whitelisted/protected apps or Google Play Services.

---

## Version 2.0.23 - 2026-12-06

### Improvements & Fixes
- **Live ADB Progress & Connection Monitoring:** Added loading spinners and clear in-progress messages when running **Test**, **Capture Profile**, **Capture Bugreport**, **Pair**, or **Connect** in the ADB panel. Added automatic 30-second live connection health checks with toast notifications when an ADB connection is established, lost, or restored.
- **Persistent Custom Time Window:** Saved your selected **Custom Window** start/end bounds per report in the browser so switching tabs or refreshing no longer resets it back to the full timeline.
- **Cleaner Agent Activity:** Hid internal duplicate-call guard entries from the Agent Activity accordion so repeated checks don't clutter the step list.

---

## Version 2.0.22 - 2026-12-06

### New Features & Improvements
- **Wireless ADB Test & 1-Click Bugreport Capture:** Added a **Test** button in the Live & Wireless ADB drawer to verify connectivity, battery level, and latency, plus a **Capture Bugreport** button to pull a full bugreport directly over Wireless or USB ADB and import it into BatteryOracle without manual file transfers.
- **Clearer ADB Status & Guided Pairing:** Fixed the ADB toolbar icon so it stays neutral slate when disconnected and turns emerald only when an active device is online, and updated Step 1 pairing to guide you straight into Step 2 (`IP:ConnectPort`).
- **Protected / Whitelisted Apps Picker:** Added a dedicated **Protected / Whitelisted Apps** panel under **Profiles -> Agent Brain** where you can search and select apps from your bugreports (such as Immich) to protect them from restriction recommendations across One-Shot reports, Device Advisor, and Live ADB actions.

---

## Version 2.0.21 - 2026-12-06

### Bug Fixes & Accuracy Improvements
- **Night & Screen-Off Drainers Chart:** Fixed a bug where charging-state background entries and post-charge reset fragments appeared as `1036` / `1041` bars on the Top Energy Drainers chart. System services (`1036`, `1041`, etc.) now resolve to clear names, charging lines are excluded, and when Android resets power counters right after charging, the chart explains why per-app totals are unavailable instead of showing misleading micro-bars.
- **Full Discharge Curve on Night Scope:** Selecting **Night Drain** now displays the full session discharge curve with the audited night window highlighted in indigo (matching Custom Window behavior) while keeping all KPIs and forensics strictly clamped to the night hours.
- **Accurate Airplane Mode & Wi-Fi Overlap Reporting:** Fixed a telemetry-summary bug that could falsely claim Wi-Fi stayed connected during Airplane Mode when Cellular-off and Wi-Fi-on happened in separate hours of the same window.
- **Post-Charge Stats Reset & Charging Delta Clarity:** Omitted trivial post-reset power tables from AI prompts and clarified in-window charging deltas so One-Shot and Agent reports rely on 100%-coverage Battery History Forensics instead of 9-second post-charge fragments.
- **Agent Auto-Scroll & Human-Readable Report Labels:** Fixed the Device Advisor thread to scroll smoothly to the bottom during live tool activity and upon report completion, and replaced opaque `R#82`-style tags with clear report labels (while showing `#ID` badges in the sidebar and workspace header).
- **Interactive Agent & Wireless ADB Polish:** Improved Agent investigation rules to compare history and inspect live ADB before synthesizing reports, ask clarifying questions on large unexplained swings, and remember the last connected Wireless ADB endpoint for faster reconnection.

---

## Version 2.0.20 - 2026-12-05

### Improvements & Fixes
- **Stable Canvas Card Header:** Fixed the inline Canvas report card header so the version, model badge, timestamp, and Canvas button stay locked on a single stable line across all panel widths without the date jumping underneath. At very narrow widths, the model badge truncates smoothly and the timestamp condenses into a clock icon.
- **Full Hover Tooltips Across Responsive Views:** Added native hover tooltips across condensed, truncated, and icon-only controls throughout the workspace (including Canvas cards, Advisor toolbar buttons and hints, top header controls, KPI cards, Standby Forensics metrics, scope pills, diagnostic toggles, and chart headers) so full labels, timestamps, and values are always visible on hover.

---

## Version 2.0.19 - 2026-12-05

### Improvements
- **Single-Line Composer Hints:** Shortened the Enter-shortcut and Markdown/slash-command hints cleanly on narrow Advisor panels so they stay on a single line.

---

## Version 2.0.18 - 2026-12-05

### Improvements & Fixes
- **Canvas Report Card Polish:** Moved the model badge into the top bar of inline Canvas report cards alongside the version and timestamp, giving the report title full width on both wide and narrow panels.
- **Single-Row Advisor Toolbar:** Fixed the bottom Advisor composer toolbar so action icons, `Re-run`, and `Send` always stay aligned on a single clean row, smoothly collapsing secondary tools into `More` as the panel narrows.

---

## Version 2.0.17 - 2026-12-05

### New Features
- **Sidebar Bugreport Edit Action:** Added an inline Edit button next to Delete in the reports sidebar so you can rename bug reports or edit their notes directly from the list.
- **Rename & Delete AI Report Versions Everywhere:** Added Rename Title and Delete Version controls directly in the Diagnostic Summary version bar, the Advisor's Artifacts Library, and Report Canvas (while keeping generated report bodies read-only).

---

## Version 2.0.16 - 2026-12-05

### Improvements & Fixes
- **Responsive Top Bar:** Reworked the top navigation bar so workspace tabs wrap cleanly below extra-large screens and the Upload, Theme, and Settings buttons are never clipped off-screen.
- **Responsive Multi-Pane & Sidebar Layout:** On narrower screens, the reports list now opens as a slide-over drawer instead of squeezing the workspace, the Advisor automatically stacks below the telemetry pane, and all KPI cards, scope selectors, and charts adapt cleanly to their own pane width.
- **Advisor Toolbar & Artifact Card Polish:** Fixed the overlapping bottom toolbar in the Device Advisor so action pills wrap and collapse gracefully without colliding with `Re-run Report` or `Send`, and redesigned the inline `Open in Canvas` card with cleaner 3-row spacing and non-wrapping model badges.

---

## Version 2.0.15 - 2026-12-05

### New Features
- **Multi-Device Isolation & Global Device Selector:** Automatically detects and registers each Android device from uploaded bug reports, adds a global Device Selector in the top header, and isolates reports, Agent Brain memory, experiments, and Advisor threads per device while keeping Wi-Fi Router profiles shared across all devices.
- **Continuous Device Forensic Advisor:** Transforms the right-hand Agent panel into a continuous device-level investigator that persists across consecutive bug reports, displays a live Focus indicator for the active report and time window, inserts focus-switch dividers, automatically compacts stale report context on report switches, and lets you cross-verify One-Shot reports or start a fresh thread at any time.
- **Raw Bugreport Archive Forensics:** Retains recent raw bug report archives per device (configurable in Settings, defaulting to the latest 10 per device) so the Advisor can autonomously list, inspect, and search any raw Android system service dump on demand.
- **Cross-Day Experiment Tracker:** Adds an Experiments drawer and Advisor integration to propose battery optimization hypotheses, mark them active, and score them (`passed`, `partial`, or `failed`) when new bug reports arrive.
- **Live & Wireless ADB Integration (Container-Ready):** Includes ADB tooling inside the container with persistent pairing keys, Wireless Debugging pair/connect/disconnect controls, 1-click live device profile capture, read-only live inspection, and strictly approval-gated tuning actions.

---

## Version 2.0.14 - 2026-12-05

### Improvements
- **Explicit Latest Version Marker:** Added a `Latest` marker to the newest version in both the Diagnostic Summary dropdown and the Report Canvas version switcher.
- **Full Discharge Curve with Custom Window Highlighting:** Switching to Custom Window now keeps the full session discharge curve visible and highlights the selected custom interval with a dedicated shaded band and toggle.
- **Stronger Report Completeness & Command Cleanup:** Tightened the interactive report completeness retry to catch partially truncated 2-section reports and normalized invalid Wi-Fi dumpsys subcommands.

---

## Version 2.0.13 - 2026-12-05

### New & Improved
- **Separated One-Shot & Agent Summary Views:** The Diagnostic Summary panel now defaults strictly to One-Shot reports, lets you switch to preview Interactive Agent reports on demand, and includes an inline version selector so you can browse any report version without opening Canvas.
- **Scope-Aware Agent Run Actions:** Switching to a scope without an Interactive Agent report now displays an unmistakable one-click Run Agent banner for that scope, and replaces the ambiguous Revise button with clear Run or Re-run Report labels.
- **Leaked Multicast-Lock Force-Stop Guidance:** Added targeted remediation guidance when an already-restricted app holds a persistent Wi-Fi Multicast Lock.

---

## Version 2.0.12 - 2026-12-05

### New & Improved
- **Wi-Fi Multicast Lock & WLAN Wake Attribution:** Automatically identifies the exact apps holding active Wi-Fi Multicast Locks and breaks down WLAN RX wakes into broadcast, multicast, and unicast traffic.
- **Universal ADB Safety & Package Protection:** Automatically blocks background or wakelock restrictions on apps protected by pinned monitoring rules, and skips commands referencing packages not found in the bug report.
- **Interactive Report Completeness Retry:** Automatically retries once if an interactive report synthesis stops early after a single section, ensuring all diagnostic sections are generated.
- **Universal Prompts & Codebase Cleanup:** Removed remaining report-specific and device-specific examples across prompts, memory deduplication, search helpers, and UI placeholders in favor of universal rules.

---

## Version 2.0.11 - 2026-12-05

### Improvements
- **Date in Stats Reset Banner:** Added the reset date alongside the time (for example, `Dec 4, 13:40`) in the Post-Charge Stats Reset warning banner so multi-day captures are immediately unambiguous.

---

## Version 2.0.10 - 2026-12-04

### Improvements
- **Compact Single-Row Summary Header:** Redesigned the AI Diagnostic Summary header bar into a single compact line with container-aware responsive buttons that smoothly collapse to icon-only controls on narrower panes.
- **Stronger Report & Memory Accuracy Guards:** Tightened prompts to prevent recommending restrictions on already-restricted or inactive apps and to cross-check radio states before saving clarification summaries.

---

## Version 2.0.9 - 2026-12-04

### Improvements
- **Consistent Monitoring Checks in One-Shot Reports:** One-shot reports now include a dedicated compliance check for every pinned app monitoring rule, avoid freezing or hiding app icons by default, and avoid inventing unverified router web-admin settings.
- **Improved Interactive Agent Anchoring & Calibration:** Interactive Agent follow-ups now stay anchored to your latest Interactive report even if you run a One-Shot report afterward, and use calibrated overnight standby rate thresholds so elevated drain is never labeled normal.
- **ADB Undo Command Fix:** Automatically corrects common undo command typos in generated shell snippets.

---

## Version 2.0.8 - 2026-12-04

### Improvements
- **Wi-Fi ON & Connected Tracking:** Tracks when Wi-Fi stays enabled and connected during standby or Airplane Mode alongside cellular-off and multicast-lock durations, preventing misattribution of Wi-Fi state.
- **Deterministic ADB Command Guard:** Automatically blocks unsafe background restrictions on Google Play Services and skips redundant background restriction commands for apps already restricted in the bug report configuration.
- **Premise Verification & Auto-Revision:** Prompts the Interactive Agent to check user assumptions against hard telemetry, automatically issue a revised report version when new context overturns the prior root cause, and avoid unverified router toggle claims.
- **Brain Near-Duplicate Deduplication:** Merges near-identical experiment notes for the same report in Agent Brain instead of creating duplicate entries.

---

## Version 2.0.7 - 2026-12-04

### New & Improved
- **Radio & Multicast Standby Forensics:** Tracks when cellular radio is powered off (such as Airplane Mode or disabled SIM) and when Wi-Fi Multicast Locks are held across every 15-minute history window, suppressing false cellular high-power transmit artifacts while cellular is off.
- **Agent-Aware One-Shot Reports:** One-Shot diagnoses now read your pinned monitoring rules and device preferences from Agent Brain, respect your router/network preferences, and block unsafe background restrictions on Google Play Services.
- **Smarter Investigation Guardrails:** Requires the Interactive Agent to ask clarifying questions when overnight drain swings by more than 40%, prevents pinning one-time experiments as permanent preferences, adds a hardware wakeup glossary, and fixes broken arrow formatting in AI reports.
- **Full-Height Report Canvas & Unified Dropdowns:** Expanded the Report Canvas to fill the full vertical pane height, redesigned its top toolbar so the title stays readable and action buttons never wrap on narrow splits, and replaced all remaining browser-native dropdowns across the app with styled menus.

---

## Version 2.0.6 - 2026-12-04

### Fixes
- **Night Window Expander Contrast:** Fixed the Night Sleep/Wake window title disappearing on hover in Light Mode.
- **Interactive Context Tooltip:** Kept the Context Occupancy tooltip open when moving the cursor onto it and made clicking the tooltip open the detailed Context panel.

---

## Version 2.0.5 - 2026-12-03

### Changes & Improvements
- **Unified Date & Time Display:** Standardized every date and time across the reports sidebar, comparison table, scope windows, KPI clamp card, token accounting table, master synthesis intervals, and tooltips into one consistent, human-readable 24-hour format.

---

## Version 2.0.4 - 2026-12-03

### Changes & Improvements
- **Compact Report Header Card:** Reduced the height of the report header card, refined the title size, separated device model from build and battery capacity details, and moved edit and note actions into compact top-right controls while hiding empty notes placeholders.
- **Readable Capture & Import Timestamps:** Formatted bug report capture timestamps in a friendly date-and-time style and added import time alongside the import date.

---

## Version 2.0.3 - 2026-12-03

### Changes & Improvements
- **Streamlined Agent Toolbar & Bottom Composer:** Replaced the crowded top action bar in the agent panel with a slim header and a compact bottom toolbar beside the Send and Revise buttons, with a More menu for secondary actions and narrow screens.
- **Always-Visible Action Panels:** Opening Models, Artifacts, Tools, Agent Brain, or Context Details now docks cleanly above the bottom bar so it stays immediately visible even when the conversation is scrolled down.
- **Compact Context Occupancy Indicator:** Added a compact context usage ring in the agent header with a hover tooltip showing the token breakdown and click-to-open detailed view.
- **Cleaner Stats-Reset Banner:** Shortened the post-charge stats-reset alert banner into concise, user-friendly language.

---

## Version 2.0.2 - 2026-12-03

### New
- **Full-Window Battery History Forensics:** Every bug report now computes full-window standby metrics across 100% of recorded history without tail truncation, including CPU awake percentage, Wi-Fi kernel wakeups and suspend aborts per hour, cellular high-power transmit transitions, and hardware coulomb-counter energy drops.
- **Stats Cycle Reset Guard:** Automatically detects when Android's cumulative power statistics reset after an audited night or standby window and displays a clear warning banner so post-reset morning activity is never misattributed to overnight drain.
- **Wi-Fi Wakeup Attribution & Burst Detection:** Surfaces how much Wi-Fi wakeup traffic comes from unattributed LAN/router packets versus Android apps, and flags apps triggering rapid periodic wakeup bursts.
- **Standby Forensics Strip:** Displays CPU Awake %, Wi-Fi Wakes and Aborts, Coulomb Drop / Cellular High-TX, and Unattributed Wi-Fi % directly beneath the main KPI cards.

### Changes & Improvements
- **Accurate Historical & App Comparisons:** Historical report and per-app comparisons now include in-window CPU awake time, Wi-Fi wakeup rates, and whether a report's cumulative stats had reset.
- **Preserved Event Log Coverage:** High-frequency CPU running state toggles no longer crowd out meaningful app wakelocks, jobs, syncs, alarms, and GPS events in the timeline window.

---

## Version 2.0.1 - 2026-12-03

### New
- **Unified Investigation Workspace:** Replaced the separate legacy chat tab on single-report views with one unified interactive agent panel that shares context across Full Timeline, Night Standby, Screen-Off, and Custom scopes via a Focus Scope selector.
- **Agent Brain Standing Rules & Hygiene:** Added dedicated standing monitoring rules that stay pinned and protected from routine overwrites, alongside automatic cleanup of stale unpinned hypotheses after five reports.
- **Historical App & Scope Tools:** The agent can now inspect per-app drain across previous bug reports and pull telemetry for any scope on demand.
- **Dark & Light Themes:** Added an application-wide Dark/Light theme switcher in the header and settings.
- **3-Segment Version Display:** Extended the header badge and health status to show full `2.0.1` semantic versioning.

### Changes & Improvements
- **Explanatory Report Titles & Unified Library:** Generated reports now carry descriptive titles showing scope, drain rate, total drop, and focus, with one-shot and interactive versions unified in the report library and canvas.
- **Manual Agent Start by Default:** Opening a report or switching scopes no longer launches the agent automatically unless you enable auto-start in settings.
- **Chronological Agent Activity & Brain Drawer:** Agent Brain updates appear inline with each investigation step, with an expandable Brain summary drawer directly below Context Occupancy.
- **Device Timezone Conversion:** Timestamps across reports, artifacts, messages, and Agent Brain entries now convert into your configured device timezone instead of showing raw UTC.
- **One-Shot Activity Scroll:** Sending a new prompt or answer scrolls once to the active agent turn so you see activity begin without locking your scroll position afterward.

### Fixes
- Fixed duplicate `v1` one-shot report entries when seeding legacy analyses.
- Fixed mid-turn context compaction and duplicate tool-call loops on lighter models.
- Fixed message edit box sizing, light-mode terminal command contrast, and composer button overlap.

---

## Version 2.0.0 - 2026-11-28

### New
- **Modern Web Interface & Unified Server:** Rebuilt the application as a responsive single-page web interface backed by a dedicated API server on port 8088, replacing the legacy single-page runner.
- **3-State AI Consultation Workspace:** Switch between side-by-side resizable split panes, stacked layout, or a draggable floating chat window whose size and position are remembered across sessions.
- **Hover-Peek & Resizable Report Sidebar:** Resize or collapse the report sidebar with automatic persistence and hover-peek access.
- **Live LLM Model Probing:** Check which models are actually reachable with your configured API keys directly from the settings dialog, using custom searchable dropdown selectors.
- **Interactive Audit Formatting:** Device configuration audits, comparisons, and syntheses now render with structured tables and copyable terminal command blocks.
- **Wi-Fi Router Controls:** Added fast roaming and transmit power controls to Wi-Fi router profiles so AI audits account for your exact network configuration.
- **Upload Name Preview & Editing:** Preview and customize the report display name before importing a bug report archive.
- **Multi-Arch Container & NAS Support:** Added automated multi-architecture container images (`amd64` and `arm64`) and a ready-to-use Synology Container Manager template.

### Changes & Improvements
- **Grounded Scoped Diagnostics:** Scoped diagnoses (Night Standby, Screen-Off Only, and Custom Time Window) now stay anchored to verified timeline activity within the selected window.
- **Stricter Actionable Guidance:** AI prompts enforce package verification and defensive ADB commands so recommendations match real installed packages.
- **Token & Cost Accounting:** Breakdown and activity-over-time views now sort by the latest report and activity timestamps first.
- **Responsive Layout & Theme Polish:** Improved header wrapping, chart tooltip legibility on dark backgrounds, and custom confirmation/error dialogs.
- **Legacy Streamlit Archived:** Moved the original 1.0 interface to the legacy archive folder while keeping full compatibility with existing SQLite databases.

### Fixes
- Fixed report markdown export behavior and prevented narrow-screen overlap in the chat header.
- Fixed a UI rendering issue in the device profile view and expanded dropdown popovers to fit long model names cleanly.

---

## Version 1.0.0 - 2026-10-07

### New
- **Android Bug Report Diagnostics:** Parse Android bug reports and battery/system dumps to extract battery discharge timelines, power consumers, and partial wakelocks.
- **Multi-Scope Analysis:** Inspect Full Timeline, Night Standby (with dedicated Bedtime and Wake-up pickers), Screen-Off Only, and Custom Time Window slices.
- **AI Diagnostics & Hierarchical Chat:** Generate cached per-scope AI analyses and ask follow-up questions in dedicated, forkable conversation threads with explicit bug report timestamps.
- **Device Profile & Settings Audit:** Import device property and system settings dumps to cross-reference battery drain against existing device hardening and Doze states.
- **Wi-Fi Router Environment Profiling:** Register home/office Wi-Fi routers with AI-assisted specification discovery and retry handling for high-demand errors.
- **Comparative Analysis & Master Synthesis:** Compare multiple battery sessions side by side and generate an executive retrospective synthesis across reports.
- **Multi-Provider LLM Support & Token Ledger:** Connect Google Gemini, OpenRouter, OpenAI, Anthropic, Groq, Ollama, LM Studio, or custom model IDs with per-action token and USD cost tracking.
- **One-Click Launchers:** Added cross-platform startup scripts for macOS, Linux, and Windows.
