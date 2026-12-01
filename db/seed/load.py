"""Idempotent loader (T-6.3, T-6.5). Needs an owner/migrator connection: ``app_rw`` cannot write ground truth.

Every statement is parameterised. Re-running leaves exactly 300 complaints and 300 ground-truth rows.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from backend.app import demo_knowledge as K
from db.seed.generate import Record

Conn = psycopg.Connection[Any]
LABEL_VERSION = "demo-0.1.0"

_SQL = {
    "t24_transactions": (
        "INSERT INTO src_t24 (complaint_id, record_ref, txn_at, txn_type, amount_gbp, "
        "incident_ref, event_date) VALUES (%s, %s, %s, 'card', 12.50, %s, %s) "
        "ON CONFLICT (record_ref) DO NOTHING"
    ),
    "cams_card_disputes": (
        "INSERT INTO src_cams (complaint_id, record_ref, opened_at, case_category, incident_ref, event_date) "
        "VALUES (%s, %s, %s, 'dispute', %s, %s) ON CONFLICT (record_ref) DO NOTHING"
    ),
    "crm_case_history": (
        "INSERT INTO src_crm (complaint_id, record_ref, contact_at, summary, incident_ref, event_date) "
        "VALUES (%s, %s, %s, 'contact', %s, %s) ON CONFLICT (record_ref) DO NOTHING"
    ),
    "call_transcripts": (
        "INSERT INTO src_verint (complaint_id, record_ref, call_at, duration_s, transcript_summary, "
        "incident_ref, event_date) VALUES (%s, %s, %s, 60, 'call', %s, %s) "
        "ON CONFLICT (record_ref) DO NOTHING"
    ),
}


def knowledge_rows() -> list[tuple[str, str, str, str, dict[str, Any]]]:
    """Mirror of the mock knowledge, for inspection. The mock servers serve from ``demo_knowledge.py``."""
    rows: list[tuple[str, str, str, str, dict[str, Any]]] = []
    for ref, rule in K.POLICY_RULES.items():
        meta = {k: v for k, v in rule.items() if k != "text"}
        rows.append((ref, "policy_rule", ref, str(rule["text"]), meta))
    for ref, cues in K.VULNERABILITY_MARKERS.items():
        rows.append(
            (ref, "vulnerability_marker", ref, "Demo marker (not an FCA category).", {"cues": list(cues)})
        )
    rows.append((K.BRAND_VOICE_REF, "brand_voice", "Demo brand voice", "Plain, polite, concise.", {}))
    rows.append((K.SOP_REF, "sop", "Demo SOP", "Demo cross-check against the retrieved rule.", {}))
    return rows


def load(conn: Conn, records: list[Record]) -> None:
    with conn.transaction():
        for ref, kind, title, body, meta in knowledge_rows():
            conn.execute(
                "INSERT INTO demo_knowledge (knowledge_ref, kind, title, body, metadata) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (knowledge_ref) DO NOTHING",
                (ref, kind, title, body, Jsonb(meta)),
            )
        for r in records:
            conn.execute(
                "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text, demo_controls) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (complaint_id) DO NOTHING",
                (r.complaint_id, r.channel, r.received_at, r.text, Jsonb(r.controls)),
            )
            for source, rows in r.sources.items():
                for row in rows:
                    conn.execute(
                        _SQL[source],
                        (
                            r.complaint_id,
                            row["record_ref"],
                            row["at"],
                            row["incident_ref"],
                            row["event_date"],
                        ),
                    )
            conn.execute(
                "INSERT INTO ground_truth (complaint_id, expected, label_version) VALUES (%s, %s, %s) "
                "ON CONFLICT (complaint_id) DO NOTHING",
                (r.complaint_id, Jsonb(r.expected), LABEL_VERSION),
            )
