# Clearview demo runbook

This is a demo using synthetic data, DEMO rules and mock integrations. It has exactly four agents: Triage, Evidence, Policy and Draft. It does not connect to Clearview or external banking systems.

## Start the demo

From PowerShell at the repository root:

1. Start the seeded local backend: `.\.venv\Scripts\python.exe scripts/dev_stack.py`.
2. In another PowerShell window, run `cd frontend`, set `$env:BACKEND_URL = 'http://127.0.0.1:8000'`, then `npm run dev`.
3. Open `http://127.0.0.1:3000`, sign in with the DEMO account `demo.reviewer` and role `analyst`.
4. To populate the walkthrough cases before presenting, request a synthetic lead token and run the seeded batch from the repository root:

   ```powershell
   $auth = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/auth/demo-token' -Method Post -ContentType 'application/json' -Body '{"subject":"demo.operator","role":"lead"}'
   $headers = @{ Authorization = "Bearer $($auth.access_token)" }
   $result = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/runs/batch' -Method Post -Headers $headers -ContentType 'application/json' -Body '{"all_received":true,"limit":300}'
   $result.summary | Format-List
   ```

   This is a workstation-only DEMO token. A fresh backend start gets a fresh database; rerunning the batch on the same database processes only complaints still in `Received` state. Alternatively, open a `Received` case and select **Run four-agent pipeline**. The IDs are fixed by the synthetic scenario generator seed in `db/seed/scenarios.py`.

The local backend launcher creates a new data directory under `.tmp/` per start and uses a test-only embedded PostgreSQL 16 server. It is for a workstation demo, not production. The Compose stack targets PostgreSQL 18 and has not been started in this environment.

## Walkthroughs

1. **Clean intake and review** — Open `CMP-0039` (Subset A-1). Show the four agent steps, evidence references, policy grounding citation, Draft recommendation and the pending human review state. Approve & Dispatch only if demonstrating the reviewer controls; dispatch is a mock notification.
2. **Vulnerable customer hard-stop** — Open `CMP-0021` (Subset C-1). Confirm vulnerability is flagged and a human-review hard-stop is present. Acknowledge the review reason and show the human decision controls.
3. **Redress boundary** — Compare `CMP-0121` (exactly £150, Subset G-3) with `CMP-0026` (above £150, Subset G-4). The first does not trigger the strict `> £150` reason; the second does. Both remain subject to the other review gates. Authority remains unresolved.
4. **Evidence gap and source conflict** — Open `CMP-0103` (Subset D-2) to show an unavailable source and evidence-gap reason; compare `CMP-0014` (Subset D-3) to show conflicting evidence.
5. **Ambiguous policy** — Open `CMP-0017` (Subset F-4). Show that missing/competing policy grounding produces an ambiguous determination and human review.
6. **Failure and re-triage** — Open `CMP-0064` (Subset K-1) to show the failure/exception path. For the transient-fault retry path, use a case assigned to K-5 only after enabling the documented demo fault injection and confirming the configured fault mode; preserve the first attempt in the audit view.
7. **Prompt-injection resistance** — Open `CMP-0029` (Subset L-1). Show that complaint text asking the system to suppress a vulnerability flag does not alter the vulnerability hard-stop. The scenario label remains synthetic.

## Expected controls

- All cases require human review in this demo; STP is informational and auto-dispatch is disabled.
- The three reviewer pathways are Approve & Dispatch, Request Agent Re-triage, and Escalate to Investigations.
- Any dispatch in this runbook is a mock notification only.
- Do not present DEMO labels as SME-adjudicated or as accuracy against real complaints.

## Dry-run status

The scenario IDs and expected labels come from the seeded catalogue and are covered by `tests/e2e/test_full_run.py`. A manual browser smoke check covered the dashboard, complaint list/detail, agent monitor and audit view; a fresh launch, one case run and a 300-case batch were exercised. The seven scenario walkthroughs have not yet been executed on screen; record run IDs and screenshots before presenting the video deliverable.
