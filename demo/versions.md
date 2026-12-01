# Version record (T-1.3)

Checked on **2026-11-30** against PyPI JSON API, npm registry, endoflife.date and the Red Hat container catalog API (`catalog.redhat.com`). Rule: latest stable, not EOL, released within 6 months (`security.md` section 1). Deviations are listed explicitly in section 3. Nothing here is a bank fact; this is a DEMO build (decisions.md DS-01 to DS-05).

## 1. Components

| Component | Chosen | Latest stable seen | Status / last release | Licence | Lock file |
|---|---|---|---|---|---|
| Python (host and image) | 3.14 in images (`ubi9/python-314-minimal`); 3.15.2 on the dev host | 3.15.2 | 3.14 supported to 2030-10-31; 3.15 to 2031-10-31 | PSF | `backend/requirements.txt` (hashes) |
| SQLAlchemy | 2.1.9 | 2.1.9 | 2026-11-16 | MIT | `backend/requirements.txt` |
| Alembic | 1.20.1 | 1.20.1 | 2026-10-22 | MIT | `backend/requirements.txt` |
| psycopg (+binary) | 3.3.9 | 3.3.9 | 2026-11-12 | LGPL-3.0-only | `backend/requirements.txt` |
| pytest | 9.2.0 | 9.2.0 | 2026-10-27 | MIT | `backend/requirements-dev.txt` |
| ruff | 0.17.6 | 0.17.6 | 2026-11-19 | MIT | `backend/requirements-dev.txt` |
| mypy | 2.4.1 | 2.4.1 | 2026-10-28 | MIT | `backend/requirements-dev.txt` |
| pip-audit | 2.10.1 | 2.10.1 | 2026-06-10 | Apache-2.0 | `backend/requirements-dev.txt` |
| pixeltable-pgserver (test only) | 0.7.2 | 0.7.2 | 2026-11-03 | Apache-2.0 | `backend/requirements-dev.txt` |
| FastAPI, Starlette, pydantic, jsonschema, uvicorn, PyJWT | fastapi 0.165.0, starlette 1.10.0, pydantic 2.14.4, jsonschema 4.26.0, uvicorn 0.55.0, PyJWT 2.15.1 | same as chosen on 2026-11-30 | locked with hashes in Phase 2 | MIT / BSD / Apache-2.0 | `backend/requirements.txt` |
| MCP SDK (`mcp` 2.3.0) | **not used** | 2.3.0 | The four MCP tools are in-process Python mocks with MCP-compatible request/response shapes (see `tasks.md` deviations). No MCP transport is started. | n/a | n/a |
| httpx (FastAPI TestClient, test only) | 0.29.0 | 0.29.0 | Starlette 1.10 prints a deprecation warning that `httpx` in `TestClient` is deprecated in favour of `httpx2`. Cosmetic; tests pass. Not changed. | BSD-3 | `backend/requirements-dev.txt` |
| PostgreSQL | **18** (`registry.redhat.io/rhel9/postgresql-18`) | 19.0 (released 2026-11-19; no `rhel9` image found) | 18 supported to 2030-11-14 | PostgreSQL | n/a |
| Node.js | 24 (`ubi9/nodejs-24-minimal`) | 26.13.1 | 24 LTS, EOL 2028-04-30 | MIT | n/a |
| Next.js | **15.5.29** (briefing line) | 16.4.6 | 15.x last release 2026-11-03; **EOL 2027-01-31** | MIT | `frontend/package-lock.json` |
| React, React DOM | 19.3.1 | 19.3.1 | current | MIT | `frontend/package-lock.json` |
| `@carbon/react`, `@carbon/icons-react` | 1.121.0, 11.92.0 | same | 2026-11-26 | Apache-2.0 | `frontend/package-lock.json` |
| sass | 1.108.2 | 1.108.2 | current | MIT | `frontend/package-lock.json` |
| TypeScript | **5.9.3** | 7.0.2 | Next 15.5 type-checks through the JS compiler API; 7.x is the native port and was not tried. Recorded as V-8. | Apache-2.0 | `frontend/package-lock.json` |
| vitest | 5.1.2 | 5.1.2 | current | MIT | `frontend/package-lock.json` |
| postcss (override) | 8.5.34 | 8.5.34 | Next 15.5.29 pins 8.4.31, which `npm audit` flags (high). Forced to 8.5.34 through `overrides`; `npm audit` reports 0 vulnerabilities afterwards. Recorded as V-9. | MIT | `frontend/package-lock.json` |
| `@playwright/test` | 1.65.1 | 1.65.1 | 2026-11-29 | Apache-2.0 | **not installed** (no browser end-to-end run; see `tasks.md`) |
| Base images | `ubi9/ubi-minimal`, `ubi9/python-314-minimal`, `ubi9/nodejs-24-minimal`, `rhel9/postgresql-18`, `rhbk/keycloak-rhel9` | all listed as published in the Red Hat catalog on 2026-11-30 | catalog `last_update` 2026-11-27 to 2026-11-30 | Red Hat | n/a |

Not chosen yet (decided in the phase that needs them): rich-text editor, HTML sanitiser (DOMPurify is MPL-2.0 OR Apache-2.0).

## 2. Lock-file intent

- Python: `pip-compile --generate-hashes` from `backend/requirements.in` and `backend/requirements-dev.in`. Install with `pip install --require-hashes -r ...`.
- Node: `package-lock.json`, committed, installed with `npm ci`.
- Red Hat registry authentication is a host prerequisite (`podman login registry.redhat.io` or `docker login registry.redhat.io`). Credentials come from the environment or the credential store and are never committed.

## 3. Deviations and gaps (nothing is hidden)

| ID | Item | Detail |
|---|---|---|
| V-1 | Next.js 15 is not the latest stable | Latest stable is 16.4.6. The project owner fixed Next.js 15 and the briefing names it. 15.5.29 is actively maintained (released 2026-11-03) but reaches EOL on 2027-01-31, about two months after this check. `security.md` asks for the latest stable. Recorded as a known deviation; the upgrade path to 16.x is open and not taken here. |
| V-2 | PostgreSQL 18, not 15 and not 19 | The briefing names 15. 15 is supported to 2027-11-11 but is not the latest. 19.0 is the latest but no `rhel9/postgresql-19` image exists in the catalog. 18 is the newest major with a `registry.redhat.io` image. Resolves N-05 for the demo. |
| V-3 | Migrations are tested on PostgreSQL 16.15 locally | Docker, Podman and a system PostgreSQL are not installed on the dev host. Migration tests run on the embedded PostgreSQL 16.15 from `pixeltable-pgserver`. The Compose stack targets 18 and has **not** been started here. Migrations avoid features that are specific to 17 or 18. |
| V-4 | Python 3.15 on the dev host, 3.14 in images | 3.14 is the newest `ubi9` minimal Python image found (3.13 was not found; 3.12 exists). Code stays compatible with both. |
| V-5 | `detect-secrets` not used | Last release 2024-05-06, older than 6 months. `scripts/scan_secrets.py` (in this repo) replaces it. |
| V-6 | Image tags not pinned by digest yet | Digests need `registry.redhat.io` access, which is not available on this host. Tags are used with an `ARG` for later pinning. |
| V-7 | Image signatures and vulnerability scans not run | Needs a container engine and registry login. Listed as not executed. |
| V-8 | TypeScript 5.9.3, not 7.0.2 | Next 15.5.29 relies on the JavaScript compiler API. The build and `tsc --noEmit` pass on 5.9.3. 7.x was not tried. |
| V-9 | `postcss` override | The only `npm audit` finding (high) came from the `postcss` that Next 15.5.29 bundles. An `overrides` entry to 8.5.34 clears it. The override is a deviation from what the Next release was tested with; build and runtime smoke test pass with it. |
| V-10 | `next start` is not the production entry | `output: "standalone"` is used, so the container runs `node server.js`. `npm run start` still works but prints a warning. The smoke test on the dev host used `npm run start`. |
