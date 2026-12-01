"""Reason acknowledgements (T-2.8, DR-17).

Revision ID: 0004
Revises: 0003

A reviewer acknowledges each human-review reason of a pipeline run before a dispatch can be approved.
One row per (run, reason). Append-only for the application role (no UPDATE, no DELETE).
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

REASONS = (
    "'vulnerable_customer','vulnerability_undetermined','redress_above_150','stp_not_eligible',"
    "'evidence_gap','policy_ambiguous','authority_unresolved','legal_threat','fca_deadline_lt_48h',"
    "'agent_or_tool_failure'"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE reason_acknowledgements (
            run_id uuid NOT NULL REFERENCES pipeline_runs(run_id),
            complaint_id text NOT NULL REFERENCES complaints(complaint_id),
            reason text NOT NULL CHECK (reason IN ({REASONS})),
            reviewer_role text NOT NULL CHECK (reviewer_role IN ('analyst','lead','manager')),
            reviewer_subject text NOT NULL CHECK (reviewer_subject ~ '[^[:space:]]'),
            acknowledged_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (run_id, reason)
        );
        CREATE INDEX ix_reason_ack_complaint ON reason_acknowledgements (complaint_id);
        GRANT SELECT, INSERT ON reason_acknowledgements TO app_rw;
        GRANT SELECT ON reason_acknowledgements TO eval_ro;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reason_acknowledgements CASCADE")
