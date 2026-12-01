# Constitution — Clearview Agentic Complaints Management

Governing principles for all specification, design and implementation work. Principles are binding. Where a principle cannot be satisfied from the sources, the item is recorded in `specs/07-open-decisions/decisions.md` and handled fail-safe (route to human review). Labels: CONFIRMED / DERIVED / UNRESOLVED / RECOMMENDED.

## Article 1 — Specification before code (CONFIRMED, PDF-OBJ)
1.1 No application code is generated until schemas, prompt contracts and MCP tool specs are complete and approved.
1.2 Artefact chain: `constitution.md` → `spec.md` → `plan.md` → `tasks.md` → implementation. Each artefact is approved before the next begins.
1.3 Contracts are frozen before implementation. A change to a frozen contract requires a recorded decision and a version bump.
1.4 The briefing requires five agent schemas but describes four agents. The fifth is not defined and shall not be invented. Implementation is blocked until decision D-01 is resolved.

## Article 2 — Truthfulness and provenance
2.1 Every fact carries a status: CONFIRMED, DERIVED, UNRESOLVED or RECOMMENDED.
2.2 No invented business rules, API endpoints, authentication details, regulatory interpretations, vulnerability markers, STP criteria or agent responsibilities.
2.3 Source wording and thresholds are preserved verbatim. DISP 1.4 and DISP 1.6 are used as stated in the briefing and are not independently verified (D-22).
2.4 Targets (e.g. < 2 min, 30–50%) are targets, not measured results. No test is reported as passed unless it was executed and evidenced.
2.5 Synthetic data is labelled synthetic and is never presented as production evidence.

## Article 3 — Business-rule invariants (CONFIRMED)
3.1 Vulnerable-customer detection triggers a mandatory human-review hard-stop (BR-01). Unknown vulnerability status is never treated as "not vulnerable".
3.2 Redress above £150 requires mandatory human review (BR-02).
3.3 STP requires confidence ≥ 90% (BR-03). STP eligibility never overrides 3.1 or 3.2.
3.4 SLA tiers: P1 4 h, P2 24 h, P3 72 h (BR-04..06).
3.5 DISP 1.4: 3-day communication; DISP 1.6: 8-week final response, as stated in the briefing (BR-07, BR-08).
3.6 Redress scale: £25 minor, £200 moderate, £500 severe (BR-09).
3.7 Delegated authority: Analyst £50, Lead £250, Manager £1,000 (BR-10).
3.8 The £150 review threshold and the delegated-authority limits are separate controls and are never merged or inferred from one another (D-07).

## Article 4 — Grounding and agent discipline
4.1 Policy, DISP and bank-profile facts are retrieved from Context Studio through `context-broker-hybrid-query` (BR-15). Model memory is not a source of regulatory text.
4.2 Four agents with fixed boundaries: Triage, Evidence, Policy, Draft. An agent performs only its contracted responsibilities and never edits upstream values.
4.3 Upstream flags (`vulnerable`, `legal_threat`, `fca_deadline_lt_48h`) are carried unchanged through every handoff.
4.4 When information is missing, ambiguous or conflicting, the agent returns an explicit status (gap, ambiguous, unknown) and routes to human review. Guessing is prohibited.
4.5 Every agent output validates against its JSON schema. Invalid output is a failure, not a partial success.

## Article 5 — Human oversight
5.1 Humans decide in three pathways: Approve & Dispatch, Request Agent Re-triage, Escalate to Investigations (CONFIRMED, PDF-S4).
5.2 A reviewer override of AI redress requires a mandatory justification note (BR-14).
5.3 Nothing is dispatched that has not cleared the review gate. Auto-dispatch of STP-eligible cases is disabled until D-05 is resolved.
5.4 The Workbench auto-alerts on: vulnerable customer detected, legal threat flag, FCA deadline < 48 h (BR-13).

## Article 6 — Auditability
6.1 Every agent run, MCP call, decision, override and dispatch is recorded via `audit-logger` (described as a tamper-proof ledger).
6.2 If the audit record cannot be written, the case is not dispatched (RECOMMENDED).
6.3 Audit trails show reasoning trace, MCP tool calls, data sources cited and FCA rule references (PDF-S4).

## Article 7 — Security and compliance (mandatory, `security.md`)
7.1 No hardcoded secrets; use environment variables or a vault; `.gitignore` present; no secrets in URLs or logs.
7.2 Services bind to `127.0.0.1` or specific internal IPs, never `0.0.0.0`; TLS ≥ 1.2 (1.3 preferred); certificate validation never disabled; timeouts mandatory.
7.3 Parameterised queries only; allow-list input validation; context-encoded output.
7.4 Generic client errors; detail only in server-side logs; no stack traces to users.
7.5 Authentication via SAML or OpenID Connect; RBAC; permission checks on every request; least privilege; secure/httpOnly/sameSite cookies.
7.6 Containers: Red Hat registry minimal images, non-root, read-only root filesystem where possible, capabilities dropped.
7.7 Dependencies: latest stable, actively maintained, licence compatible, lock files committed, vulnerability scanned.
7.8 Structured logging; never log passwords, tokens, PII or credit-card data.
7.9 PII and call-transcript retention is unresolved (D-21); data minimisation applies until resolved.

## Article 8 — Quality and change control
8.1 Every requirement is traceable to a source and to at least one test case (`specs/06-evaluation/evaluation-matrix.md`).
8.2 Minimal change: no features beyond the specification.
8.3 Existing files are never overwritten; `process-studio/process-blueprint.md` and the briefing PDF are read-only inputs.
8.4 Evaluation uses the 300-case ground truth defined for the capstone; labels are never invented or altered.

## Article 9 — Amendment
Amendments require a recorded decision in `specs/07-open-decisions/decisions.md` and approval by the project lead (approver identity: N-12).
