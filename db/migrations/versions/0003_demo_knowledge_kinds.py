"""Mock-knowledge kinds and evidence cross-check keys (DR-02..DR-09, DR-26).

Revision ID: 0003
Revises: 0002

- Widens demo_knowledge.kind for the mock Context Studio content.
- complaints.demo_controls: per-case behaviour of the MOCK environment (source outages, rule coverage,
  fault injection, DR-24). It is read only by the mock tool servers, never by agents, and is not a label.
- Adds incident_ref and event_date to the four mock evidence tables so the Evidence agent can detect
  "same event recorded with different dates" (evidence.prompt.md task step 5) without reading content.
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

OLD = (
    "'policy_rule','vulnerability_marker','priority_criterion','sentiment_scale',"
    "'legal_cue','redress_rule','sop'"
)
NEW = OLD + ",'category_cue','deadline_basis','channel_weighting','brand_voice'"
SOURCES = ("src_t24", "src_cams", "src_crm", "src_verint")


def upgrade() -> None:
    op.execute("ALTER TABLE demo_knowledge DROP CONSTRAINT IF EXISTS demo_knowledge_kind_check")
    op.execute(f"ALTER TABLE demo_knowledge ADD CONSTRAINT demo_knowledge_kind_check CHECK (kind IN ({NEW}))")
    op.execute("ALTER TABLE complaints ADD COLUMN demo_controls jsonb NOT NULL DEFAULT '{}'::jsonb")
    for table in SOURCES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN incident_ref text, ADD COLUMN event_date date")


def downgrade() -> None:
    op.execute("ALTER TABLE complaints DROP COLUMN IF EXISTS demo_controls")
    for table in SOURCES:
        op.execute(
            f"ALTER TABLE {table} DROP COLUMN IF EXISTS incident_ref, DROP COLUMN IF EXISTS event_date"
        )
    op.execute(
        "DELETE FROM demo_knowledge WHERE kind IN ('category_cue','deadline_basis','channel_weighting','brand_voice')"
    )
    op.execute("ALTER TABLE demo_knowledge DROP CONSTRAINT IF EXISTS demo_knowledge_kind_check")
    op.execute(f"ALTER TABLE demo_knowledge ADD CONSTRAINT demo_knowledge_kind_check CHECK (kind IN ({OLD}))")
