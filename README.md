# Clearview Complaints Management demo

This repository contains the four-agent synthetic demo required by the current project decisions. It is not a production banking system. The agents are deterministic Python engines, external banking and notification systems are mocked, and DEMO labels are not SME-adjudicated. See [the project decisions](specs/07-open-decisions/decisions.md) and [the task status](tasks.md) for the known gaps.

## Run locally on Windows

Prerequisites: Python 3.14+ and Node.js 24+. The checked-in `.venv` is local to the authoring workstation; create/install the locked Python dependencies as described in `demo/versions.md` if it is unavailable. Node dependencies are locked in `frontend/package-lock.json`.

1. From the repository root, start the seeded local API and embedded PostgreSQL:

   ```powershell
   .\.venv\Scripts\python.exe scripts/dev_stack.py
   ```

   The launcher creates a new embedded PostgreSQL data directory under `.tmp/` each time, starts Uvicorn on loopback port 8000, and seeds 300 synthetic complaints. Existing demo data is left intact. Stop it with Ctrl+C.

2. In a second PowerShell window, install frontend dependencies once if needed, then start Next.js:

   ```powershell
   Set-Location frontend
   npm ci
   $env:BACKEND_URL = 'http://127.0.0.1:8000'
   npm run dev
   ```

3. Open `http://127.0.0.1:3000`. The DEMO sign-in page allows choosing a demo role; this is a role-play stub, not real authentication. Use `demo.reviewer` and `analyst` for the reviewer walkthrough. See [the demo runbook](demo/runbook.md).

The local launcher uses test-only embedded PostgreSQL 16. For the hardened Compose stack (PostgreSQL 18), configure the variables in `.env.example` in an untracked `.env`, authenticate to `registry.redhat.io`, then use the `up`, `migrate`, and `seed` targets documented in `tasks.md`. Compose has not been verified in this environment.

## Checks

Run the existing project targets from the root:

```powershell
.\scripts\run.ps1 lint
.\scripts\run.ps1 typecheck
.\scripts\run.ps1 test:unit
.\scripts\run.ps1 test:e2e
.\scripts\run.ps1 eval:ground-truth
.\scripts\run.ps1 eval:perf
.\scripts\run.ps1 scan:security
```

Frontend checks run from `frontend/`:

```powershell
npm test -- --run
npm run typecheck
npm run build
```

The 300-case evaluation writes a synthetic-data report to `.tmp/full-run-report.json`. The checked report from this audit is [ground-truth-report.json](specs/06-evaluation/ground-truth-report.json). Reports identify their labels as DEMO, report mismatches without accuracy thresholds, and record test-environment latency. They are not production evidence. See [execution evidence](specs/06-evaluation/execution-evidence.md) for the checks actually run during the latest audit and known limitations.

## Scope and limitations

- Exactly four agents: Triage, Evidence, Policy and Draft. Do not add a fifth agent/schema; D-01 is resolved for this demo scope only.
- The four named tool interfaces are local mocks. No live Temenos, CAMS, Salesforce, Verint, Context Studio production data, or notification channel is connected.
- All cases require human review in this demo; STP does not trigger automatic dispatch.
- A manual browser smoke check covered the dashboard, complaint list/detail, agent monitor and audit view, including starting a pipeline from a fresh case. Read-only Context Studio JSON-LD snapshots and three query-source records are in `context-studio/`; the connector did not expose a formal export action. Process Studio output, automated Playwright tests, Compose/container validation, and the seven-step demo video/evidence pack remain outstanding.
- This implementation is not a substitute for SME, compliance, security, or production approval.
