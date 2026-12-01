# AGENTS.md — Clearview Complaints Management (Agent Context)

Audience: AI coding agents (IBM Bob, Kiro, Cursor, Windsurf) working in this repository.
Status: Milestone 3 (demo implementation, dependency order in `tasks.md`). **The spec-first gate in section 3 is cleared for the dummy/demo build only (`specs/07-open-decisions/decisions.md` section 9, DS-01 to DS-05).** Exactly four agents; no fifth agent or schema.

Status labels used everywhere: **CONFIRMED** (stated in a source), **DERIVED** (logical/arithmetic consequence of confirmed facts), **UNRESOLVED** (not in sources; tracked in `specs/07-open-decisions/decisions.md`), **RECOMMENDED** (design proposal needing approval).

## 1. Authoritative sources (precedence order)

| Rank | Source | Notes |
|---|---|---|
| 1 | `FDU-AIIS_Capstone_Student_Briefing_v2.1.pdf` | Capstone briefing. Cited as PDF-CS, PDF-OBJ, PDF-BG, PDF-DOD, PDF-ARCH, PDF-S1..S4 (by slide title). |
| 2 | `process-studio/process-blueprint.md` | Manually authored replacement blueprint (NOT Process Studio output, decision D-15). Provides BR-01..BR-15, U-1..U-23, ATS1–ATS22 mapping. |
| 3 | Context Studio context `ctx_4c451098f9e1` (IBM Context Studio MCP) | Process ontology and synthetic datasets only. Synthetic data is not production evidence. |
| 4 | IBM Bob global security rules (`security.md`) | Mandatory; override any convenience. |

If sources conflict, the higher rank wins and the conflict is recorded in `specs/07-open-decisions/decisions.md`. Never resolve a conflict silently.

## 2. Repository layout

| Path | Purpose | State |
|---|---|---|
| `AGENTS.md`, `constitution.md` | Governance | Created (M2) |
| `specs/01-requirements/spec.md` | What/why, user stories, FR/NFR, acceptance criteria | Created (M2) |
| `specs/02-architecture/plan.md` | Architecture, DB, security, orchestration | Created (M2) |
| `specs/03-agent-schemas/*.schema.json` | JSON Schema 2020-12 handoff contracts (4 of 5 required; fifth blocked by D-01) | Created (M2) |
| `specs/04-prompt-contracts/*.md` | ROLE/BOUNDARY/TASK/GUARDRAILS/OUTPUT FORMAT/EXAMPLES per agent | Created (M2) |
| `specs/05-mcp-contracts/*.yaml` | MCP interface specs (x4); proposed vs confirmed separated | Created (M2) |
| `specs/06-evaluation/evaluation-matrix.md` | Requirements → schema → test traceability | Created (M2) |
| `specs/07-open-decisions/decisions.md` | All unresolved items, incl. blocking D-01 | Created (M2) |
| `process-studio/` | Process blueprint (input) | Exists; do not edit |
| `context-studio/` | JSON-LD ontology export (briefing DoD area 1) | Not present; out of M2 scope |
| `/agents`, `/frontend`, `/backend`, `/db` | Implementation folders named in the briefing | Not created; Milestone 3 only |

## 3. Spec-first gate (CONFIRMED, PDF-OBJ)

"Do NOT generate code until your SDD contracts (schemas, prompt contracts, MCP tool specs) are complete."

The three former blockers are resolved **for the demo only** (DS-01 to DS-05 in `decisions.md` section 9; they are not real-bank facts):
1. D-01 (five schemas required, four agents described): intentional four-agent scope (DS-01). Do not create a fifth agent or schema.
2. UNRESOLVED schema fields: implemented as labelled DEMO assumptions DR-01 to DR-24 in `tasks.md` (DS-03). Fail safe to human review where a value is unresolved.
3. D-04 (MCP endpoints/authentication): local mock MCP-compatible servers (DS-02).

Spec chain: `constitution.md` → `spec.md` → `plan.md` → (tasks.md, Milestone 3) → implementation.

## 4. Fixed business rules (CONFIRMED — never alter, never infer around)

| ID | Rule |
|---|---|
| BR-01 | Vulnerable-customer detection → mandatory human-review hard-stop. |
| BR-02 | Redress **> £150** → mandatory human review (HITL). |
| BR-03 | STP confidence threshold **≥ 90%**. |
| BR-04/05/06 | P1 = 4 h, P2 = 24 h, P3 = 72 h. |
| BR-07 | FCA DISP 1.4: 3-day Summary Resolution Communication (as stated in briefing; day type unresolved, D-10). |
| BR-08 | FCA DISP 1.6: 8-week statutory final response (as stated in briefing). |
| BR-09 | Redress scale £25 minor / £200 moderate / £500 severe (exact-vs-limit semantics unresolved, D-08). |
| BR-10 | Delegated authority: Analyst £50 / Lead £250 / Manager £1,000. |

**The £150 mandatory-review threshold and the delegated-authority limits are separate controls. Never merge, derive one from the other, or use £150 as an authority limit.** How they combine is unresolved (D-07).

## 5. Agents and handoffs (CONFIRMED: four agents)

`Triage → Evidence → Policy → Draft → (Human Review | Dispatch)`.
Each handoff is validated against its schema: `triage.schema.json` (Triage→Evidence), `evidence.schema.json` (Evidence→Policy), `policy.schema.json` (Policy→Draft), `draft.schema.json` (Draft→Human Review/Dispatch).
The briefing requires **five** agent schemas. The fifth is **not defined in any source and must not be invented**; the demo is intentionally four-agent (D-01, DS-01).

MCP tool layer (CONFIRMED names): `secure-query-executor`, `context-broker-hybrid-query`, `notification-service`, `audit-logger`.

## 6. Rules for coding agents

1. Read `constitution.md` first. Do not contradict it.
2. Do not invent: business rules, API endpoints, authentication details, regulatory interpretations, vulnerability markers, STP criteria, agent responsibilities, or the fifth agent.
3. When a required value is UNRESOLVED, fail safe: route to human review, and cite the decision ID. Do not pick a default.
4. Flags `vulnerable`, `legal_threat`, `fca_deadline_lt_48h` are carried unchanged through every handoff; only Triage sets them (legal-threat/deadline ownership: D-09, D-10).
5. Never treat `vulnerability.status = unknown` as `not_vulnerable`.
6. Never dispatch without: audit record written, review gate cleared (BR-01, BR-02, not-STP, evidence gap, ambiguity, authority unresolved).
7. Ground every policy decision in Context Studio via `context-broker-hybrid-query` (BR-15). No model-memory regulatory text.
8. Security (mandatory, `security.md`): no hardcoded secrets; env vars/vault; `.gitignore` must exist before commits; bind services to `127.0.0.1`; TLS ≥ 1.2; parameterised queries only; no PII/secrets in logs; generic client errors; non-root containers from `registry.redhat.io`; latest stable, actively maintained dependencies with lock files.
9. Data: synthetic data only (`data_classification` = synthetic). No real customer data.
10. Do not overwrite existing files. Do not edit `process-studio/process-blueprint.md` or the briefing PDF.
11. Do not claim a test passed unless it was executed; record execution evidence in `specs/06-evaluation/evaluation-matrix.md`.

## 7. Planned technology (CONFIRMED in PDF-S4; versions per security policy)

Next.js 15 + Carbon Design System; Python backend and agent orchestrator (N-04, DS-04); PostgreSQL + SQLAlchemy/Alembic (replaces Prisma, DEV-01 in `tasks.md`); MCP tool endpoints (x4); Docker Compose. Version currency vs security policy: N-05.

## 8. Build/test commands

Defined by `tasks.md` (entry-point scripts under `/scripts`, created in T-1.2). Do not invent commands that are not in `tasks.md` or `/scripts`.
