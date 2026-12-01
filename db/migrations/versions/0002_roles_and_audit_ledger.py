"""Roles, least-privilege grants and audit-ledger immutability (T-1.6).

Revision ID: 0002
Revises: 0001

Design
- Roles are created NOLOGIN here. Passwords are never in git: ``db/provision_roles.py`` sets
  ``LOGIN PASSWORD`` from environment variables.
- ``audit_ledger`` rows get ``seq``, ``prev_hash``, ``hash`` and ``created_at`` from a BEFORE INSERT
  trigger, so a client cannot choose them. ``hash = sha256(prev_hash | record fields)``.
- UPDATE, DELETE and TRUNCATE are rejected by triggers (they fire for every role, superusers
  included, unless the trigger is explicitly disabled by the table owner) and by missing privileges.
- ``audit_verify()`` recomputes the chain and reports the first broken record.
- Limitation (DEMO): deleting the newest rows is not detectable without an external anchor of the
  latest hash. Recorded here, not hidden.
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ROLES = ("migrator", "app_rw", "audit_writer", "eval_ro")

# Tables the application role may read and write (no DELETE on anything).
APP_RW_UPDATE = "complaints, pipeline_runs, agent_runs, exception_queue, alerts, letters, dispatches"
APP_RW_APPEND = "handoffs, mcp_call_log, letter_versions, review_decisions, redress_overrides"
APP_RW_READ_ONLY = "src_t24, src_cams, src_crm, src_verint, demo_knowledge, audit_ledger"


def upgrade() -> None:
    for role in ROLES:
        op.execute(
            f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    CREATE ROLE {role} NOLOGIN;
                END IF;
            END
            $$;
            """
        )

    op.execute(
        f"""
        REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
        REVOKE CREATE ON SCHEMA public FROM PUBLIC;
        GRANT USAGE ON SCHEMA public TO migrator, app_rw, audit_writer, eval_ro;
        GRANT CREATE ON SCHEMA public TO migrator;

        -- app_rw: the application and agent path. No access to ground_truth or evaluation_* (INV-10),
        -- no INSERT/UPDATE/DELETE on audit_ledger, no DELETE anywhere.
        GRANT SELECT, INSERT, UPDATE ON {APP_RW_UPDATE} TO app_rw;
        GRANT SELECT, INSERT ON {APP_RW_APPEND} TO app_rw;
        GRANT SELECT ON {APP_RW_READ_ONLY} TO app_rw;

        -- audit_writer: the only role that can append to the ledger.
        GRANT SELECT, INSERT ON audit_ledger TO audit_writer;

        -- eval_ro: reads everything (including ground_truth) for the harness; writes only its results.
        GRANT SELECT ON ALL TABLES IN SCHEMA public TO eval_ro;
        GRANT INSERT ON evaluation_runs, evaluation_results TO eval_ro;
        GRANT UPDATE ON evaluation_runs TO eval_ro;
        """
    )

    # Pure hash function, shared by the insert trigger and the verifier.
    op.execute(
        """
        CREATE FUNCTION audit_compute_hash(prev text, r audit_ledger) RETURNS text
        LANGUAGE sql IMMUTABLE
        SET search_path = public, pg_temp
        AS $$
            SELECT encode(
                sha256(convert_to(
                    concat_ws('|',
                        prev,
                        r.seq::text,
                        r.record_id::text,
                        coalesce(r.correlation_id::text, ''),
                        coalesce(r.complaint_id, ''),
                        r.actor,
                        r.event_type,
                        r.refs::text,
                        coalesce(r.note, ''),
                        extract(epoch FROM r.created_at)::text
                    ), 'UTF8')),
                'hex')
        $$;

        CREATE FUNCTION audit_ledger_before_insert() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            last_seq bigint;
            last_hash text;
        BEGIN
            -- Serialise appenders so seq order equals commit order.
            PERFORM pg_advisory_xact_lock(727001);
            SELECT seq, hash INTO last_seq, last_hash
              FROM audit_ledger ORDER BY seq DESC LIMIT 1;
            NEW.seq := coalesce(last_seq, 0) + 1;
            NEW.prev_hash := coalesce(last_hash, repeat('0', 64));
            NEW.created_at := clock_timestamp();
            NEW.hash := audit_compute_hash(NEW.prev_hash, NEW);
            RETURN NEW;
        END
        $$;

        CREATE FUNCTION audit_ledger_reject_change() RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'audit_ledger is append-only' USING ERRCODE = 'integrity_constraint_violation';
        END
        $$;

        CREATE TRIGGER audit_ledger_chain
            BEFORE INSERT ON audit_ledger
            FOR EACH ROW EXECUTE FUNCTION audit_ledger_before_insert();
        CREATE TRIGGER audit_ledger_no_update_delete
            BEFORE UPDATE OR DELETE ON audit_ledger
            FOR EACH ROW EXECUTE FUNCTION audit_ledger_reject_change();
        CREATE TRIGGER audit_ledger_no_truncate
            BEFORE TRUNCATE ON audit_ledger
            FOR EACH STATEMENT EXECUTE FUNCTION audit_ledger_reject_change();

        -- Returns one row. ok = true when the whole chain verifies; otherwise first_bad_seq is the
        -- first record whose sequence, previous hash or hash does not match.
        CREATE FUNCTION audit_verify(OUT ok boolean, OUT checked bigint, OUT first_bad_seq bigint)
        LANGUAGE plpgsql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            r audit_ledger;
            expected_seq bigint := 0;
            expected_prev text := repeat('0', 64);
        BEGIN
            ok := true;
            checked := 0;
            first_bad_seq := NULL;
            FOR r IN SELECT * FROM audit_ledger ORDER BY seq LOOP
                expected_seq := expected_seq + 1;
                IF r.seq <> expected_seq
                   OR r.prev_hash <> expected_prev
                   OR r.hash <> audit_compute_hash(expected_prev, r) THEN
                    ok := false;
                    first_bad_seq := r.seq;
                    RETURN;
                END IF;
                expected_prev := r.hash;
                checked := checked + 1;
            END LOOP;
        END
        $$;

        REVOKE ALL ON FUNCTION audit_verify() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION audit_verify() TO app_rw, audit_writer, eval_ro, migrator;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS audit_ledger_no_truncate ON audit_ledger;
        DROP TRIGGER IF EXISTS audit_ledger_no_update_delete ON audit_ledger;
        DROP TRIGGER IF EXISTS audit_ledger_chain ON audit_ledger;
        DROP FUNCTION IF EXISTS audit_verify();
        DROP FUNCTION IF EXISTS audit_ledger_reject_change();
        DROP FUNCTION IF EXISTS audit_ledger_before_insert();
        DROP FUNCTION IF EXISTS audit_compute_hash(text, audit_ledger);
        REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_rw, audit_writer, eval_ro;
        """
    )
    # Roles are cluster-wide objects and are intentionally not dropped by a downgrade.
