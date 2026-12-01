"""Core schema (T-1.5).

Revision ID: 0001
Revises:

Notes
- DEMO labels: complaint id format (DR-01) and the sentiment bands are demo values, not bank facts.
- No column can hold names, card numbers or account numbers. Evidence mock tables use opaque refs.
- Every table that carries case content has ``data_classification`` constrained to ``synthetic``.
"""

from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

AGENT_IDS = "('triage-agent','evidence-agent','policy-agent','draft-agent')"
SYNTHETIC = "data_classification text NOT NULL DEFAULT 'synthetic' CHECK (data_classification = 'synthetic')"

# Dropped in reverse dependency order by downgrade().
TABLES = [
    "complaints",
    "pipeline_runs",
    "agent_runs",
    "handoffs",
    "mcp_call_log",
    "audit_ledger",
    "letters",
    "letter_versions",
    "review_decisions",
    "redress_overrides",
    "dispatches",
    "exception_queue",
    "alerts",
    "src_t24",
    "src_cams",
    "src_crm",
    "src_verint",
    "demo_knowledge",
    "ground_truth",
    "evaluation_runs",
    "evaluation_results",
]


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE complaints (
            complaint_id text PRIMARY KEY CHECK (complaint_id ~ '^CMP-[0-9]{{4}}$'),
            channel text NOT NULL CHECK (channel IN
                ('Branch','Call Centre','Mobile App','Email','Social Media')),
            received_at timestamptz NOT NULL,
            complaint_text text NOT NULL CHECK (complaint_text ~ '[^[:space:]]'),
            status text NOT NULL DEFAULT 'Received' CHECK (status IN
                ('Received','Triaged','EvidenceCompiled','PolicyDetermined','Drafted',
                 'PendingHumanReview','ExceptionQueue','Dispatched','Investigations')),
            current_run_id uuid,
            -- Projection of the latest Triage/Policy handoff, for filtering only (source of truth: handoffs).
            category text CHECK (category IN
                ('Duplicate charges & wrong fees','ATM & payment failures','Unauthorised transactions',
                 'Mortgage & loan disputes','Account closure & switching','Data & privacy concerns')),
            priority text CHECK (priority IN ('P1','P2','P3')),
            sentiment_score numeric(4,3) CHECK (sentiment_score BETWEEN -1 AND 1),
            -- DEMO bands (DR-04); boundaries are defined by the demo knowledge, not stored here.
            sentiment_band text CHECK (sentiment_band IN ('negative','neutral','positive')),
            vulnerability_status text CHECK (vulnerability_status IN
                ('vulnerable','not_vulnerable','unknown')),
            flag_vulnerable boolean NOT NULL DEFAULT false,
            flag_legal_threat boolean NOT NULL DEFAULT false,
            flag_fca_deadline_lt_48h boolean NOT NULL DEFAULT false,
            redress_amount_gbp numeric(10,2) CHECK (redress_amount_gbp >= 0),
            {SYNTHETIC},
            created_at timestamptz NOT NULL DEFAULT now(),
            -- BR-01: a vulnerable status always carries the vulnerable flag.
            CHECK (vulnerability_status IS DISTINCT FROM 'vulnerable' OR flag_vulnerable)
        );

        CREATE TABLE pipeline_runs (
            run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            attempt_no integer NOT NULL CHECK (attempt_no >= 1),
            correlation_id uuid NOT NULL DEFAULT gen_random_uuid(),
            status text NOT NULL CHECK (status IN
                ('queued','running','completed','completed_with_gaps','failed')),
            started_at timestamptz,
            ended_at timestamptz,
            retriage_reason_ref text,
            prior_run_id uuid REFERENCES pipeline_runs(run_id),
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (complaint_id, attempt_no),
            CHECK (attempt_no = 1 OR prior_run_id IS NOT NULL)
        );
        ALTER TABLE complaints
            ADD CONSTRAINT complaints_current_run_fk
            FOREIGN KEY (current_run_id) REFERENCES pipeline_runs(run_id);

        CREATE TABLE agent_runs (
            agent_run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            run_id uuid NOT NULL REFERENCES pipeline_runs(run_id),
            -- INV-11: exactly four agents. No other id is storable.
            agent_id text NOT NULL CHECK (agent_id IN {AGENT_IDS}),
            status text NOT NULL CHECK (status IN
                ('pending','running','completed','completed_with_gaps','failed')),
            started_at timestamptz,
            completed_at timestamptz,
            confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
            UNIQUE (run_id, agent_id)
        );

        CREATE TABLE handoffs (
            handoff_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            agent_run_id uuid NOT NULL REFERENCES agent_runs(agent_run_id),
            schema_name text NOT NULL CHECK (schema_name IN ('triage','evidence','policy','draft')),
            payload jsonb NOT NULL,
            valid boolean NOT NULL,
            validated_at timestamptz NOT NULL DEFAULT now(),
            {SYNTHETIC}
        );

        CREATE TABLE mcp_call_log (
            call_ref text PRIMARY KEY,
            run_id uuid REFERENCES pipeline_runs(run_id),
            caller text NOT NULL,
            tool text NOT NULL CHECK (tool IN
                ('secure-query-executor','context-broker-hybrid-query',
                 'notification-service','audit-logger')),
            status text NOT NULL CHECK (status IN ('ok','error','timeout')),
            latency_ms integer CHECK (latency_ms >= 0),
            error_code text,
            called_at timestamptz NOT NULL DEFAULT now()
        );

        -- Append-only, hash-chained (DR-19). seq, prev_hash, hash and created_at are set by a trigger
        -- in migration 0002; clients cannot choose them.
        CREATE TABLE audit_ledger (
            seq bigint PRIMARY KEY,
            record_id uuid NOT NULL DEFAULT gen_random_uuid(),
            correlation_id uuid,
            complaint_id text,
            actor text NOT NULL CHECK (actor ~ '[^[:space:]]'),
            event_type text NOT NULL CHECK (event_type ~ '[^[:space:]]'),
            refs jsonb NOT NULL DEFAULT '{{}}'::jsonb,
            note text,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            prev_hash char(64) NOT NULL DEFAULT repeat('0', 64),
            hash char(64) NOT NULL DEFAULT repeat('0', 64),
            UNIQUE (record_id)
        );

        CREATE TABLE letters (
            letter_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            draft_ref text NOT NULL UNIQUE,
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            run_id uuid REFERENCES pipeline_runs(run_id),
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE letter_versions (
            letter_id uuid NOT NULL REFERENCES letters(letter_id),
            version_no integer NOT NULL CHECK (version_no >= 1),
            body text NOT NULL,
            author_role text NOT NULL CHECK (author_role IN
                ('draft-agent','analyst','lead','manager')),
            created_at timestamptz NOT NULL DEFAULT now(),
            {SYNTHETIC},
            PRIMARY KEY (letter_id, version_no)
        );

        CREATE TABLE review_decisions (
            decision_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            run_id uuid REFERENCES pipeline_runs(run_id),
            -- DR-13 / DR-23: three confirmed pathways only. "Reject" maps to request_retriage.
            pathway text NOT NULL CHECK (pathway IN
                ('approve_dispatch','request_retriage','escalate_investigations')),
            reviewer_role text NOT NULL CHECK (reviewer_role IN ('analyst','lead','manager')),
            reviewer_subject text NOT NULL CHECK (reviewer_subject ~ '[^[:space:]]'),
            reason_ref text,
            acknowledged_reasons text[] NOT NULL DEFAULT '{{}}',
            decided_at timestamptz NOT NULL DEFAULT now(),
            CHECK (pathway = 'approve_dispatch' OR (reason_ref IS NOT NULL AND reason_ref ~ '[^[:space:]]'))
        );

        CREATE TABLE redress_overrides (
            override_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            run_id uuid REFERENCES pipeline_runs(run_id),
            amount_before_gbp numeric(10,2) NOT NULL CHECK (amount_before_gbp >= 0),
            amount_after_gbp numeric(10,2) NOT NULL CHECK (amount_after_gbp >= 0),
            -- BR-14: a justification is mandatory and may not be blank.
            justification text NOT NULL CHECK (justification ~ '[^[:space:]]'),
            reviewer_role text NOT NULL CHECK (reviewer_role IN ('analyst','lead','manager')),
            reviewer_subject text NOT NULL CHECK (reviewer_subject ~ '[^[:space:]]'),
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE dispatches (
            dispatch_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            attempt_no integer NOT NULL CHECK (attempt_no >= 1),
            decision_id uuid NOT NULL REFERENCES review_decisions(decision_id),
            notification_ref text,
            status text NOT NULL CHECK (status IN ('recorded','sent','failed')),
            dispatched_at timestamptz NOT NULL DEFAULT now(),
            -- Idempotency: one dispatch per complaint and attempt.
            UNIQUE (complaint_id, attempt_no)
        );

        CREATE TABLE exception_queue (
            exception_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            run_id uuid REFERENCES pipeline_runs(run_id),
            code text NOT NULL CHECK (code ~ '[^[:space:]]'),
            agent_id text CHECK (agent_id IN {AGENT_IDS}),
            audit_ref text,
            state text NOT NULL DEFAULT 'open' CHECK (state IN ('open','returned_to_review','closed')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE alerts (
            alert_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            alert_type text NOT NULL CHECK (alert_type IN
                ('vulnerable','vulnerability_undetermined','legal_threat','fca_deadline_lt_48h')),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            raised_at timestamptz NOT NULL DEFAULT now(),
            acknowledged_by text,
            acknowledged_at timestamptz,
            CHECK ((acknowledged_by IS NULL) = (acknowledged_at IS NULL))
        );

        -- Mock evidence sources behind secure-query-executor (DS-02). Opaque refs only.
        CREATE TABLE src_t24 (
            row_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            record_ref text NOT NULL UNIQUE,
            txn_at timestamptz NOT NULL,
            txn_type text NOT NULL,
            amount_gbp numeric(12,2) NOT NULL,
            merchant_ref text,
            {SYNTHETIC}
        );
        CREATE TABLE src_cams (
            row_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            record_ref text NOT NULL UNIQUE,
            opened_at timestamptz NOT NULL,
            case_category text NOT NULL,
            outcome text,
            {SYNTHETIC}
        );
        CREATE TABLE src_crm (
            row_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            record_ref text NOT NULL UNIQUE,
            contact_at timestamptz NOT NULL,
            summary text NOT NULL,
            {SYNTHETIC}
        );
        CREATE TABLE src_verint (
            row_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            record_ref text NOT NULL UNIQUE,
            call_at timestamptz NOT NULL,
            duration_s integer NOT NULL CHECK (duration_s >= 0),
            transcript_summary text NOT NULL,
            {SYNTHETIC}
        );

        -- Mock Context Studio content for the hybrid-query mock (DR-09). Not regulatory text.
        CREATE TABLE demo_knowledge (
            knowledge_ref text PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN
                ('policy_rule','vulnerability_marker','priority_criterion','sentiment_scale',
                 'legal_cue','redress_rule','sop')),
            title text NOT NULL,
            body text NOT NULL,
            metadata jsonb NOT NULL DEFAULT '{{}}'::jsonb,
            {SYNTHETIC}
        );

        -- Expected labels. Read only by the evaluation harness, never by agents (INV-10).
        CREATE TABLE ground_truth (
            complaint_id text PRIMARY KEY REFERENCES complaints(complaint_id),
            expected jsonb NOT NULL,
            label_version text NOT NULL,
            {SYNTHETIC}
        );

        CREATE TABLE evaluation_runs (
            eval_run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            dataset_hash text,
            result_hash text,
            status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','completed','failed'))
        );
        CREATE TABLE evaluation_results (
            result_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            eval_run_id uuid NOT NULL REFERENCES evaluation_runs(eval_run_id),
            test_case_id text NOT NULL,
            complaint_id text REFERENCES complaints(complaint_id),
            passed boolean NOT NULL,
            detail jsonb NOT NULL DEFAULT '{{}}'::jsonb
        );

        -- Complaint-table filters (NFR-11).
        CREATE INDEX ix_complaints_status ON complaints (status);
        CREATE INDEX ix_complaints_priority ON complaints (priority);
        CREATE INDEX ix_complaints_channel ON complaints (channel);
        CREATE INDEX ix_complaints_sentiment_band ON complaints (sentiment_band);
        CREATE INDEX ix_complaints_vulnerability_status ON complaints (vulnerability_status);
        CREATE INDEX ix_complaints_status_received_at ON complaints (status, received_at);

        -- Foreign-key and lookup indexes.
        CREATE INDEX ix_agent_runs_run_id ON agent_runs (run_id);
        CREATE INDEX ix_handoffs_agent_run_id ON handoffs (agent_run_id);
        CREATE INDEX ix_mcp_call_log_run_id ON mcp_call_log (run_id);
        CREATE INDEX ix_audit_ledger_complaint ON audit_ledger (complaint_id, seq);
        CREATE INDEX ix_audit_ledger_correlation ON audit_ledger (correlation_id);
        CREATE INDEX ix_letters_complaint ON letters (complaint_id);
        CREATE INDEX ix_review_decisions_complaint ON review_decisions (complaint_id, decided_at);
        CREATE INDEX ix_redress_overrides_complaint ON redress_overrides (complaint_id);
        CREATE INDEX ix_exception_queue_state ON exception_queue (state);
        CREATE INDEX ix_alerts_open ON alerts (raised_at) WHERE acknowledged_by IS NULL;
        CREATE INDEX ix_src_t24_complaint ON src_t24 (complaint_id);
        CREATE INDEX ix_src_cams_complaint ON src_cams (complaint_id);
        CREATE INDEX ix_src_crm_complaint ON src_crm (complaint_id);
        CREATE INDEX ix_src_verint_complaint ON src_verint (complaint_id);
        CREATE INDEX ix_evaluation_results_run ON evaluation_results (eval_run_id);
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE complaints DROP CONSTRAINT IF EXISTS complaints_current_run_fk")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
