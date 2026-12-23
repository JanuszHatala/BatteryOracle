# Repository Agent Instructions

Canonical git workflow, branching, and verification rules live in [.agents/rules/git-workflow.md](.agents/rules/git-workflow.md).
Canonical Knowledge Base and release-sync rules live in [.agents/rules/knowledge-base.md](.agents/rules/knowledge-base.md).
Project engineering memory starts at [docs/kb/INDEX.md](docs/kb/INDEX.md), and user-facing release history lives in [RELEASE_NOTES.md](RELEASE_NOTES.md).

## Key Rules Summary

- **Zero Direct Commits to `main`**: All work must happen on semantic branches (`feat/...`, `fix/...`, `chore/...`, `docs/...`) and land via Pull Request.
- **Mandatory Git Identity**: Every commit must use `Janusz Hatala <janusz.hatala@gmail.com>`.
- **Knowledge Base & Release Sync**:
  - Read `docs/kb/INDEX.md` (and relevant KB docs) before designing changes, and keep `docs/kb/` updated in the same branch/PR as code changes.
  - On every completed implementation with a successful build (and every release PR or `v*.*.*` tag), increment the 3rd SemVer segment (`MAJOR.MINOR.PATCH`), update [RELEASE_NOTES.md](RELEASE_NOTES.md), [docs/kb/INDEX.md](docs/kb/INDEX.md), and [docs/kb/CHANGELOG.md](docs/kb/CHANGELOG.md), and keep version strings synchronized across `api_server.py` (`APP_VERSION`) and `frontend/package.json`.
- **Local-First, Low-CI-Burn Workflow**:
  - Run `pytest -v`, `python -m compileall api_server.py schemas.py telemetry_service.py db.py parser.py llm_manager.py web_search.py tests/`, and `cd frontend && npm run build` (when `frontend/` changes) locally before pushing.
  - Push to remote only when ready for PR review/merge rather than after every intermediate edit.
  - When working across multiple local AI threads on the same machine, share changes locally (`git rebase` or `git cherry-pick` between local feature branches) instead of pushing intermediate commits just to sync threads.
