# Feature Backlog & Postponed Scope

## Planned / Postponed Features

- **OpenRouter Jev System-One Decision Gate Adapter:** Optional non-generative HTTP adapter for TypeSafe AI's `Jev` decision model on OpenRouter to perform ultra-cheap binary triage (e.g., deciding whether an anomaly requires user clarification or Brain archival) alongside the generative 3-role routing.
- **Multi-User SQLite Tenant Isolation (Phase 2):** Scope all 14 SQLite tables (`reports`, `devices`, `agent_sessions`, `agent_memory`, `device_brain_cards`, `agent_experiments`, etc.) by authenticated Cloudflare user email (`owner_email`) or isolated per-user databases, building on Phase 1 JWT identity and `admin`/`user` RBAC introduced in `2.0.62`.

## Known Technical Debt

- **Shared Version Source:** Version `"2.0.0"` is currently declared independently in [`api_server.py`](../../api_server.py) and [`frontend/package.json`](../../frontend/package.json). Keep both synchronized during releases (or centralize in a future release chore).
- **Root Requirements Still Include Legacy Deps:** [`requirements.txt`](../../requirements.txt) still lists `streamlit>=1.40.0` and `plotly>=5.18.0` for the retired [`legacy/app.py`](../../legacy/app.py) reference app, which increases Docker image build size unnecessarily for the FastAPI runtime.
- **GitHub Release Tags:** `.github/workflows/docker-publish.yml` supports `v*.*.*` semver tags, though `2.0.0` has been published from `main` without a corresponding `v2.0.0` git tag yet.
