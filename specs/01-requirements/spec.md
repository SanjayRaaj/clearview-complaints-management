# Specification — Clearview Agentic Complaints Management (spec.md)

| Attribute | Value |
|---|---|
| Version | 0.1.0 (Milestone 2, SDD) |
| Scope | The *what* and *why*. Technology choices are in `specs/02-architecture/plan.md`. |
| Sources | PDF = `FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf` (slides cited by title: CS, OBJ, BG, DOD, ARCH, S1–S4); BP = `process-studio/process-blueprint.md`; CS-DATA = synthetic datasets in Context Studio context `ctx_4c451098f9e1` |
| Status labels | **CONFIRMED** (stated in a source) · **DERIVED** (logical/arithmetic consequence) · **UNRESOLVED** (not in sources; see `specs/07-open-decisions/decisions.md`) · **RECOMMENDED** (design proposal needing approval) |
| Blocking item | **D-01**: briefing requires five agent schemas, describes four agents. Fifth not defined, not invented. |

## 1. Business context

Clearview Retail Bank plc: UK-regulated, founded 1882, 3.2 million customers, 420 branches, 12,400 staff, £38bn AUM; regulators FCA (conduct) and PRA (prudential); LSE: CLVW (CONFIRMED, PDF-CS/BG). Problem: 50,000+ complaints per month processed manually; FCA DISP breach risk is high; £12M potential fines in 2026 (CONFIRMED).

As-is pain points (CONFIRMED, PDF-BG): 7–10 day average resolution (FCA limit 8 weeks, SRC 3 days); 40% mis-routing on first triage; 60%+ analyst time on manual evidence gathering; £48 average cost per case; static-PDF policy look-up causing inconsistent redress; vulnerable customers (~14% of complaints) not consistently identified at intake.

Complaint intake mix (CONFIRMED, PDF-BG): Branch 22%, Call Centre 34%, Mobile App 21%, Email 14%, Social Media 9%. Categories: Duplicate charges & wrong fees 28%, ATM & payment failures 22%, Unauthorised transactions 18%, Mortgage & loan disputes 15%, Account closure & switching 10%, Data & privacy concerns 7%. Seasonal pattern: Dec/Jan surge, +40% volume (CONFIRMED, PDF-S1).

## 2. Business objectives

| ID | Objective | Target (target, not measured) | Status | Measurement definition |
|---|---|---|---|---|
| BO-01 | Replace manual processing with a four-agent swarm Triage → Evidence → Policy → Draft | End-to-end < 2 min per complaint | CONFIRMED target | UNRESOLVED (D-14): human-review time included? percentile vs average? |
| BO-02 | Reduce complaint cycle time | 30–50% reduction | CONFIRMED target | UNRESOLVED (D-14). Illustrative arithmetic only: 30–50% of a 7–10 day baseline ≈ 3.5–7 days (DERIVED, not a target). |
| BO-03 | Reduce cost per case | "2× cost savings" | CONFIRMED target | Interpretation UNRESOLVED (D-14). Baseline £48/case is CONFIRMED; no target cost is set here. |
| BO-04 | FCA DISP compliance | 100% | CONFIRMED target | UNRESOLVED (D-14): which obligations, which population. |
| BO-05 | Identify vulnerable customers reliably | Zero vulnerable-customer misses | CONFIRMED target | UNRESOLVED (D-14, D-16): needs the 13 markers and labelled ground truth. |
| BO-06 | Ground every agent decision in verifiable bank context | "Zero inference without factual basis" | CONFIRMED (PDF-S1) | Citation-traceability test TC-25. |
| BO-07 | Provide governed human oversight with full audit trail | Supervisor dashboard, inline approval, audit trails, vulnerable-customer guardrails | CONFIRMED (PDF-BG/S4) | Acceptance criteria AC-05..AC-12. |
| BO-08 | Specify before coding | All schemas, prompt contracts and MCP specs frozen before code | CONFIRMED (PDF-OBJ/BG) | Constitution Art. 1. |

## 3. Stakeholders and actors

| Actor | Role in the system | Source |
|---|---|---|
| Customer | Raises complaint through one of five channels; receives resolution via Email/SMS/Push | CONFIRMED |
| Vulnerable customer | Customer for whom FCA Consumer Duty vulnerability markers apply (13 categories; not enumerated, D-16) | CONFIRMED (existence); markers UNRESOLVED |
| Complaints Analyst | Human reviewer; delegated redress authority £50 | CONFIRMED (authority) |
| Team Lead | Delegated redress authority £250 | CONFIRMED (authority) |
| Manager | Delegated redress authority £1,000 | CONFIRMED (authority) |
| Supervisor | Uses the Monitoring Workbench dashboard ("Supervisor dashboard") | CONFIRMED |
| Four agents | Triage, Evidence, Policy, Draft | CONFIRMED |
| Fifth agent | Not defined | UNRESOLVED (D-01, BLOCKING) |
| Capstone reviewer | Evaluates SDD rigor (25%), Context Studio (20%), Process Studio (20%), Implementation (20%), Demo (15%) | CONFIRMED |

## 4. User stories

| ID | Story | Related FR | Status |
|---|---|---|---|
| US-01 | As a customer, I want my complaint accepted through any of five channels so that I am not forced into one channel. | FR-01 | CONFIRMED (channels) |
| US-02 | As an analyst, I want each complaint classified into a known category with a priority and SLA so that it reaches the right handler first time. | FR-02, FR-03, FR-06 | CONFIRMED |
| US-03 | As a supervisor, I want vulnerable customers flagged at intake and held for human review so that none is missed or auto-resolved. | FR-04, FR-24, FR-38 | CONFIRMED (BR-01) |
| US-04 | As an analyst, I want evidence from T24, CAMS, Salesforce CRM and Verint compiled automatically with per-source status so that I stop spending 60%+ of my time gathering it. | FR-09..FR-13 | CONFIRMED (sources) / RECOMMENDED (status fields) |
| US-05 | As an analyst, I want applicable FCA DISP rules, redress, precedents and SOP checks produced from the knowledge graph so that decisions are consistent. | FR-14..FR-19 | CONFIRMED |
| US-06 | As an analyst, I want a draft resolution letter in the bank's brand voice (empathic, legally precise, non-defensive) that I can edit inline. | FR-21, FR-32 | CONFIRMED |
| US-07 | As an approver, I want any redress above £150 routed to me for mandatory review so that large payouts are never automatic. | FR-39 | CONFIRMED (BR-02) |
| US-08 | As an analyst, I want to accept or override AI redress with a mandatory justification so that overrides are accountable. | FR-31 | CONFIRMED (BR-14) |
| US-09 | As a reviewer, I want three decision pathways (Approve & Dispatch, Request Agent Re-triage, Escalate to Investigations). | FR-33 | CONFIRMED |
| US-10 | As a supervisor, I want live KPIs (Total Active Cases, In-Flight Pipeline, P1 Breach Risk, Avg Redress Payout, STP Rate %) and a filterable complaint table. | FR-26, FR-27 | CONFIRMED |
| US-11 | As a supervisor, I want alerts when a vulnerable customer is detected, a legal threat is flagged, or an FCA deadline is under 48 hours away. | FR-34 | CONFIRMED (alerts); semantics UNRESOLVED (D-09, D-10) |
| US-12 | As an auditor, I want a full audit trail (reasoning trace, MCP tool calls, data sources cited, FCA rule references). | FR-23, FR-29, FR-35 | CONFIRMED |
| US-13 | As a supervisor, I want failed or incomplete cases placed in an exception queue and never dispatched. | FR-41 | RECOMMENDED (BP H8) |
| US-14 | As a capstone reviewer, I want an evaluation against a 300-case ground truth so that accuracy and safety claims are evidenced. | FR-37 | CONFIRMED (300-case requirement) |

## 5. Functional requirements

Priority: M = mandatory per source; S = RECOMMENDED. Owner column uses the four confirmed agents or system components. "BP ATS" refers to blueprint step names (grouping is DERIVED except ATS10 → EVIDENCE_AGENT).

### 5.1 Triage Agent (BP ATS1–ATS6)

| ID | Requirement | Status | Open items |
|---|---|---|---|
| FR-01 | Accept a complaint from Branch, Call Centre, Mobile App, Email or Social Media and record the channel. | CONFIRMED | Trigger mechanism: D-19 |
| FR-02 | Extract intent and map it to one of six categories: Duplicate charges & wrong fees; ATM & payment failures; Unauthorised transactions; Mortgage & loan disputes; Account closure & switching; Data & privacy concerns. | CONFIRMED | Ground-truth wording uses "and" not "&" (N-02) |
| FR-03 | Assign P1 (4 h), P2 (24 h) or P3 (72 h). | CONFIRMED (hours) | Assignment criteria: D-18 |
| FR-04 | Detect vulnerability indicators and set a vulnerability flag; if the check cannot run or is inconclusive set status `unknown` (never "not vulnerable"). | CONFIRMED (flag) / RECOMMENDED (`unknown`) | 13 markers: D-16 |
| FR-05 | Produce a sentiment score and apply channel weighting. | CONFIRMED (concepts) | Scale/formula: D-20 |
| FR-06 | Route the complaint to a handler (ATS6). | CONFIRMED (concept) | Target agent vs human team: D-12 |
| FR-07 | Set a legal-threat flag. | CONFIRMED (concept, PDF-S4) | Detection, owner, action: D-09 |
| FR-08 | Compute whether an FCA deadline is < 48 h away at each handoff and at review. | CONFIRMED (alert) / RECOMMENDED (computation points) | Which deadline, calendar vs business time: D-10 |

### 5.2 Evidence Agent (BP ATS7–ATS11)

| ID | Requirement | Status | Open items |
|---|---|---|---|
| FR-09 | Query Temenos T24 and retrieve a 90-day transaction log (balances, overdraft, fee ledger). | CONFIRMED | Identifier set: D-04 |
| FR-10 | Retrieve FIS CAMS card dispute records (debit/credit authorisations, chargebacks). | CONFIRMED | Access path: D-04 |
| FR-11 | Retrieve Salesforce FSC CRM case history, interaction log and KYC. | CONFIRMED | Access path: D-04 |
| FR-12 | Retrieve Verint IVR call recordings and speech-to-text transcripts. | CONFIRMED | Access path: D-04; retention/PII: D-21 |
| FR-13 | Compile an evidence package with per-source status (`retrieved`, `unavailable`, `empty`), missing sources and inconsistencies; set `evidence_gap` when any source is unavailable or sources conflict. | CONFIRMED (package) / RECOMMENDED (status fields, gap rule) | Which sources are "required": D-04 |

### 5.3 Policy Agent (BP ATS12–ATS16)

| ID | Requirement | Status | Open items |
|---|---|---|---|
| FR-14 | Match applicable FCA DISP rules using `context-broker-hybrid-query`; cite them. | CONFIRMED | Rule text verification: D-22 |
| FR-15 | Calculate redress against the scale £25 minor, £200 moderate, £500 severe. | CONFIRMED (scale) | Calculation method: D-08; bands exact vs limit: D-08 |
| FR-16 | Adjudicate liability. | CONFIRMED (concept) | Logic/format: D-17 (see decisions N-14) |
| FR-17 | Search precedents (3-year anonymised archive; 2,400 upheld cases with rationale; FOS appeal outcomes). | CONFIRMED (knowledge) | Result format |
| FR-18 | Cross-check SOPs. | CONFIRMED (concept) | SOP source: N-14 |
| FR-19 | Produce outcome Uphold / Partial Uphold / Reject with confidence, DISP citation, redress amount and reasoning summary; return `ambiguous` with competing citations (no outcome) when no rule/precedent applies or rules conflict. | CONFIRMED (outputs) / RECOMMENDED (`ambiguous`) | Confidence scale: D-06 |

### 5.4 Draft Agent (BP ATS17–ATS22; ATS21/22 ownership DERIVED, D-12)

| ID | Requirement | Status | Open items |
|---|---|---|---|
| FR-20 | Determine STP eligibility: eligible only if confidence ≥ 90%. | CONFIRMED (threshold) | Other criteria, compared confidence, dispatch semantics: D-05 |
| FR-21 | Draft the resolution letter in the brand voice: empathic, legally precise, non-defensive. | CONFIRMED | Gold-standard examples source (Context Studio, PDF-S1) |
| FR-22 | Package the redress decision (amount, band, required authority). | CONFIRMED (concept) | Amount→authority mapping: D-07 |
| FR-23 | Build the audit trail record. | CONFIRMED | Ledger schema: D-04 |
| FR-24 | Submit to human review whenever any hard-stop or mandatory-review condition applies, STP is not eligible, evidence is incomplete, policy is ambiguous, or authority is undetermined. | CONFIRMED (BR-01, BR-02) / RECOMMENDED (others) | D-13 scope |
| FR-25 | Trigger dispatch via `notification-service` (Email / SMS / Push) only after the review gate is cleared. | CONFIRMED (channels) / RECOMMENDED (gate precondition) | Auto-dispatch of STP cases: D-05 |

### 5.5 Monitoring Workbench (CONFIRMED, PDF-S4)

| ID | Requirement |
|---|---|
| FR-26 | Live KPI cards: Total Active Cases, In-Flight Pipeline, P1 Breach Risk, Avg Redress Payout, STP Rate %. |
| FR-27 | Filterable complaint table: Status, Priority (P1/P2/P3), Channel, Sentiment, Vulnerability flag. |
| FR-28 | Agent Execution Monitor: step-by-step pipeline view with per-agent latency and confidence scores. |
| FR-29 | Audit trail viewer: full reasoning trace, MCP tool calls, data sources cited, FCA rule references. |
| FR-30 | Human Validation Panel: AI recommendation display (outcome with confidence, DISP citation, redress amount, reasoning summary). |
| FR-31 | Interactive redress adjustment: accept AI redress or override with a mandatory justification note. |
| FR-32 | Inline rich-text letter editor for the AI-drafted response before dispatch. |
| FR-33 | Three decision pathways: Approve & Dispatch; Request Agent Re-triage; Escalate to Investigations. "Reject" semantics (draft vs complaint outcome) UNRESOLVED (D-11). |
| FR-34 | Auto-triggered safety alerts: vulnerable customer detected; legal threat flag; FCA deadline < 48 h. |

### 5.6 Cross-cutting

| ID | Requirement | Status |
|---|---|---|
| FR-35 | Every MCP call is logged and referenced by `call_ref` in the handoff (`mcp_calls[]`) and in the audit ledger. | CONFIRMED (PDF-DOD "MCP calls logged") |
| FR-36 | Every agent output validates against its JSON schema in `specs/03-agent-schemas/`; invalid output is a failure routed to the exception queue. | RECOMMENDED |
| FR-37 | Seed 300 synthetic complaints in PostgreSQL (or equivalent), indexed; use the 300-case ground truth for evaluation. | CONFIRMED |
| FR-38 | The vulnerable-customer hard-stop is enforced independently of STP eligibility and confidence. | CONFIRMED (BR-01) / DERIVED (precedence over STP, U-5 notes it is not stated) |
| FR-39 | Redress strictly above £150 forces mandatory human review; exactly £150 does not trigger BR-02 (reading of "above"). | CONFIRMED (BR-02) / DERIVED (boundary) |
| FR-40 | Display required delegated authority (Analyst £50 / Lead £250 / Manager £1,000) without deriving it from the £150 threshold; when the mapping is undetermined, show "authority unresolved" and require review. | CONFIRMED (values) / UNRESOLVED (mapping, D-07) |
| FR-41 | Exception queue for agent/tool failure, schema-invalid output or audit-write failure; such cases are never dispatched. | RECOMMENDED (BP H8) |
| FR-42 | Request Agent Re-triage returns the case to Triage with the reviewer's reason and retains the prior run in the audit trail. | RECOMMENDED (BP 6.2) |

## 6. Business rules (CONFIRMED, preserved verbatim)

| ID | Rule |
|---|---|
| BR-01 | Vulnerable-customer detection → mandatory human-review hard-stop. |
| BR-02 | Redress above £150 → mandatory human review (HITL). |
| BR-03 | STP confidence threshold ≥ 90% (auto-recommend eligible). |
| BR-04 / 05 / 06 | P1 4 h; P2 24 h; P3 72 h. |
| BR-07 | FCA DISP 1.4: 3-day Summary Resolution Communication (as stated in the briefing). |
| BR-08 | FCA DISP 1.6: 8-week statutory final response (as stated in the briefing). |
| BR-09 | Redress scale £25 minor, £200 moderate, £500 severe. |
| BR-10 | Delegated authority: Analyst £50, Lead £250, Manager £1,000. |
| BR-11 | Brand voice: empathic, legally precise, non-defensive. |
| BR-12 | Escalation paths: FOS referral, Internal Ombudsman. |
| BR-13 | Auto-triggered alerts: vulnerable customer, legal threat flag, FCA deadline < 48 h. |
| BR-14 | Analyst override of AI redress requires a mandatory justification note. |
| BR-15 | Agent outputs grounded in Context Studio. |

**Separation of controls:** £150 (BR-02) is a review trigger. £50/£250/£1,000 (BR-10) are delegated approval limits. £25/£200/£500 (BR-09) is the redress scale. They are three independent facts. £150 equals none of the others. How they combine (for example who approves £100) is UNRESOLVED (D-07).

## 7. Non-functional requirements

| ID | Requirement | Status |
|---|---|---|
| NFR-01 | End-to-end pipeline latency target < 2 min per complaint. Measured per agent and total; start/stop events and percentile UNRESOLVED (D-14). | CONFIRMED target |
| NFR-02 | Capacity: 50,000+ complaints/month; Dec/Jan surge +40% ⇒ ≥ 70,000/month at peak (50,000 × 1.4). Concurrency model UNRESOLVED (D-19). | CONFIRMED volume / DERIVED peak |
| NFR-03 | Availability, RPO/RTO, throttling limits of source systems. | UNRESOLVED (not in sources; N-11) |
| NFR-04 | Security per mandatory rules: no hardcoded secrets; TLS ≥ 1.2; loopback/internal binding only; parameterised queries; input validation; generic client errors; structured logs without PII/secrets; RBAC checked on every request; SAML/OIDC authentication; non-root minimal containers; dependency scanning and lock files. | CONFIRMED (organisational policy) |
| NFR-05 | Auditability: audit-logger is a "tamper-proof ledger"; append-only; every agent run, MCP call, review decision, override and dispatch recorded. | CONFIRMED (description) |
| NFR-06 | Grounding: policy and bank-profile claims traceable to a Context Studio result. | CONFIRMED |
| NFR-07 | Data: only synthetic data is used; records carry a data classification. | CONFIRMED (synthetic datasets) |
| NFR-08 | Observability: per-agent latency and confidence visible in the Workbench. | CONFIRMED |
| NFR-09 | Reproducibility: Docker Compose local deployment. | CONFIRMED (technology list) |
| NFR-10 | Retention and PII handling of transcripts and transaction data. | UNRESOLVED (D-21) |
| NFR-11 | Indexed DB for performance on the 300-case seed and complaint-table filters. | CONFIRMED (PDF-DOD "indexed for performance") |
| NFR-12 | FCA Consumer Duty: four outcomes including vulnerable customers are considered. The four outcomes are not enumerated in the sources. | CONFIRMED (reference) / UNRESOLVED (outcomes list, N-13) |
| NFR-13 | Version currency of PostgreSQL 15 / Next.js 15 vs the security rule "latest stable". | UNRESOLVED (N-05) |

## 8. Process model

### 8.1 Case lifecycle (states are RECOMMENDED; `Pending Human Review` appears in synthetic data)

```mermaid
stateDiagram-v2
    [*] --> Received
    Received --> Triaged: Triage handoff valid
    Triaged --> EvidenceCompiled: Evidence handoff valid
    EvidenceCompiled --> PolicyDetermined: Policy handoff valid
    PolicyDetermined --> Drafted: Draft handoff valid
    Drafted --> PendingHumanReview: any review reason or STP not eligible
    Drafted --> ReadyToDispatch: no review reason AND STP eligible AND auto-dispatch allowed (D-05)
    PendingHumanReview --> Dispatched: Approve & Dispatch
    PendingHumanReview --> Received: Request Agent Re-triage
    PendingHumanReview --> Investigations: Escalate to Investigations
    ReadyToDispatch --> Dispatched
    Triaged --> ExceptionQueue: failure
    EvidenceCompiled --> ExceptionQueue: failure
    PolicyDetermined --> ExceptionQueue: failure
    Drafted --> ExceptionQueue: failure or audit write failed
    ExceptionQueue --> PendingHumanReview
    Dispatched --> [*]
    Investigations --> [*]
```

### 8.2 Actor and system context

```mermaid
flowchart LR
    C["Customer<br/>5 channels"] --> TRI
    subgraph PIPE["Agent pipeline"]
        TRI["Triage"] --> EVI["Evidence"] --> POL["Policy"] --> DRA["Draft"]
    end
    DRA --> WB["Monitoring Workbench<br/>Human Validation Panel"]
    WB -->|"Approve & Dispatch"| NS["notification-service<br/>Email / SMS / Push"]
    NS --> C
    WB -->|"Request Agent Re-triage"| TRI
    WB -->|"Escalate to Investigations"| INV["Investigations"]
    PIPE -.-> CB["context-broker-hybrid-query<br/>Context Studio"]
    PIPE -.-> SQ["secure-query-executor<br/>Postgres / T24"]
    PIPE -.-> AL["audit-logger"]
    WB -.-> AL
```

### 8.3 Human-review gate (precedence)

```mermaid
flowchart TD
    A["Draft complete"] --> V{"Vulnerable flag = true<br/>or status unknown?"}
    V -->|yes| H["Human review (hard-stop)"]
    V -->|no| R{"Redress > £150?"}
    R -->|yes| H
    R -->|no| O{"Legal threat, FCA deadline under 48h,<br/>evidence gap, policy ambiguous,<br/>authority unresolved, failure?"}
    O -->|yes| H
    O -->|no| S{"STP confidence >= 90%<br/>and other STP criteria (D-05)?"}
    S -->|no| H
    S -->|yes| P["STP-eligible: auto-dispatch vs approval UNRESOLVED (D-05)"]
```

## 9. Constraints and assumptions

- C-01 No application code until the spec gate clears (CONFIRMED).
- C-02 Four agents only. The fifth agent is not invented (D-01).
- C-03 Technology as named in the briefing: Next.js 15 + Carbon; Python/Node.js orchestrator; PostgreSQL 15 + Prisma; four MCP endpoints; Docker Compose. Orchestrator language choice open (N-04).
- C-04 MCP endpoint, authentication, error and timeout details are not defined by any source (D-04); `specs/05-mcp-contracts/` separates PROPOSED interfaces from CONFIRMED facts.
- C-05 Briefing figures lack measurement period and data source (D-23); they are not baselines.

## 10. Acceptance criteria

Acceptance is stated as testable criteria. Execution status of every criterion is "Not executed" at Milestone 2; see `specs/06-evaluation/evaluation-matrix.md`.

| ID | Criterion (Given / When / Then) | Rules / FR | Tests |
|---|---|---|---|
| AC-01 | Given a complaint from any of the five channels, when Triage completes, then channel, one of six categories, priority with matching SLA hours (P1=4, P2=24, P3=72) and routing are populated and the output validates against `triage.schema.json`. | FR-01..03, FR-06, BR-04..06 | TC-01..TC-05, TC-20 |
| AC-02 | Given a vulnerable customer, when any agent produces a handoff, then `flags.vulnerable = true`, the review reason `vulnerable_customer` is present, `to = human_review` and nothing is dispatched. | BR-01, FR-04, FR-38 | TC-06, TC-07, TC-11 |
| AC-03 | Given vulnerability status cannot be determined, then status is `unknown`, the case is routed to human review and is never recorded as `not_vulnerable`. | FR-04 | TC-17 |
| AC-04 | Given redress strictly above £150, then `exceeds_hitl_threshold = true`, `redress_above_150` is in the review reasons and the case goes to human review; at exactly £150 BR-02 is not triggered. | BR-02, FR-39 | TC-08, TC-09, TC-13 |
| AC-05 | Given STP confidence < 0.90, then `stp.eligible = false` and the case goes to human review; STP eligibility never removes a hard-stop. | BR-03, FR-20, FR-38 | TC-10, TC-11 |
| AC-06 | Given any source is unavailable or sources conflict, then `evidence_gap = true`, status is `completed_with_gaps`, and the case goes to human review; the Policy Agent issues no automated outcome without stating the gap. | FR-13, FR-41 | TC-15 |
| AC-07 | Given no applicable rule/precedent or conflicting rules, then Policy returns `determination = ambiguous`, `outcome = null` and competing citations; the case goes to human review. | FR-19 | TC-16 |
| AC-08 | Given any determined outcome, then at least one DISP citation traceable to a `context-broker-hybrid-query` result is present. | BR-15, FR-14 | TC-25 |
| AC-09 | Given a redress amount, then the delegated authority is shown from the confirmed values only; when the mapping is undetermined the case is flagged `authority_unresolved`; £150 is never used as an authority limit. | BR-10, FR-40, D-07 | TC-14 |
| AC-10 | Given a reviewer overrides AI redress, then a justification note is mandatory and recorded in the audit ledger. | BR-14, FR-31 | TC-23 |
| AC-11 | Given the review gate is not cleared or the audit record cannot be written, then no dispatch occurs. | FR-25, FR-41 | TC-18 |
| AC-12 | Given a pipeline run, then every MCP call is logged with a `call_ref` and the audit trail shows reasoning trace, MCP calls, data sources and FCA rule references. | FR-23, FR-29, FR-35 | TC-19 |
| AC-13 | Given the Workbench, then the KPI cards, complaint-table filters, agent monitor, audit viewer and three decision pathways are present and the three guardrail alerts fire. | FR-26..FR-34 | TC-31, TC-32, TC-21, TC-22, TC-28 |
| AC-14 | Given a complaint, then end-to-end pipeline time is measured per agent and in total against the < 2 min target. | BO-01, NFR-01 | TC-26 |
| AC-15 | Given the 300 synthetic complaints, then they are seeded, indexed, and evaluated against the 300-case ground truth with reported (executed) results only. | FR-37 | TC-02..TC-06, TC-10, TC-12, TC-30 |
| AC-16 | Given the SDD package, then exactly the four defined agent schemas exist and the missing fifth is recorded as blocking decision D-01; no `[STUDENT_DEFINE]` placeholders remain. | PDF-DOD | TC-29 |
| AC-17 | Given security rules, then no secret is committed, services bind to loopback/internal addresses, errors are generic, and logs exclude PII/secrets. | NFR-04 | TC-27 |

## 11. Out of scope for Milestone 2

Application code, database migrations, Context Studio ontology export (`/context-studio/`), Process Studio Enterprise App Kit (D-15), demo video, and `tasks.md`.
