# Architectural Decision Records

## ADR-001: FastAPI + React 19 SPA Replacing Streamlit
- **Status:** Accepted
- **Context:** The initial Streamlit 1.0 implementation (`legacy/app.py`) suffered from full-page reruns, rigid Emotion CSS overrides, and lack of native resizable split panes or draggable floating chat windows.
- **Decision:** Migrate the UI to a React 19 + TypeScript + Vite + Tailwind CSS v4 SPA served by a FastAPI REST backend (`api_server.py`, `schemas.py`), while reusing `parser.py`, `db.py`, `llm_manager.py`, and `web_search.py`.
- **Consequences:** Enables native 3-state chat layouts (`split`, `stacked`, `floating`), clean API contracts, and SPA routing; requires building `frontend/dist` into `static/` for single-port serving. See [MIGRATION_SPEC_FASTAPI_REACT.md](../../MIGRATION_SPEC_FASTAPI_REACT.md).

## ADR-002: SQLite Single-File Persistence with Non-Destructive Startup Migrations
- **Status:** Accepted
- **Context:** Users upgrade containers or switch between local and NAS deployments with existing `battery_oracle.db` files containing reports, chat threads, profiles, and token history.
- **Decision:** Keep SQLite (`db.py`) with `_resolve_db_path()` honoring `BATTERY_ORACLE_DB_PATH` (falling back to `data/battery_oracle.db` then `battery_oracle.db`), and run non-destructive `PRAGMA table_info` + `ALTER TABLE` checks in `init_db()` on FastAPI lifespan startup.
- **Consequences:** Zero-downtime schema evolution across existing databases without external DB services or migration runners; limits concurrent write scaling to single-node deployments.

## ADR-003: Unified Multi-Stage Docker Container on Port 8088
- **Status:** Accepted
- **Context:** Running separate frontend and backend containers complicates Synology DSM Container Manager setup and local self-hosting.
- **Decision:** Build `frontend/` in a Node 20 builder stage and copy `dist/` into `/app/static` inside a Python 3.12 runtime image (`Dockerfile`), serving both `/api/v1/*` and SPA fallback routes from Uvicorn on port `8088`.
- **Consequences:** Single container and single port (`8088`) for local Compose (`docker-compose.yml`), Synology NAS (`docker-compose.synology.yml`), and multi-arch GHCR releases (`linux/amd64`, `linux/arm64`).

## ADR-004: Grounded Scoped Telemetry & Device/Router Context Injection
- **Status:** Accepted
- **Context:** Unscoped bugreport summaries caused LLMs to hallucinate generic app names, miss window-specific wakeups, or recommend disabling settings already turned off on the device.
- **Decision:** Pre-resolve UID mappings to real packages (`replace_uids_safely`), aggregate timeline events inside the selected window (`aggregate_timeline_events_in_window`), and prepend the active device profile audit summary and active Wi-Fi router profiles (`parser.py`, `telemetry_service.py`, `llm_manager.py`).
- **Consequences:** Higher diagnostic precision and actionable ADB commands; increases prompt size when device profiles and multiple routers are active.

## ADR-005: Reusable GFM & Interactive Code Block Markdown Renderer
- **Status:** Accepted
- **Context:** Raw `ReactMarkdown` rendering flattened audit tables and shell commands, making ADB snippets hard to copy and tables prone to clipping.
- **Decision:** Standardize AI report rendering on `MarkdownView.tsx` + `CodeBlock.tsx` across diagnosis, profile audits, comparisons, and synthesis views, backed by prompt formatting rules in `llm_manager.py` and regression tests in `tests/test_markdown_audit.py`.
- **Consequences:** Consistent dark-theme GFM tables and copyable command blocks without altering raw `.md` exports.

## ADR-006: Local-First CI Governance & Semantic Branching
- **Status:** Accepted
- **Context:** Frequent intermediate pushes trigger unnecessary GitHub Actions builds and GHCR churn.
- **Decision:** Enforce zero direct commits to `main`, semantic branches (`feat/...`, `fix/...`, `chore/...`, `docs/...`), mandatory git identity (`Janusz Hatala <janusz.hatala@gmail.com>`), and local verification (`pytest -v`, `compileall`, `npm run build`) prior to pushing PRs.
- **Consequences:** Documented in [AGENTS.md](../../AGENTS.md) and [.agents/rules/git-workflow.md](../../.agents/rules/git-workflow.md); lowers CI burn and keeps `main` clean.

## ADR-007: Bugreport-Native Point-in-Time Config & Structured 1x Telemetry Persistence
- **Status:** Accepted
- **Context:** Relying on manual Device Profiles caused stale ground truth and inverted AppOps classifications, while naive line-scanning double-counted hardware mAh and truncated Partial Wakelocks.
- **Decision:** Extract point-in-time `appops`, `deviceidle`, `usagestats`, `settings`, and `netpolicy` plus structured 1x power/wakelock/wakeup data and compact `Battery History` timeline events directly into SQLite (`reports.config_snapshot_json`, `structured_telemetry_json`, `timeline_events_json`), with an idempotent backfill utility (`backfill_reports.py`).
- **Consequences:** Eliminates redundant ADB recommendations and 2x chart inflation; decouples scoped timeline analysis from raw `.zip` disk availability.

## ADR-008: Provider-Agnostic Interactive Agent, 3-Role Routing, & Bounded Two-Tier Agent Brain
- **Status:** Accepted
- **Context:** One-shot diagnoses lacked real-world user context (executed ADB commands, OS reverts, intentional exemptions) and dumped oversized telemetry blocks into prompts.
- **Decision:** Implement an SSE-streamed JSON-action agent loop (`agent_service.py`) with Progressive Disclosure, configurable tool autonomy (`agent_tools.py`), 3-role multi-provider routing (`Primary`, `Agent`, `Compactor`), live context occupancy + `/compact`/`/summarize`, and a two-tier Agent Brain (`agent_brain.py`: `<= 450`-token Tier-1 Core Device Card + searchable/auto-compacting Tier-2 `agent_memory`).
- **Consequences:** Works uniformly across Gemini, OpenRouter, OpenAI, Anthropic, Groq, and local Ollama/LM Studio while keeping token usage tightly bounded.

## ADR-009: Multi-Device Isolation, Continuous Device Advisor, Raw Archive Forensics & Safety-Gated ADB
- **Status:** Accepted
- **Context:** Scoping the Interactive Agent 1:1 to a single `report_id` made it behave like a second one-shot report generator rather than an ongoing investigator across multi-day bugreports, while mixing devices risked cross-contaminating Brain memory and experiments.
- **Decision:** Register each auto-detected `device_key` in a `devices` table (`db.py`) and isolate reports, Agent Brain, `agent_experiments`, raw archive quotas (`bugreport_archive.py`), and continuous `agent_sessions` per device while sharing `wifi_routers`. Keep One-Shot reports fast and deterministic on the left, while the right-hand Continuous Device Advisor tracks dynamic `(report_id, scope)` focus, auto-compacts stale report tool outputs on switch, streams raw `dumpsys` sections on demand, tracks cross-day experiments, and exposes container-ready Wireless/USB ADB (`adb_service.py`) with `adb_execute` locked behind `always_require_approval`.
- **Consequences:** Clear separation of roles between One-Shot reporting and continuous forensic investigation; requires `android-tools-adb` and persistent `/app/data/adb` + `/app/data/archives` storage in Docker.

## ADR-010: Cloudflare Access JWT Verification, Fail-Closed LAN Bypass & Phased RBAC
- **Status:** Accepted
- **Context:** Exposing BatteryOracle on the internet from a Synology NAS via an existing `cloudflared` container requires cryptographic origin verification so requests cannot bypass Cloudflare Access, while preserving convenient direct LAN access and avoiding an invasive 14-table multi-tenant rewrite in the same migration PR.
- **Decision:** Verify RS256 Cloudflare Access JWTs (`Cf-Access-Jwt-Assertion` or `CF_Authorization`) against Cloudflare JWKS in `auth.py` with `aud`, `iss`, `exp`, and optional `CF_ACCESS_ALLOWED_EMAILS`. Enforce a strict fail-closed LAN bypass that rejects bypass whenever `Cf-Ray`, `Cf-Connecting-IP`, `Cf-Access-Jwt-Assertion`, or a `CF_ACCESS_PUBLIC_HOSTS` hostname is present, or when client IP is outside `CF_ACCESS_BYPASS_CIDRS`. Ship Phase 1 RBAC (`admin` vs `user`, protecting `/api/v1/settings*` and `/api/v1/adb/*`) now and track Phase 2 per-user SQLite tenant isolation in [BACKLOG.md](./BACKLOG.md).
- **Consequences:** Safe co-location of `cloudflared` and `battery-oracle` on the same NAS; `/api/v1/health` remains open for container/Watchtower healthchecks; local development remains unaffected when `CF_ACCESS_ENABLED=false`.
