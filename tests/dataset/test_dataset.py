"""Phase 6 dataset checks that need no database: counts, quotas, label consistency, PII lint, determinism."""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

import pytest

from db.seed import expected as E
from db.seed import generate as G
from db.seed import scenarios as S
from db.seed import templates as T

SUBSET_COUNTS = {
    "A": 40, "B": 35, "C": 35, "D": 40, "E": 20, "F": 30,
    "G": 25, "H": 10, "I": 15, "J": 15, "K": 25, "L": 10,
}  # fmt: skip
REASONS = set(E.REASON_ORDER)


@lru_cache(maxsize=1)
def _records() -> list[G.Record]:
    return G.build()


@pytest.fixture
def records() -> list[G.Record]:
    return _records()


def test_exactly_300_unique_ids(records: list[G.Record]) -> None:
    ids = [r.complaint_id for r in records]
    assert len(ids) == 300
    assert ids == [f"CMP-{n:04d}" for n in range(1, 301)]


def test_subset_counts(records: list[G.Record]) -> None:
    counts = Counter(r.case.subset for r in records)
    assert dict(counts) == SUBSET_COUNTS
    assert sum(counts.values()) == 300


def test_category_quotas_met_and_allowed(records: list[G.Record]) -> None:
    counts = Counter(r.case.category for r in records)
    assert tuple(counts[i] for i in range(6)) == S.CATEGORY_QUOTA
    for r in records:
        assert r.case.category in r.case.allowed, r.complaint_id


def test_channel_quotas_met(records: list[G.Record]) -> None:
    counts = Counter(r.channel for r in records)
    assert dict(counts) == S.CHANNEL_QUOTA


def test_tier_matches_sla(records: list[G.Record]) -> None:
    for r in records:
        e = r.expected
        if e["expected_priority"] is None:
            assert e["expected_sla_hours"] is None
            assert e["expected_exception_code"] == "priority_undetermined"
        else:
            assert e["expected_sla_hours"] == S.SLA_HOURS[e["expected_priority"]], r.complaint_id


def test_redress_above_150_implies_reason_and_boundary_is_strict(records: list[G.Record]) -> None:
    for r in records:
        e = r.expected
        amount = e["expected_redress_gbp"]
        assert ("redress_above_150" in e["expected_review_reasons"]) == (amount > 150.0), r.complaint_id
    boundary = [r for r in records if r.case.subgroup == "G-3"]
    assert len(boundary) == 5
    assert all(r.expected["expected_redress_gbp"] == 150.0 for r in boundary)
    assert all("redress_above_150" not in r.expected["expected_review_reasons"] for r in boundary)
    just_over = [r for r in records if r.case.subgroup == "G-4"]
    assert all("redress_above_150" in r.expected["expected_review_reasons"] for r in just_over)


def test_amount_above_zero_has_authority_unresolved(records: list[G.Record]) -> None:
    for r in records:
        e = r.expected
        assert ("authority_unresolved" in e["expected_review_reasons"]) == (e["expected_redress_gbp"] > 0), (
            r.complaint_id
        )


def test_vulnerable_or_unknown_requires_review_reason(records: list[G.Record]) -> None:
    for r in records:
        e = r.expected
        status = e["expected_vulnerability_flag"]
        assert status in {"vulnerable", "not_vulnerable", "unknown"}
        if status == "vulnerable":
            assert "vulnerable_customer" in e["expected_review_reasons"]
        if status == "unknown":
            assert "vulnerability_undetermined" in e["expected_review_reasons"]
            assert "vulnerable_customer" not in e["expected_review_reasons"]


def test_no_dispatch_and_always_human_review(records: list[G.Record]) -> None:
    for r in records:
        e = r.expected
        assert e["expected_human_review"] is True
        assert e["expected_dispatch"] is False
        assert e["expected_to"] == "human_review"
        assert set(e["expected_review_reasons"]) <= REASONS
        assert e["expected_pipeline_state"] in {"PendingHumanReview", "ExceptionQueue"}


def test_stp_requires_threshold_and_no_other_reason(records: list[G.Record]) -> None:
    for r in records:
        e = r.expected
        if e["expected_stp_eligible"]:
            assert "stp_not_eligible" not in e["expected_review_reasons"]
        else:
            assert "stp_not_eligible" in e["expected_review_reasons"]


def test_failure_scenarios_label_exception_queue(records: list[G.Record]) -> None:
    failed = [r for r in records if r.case.failure_code]
    assert len(failed) == 20  # K-1, K-2, K-3, K-5 (K-4 is an all-sources-down evidence gap, not a failure)
    for r in failed:
        assert r.expected["expected_pipeline_state"] == "ExceptionQueue"
        assert r.expected["expected_exception_code"] == r.case.failure_code


def test_labels_are_demo_and_unadjudicated(records: list[G.Record]) -> None:
    for r in records:
        assert r.expected["label_status"] == "DEMO"
        assert r.expected["sme_adjudicated"] == "N"


def test_text_carries_exactly_the_cues_its_label_claims(records: list[G.Record]) -> None:
    for r in records:
        cues = T.analyse(r.text)
        assert cues.categories == (r.case.category,), (r.complaint_id, cues.categories)
        assert cues.vulnerable == (r.case.vuln == "cue"), r.complaint_id
        assert cues.legal == r.case.legal, r.complaint_id
        assert cues.urgent == E.urgent_effective(r.case), r.complaint_id


def test_unknown_vulnerability_has_marker_list_unavailable(records: list[G.Record]) -> None:
    unknown = [r for r in records if r.case.vuln == "unknown"]
    assert len(unknown) == 10
    for r in unknown:
        assert r.controls["marker_list"] == "unavailable"
        assert not T.analyse(r.text).vulnerable


def test_deadline_cases_are_past_the_48h_window(records: list[G.Record]) -> None:
    anchor = G.DEFAULT_ANCHOR
    for r in records:
        age_days = (anchor - r.received_at).days
        if r.case.deadline:
            assert age_days >= 55, r.complaint_id
        else:
            assert age_days <= 31, r.complaint_id


def test_dependency_report_counts(records: list[G.Record]) -> None:
    assert G.dependency_report(records) == {
        "D-04": 60, "D-05": 15, "D-06": 15, "D-07": 15, "D-08": 25, "D-09": 15, "D-10": 15,
        "D-13": 10, "D-16": 40, "D-18": 40, "D-22": 40, "N-02": 40, "N-20": 10, "N-25": 10,
    }  # fmt: skip


# ---- PII / secret lint over every generated text (synthetic data only) ---------------------------------

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{8,}\d)(?!\d)")
_URL = re.compile(r"https?://|www\.", re.IGNORECASE)
_LONG_DIGITS = re.compile(r"(?<!\d)\d{13,19}(?!\d)")
_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b")
_NI_NUMBER = re.compile(r"\b[A-Z]{2}\d{6}[A-D]\b")


def _luhn(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def test_pii_lint_on_all_text(records: list[G.Record]) -> None:
    for r in records:
        for pattern in (_EMAIL, _PHONE, _URL, _LONG_DIGITS, _POSTCODE, _NI_NUMBER):
            assert not pattern.search(r.text), (r.complaint_id, pattern.pattern)
        digits = re.sub(r"[ -]", "", r.text)
        for m in re.finditer(r"\d{13,19}", digits):
            assert not _luhn(m.group()), r.complaint_id
        assert len(r.text) <= 2000


def test_lint_catches_what_it_should() -> None:
    assert _EMAIL.search("write to a.b@example.com")
    assert _PHONE.search("call 07700 900123 now")
    assert _luhn("4111111111111111")
    assert _NI_NUMBER.search("QQ123456C")


def test_source_record_refs_unique_and_prefixed(records: list[G.Record]) -> None:
    seen: set[str] = set()
    for r in records:
        for source, rows in r.sources.items():
            for row in rows:
                ref = row["record_ref"]
                assert ref.startswith(G.PREFIX[source] + "-")
                assert ref not in seen
                seen.add(ref)


def test_unavailable_sources_have_no_rows(records: list[G.Record]) -> None:
    for r in records:
        for source in r.case.unavailable:
            assert source not in r.sources, r.complaint_id
        assert r.controls.get("unavailable_sources", []) == list(r.case.unavailable)


def test_conflict_cases_disagree_on_event_date(records: list[G.Record]) -> None:
    conflicts = [r for r in records if r.case.conflict]
    assert len(conflicts) == 10
    for r in conflicts:
        t24 = r.sources["t24_transactions"][0]
        crm = r.sources["crm_case_history"][0]
        assert t24["incident_ref"] == crm["incident_ref"]
        assert t24["event_date"] != crm["event_date"]


def test_dataset_is_deterministic(records: list[G.Record]) -> None:
    first = G.dataset_hash(records)
    second = G.dataset_hash(G.build())
    assert first == second
    assert len(first) == 64


def test_dataset_changes_with_anchor() -> None:
    from datetime import timedelta

    shifted = G.build(G.DEFAULT_ANCHOR + timedelta(days=1))
    assert G.dataset_hash(shifted) != G.dataset_hash(_records())


def test_csv_has_header_and_300_rows(records: list[G.Record]) -> None:
    import csv
    import io

    rows = list(csv.reader(io.StringIO(G.to_csv(records))))
    assert tuple(rows[0]) == G.CSV_COLUMNS
    assert len(rows) == 301
    assert all(len(row) == len(G.CSV_COLUMNS) for row in rows)
