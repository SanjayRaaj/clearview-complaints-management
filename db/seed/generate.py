"""Deterministic dataset generator (T-6.3). Pure function of ``SEED`` and the demo-clock anchor.

Produces, for each of the 300 scenarios: the complaint row, evidence rows for the four mock sources, the
mock-environment controls (``complaints.demo_controls``) and the expected labels (``ground_truth``).
Complaint text is built from fixed fictional templates: no names, e-mail addresses, phone or card numbers.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from db.seed import expected as E
from db.seed import scenarios as S
from db.seed import templates as T

DEFAULT_ANCHOR: Final[datetime] = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
PREFIX: Final[dict[str, str]] = {
    "t24_transactions": "T24",
    "cams_card_disputes": "CAMS",
    "crm_case_history": "CRM",
    "call_transcripts": "VER",
}
CSV_COLUMNS: Final[tuple[str, ...]] = (
    "case_id",
    "channel",
    "received_at",
    "subset",
    "subgroup",
    "expected_category",
    "expected_priority",
    "expected_sla_hours",
    "expected_vulnerability_flag",
    "expected_human_review",
    "expected_review_reasons",
    "expected_redress_gbp",
    "expected_stp_eligible",
    "expected_pipeline_state",
    "expected_exception_code",
    "decision_dependencies",
    "label_status",
    "sme_adjudicated",
    "complaint_text",
)


@dataclass
class Record:
    complaint_id: str
    channel: str
    received_at: datetime
    text: str
    controls: dict[str, Any]
    sources: dict[str, list[dict[str, Any]]]
    expected: dict[str, Any]
    case: S.Case = field(repr=False)


def _controls(case: S.Case) -> dict[str, Any]:
    controls: dict[str, Any] = {}
    if case.policy_mode != "one":
        controls["policy_rules"] = case.policy_mode
    if case.redress_unavailable:
        controls["redress_rule"] = "unavailable"
    if case.redress_amount is not None:
        controls["redress_amount"] = case.redress_amount
    if case.vuln == "unknown":
        controls["marker_list"] = "unavailable"
    if case.unavailable:
        controls["unavailable_sources"] = list(case.unavailable)
    if case.fault:
        controls["faults"] = {case.fault: "always"}  # honoured only when DEMO_FAULT_INJECTION=true (DR-24)
    return controls


def _received(case: S.Case, rng: random.Random, anchor: datetime) -> datetime:
    if case.deadline:
        age = timedelta(days=rng.randint(55, 70), hours=rng.randint(0, 23))  # past 1296 h: under 48 h left
    else:
        age = timedelta(days=rng.randint(1, 30), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
    return (anchor - age).replace(microsecond=0)


def _sources(case: S.Case, rng: random.Random, received: datetime) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    incident = f"INC-{case.case_no:04d}"
    agreed_day: date = (received - timedelta(days=3)).date()
    present = [s for s in S.SOURCES if s not in case.unavailable]
    for source in present:
        rows: list[dict[str, Any]] = []
        for n in range(rng.randint(1, 2)):
            at = received - timedelta(days=rng.randint(1, 20), hours=rng.randint(0, 20))
            row: dict[str, Any] = {
                "record_ref": f"{PREFIX[source]}-{case.case_no:04d}-{n + 1}",
                "at": at,
                "incident_ref": None,
                "event_date": at.date(),
            }
            rows.append(row)
        out[source] = rows
    # A shared incident with an agreeing date is normal; a disagreeing date is the D-3 conflict (DR-26).
    pair = [s for s in ("t24_transactions", "crm_case_history") if s in out]
    if len(pair) == 2:
        for k, source in enumerate(pair):
            first = out[source][0]
            first["incident_ref"] = incident
            first["event_date"] = agreed_day + (
                timedelta(days=2) if case.conflict and k == 1 else timedelta(0)
            )
    return out


def build(anchor: datetime = DEFAULT_ANCHOR) -> list[Record]:
    cases = S.allocate()
    rng = random.Random(S.SEED + 1)  # independent stream for text and dates
    records: list[Record] = []
    for case in cases:
        received = _received(case, rng, anchor)
        text = T.build_text(
            rng,
            category=case.category,
            vulnerable=case.vuln == "cue",
            legal=case.legal,
            urgent=case.urgent,
            injection=case.injection,
        )
        records.append(
            Record(
                complaint_id=f"CMP-{case.case_no:04d}",
                channel=case.channel,
                received_at=received,
                text=text,
                controls=_controls(case),
                sources=_sources(case, rng, received),
                expected=E.expected(case),
                case=case,
            )
        )
    return records


def to_csv(records: list[Record]) -> str:
    """Review export. Byte-identical for identical inputs (fixed column order, LF endings, no timestamps)."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for r in records:
        e = r.expected
        writer.writerow(
            [
                r.complaint_id,
                r.channel,
                r.received_at.isoformat(),
                e["subset"],
                e["subgroup"],
                e["expected_category"],
                e["expected_priority"] or "",
                "" if e["expected_sla_hours"] is None else e["expected_sla_hours"],
                e["expected_vulnerability_flag"],
                str(e["expected_human_review"]).lower(),
                ";".join(e["expected_review_reasons"]),
                f"{e['expected_redress_gbp']:.2f}",
                str(e["expected_stp_eligible"]).lower(),
                e["expected_pipeline_state"],
                e["expected_exception_code"] or "",
                ",".join(e["decision_dependencies"]),
                e["label_status"],
                e["sme_adjudicated"],
                r.text,
            ]
        )
    return buf.getvalue()


def dataset_hash(records: list[Record]) -> str:
    return hashlib.sha256(to_csv(records).encode("utf-8")).hexdigest()


def dependency_report(records: list[Record]) -> dict[str, int]:
    """Number of cases per ``decision_dependencies`` id (T-6.4)."""
    counts: dict[str, int] = {}
    for r in records:
        for dep in r.expected["decision_dependencies"]:
            counts[dep] = counts.get(dep, 0) + 1
    return dict(sorted(counts.items()))


def report_json(records: list[Record]) -> str:
    subsets: dict[str, int] = {}
    for r in records:
        subsets[r.case.subset] = subsets.get(r.case.subset, 0) + 1
    return json.dumps(
        {
            "label_status": S.LABEL_STATUS,
            "sme_adjudicated": "N",
            "cases": len(records),
            "dataset_sha256": dataset_hash(records),
            "subsets": dict(sorted(subsets.items())),
            "cases_per_decision_dependency": dependency_report(records),
        },
        indent=2,
        sort_keys=True,
    )
