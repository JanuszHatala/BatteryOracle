# Project Knowledge Base Enforcement Rule

`docs/kb/` is the canonical engineering memory of this repository, and root `RELEASE_NOTES.md` is the canonical user-facing release log. Keep both accurate on every task and with every released version.

## Mandatory Lifecycle

1. **Before Planning or Designing:**
   - Read `docs/kb/INDEX.md` and relevant sections of `FEATURES.md`, `DECISIONS.md`, and `BACKLOG.md`.
   - Do not re-propose rejected approaches or duplicate already-built groundwork (e.g. existing DB tables or backlog items).

2. **During Implementation (Every Feature, Fix, or Release Branch):**
   - Update `docs/kb/FEATURES.md` in place when user-facing behavior, UI flows, or data contracts change.
   - Record non-obvious architectural, schema, or dependency choices as a new `ADR-NNN` entry in `docs/kb/DECISIONS.md`.
   - When work is deferred for later, add or update an entry in `docs/kb/BACKLOG.md` immediately; prune items once shipped.

3. **On Every Completed Implementation With a Successful Build / Released Version (Version Bump, Release PR, or `v*.*.*` Tag):**
   - Increment the 3-segment SemVer patch number (`MAJOR.MINOR.PATCH`, e.g., `2.0.0` -> `2.0.1`) on every completed implementation with a successful build.
   - Update `RELEASE_NOTES.md` with a new section describing the released version in plain user language (New, Changes & Improvements, Fixes; zero class, method, variable, or file names).
   - Update `docs/kb/INDEX.md` (`Current Version`).
   - Update `docs/kb/CHANGELOG.md` by moving `[Unreleased]` entries into a dated `## [<version>] - YYYY-MM-DD` section and linking to `../../RELEASE_NOTES.md`.
   - Keep the version string synchronized across `api_server.py` (`APP_VERSION` used by FastAPI `version` and `/api/v1/health`), `frontend/package.json` (auto-injected into `Header.tsx` via `vite.config.ts`), `docs/kb/INDEX.md`, `docs/kb/CHANGELOG.md`, and `RELEASE_NOTES.md`.

4. **Before Committing / Opening a PR:**
   - Verify `RELEASE_NOTES.md` and `docs/kb/` updates are included in the same branch/PR as the code changes.
   - Verify file paths, version numbers, and symbol names cited in `docs/kb/` match the repository state.
   - Do not use em-dashes in KB or release notes files; use hyphens (`-`) or colons (`:`).
