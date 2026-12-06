# BatteryOracle Knowledge Base

- **Current Version:** `2.0.26` (Port `8088`)
- **Platform / Stack:** Python 3.10-3.14 (FastAPI, Uvicorn, Pydantic v2, SQLite3, Pandas, LiteLLM, `ddgs`) + React 19 (TypeScript, Vite 6, Tailwind CSS v4, Recharts, `react-resizable-panels`) + multi-stage Docker (`linux/amd64`, `linux/arm64`)
- **Repository Rules:** [AGENTS.md](../../AGENTS.md), [git-workflow.md](../../.agents/rules/git-workflow.md), [knowledge-base.md](../../.agents/rules/knowledge-base.md)

## Document Map & Ownership

- [FEATURES.md](./FEATURES.md) - Canonical specification of current implemented capabilities.
- [BACKLOG.md](./BACKLOG.md) - Deferred features, future enhancements, and known tech debt.
- [DECISIONS.md](./DECISIONS.md) - Architectural Decision Records (`ADR-001`+).
- [CHANGELOG.md](./CHANGELOG.md) - Technical release index linking to [RELEASE_NOTES.md](../../RELEASE_NOTES.md).

### Deep Reference Docs

- [README.md](../../README.md) - Setup, ADB capture instructions, Docker, and Synology NAS deployment guide.
- [MIGRATION_SPEC_FASTAPI_REACT.md](../../MIGRATION_SPEC_FASTAPI_REACT.md) - BatteryOracle 2.0 FastAPI + React migration blueprint.
- [2026-10-12-fastapi-react-migration.md](../superpowers/plans/2026-10-12-fastapi-react-migration.md) - Phase 1-5 migration implementation plan.
- [2026-10-18-ai-configuration-audit-formatting.md](../superpowers/plans/2026-10-18-ai-configuration-audit-formatting.md) - `MarkdownView` and audit formatting plan.

## High-Level Architecture

- **Backend API & SPA Host:** [`api_server.py`](../../api_server.py) serves REST/streaming endpoints under `/api/v1/*` and compiled React static assets from `static/` on port `8088`, validated by [`schemas.py`](../../schemas.py).
- **Parsing & Telemetry Slicing:** [`parser.py`](../../parser.py) and [`telemetry_service.py`](../../telemetry_service.py) extract UID maps, `batterystats` power/wakelock data, discharge timelines, and scope-bounded KPIs.
- **Persistence:** [`db.py`](../../db.py) manages 14 SQLite tables (`BATTERY_ORACLE_DB_PATH`, defaulting to `data/battery_oracle.db` or `battery_oracle.db`) with non-destructive startup column checks and idempotent device backfills.
- **AI & Web Intelligence:** [`llm_manager.py`](../../llm_manager.py) orchestrates 3-role multi-provider LiteLLM routing (`primary`, `agent`, `compactor`), prompt templates, live model probing, and token/cost accounting; [`web_search.py`](../../web_search.py) runs DuckDuckGo (`ddgs`) package & battery-knowledge lookups.
- **Continuous Device Advisor, Raw Forensics & Live ADB:** [`agent_service.py`](../../agent_service.py), [`agent_tools.py`](../../agent_tools.py), [`agent_brain.py`](../../agent_brain.py), [`bugreport_archive.py`](../../bugreport_archive.py), and [`adb_service.py`](../../adb_service.py) power device-isolated continuous investigations, streaming raw `dumpsys` inspection, cross-day experiments, two-tier OS-revert memory, and safety-gated Wireless/USB ADB.
- **Frontend SPA:** [`frontend/src/App.tsx`](../../frontend/src/App.tsx) hosts 5 workspace views (`single`, `compare`, `profile`, `master`, `accounting`) and a 3-state AI chat layout (`split`, `stacked`, `floating`).
- **Legacy Archive:** [`legacy/`](../../legacy/) preserves the retired Streamlit 1.0 app (`app.py`, `run_legacy.sh`) for reference only.
