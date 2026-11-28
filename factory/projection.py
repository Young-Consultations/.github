"""Project one frozen V5 reference delivery, never authorize an action.

This deliberately narrow adapter validates normalized historical observations.
It is not a GitHub authentication mechanism or a general-purpose V5 receiver.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from typing import Any

SOURCE = "Young-Consultations/portfolio-tasks#178"
TARGET = "Young-Consultations/consulting-playbook"
DELIVERY = "task-47fb673bb89bfac5178eb8b14614c4ac"
ORG = "https://github.com/Young-Consultations/"
SOURCE_URL = ORG + "portfolio-tasks/issues/178"
PR_URL = ORG + "consulting-playbook/pull/110"
RUN_URL = ORG + "consulting-playbook/actions/runs/46159064631"
RELEASE_URL = ORG + ".github/blob/37c84d0dbba03effc67ee5ee1819e77b5bc9e0c5/docs/releases/5.0.0.md"
CONTROL = "3cce887fc393fa80ed8f79308ca9b9c7241ce622"
ADAPTER = "e4328a6ddde2da6e691b8127b01863b659a5537b"
HEAD = "cc7915d24960fa81f22182115f6c9447acef730a"
BASE = "f503a98f668e97e1717df07c6897f45515260f5f"
CONTRACT = "ai-sdlc-contract/v2"
RELEASE = "ai-sdlc-v5.0.0"
RESULT_DIGEST = "f243fbf7a7bc20208a2c50378af946ba9b23975924d2163eb874033dca589568"
EFFECT_DIGEST = "ccbd9350ddd7321035b56af4613fc8073bd8cb83fe1ab84e24ac119d4ff8e9dc"
CI_IDS = ("46161241897", "46161241914")
SOURCE_BASE = "4f39a86f7601db6a96dcad200c46277b48c72d6c"
RUNS = {
    "routing": ("46159021971", SOURCE_BASE, "portfolio-tasks"),
    "execution": ("46159064631", ADAPTER, "consulting-playbook"),
    "projection": ("46161262669", SOURCE_BASE, "portfolio-tasks"),
}
FRESHNESS = timedelta(hours=24)  # prototype display threshold, not V5 readiness
MAX_BYTES = 64 * 1024
MAX_RECORDS = 32
JOURNAL = {
    "admission": ("7241350474", "mightyjoe909"),
    "receipt": ("7241670537", "ai-sdlc-result-writer[bot]"),
    "forward": ("7241670799", "ai-sdlc-result-writer[bot]"),
    "projection": ("7241673538", "github-actions[bot]"),
}
COMMON = dict(contract_version=CONTRACT, correlation_id=DELIVERY,
              delivery_id=DELIVERY, source_issue=SOURCE, target_repository=TARGET)
RESULT_FIELDS = frozenset({"branch_name", "completed_at", "contract_version",
    "correlation_id", "delivery_id", "execution_status", "failure_category",
    "failure_message", "pull_request_url", "started_at", "target_repository",
    "test_result", "validation_result", "workflow_url"})


class EvidenceError(ValueError):
    """Safe error code only; never include untrusted content."""


def timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value
    ):
        raise EvidenceError("INVALID_TIMESTAMP")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise EvidenceError("INVALID_TIMESTAMP") from None


def digest(value: dict) -> str:
    # Matches immutable receiver canonical_digest (GitHub blob 5e4def7...).
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def effect_digest(result: dict) -> str:
    # Visible managed-draft effect is intentionally distinct from result identity.
    value = {k: result[k] for k in ("contract_version", "correlation_id", "delivery_id",
        "target_repository", "branch_name", "pull_request_url", "validation_result",
        "test_result", "failure_category")}
    value["effect_class"] = "managed-draft"
    return digest(value)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise EvidenceError(code)


def _exact(record: Any, expected: dict, code: str) -> None:
    _require(isinstance(record, dict) and record == expected, code)


def _shape(value: Any, fields: set, code: str) -> dict:
    _require(isinstance(value, dict) and set(value) == fields, code)
    return value


def _records(data: Any) -> dict:
    _require(isinstance(data, list) and len(data) <= MAX_RECORDS, "INVALID_JOURNAL")
    records: dict = {}
    for row in data:
        _shape(row, {"kind", "comment_id", "author", "url", "created_at", "marker"}, "INVALID_JOURNAL")
        kind = row["kind"]
        _require(isinstance(kind, str) and kind in JOURNAL, "UNKNOWN_JOURNAL_KIND")
        cid, author = JOURNAL[kind]
        _require(row["comment_id"] == cid and row["author"] == author and
                 row["url"] == SOURCE_URL + "#issuecomment-" + cid, "UNTRUSTED_JOURNAL")
        timestamp(row["created_at"])
        if kind in records:
            _require(records[kind] == row, "CONFLICTING_JOURNAL")
        records[kind] = row
    return records


def _check_journal(records: dict, result: Any, observed: datetime) -> tuple[str, str]:
    _require(set(records) == set(JOURNAL), "MISSING_JOURNAL")
    times = [timestamp(records[k]["created_at"]) for k in JOURNAL]
    _require(times == sorted(times) and times[-1] <= observed, "INVALID_JOURNAL_ORDER")
    _exact(records["admission"]["marker"], dict(COMMON, control_plane_release=RELEASE,
        activation_revision="a36acc1d31b354aa293f4ad9d9610169c0fcce14",
        activation_sha256="d1ade8bf193022e72a35738f5baf61528d98441bee28285c5e65a4c7e1dbd9aa"), "ADMISSION_MISMATCH")
    _shape(result, set(RESULT_FIELDS), "INVALID_RESULT")
    start, end = timestamp(result["started_at"]), timestamp(result["completed_at"])
    _require(times[0] <= start <= end <= times[1], "INVALID_RESULT_ORDER")
    # Closed, exact known success path; reject all unsupported v2 variants.
    for key, value in {"contract_version": CONTRACT, "correlation_id": DELIVERY,
        "delivery_id": DELIVERY, "target_repository": TARGET, "execution_status": "draft-pr-created",
        "branch_name": "codex/" + DELIVERY, "pull_request_url": PR_URL, "workflow_url": RUN_URL,
        "validation_result": "passed", "test_result": "passed", "failure_category": "none",
        "failure_message": None}.items():
        _require(result[key] == value, "RESULT_BINDING_MISMATCH")
    rd, ed = digest(result), effect_digest(result)
    _require(rd == RESULT_DIGEST and ed == EFFECT_DIGEST, "REFERENCE_DIGEST_MISMATCH")
    receipt = dict(COMMON, effect_class="managed-draft", effect_sha256=ed, result_sha256=rd)
    _exact(records["receipt"]["marker"], dict(receipt, receiver_run_id="46159064631"), "RECEIPT_MISMATCH")
    _exact(records["forward"]["marker"], receipt, "FORWARD_MISMATCH")
    _exact(records["projection"]["marker"], {"delivery_id": DELIVERY, "result_sha256": rd}, "PROJECTION_MISMATCH")
    return rd, ed


def _check_runs(rows: Any) -> None:
    _shape(rows, set(RUNS), "RUN_EVIDENCE_MISSING")
    for kind, (rid, sha, repo) in RUNS.items():
        _exact(rows[kind], {"run_id": rid, "head_sha": sha, "conclusion": "success",
            "status": "completed", "attempt": 1, "url": ORG + repo + "/actions/runs/" + rid},
            "RUN_BINDING_MISMATCH")
        _require(type(rows[kind]["attempt"]) is int, "INVALID_ATTEMPT")


def _check_ci(rows: Any) -> None:
    _require(isinstance(rows, list) and len(rows) == len(CI_IDS), "CI_MISSING_OR_DUPLICATE")
    expected = [{"run_id": rid, "head_sha": HEAD, "conclusion": "success", "status": "completed",
                 "attempt": 1, "url": ORG + "consulting-playbook/actions/runs/" + rid} for rid in CI_IDS]
    _require(all(isinstance(row, dict) and type(row.get("attempt")) is int for row in rows), "INVALID_ATTEMPT")
    _require(all(any(row == item for row in rows) for item in expected), "CI_HEAD_OR_RESULT_MISMATCH")


def _accounting(value: Any) -> dict:
    expected = {"estimated_usd": "0.05018", "provider_requests": 5, "cli_invocations": 1,
        "invoice_verified": False, "source_url": ORG + ".github/issues/77#issuecomment-7241840119"}
    if isinstance(value, dict) and value == expected and type(value["provider_requests"]) is int and type(value["cli_invocations"]) is int and value["invoice_verified"] is False:
        return dict(expected, confidence="owner-accepted-correlated-estimate")
    return {"estimated_usd": None, "provider_requests": None, "cli_invocations": None,
            "invoice_verified": False, "confidence": "unknown"}


def project(data: Any, as_of: str) -> dict:
    """Return safe, JSON-ready snapshot. Untrusted strings are never echoed."""
    now = timestamp(as_of)
    snapshot = {"schema_version": 1, "as_of": now.isoformat().replace("+00:00", "Z"),
        "mode": "offline-historical-reference", "source_issue": SOURCE, "delivery_id": DELIVERY,
        "correlation_id": DELIVERY, "target": TARGET, "control_plane_sha": CONTROL,
        "adapter_sha": ADAPTER, "observation_time": None, "freshness": "unknown",
        "admission": "unknown", "execution": "unknown", "verification": "unknown",
        "historical_acceptance": "unknown", "current_acceptance": "unknown", "integration": "unknown",
        "current_authority": "held", "eligible_for_execution": False,
        "attempt": None, "journal_sources": {},
        "retired_issue_176": {"eligible_for_execution": False, "disposition": "retired-do-not-replay"},
        "result_sha256": None, "effect_sha256": None, "accounting": _accounting(None),
        "metrics": {"autonomous_completion_rate": None, "human_minutes": None, "throughput": None,
                    "rework_hours": None, "defect_escape_distance": None},
        "confidence": "normalized-fixture-not-live-authentication", "problems": [],
        "sources": {"release": RELEASE_URL, "issue": SOURCE_URL, "pr": PR_URL,
                    "execution": RUN_URL, "acceptance": ORG + ".github/issues/77#issuecomment-7241903278"},
        "safe_next_action": "inspect historical evidence; do not execute"}
    try:
        _require(isinstance(data, dict), "INVALID_FIXTURE")
        _require(set(data) <= {"schema_version", "kind", "observed_at", "source_issue", "delivery_id",
            "target", "release", "journal", "result", "runs", "ci", "acceptance", "pr", "accounting"}, "UNEXPECTED_FIELD")
        _require(type(data.get("schema_version")) is int and data["schema_version"] == 1 and
            data.get("kind") == "historical-observation", "INVALID_FIXTURE_VERSION")
        _require(data.get("source_issue") == SOURCE and data.get("delivery_id") == DELIVERY and data.get("target") == TARGET,
            "UNSUPPORTED_OR_RETIRED_DELIVERY")
        observed = timestamp(data.get("observed_at"))
        _require(observed <= now, "FUTURE_OBSERVATION")
        snapshot["observation_time"] = observed.isoformat().replace("+00:00", "Z")
        snapshot["freshness"] = "stale" if now - observed > FRESHNESS else "recent-historical"
        _exact(data.get("release"), {"control_plane_sha": CONTROL, "adapter_sha": ADAPTER,
            "version": RELEASE, "url": RELEASE_URL}, "RELEASE_MISMATCH")
        records = _records(data.get("journal"))
        rd, ed = _check_journal(records, data.get("result"), observed)
        _check_runs(data.get("runs"))
        snapshot.update(admission="recorded-accepted", execution="recorded-success", result_sha256=rd, effect_sha256=ed,
            attempt={"run_id": RUNS["execution"][0], "run_attempt": 1},
            journal_sources={kind: SOURCE_URL + "#issuecomment-" + cid for kind, (cid, _) in JOURNAL.items()})
        snapshot["sources"].update({kind: ORG + repo + "/actions/runs/" + rid for kind, (rid, _, repo) in RUNS.items()})
        _check_ci(data.get("ci"))
        snapshot["verification"] = "recorded-exact-head-pass"
        acceptance = {"author": "mightyjoe909", "head_sha": HEAD, "status": "accepted",
            "url": snapshot["sources"]["acceptance"], "created_at": "2026-11-28T16:00:34Z"}
        _exact(data.get("acceptance"), acceptance, "ACCEPTANCE_MISSING_OR_MISMATCH")
        _require(timestamp(acceptance["created_at"]) <= observed, "FUTURE_ACCEPTANCE")
        snapshot["historical_acceptance"] = "recorded-owner-accepted"
        snapshot["accounting"] = _accounting(data.get("accounting"))
        pr = _shape(data.get("pr"), {"url", "head_sha", "base_sha", "state", "draft", "merged"}, "PR_MISSING_OR_MALFORMED")
        _require(pr["url"] == PR_URL and type(pr["draft"]) is bool and type(pr["merged"]) is bool and
            isinstance(pr["head_sha"], str) and re.fullmatch(r"[0-9a-f]{40}", pr["head_sha"]) and
            isinstance(pr["base_sha"], str) and re.fullmatch(r"[0-9a-f]{40}", pr["base_sha"]), "PR_BINDING_MISMATCH")
        _require(pr["state"] == "open" and pr["draft"] is True and pr["merged"] is False, "PR_STATE_CHANGED_OR_UNSUPPORTED")
        snapshot["integration"] = "observed-open-draft-unmerged"
        _require(pr["head_sha"] == HEAD and pr["base_sha"] == BASE, "PR_REVISION_CHANGED")
        if snapshot["freshness"] == "stale":
            snapshot["problems"].append("STALE_OBSERVATION")
        else:
            snapshot["current_acceptance"] = "recorded-exact-head-at-observation"
        if snapshot["accounting"]["confidence"] == "unknown":
            snapshot["problems"].append("ACCOUNTING_UNKNOWN")
    except EvidenceError as exc:
        snapshot["problems"].append(str(exc))
        snapshot["current_acceptance"] = "blocked"
        snapshot["safe_next_action"] = "reconcile evidence offline; do not execute"
    return snapshot


def _unique_pairs(pairs: list) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError("DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def load_fixture(raw: bytes) -> Any:
    if len(raw) > MAX_BYTES:
        raise EvidenceError("FIXTURE_TOO_LARGE")
    try:
        return json.loads(raw, object_pairs_hook=_unique_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(EvidenceError("INVALID_JSON_CONSTANT")))
    except EvidenceError:
        raise
    except (ValueError, UnicodeError, RecursionError):
        raise EvidenceError("INVALID_JSON") from None
