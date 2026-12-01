# Execution evidence and completion status

Recorded 2026-11-30. All data in test runs is synthetic and all rules are DEMO rules. The label set is not SME-adjudicated (`sme_adjudicated=N`). Results describe conformance to the demo scenarios, not real complaint accuracy or production performance.

## Repository audit

- Existing implementation: four deterministic agents under `agents/`; orchestration, review, API and in-process mock tools under `backend/app/`; PostgreSQL schema and Alembic migrations under `db/`; 300-case synthetic scenario generator under `db/seed/`; Next.js/Carbon Workbench under `frontend/`; contracts and specs under `specs/`; local scripts under `scripts/`; test suites under `tests/`.
- The process blueprint exists at `process-studio/process-blueprint.md` and identifies itself as a manually authored replacement, not Process Studio output. At audit start there was no Context Studio snapshot or Product/App Kit artifact. Read-only Context Studio JSON-LD snapshots and query evidence have now been added under `context-studio/`.
- The IBM ICA connection exposed the Clearview context `ctx_4c451098f9e1`, ontology versions V2 and reviewed V3, and 17 manually ingested synthetic/reference documents. The metadata reported zero extracted nodes and relationships for those uploads. Three read-only hybrid queries were run for business rules/review gates, the four-agent architecture/MCP names, and synthetic edge cases. All three returned without API errors, with graph traversals and semantic-source citations; the query evidence is recorded locally. The connector exposed no dedicated Context Studio export action, so the JSON-LD files are labeled as retrieved snapshots, not UI exports.
- The repository initially had no `README.md`; one was added during this audit. No `.git` directory is present, so git status, branch, commit and diff inspection could not run. Bob-specific changes cannot be identified from version history; the existing files were preserved. No schema, prompt contract, MCP contract, source PDF, or process blueprint was edited.
- The local demo launcher initially failed when invoked as documented because the repository root was not on Python's import path. The launcher now adds the root to `sys.path` and defaults to a new embedded database directory for each run so prior demo activity cannot leak into a fresh walkthrough.
- The PDF was inspected (14 pages). Its Definition of Done calls for five agent schemas while the architecture calls for a four-agent workflow; the project decision register resolves four agents only for the demo (DS-01), without claiming that the source-level five-schema criterion is met. D-04 is resolved only for the demo by local mocks (DS-02); no live MCP transport or banking integration is verified.

## Checks executed

| Check | Command | Result |
|---|---|---|
| Python full suite | `scripts/run.ps1 test:unit` | 275 passed, 0 failed, 1 existing Starlette/httpx deprecation warning. Rerun with local-socket permission after the sandbox blocked embedded PostgreSQL setup. |
| Updated 300-case evaluation | `scripts/run.ps1 eval:ground-truth` | 5 passed. 300 cases: 280 `PendingHumanReview`, 20 `ExceptionQueue`; 0 demo-label mismatches; 0 dispatches before human approval; four-agent invariant and audit-chain checks passed. |
| Python lint/format | `scripts/run.ps1 lint` | Passed after the evaluation changes. |
| Python types | `scripts/run.ps1 typecheck` | Passed after the evaluation changes: 64 source files. |
| Frontend unit tests | `npm test -- --run` (from `frontend/`) | 34 passed across 2 test files. |
| Frontend typecheck | `npm run typecheck` (from `frontend/`) | Passed. |
| Frontend production build | `npm run build` (from `frontend/`) | Passed; Next.js generated 11 routes. Carbon emitted feature-flag notices. |
| Premium responsive UI pass | Manual browser review at 390, 619, 820 and 1440 CSS pixels | Dashboard, complaint list/detail, and demo-rules pages reviewed. Mobile navigation remains reachable; the case detail stacks below 1056 px; demo-rules table scrolls within its own keyboard-focusable region; no page-level horizontal overflow observed. |
| Single-color pinned demo header | Manual browser scroll check on the complaints page | Removed the yellow global synthetic-data banner. The DEMO · synthetic data label remains in muted text inside the pinned navy header; scrolling keeps the single-color header at the top without a gap. |
| Audit page and fixed navigation recheck | Manual browser review at 604 CSS pixels; measured document, body, main, header and navigation widths | Audit entries reflow into labeled cards with all seven fields visible. The document, body, main and header navigation measured 604 px wide with no horizontal overflow; all six navigation links fit in the fixed header without horizontal scrolling. |
| Frontend checks after audit layout update | `npm test -- --run`, `npm run typecheck`, `npm run build` (from `frontend/`) | 34 tests passed and TypeScript passed. Production build compiled and generated all 10 static pages, then failed while Next.js copied standalone traced files into `.next/standalone` with Windows `EPERM` directory-creation errors. Build completion is not verified for this update. |
| Frontend production build retry | `npm run build` (from `frontend/`, after the sandbox denied standalone artifact writes) | Passed; Next.js generated all 10 routes and completed standalone output. |
| Standalone CSS delivery repair | `npm run build` with post-build static asset copy; `npm run start`; manual browser check at 1280 CSS pixels | Fixed the start command to run Next.js's standalone server and copy `.next/static` into `.next/standalone/.next/static`. Fresh login page loaded the Carbon and Clearview CSS (system font stack, navy demo banner, rounded card, shadow and canvas background); no horizontal overflow observed. |
| Demo sign-in recovery | `POST /api/session`, followed by authenticated `GET /api/proxy/kpis` with the returned cookie | Existing loopback demo API on port 8000 accepted a synthetic analyst token. Frontend returned HTTP 200 and an HttpOnly session cookie; authenticated KPI proxy returned HTTP 200 with data. Frontend start now defaults `BACKEND_URL` to `http://127.0.0.1:8000`. A second dev API launcher was not started because port 8000 was already occupied. |
| Frontend regression after visual changes | `npm test -- --run`, `npm run typecheck`, `npm run build` (from `frontend/`) | 34 tests passed, typecheck passed, and production build generated 11 routes. |
| Secret scan | `scripts/run.ps1 scan:security` | `scripts/scan_secrets.py`: no findings. |
| Python dependency audit | Included in `scripts/run.ps1 scan:security` | No known vulnerabilities. |
| PDF review | Extracted text from `FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf` | 14 pages inspected; key architecture and DoD slides located. |
| IBM ICA discovery | Context list, metadata, ontology schema and three hybrid queries for `ctx_4c451098f9e1` | Three query calls returned without API errors; source citations and query summaries are recorded under `context-studio/queries/`. No Context Studio mutation was performed. |
| JSON-LD snapshot integrity | Python `json.loads` over `context-studio/exports/*.jsonld` | Both snapshots parsed; V2 has 115 graph entries and reviewed V3 has 30. Each snapshot lists exactly the four defined agents. |
| Manual browser smoke check | Local Next.js + API at loopback | Dashboard, 300-row complaint list, vulnerable complaint detail/review gates, four-agent monitor and audit chain view rendered and their API calls returned HTTP 200. Audit view showed `OK` for 1,156 entries in the pre-existing local database; this is not evidence for a fresh launch. No reviewer decision or dispatch was triggered during this smoke check. |
| Fresh-launch pipeline UI check | `scripts/dev_stack.py`, Next.js dev server, browser at loopback | Fresh seed showed 300 `Received` cases. Opened `CMP-0001`, clicked **Run four-agent pipeline**, and observed `PendingHumanReview`, generated draft, redress-above-£150 gate, unresolved authority gate, and disabled Approve and dispatch. No human decision was taken. |
| Fresh-launch 300-case batch | `POST /runs/batch` with DEMO lead token, `{ all_received: true, limit: 300 }` | Processed 299 remaining cases after the first UI run: 279 `PendingHumanReview` and 20 `ExceptionQueue`, for 280/20 across all 300. The monitor showed the four expected agents. `/audit/verify` returned `ok`; dispatch audit items and complaints in `Dispatched` were both zero. This was a local synthetic demo run. |
| Audit after UI-started run | `GET /audit/verify` | `ok: true`, 4 entries checked, no bad sequence. Dispatch audit items: 0. |
| Fresh launcher endpoints | Local loopback | Backend OpenAPI and frontend login endpoints returned HTTP 200 after startup and migrations. |

The full Python suite was first attempted in the sandbox and reported 202 passed plus 73 database setup errors because loopback access was denied. The authorized rerun completed all 275 successfully. The retained report is `specs/06-evaluation/ground-truth-report.json`; it records dataset hash `7b6bae542182da530544415cdf4a388db8e34e740f8cb84987568f7138687df3`, evaluation run ID `036f14eb-7aef-4e87-931b-7e6c7f100303`, and report SHA-256 `4a69dea8e679a6b9f189935b33a80cca4ca019cb8eeeaaa209e1df03c79db571`. The test database is intentionally dropped after execution, so its evaluation rows/run ID are not durable deployment records.

## Requirements traceability

| Requirement | Source | Implementation/evidence | Status |
|---|---|---|---|
| Four-agent flow and frozen handoff contracts | PDF architecture; DS-01; `specs/03-agent-schemas/`, `specs/04-prompt-contracts/` | `agents/`, `backend/app/orchestrator.py`; full suite and end-to-end checks | Implemented and checked in demo |
| Mock MCP tool layer and no fabricated live integrations | DS-02; `specs/05-mcp-contracts/` | `backend/app/tools.py`, `mock_servers.py`, `notification.py`; tests | Mock behavior checked; real MCP transport not implemented/verified |
| 300 synthetic cases and separate demo labels | PDF DoD; PD-6; `db/seed/` | `tests/dataset/`, `tests/integration/test_seed.py`, `tests/e2e/test_full_run.py` | Seed and evaluation checks passed in embedded PostgreSQL |
| Human review, safety invariants, audit chain | BR-01/02/03; Constitution Articles 3–6 | `backend/app/review.py`, `orchestrator.py`; end-to-end checks | Checked for the demo scenarios |
| Next.js 15/Carbon workbench | PDF DoD; PD-4 | `frontend/src/`; 34 unit tests, TypeScript check and manual smoke check of dashboard, complaint list/detail, agent monitor and audit | Pages rendered and API calls succeeded in the existing local demo instance; full runbook and automated browser suite remain unverified |
| PostgreSQL persistence and migrations | PDF architecture; PD-5 | `db/migrations/`; database test suite | Embedded PostgreSQL tests passed; Compose PostgreSQL 18 not run |
| Context Studio JSON-LD export and three successful hybrid queries | PDF DoD area 1 | Retrieved V2 and reviewed V3 JSON-LD snapshots under `context-studio/exports/`; three successful read-only hybrid query records with top source citations under `context-studio/queries/` | Local snapshots and queries are checked; formal Context Studio UI export and Git commit could not be performed through the available connector/repository |
| Process Studio AS-IS/TO-BE with timings and routing-error data | PDF DoD area 2 | `process-studio/process-blueprint.md` manual replacement | Incomplete as a Process Studio deliverable; measured timing/routing data unresolved |
| Workbench/browser end-to-end validation | Tasks T-7.5 | Manual browser smoke check of core pages and a fresh-case click-through that starts a pipeline and verifies the updated review gate; no Playwright suite | Partially checked; filter-combination, XSS, delayed-refresh and full UI acceptance cases remain unverified |
| Performance report | Tasks T-7.6 | `scripts/run.ps1 eval:perf`; per-case and per-agent min/p50/p95/max in the JSON report | Command passed (5 tests); local test environment only; Compose was not exercised |
| Demo walkthrough and video evidence | PDF DoD; tasks T-7.8/T-7.9 | `demo/runbook.md` | Script written; seven UI walkthroughs and video not executed |

## Remaining work and execution limits

- The local run uses an embedded PostgreSQL 16 test server. Docker and Podman are not installed, so the Compose stack, RHEL PostgreSQL 18 image, container hardening, and fresh Compose reproduction were not checked.
- A manual visual smoke check covered five core views and the new in-app pipeline start flow. No Playwright browser tests are configured (`frontend/package.json` does not install Playwright), and the seven walkthroughs have not been run end to end.
- `scripts/run.ps1 eval:perf` uses the same 300-case measurement harness. It passed and the report includes min/p50/p95/max case and agent latency. These figures are not production evidence.
- `demo/runbook.md` has only been partially dry-run in the browser. The user-facing video, screenshots and evidence pack remain to be created.
- IBM ICA tools available in this session were read/query tools for context metadata/schema/hybrid query and event posting. Retrieved snapshots and query citations are recorded locally; no Context Studio mutation, Process Studio editing, Product/App Kit operation, or ingestion event was invoked. Existing IBM artefacts were not changed.
- This repository has no Git metadata, so current branch/working-tree status, Bob attribution, and frozen-file diff verification cannot be reported.

## Final status

**IMPLEMENTED BUT PARTIALLY VERIFIED.** The four-agent synthetic demo and its backend/frontend checks are present, and the full Python suite, updated 300-case evaluation, and performance target passed. The capstone submission is not complete: Context Studio export/query evidence, Process Studio deliverables, browser walkthrough/Playwright checks, Compose/container validation, and video/evidence-pack steps remain outstanding.
