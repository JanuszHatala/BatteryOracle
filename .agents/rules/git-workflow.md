# Git Branching & Contribution Governance Rules

This repository strictly enforces the following git workflow and contribution rules:

## 1. Zero Direct Commits to `main`
- Direct commits to `main` are strictly forbidden.
- All development, fixes, refactorings, and documentation updates must occur on semantic branches:
  - `feat/...` for new features and enhancements
  - `fix/...` for bug fixes and patches
  - `chore/...` for build, CI, dependency updates, and maintenance
  - `docs/...` for standalone documentation updates

## 2. Mandatory Identity Rule
- Every commit author and committer identity must strictly match:
  - **Name**: `Janusz Hatala`
  - **Email**: `janusz.hatala@gmail.com`
- Under no circumstances may corporate or other personal accounts (e.g. `januszhatala-tb` / `janusz.hatala@timebook.net`) appear in commit history, PRs, or repository configurations.
- Verify prior to committing:
  ```bash
  git config user.name "Janusz Hatala"
  git config user.email "janusz.hatala@gmail.com"
  ```

## 3. Local Testing Prior to Push
- All tests and compilation checks must pass locally before pushing to remote:
  ```bash
  pytest -v
  python -m compileall api_server.py schemas.py telemetry_service.py db.py parser.py llm_manager.py web_search.py tests/
  ```
- When `frontend/` files are modified, also verify the production build locally before pushing:
  ```bash
  cd frontend && npm run build
  ```

### Local-First & Low-CI-Burn Workflow
- Run tests and builds locally before pushing; push to remote only when ready for PR review/merge rather than after every intermediate edit.
- When working across multiple local AI threads on the same machine, share changes locally (`git rebase` or `git cherry-pick` between local feature branches) instead of pushing intermediate commits just to sync threads.
- Keep `main` clean and follow the branching and PR rules in this file.

## 4. Knowledge Base & Release Sync Protocol
- Follow [knowledge-base.md](./knowledge-base.md) on every branch:
  - Keep `docs/kb/` (`FEATURES.md`, `DECISIONS.md`, `BACKLOG.md`, `CHANGELOG.md`) synchronized in the same branch/PR as code changes.
  - For every released version (version bump, release PR, or `v*.*.*` tag):
    - Update `RELEASE_NOTES.md` with plain-language user notes for the published version.
    - Update `docs/kb/INDEX.md` (`Current Version`) and `docs/kb/CHANGELOG.md` (promote `[Unreleased]` entries to the new dated version section).
    - Verify the version string matches across `api_server.py`, `frontend/package.json`, `docs/kb/INDEX.md`, `docs/kb/CHANGELOG.md`, and `RELEASE_NOTES.md`.

## 5. Pull Request Protocol
- Push semantic branch to remote:
  ```bash
  git push -u origin <branch-name>
  ```
- Open a Pull Request targeting `main`:
  ```bash
  gh pr create --fill
  ```
- Wait for all CI checks (GitHub Actions `CI / Test and Build Verification`) to pass.
- Merge into `main` using squash or rebase merge via GitHub CLI or PR UI:
  ```bash
  gh pr merge --merge --delete-branch
  ```
- Switch back to `main` and pull updates:
  ```bash
  git checkout main
  git pull origin main
  ```
