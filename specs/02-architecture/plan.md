# Architecture Plan (plan.md)

| Attribute | Value |
|---|---|
| Version | 0.1.0 DRAFT (Milestone 2, SDD). **Not approved.** |
| Scope | The *how*: components, flow, interfaces, controls. No application code, no migrations, no deployment. |
| Inputs | `specs/01-requirements/spec.md` (SPEC), `constitution.md` (CON), `process-studio/process-blueprint.md` (BP), `specs/03-agent-schemas/*.schema.json` (SCH), `FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf` (PDF, slides cited by title) |
| Labels | **CONFIRMED** (stated in a source) / **DERIVED** (consequence of confirmed facts) / **PROPOSED** (this plan's design proposal, not approved; equals RECOMMENDED elsewhere) / **UNRESOLVED** (see `specs/07-open-decisions/decisions.md`, "DEC") |
| Gate | Implementation remains blocked: DEC D-01 (five schemas vs four agents) and D-04 (MCP details) are open (AGENTS.md section 3, CON 1.4). |

Everything in this document that is not labelled CONFIRMED is a proposal. Nothing here has been built, connected or tested.

## 1. Architecture overview

CONFIRMED (PDF "Solution Architecture"): five client channels feed a sequential four-agent pipeline (Triage, Evidence, Policy, Draft). Agents use an MCP tool layer of four tools. A Monitoring Workbench provides human-in-the-loop governance. Context Studio, Process Studio, Postgres and IBM Bob/ICA form the knowledge and tooling foundation.

```mermaid
flowchart LR
    CH["Channels (CONFIRMED)<br/>Branch, Call Centre, Mobile App, Email, Social Media"] --> ORCH
    subgraph ORCH["Orchestration (PROPOSED boundary; trigger UNRESOLVED D-19)"]
        TRI["1 Triage"] --> EVI["2 Evidence"] --> POL["3 Policy"] --> DRA["4 Draft"]
    end
    subgraph MCP["MCP tool layer (names CONFIRMED; interfaces UNRESOLVED D-04)"]
        SQE["secure-query-executor"]
        CBH["context-broker-hybrid-query"]
        NS["notification-service"]
        AL["audit-logger"]
    end
    ORCH -.-> MCP
    DRA --> WB["Monitoring Workbench<br/>Human Validation Panel"]
    WB -->|Approve and Dispatch| NS
    WB -->|Request Agent Re-triage| TRI
    WB -->|Escalate to Investigations| INV["Investigations"]
    CBH --> CS["Context Studio<br/>ctx_4c451098f9e1 (synthetic)"]
    SQE --> PG[("Postgres")]
    SQE --> T24["Temenos T24"]
    EVI -. "path UNRESOLVED D-04" .-> EXT["CAMS / Salesforce / Verint"]
```

Design principles carried from CON: spec before code (Art. 1); no invented rules (Art. 2); human oversight and fail-safe routing (Art. 4.4, 5); full auditability (Art. 6); security rules (Art. 7).

## 2. Agent responsibilities and boundaries

Agent set: **four** (CONFIRMED). A fifth agent is **not defined and not invented** (D-01). No orchestrator, review or monitor agent is added by this plan; orchestration (section 3) is a *system function*, not an agent, and whether the briefing's fifth schema refers to it is open (D-01).

| Agent | Responsibilities (source) | Must not do | Output contract |
|---|---|---|---|
| Triage (ATS1-ATS6) | Intent extraction, P1/P2/P3 SLA, vulnerability flag, sentiment score, channel weighting, routing (PDF "Solution Architecture"; BP 3.3.1) | Query evidence systems; match DISP rules; compute redress; draft letters; dispatch | `triage.schema.json` |
| Evidence (ATS7-ATS11) | T24 query and 90-day log, CAMS card disputes, CRM case history, Verint call transcripts, compile evidence package | Change any Triage flag; interpret policy; compute redress; draft letters | `evidence.schema.json` |
| Policy (ATS12-ATS16) | FCA DISP matching, redress calculation, liability adjudication, precedent search, SOP cross-check | Re-triage; fetch new evidence from source systems; draft letters; decide STP or dispatch | `policy.schema.json` |
| Draft (ATS17-ATS22; ATS21/22 ownership DERIVED, D-12) | STP eligibility, resolution letter, redress packaging, audit trail build, submit for human review, dispatch trigger | Alter upstream values; invent outcomes or redress; dispatch before the review gate is cleared | `draft.schema.json` |

Cross-agent rules (CONFIRMED/DERIVED from CON 4.2-4.4): an agent performs only its contracted responsibilities, never edits upstream values, carries flags `vulnerable`, `legal_threat`, `fca_deadline_lt_48h` unchanged, and returns explicit status (gap, ambiguous, unknown) instead of guessing. The "only Triage sets flags" convention (AGENTS.md 6.4) is a project convention; legal-threat and deadline ownership are open (D-09, D-10).

## 3. Execution sequence

Sequential order is CONFIRMED. Everything inside a step is PROPOSED.

```mermaid
sequenceDiagram
    participant IN as Intake (trigger UNRESOLVED D-19)
    participant O as Orchestrator (PROPOSED)
    participant T as Triage
    participant E as Evidence
    participant P as Policy
    participant D as Draft
    participant AL as audit-logger
    participant W as Workbench
    IN->>O: complaint event
    O->>T: run
    T->>AL: audit entry
    T-->>O: triage handoff (validated vs triage.schema.json)
    O->>E: run
    E->>AL: audit entry
    E-->>O: evidence handoff (validated)
    O->>P: run
    P->>AL: audit entry
    P-->>O: policy handoff (validated)
    O->>D: run
    D->>AL: audit entry (must succeed before routing)
    D-->>O: draft handoff (validated)
    O->>W: to = human_review (all cases while D-05 open)
```

Sequence rules:
1. Each handoff is validated against its schema before the next agent starts (CON 4.5, SPEC FR-36). Invalid output is a failure routed to the exception queue (PROPOSED, FR-41).
2. Evidence sub-queries (T24, CAMS, Salesforce, Verint) may run in parallel; this is PROPOSED and open (D-19).
3. Because auto-dispatch is disabled until D-05 is resolved (CON 5.3), the Draft handoff in this plan always has `to = human_review`. The `dispatch` branch is specified in the schema but is **not enabled**.
4. A vulnerable (or `unknown`) case continues through the pipeline carrying the flag and is blocked from dispatch (PROPOSED reading of BR-01; halt-at-detection vs block-at-dispatch is open, D-13).

## 4. Data flow and handoff sequence

| # | Handoff | Schema | Key payload | Review-relevant fields |
|---|---|---|---|---|
| H1 | Triage -> Evidence | `triage.schema.json` | channel, channel_weighting (null until D-20), intent{category, confidence}, priority{tier, sla_hours}, vulnerability{status, markers, human_review_hard_stop}, sentiment{score}, legal_threat_flag, routing{handler} | `flags`, `human_review_reasons` |
| H2 | Evidence -> Policy | `evidence.schema.json` | triage_context, evidence_package (4 sources, T24 `window_days = 90`), completeness, evidence_gap | `evidence_gap` => `completed_with_gaps` + `evidence_gap` reason |
| H3 | Policy -> Draft | `policy.schema.json` | recommendation{determination, outcome, confidence, fca_disp_citations, liability, reasoning_summary, competing_citations}, redress, precedents, sop_crosscheck, carry_forward | `exceeds_hitl_threshold`, `policy_ambiguous`, `authority_unresolved` |
| H4 | Draft -> Human review / dispatch | `draft.schema.json` | stp, letter (reference only), redress_package, hard_stops, human_review_required, decision_pathways_available, dispatch | `to`, `audit_refs` (minItems 1) |

Envelope fields common to all four (SCH): `schema_version` 0.1.0, `handoff_id`, `complaint_id` (format UNRESOLVED, N-09), `correlation_id`, `from_agent`/`to_agent` or `to`, `status` (`completed`, `completed_with_gaps`, `failed`; RECOMMENDED), `timestamps`, `confidence` (0-1, provisional, D-06), `evidence_refs`, `audit_refs`, `mcp_calls[] {tool, call_ref}`, `flags`, `human_review_reasons`, optional `errors[] {code, detail_ref}`.

Known schema limitations (not edited; frozen per CON 1.3): no "undetermined" priority or category (N-18); Policy/Draft schemas do not carry category or priority (N-19); `triage_context` omits `fca_deadline_lt_48h` (carried in `flags`, I-09).

Data minimisation (DERIVED from CON 7.9, D-21): handoffs carry references (`evidence_refs`, `draft_ref`, `marker_ref`), not raw transcripts, transaction rows or letter bodies.

## 5. Proposed MCP integration architecture

Tool names are CONFIRMED (PDF "Solution Architecture"). Everything else is PROPOSED and recorded in `specs/05-mcp-contracts/*.yaml`. **These YAML files are interface specifications, not evidence that any MCP server exists or is connected.** Spec file names are by owning agent (`triage`, `evidence`, `policy`, `draft`), as requested; each file therefore describes how one agent uses the four confirmed tools.

| Tool (CONFIRMED) | Confirmed role | Proposed consumers (DERIVED, N-17) | Spec file(s) |
|---|---|---|---|
| `context-broker-hybrid-query` | vector + graph retrieval over Context Studio | Triage, Policy, Draft | triage, policy, draft |
| `secure-query-executor` | Postgres / T24 | Triage (complaint tables, if needed), Evidence | triage, evidence |
| `audit-logger` | tamper-proof ledger | All four agents; Workbench | all four |
| `notification-service` | Email / SMS / Push | Draft (dispatch, only after review gate; disabled while D-05 open) | draft |

Proposed integration rules:
- Agents never call source systems directly; every external access passes through an MCP tool (BR-15 and FR-35).
- Each agent receives only the tools it needs (least privilege, security.md section 6); the per-agent mapping is itself unapproved (N-17).
- Every call returns a `call_ref` that is stored in the handoff `mcp_calls[]` and in the ledger (FR-35).
- CAMS, Salesforce and Verint access paths are **not mapped to any tool** by any source (D-04). The Evidence spec marks these as `UNRESOLVED` and requires the Evidence Agent to report `unavailable` rather than substitute another route.
- Endpoint URLs, authentication credentials and request/response wire formats are not defined by any source and are left as `UNRESOLVED` in the YAML.

## 6. Context Studio integration

CONFIRMED: Context Studio holds bank profile, IT API schemas, FCA DISP rules and historical precedents as a queryable knowledge graph; "Every agent call routes through this graph" (PDF "Step 1"); context `ctx_4c451098f9e1` holds the ontology (ATS1-ATS22) and **synthetic** datasets (CS-DATA). Integration with IBM Bob is via MCP (PDF "Step 3").

PROPOSED rules:
1. Policy conclusions, DISP citations, redress scale, authority values, vulnerability marker references and brand-voice examples are retrieved through `context-broker-hybrid-query` and carried as `source_ref` (policy citation) or `marker_ref` / `grounding_refs`. Model memory is not a source of regulatory text (CON 4.1).
2. An empty or conflicting result yields `determination = ambiguous` (Policy) or `vulnerability.status = unknown` (Triage); the agent never fills the gap from memory.
3. Synthetic datasets (`complaints.csv`, `resolutions.csv`, `ground_truth_300.csv`) are never used as policy or as a baseline (BP 0.3, D-23). Their `authority_band` or `human_review_reason` columns are not adopted as rules (D-07).
4. The briefing's DoD requires 3+ validated hybrid queries and a JSON-LD export in `/context-studio/`. That export folder does not exist and is out of scope for this milestone (SPEC section 11).

## 7. External system integration points

| System | Data (CONFIRMED, PDF "Step 1") | Access path | Status |
|---|---|---|---|
| Temenos T24 | Balances, overdraft, fee ledger; 90-day transaction log | `secure-query-executor` ("Postgres / T24") | Tool named; interface UNRESOLVED (D-04) |
| FIS CAMS | Debit/credit authorisations, chargebacks | none stated | UNRESOLVED (D-04, N-17) |
| Salesforce FSC CRM | Case history, interaction log, KYC | none stated | UNRESOLVED (D-04, N-17) |
| Verint IVR | Call recordings, speech-to-text transcripts | none stated | UNRESOLVED (D-04, D-21) |
| Postgres | Normalised complaint and resolution tables; audit data | `secure-query-executor` | Tool named; schema out of scope (no migrations) |
| REST APIs | `/accounts`, `/transactions`, `/cards`, `/customers` named in PDF "Step 1" | not mapped to any tool | UNRESOLVED; not used by this plan |
| `notification-service` | Email / SMS / Push dispatch | MCP tool | disabled until D-05 and review gate |

No credentials, hostnames or endpoints are defined here.

## 8. Human-in-the-loop pathways

CONFIRMED (PDF "Step 4"): three decision pathways, interactive redress adjustment with mandatory justification (BR-14), inline letter editor, auto-triggered alerts for vulnerable customer, legal threat flag and FCA deadline < 48 h (BR-13).

```mermaid
flowchart TD
    A["Draft handoff"] --> V{"vulnerable or unknown?"}
    V -->|yes| H["Human review (hard-stop, BR-01)"]
    V -->|no| R{"redress strictly above 150 GBP? (BR-02)"}
    R -->|yes| H
    R -->|no| O{"legal threat, deadline < 48h, evidence gap,<br/>policy ambiguous, authority unresolved, failure,<br/>STP not eligible?"}
    O -->|yes| H
    O -->|no| S["STP-eligible: dispatch semantics UNRESOLVED (D-05)<br/>PROPOSED: still routed to human review"]
    S --> H
    H --> AP["Approve and Dispatch"]
    H --> RT["Request Agent Re-triage"]
    H --> ES["Escalate to Investigations"]
    AP --> NS["notification-service"]
    RT --> TRI["Triage (prior run retained in audit trail, FR-42)"]
```

Notes: "Reject" as a reviewer action is not one of the three confirmed pathways (D-11). FOS referral and Internal Ombudsman mapping is open (D-11). The three controls £150 (BR-02), £50/£250/£1,000 (BR-10) and £25/£200/£500 (BR-09) are never merged; the display of required authority follows FR-40 and shows "authority unresolved" while D-07 is open.

## 9. Security, privacy and audit considerations

All items are CONFIRMED organisational policy (`security.md`, NFR-04) unless marked PROPOSED.

| Area | Control |
|---|---|
| Secrets | No hardcoded secrets; environment variables or vault; `.gitignore` must exist before commits (it does **not** exist in the repository today). |
| Network | Services bind to `127.0.0.1` or specific internal IPs, never `0.0.0.0`; TLS >= 1.2 (1.3 preferred); certificate validation never disabled; timeouts mandatory. |
| AuthN/Z | SAML or OpenID Connect for users; RBAC checked on every request; least privilege per agent and per MCP tool (PROPOSED mapping, N-17). |
| Input/output | Allow-list validation, parameterised queries only, context-encoded output. |
| Errors | Generic client errors; detail only in server-side logs; no stack traces to users. |
| Data | Synthetic data only; `data_classification = synthetic` (NFR-07). PII/transcript retention UNRESOLVED (D-21); data minimisation applies; references instead of content. |
| Logging | Structured logs; never log PII, passwords, tokens or card data (security.md section 8). |
| Containers | Minimal Red Hat registry images, non-root, read-only root filesystem where possible, capabilities dropped (security.md section 2). |
| Dependencies | Latest stable, maintained, lock files committed, scanned. Briefing technology versions (PostgreSQL 15, Next.js 15) not verified against this rule (N-05). |
| Audit | `audit-logger` is a "tamper-proof ledger" (CONFIRMED description; schema UNRESOLVED, D-04). Every agent run, MCP call, review decision, override and dispatch is recorded. If the audit record cannot be written the case is not dispatched (PROPOSED, CON 6.2, `draft.schema.json` `audit_refs` minItems 1). |
| Vulnerable-customer data | Vulnerability status and marker references are sensitive; marker contents not defined (D-16). |

## 10. Error handling and retry considerations

All numbers are intentionally absent; timeouts, retry counts and backoff are `TBD` until D-04, D-19 and N-11 are resolved. Security rules require that timeouts exist.

| Failure | PROPOSED handling | Resulting review reason / status |
|---|---|---|
| Source system unavailable or empty | Record per-source status; no substitute source; set `evidence_gap` | `evidence_gap`, `completed_with_gaps` |
| Conflicting sources | List in `completeness.inconsistencies`; set `evidence_gap` | `evidence_gap` |
| Context Studio result empty/conflicting | Policy: `determination = ambiguous`, `outcome = null`, competing citations. Triage: `vulnerability.status = unknown` | `policy_ambiguous` / `vulnerability_undetermined` |
| Agent or MCP call failure after retries (policy TBD) | `status = failed`, generic `errors[].code`, exception queue | `agent_or_tool_failure` |
| Schema-invalid output | Reject handoff; do not start next agent; exception queue (FR-36, FR-41) | `agent_or_tool_failure` |
| `audit-logger` write failure | No dispatch; case held | `agent_or_tool_failure` |
| `notification-service` failure | Hold in review with `dispatch.status = failed` | n/a |
| Idempotency | Retries must reuse `handoff_id`/`correlation_id` and must not duplicate a dispatch (PROPOSED; mechanism UNRESOLVED) | n/a |

Retries never loosen a guardrail; a retry may not change a flag, a threshold or a review reason.

## 11. Observability and logging

CONFIRMED needs (PDF "Step 4"): per-agent latency and confidence scores in the Agent Execution Monitor; audit viewer with reasoning trace, MCP tool calls, data sources cited, FCA rule references; KPI cards (Total Active Cases, In-Flight Pipeline, P1 Breach Risk, Avg Redress Payout, STP Rate %).

PROPOSED: derive latency from the schema `timestamps` (received/completed/handoff); correlate everything by `correlation_id` and `complaint_id`; log structured events with codes, never content. "Reasoning trace" is stored as a reference, not embedded; its format is UNRESOLVED (D-04). The latency target (< 2 min) measurement is open (D-14).

## 12. Technology choices

| Item | Source | Status |
|---|---|---|
| Next.js 15 + Carbon Design System | PDF "Step 4" | CONFIRMED named; version currency N-05 |
| Python or Node.js agent orchestrator | PDF "Step 4" | CONFIRMED named; **choice open (N-04)**. This plan makes no choice. |
| PostgreSQL 15 + Prisma ORM | PDF "Step 4" | CONFIRMED named; version currency N-05 |
| MCP tool endpoints (x4) | PDF "Step 4" | CONFIRMED |
| Docker Compose (local), IBM GitHub | PDF "Step 4" | CONFIRMED |
| ICA Agentic Studio / Bob exposure of agents as MCP servers or Agent Cards | PDF "Step 3" | CONFIRMED method; distinct from the four tool-layer MCP tools |
| Anything else (queue, cache, framework) | none | Not proposed. Out of this plan until approved. |

## 13. Architecture decisions and unresolved dependencies

| ID | Decision | Status | Depends on |
|---|---|---|---|
| AD-01 | Four-agent sequential pipeline | CONFIRMED | n/a |
| AD-02 | Orchestration is a system function, not an agent | PROPOSED | D-01, D-19 |
| AD-03 | Schema validation at every handoff | PROPOSED (FR-36) | schemas |
| AD-04 | All cases route to human review while STP semantics are unresolved | CONFIRMED by CON 5.3 (auto-dispatch disabled) | D-05 |
| AD-05 | Vulnerable and `unknown` cases carry the flag through the pipeline and are blocked from dispatch | PROPOSED | D-13, N-20 |
| AD-06 | Exception queue for failures; no dispatch | PROPOSED (FR-41) | D-19 |
| AD-07 | References, not content, in handoffs and ledger | PROPOSED | D-21 |
| AD-08 | Per-agent MCP least-privilege mapping | PROPOSED | N-17, D-04 |
| AD-09 | Synthetic data is never policy or baseline | CONFIRMED (CON 2.5) | D-23 |

Unresolved dependencies that block build: D-01, D-04, plus D-05, D-06, D-07, D-08, D-09, D-10, D-16, D-18, D-20 (schema fields an implementation would have to guess; AGENTS.md section 3 item 2). See `specs/07-open-decisions/decisions.md`.

## 14. Traceability to requirements

| Plan section | Requirements (SPEC) | Rules / ACs |
|---|---|---|
| 1, 3 | BO-01, FR-01..FR-25, FR-36 | AC-01, AC-14 |
| 2 | FR-01..FR-25, CON 4.2 | AC-01, AC-16 |
| 4 | FR-35, FR-36, NFR-07 | AC-12, AC-16 |
| 5, 7 | FR-09..FR-12, FR-23, FR-35, C-04 | AC-12 |
| 6 | FR-14, FR-17, NFR-06, BR-15 | AC-08 |
| 8 | FR-24, FR-25, FR-31..FR-34, FR-38..FR-40, FR-42, BR-01, BR-02, BR-10, BR-13, BR-14 | AC-02..AC-05, AC-09..AC-11, AC-13 |
| 9 | NFR-04, NFR-05, NFR-07, NFR-10, AC-17 | AC-11, AC-17 |
| 10 | FR-13, FR-19, FR-41 | AC-06, AC-07, AC-11 |
| 11 | NFR-01, NFR-08, FR-26..FR-29 | AC-13, AC-14 |
| 12, 13 | C-03, NFR-09, NFR-13 | n/a |

Evidence of verification for every row is in `specs/06-evaluation/evaluation-matrix.md`. No criterion has been executed (status "Not executed").
