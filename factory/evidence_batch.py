"""F4.5b offline, digest-pinned historical evidence gateway; no live trust."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
import json
import re

from . import projection as p
from . import supervisor as s

# Reviewed exact fixture at aab4fc9...; never accept a caller-supplied catalog.
_CAPTURE_178 = "2239f2c07ee0145ee44dd8dfd66fb425b52843388e09f90af501ae668674093d"
# SF45B-01: full frozen projector output profiles (all fields except as_of).
# Derived from the exact accepted F3.1 implementation and pinned #178 bytes;
# any profile change requires review, not a caller-provided replacement digest.
_PROJECTION_RECENT = "6afde6c34b0135f18c4d50def73db3e1c73fa59d2a8bba7248e0e4ff2bca4dc3"
_PROJECTION_STALE = "65ea88c1caf65a47554c72c1819693fe2472522327e3ea81d211c2472cd4a863"
MAX_CAPTURES = 8
MAX_CAPTURE_BYTES = 64 * 1024
MAX_BATCH_BYTES = MAX_CAPTURES * MAX_CAPTURE_BYTES
_RETIRED = frozenset("Young-Consultations/portfolio-tasks#" + n for n in ("167", "170", "176"))
_P0 = frozenset({"IDENTITY_CONFLICT", "SOURCE_HISTORY_CONFLICT", "MATERIAL_REVISION_CONFLICT",
    "ATTEMPT_CONFLICT", "PR_REVISION_CONFLICT", "CI_CONFLICT", "RESULT_CONFLICT",
    "EFFECT_CONFLICT", "JOURNAL_CONFLICT", "CAPTURE_CONFLICT", "FUTURE_OBSERVATION",
    "RETIRED_SOURCE", "VERIFICATION_FAILED"})
_P1 = frozenset({"STALE_OBSERVATION", "VERIFICATION_MISSING", "ACCOUNTING_UNKNOWN"})
_REVIEW = "INTEGRATION_DECISION_HELD"


@dataclass(frozen=True)
class _Observation:
    """Internal, already-bound facts only. Not an authentication API.

    Tests exercise this seam with inert non-provider identities. The public
    gateway constructs observations only from the pinned historical capture.
    """
    source: str
    delivery: str
    correlation: str
    target: str
    capture_digest: str
    material_revision: str | None
    attempts: tuple[tuple[str, str, str, int, str], ...]
    pr_revision: tuple[str, str, str]
    ci: tuple[tuple[str, str, int, str], ...]
    result_digest: str
    effect_digest: str
    # (marker role, physical resource ID, content digest), normalized order.
    markers: tuple[tuple[str, str, str], ...]
    problems: tuple[str, ...] = ()


def _rank(observations: tuple[_Observation, ...]) -> list[dict]:
    """Pure private grouping seam; no latest-wins or authority/provenance claims."""
    groups: dict[tuple[str, str], set[_Observation]] = {}
    for row in observations:
        # Normalize only repeated reads of the same physical resource/content;
        # distinct physical marker IDs are retained for conflict detection.
        problems = set(row.problems)
        # Check exact attempt types before hashing/deduplication (True == 1).
        if any(type(a[3]) is not int or a[3] < 1 for a in row.attempts):
            problems.add("ATTEMPT_CONFLICT")
        if any(type(c[2]) is not int or c[2] < 1 for c in row.ci):
            problems.add("CI_CONFLICT")
        row = replace(row, markers=tuple(sorted(set(row.markers))),
                      problems=tuple(sorted(problems)))
        groups.setdefault((row.source, row.delivery), set()).add(row)
    queue = []
    for (source, delivery), rows in groups.items():
        codes = {code for row in rows for code in row.problems}
        if not codes <= _P0 | _P1:
            raise ValueError("unknown internal blocker")
        if source in _RETIRED:
            codes.add("RETIRED_SOURCE")
        if any(other_delivery == delivery and other_source != source
               for other_source, other_delivery in groups):
            codes.add("IDENTITY_CONFLICT")
        if any(other_source == source and other_delivery != delivery
               for other_source, other_delivery in groups):
            codes.add("SOURCE_HISTORY_CONFLICT")
        for fields, code in (
            (("correlation", "target"), "IDENTITY_CONFLICT"),
            (("material_revision",), "MATERIAL_REVISION_CONFLICT"),
            (("attempts",), "ATTEMPT_CONFLICT"),
            (("pr_revision",), "PR_REVISION_CONFLICT"),
            (("ci",), "CI_CONFLICT"),
            (("result_digest",), "RESULT_CONFLICT"),
            (("effect_digest",), "EFFECT_CONFLICT"),
            (("markers",), "JOURNAL_CONFLICT"),
        ):
            if len({tuple(getattr(row, field) for field in fields) for row in rows}) > 1:
                codes.add(code)
        if len(rows) > 1:
            # Even a different capture with otherwise equivalent facts is not
            # an independently qualified supersession in this initial slice.
            codes.add("CAPTURE_CONFLICT")
        if any(row.capture_digest == other.capture_digest and row != other
               for row in rows for other_rows in groups.values() for other in other_rows):
            codes.add("CAPTURE_CONFLICT")
        for row in rows:
            # Repeated observations of one physical marker are not multiple
            # journal writes. Distinct physical IDs for one role are ambiguous.
            for role, resource, content in set(row.markers):
                if any((r == role and i != resource) or
                       (i == resource and (r != role or d != content))
                       for r, i, d in row.markers):
                    codes.add("JOURNAL_CONFLICT")
            # Run/attempt is a separate identity from logical delivery.
            if len({a[0] for a in row.attempts}) != len(set(row.attempts)):
                codes.add("ATTEMPT_CONFLICT")
            if len({c[:2] for c in row.ci}) != len(set(row.ci)):
                codes.add("CI_CONFLICT")
            execution_runs = {a[1:3] for a in row.attempts if a[0] == "execution"}
            if any(execution_runs & {a[1:3] for a in other.attempts if a[0] == "execution"}
                   for key, others in groups.items() if key != (source, delivery) for other in others):
                codes.add("ATTEMPT_CONFLICT")
        priority = 0 if codes & _P0 else 1 if codes else 2
        queue.append(dict(source_issue=source, delivery_id=delivery, priority=priority,
                          codes=sorted(codes, key=lambda code: (code not in _P0, code)) or [_REVIEW],
                          disposition="BLOCK" if codes else "ESCALATE"))
    queue.sort(key=lambda row: (row["priority"], row["source_issue"], row["delivery_id"]))
    blocked = any(row["disposition"] == "BLOCK" for row in queue)
    for row in queue:
        row["recommendation"] = (
            "Reconcile evidence offline; do not execute." if row["priority"] < 2 else
            "Defer historical review until blockers are reconciled." if blocked else
            "Ask the owner whether to initiate a fresh integration-readiness review; do not merge.")
    return queue


def _response(code: str | None = None, *, queue: list | None = None,
              evidence: dict | None = None, count: int = 0, duplicates: int = 0) -> dict:
    queue = queue or []
    return dict(schema_version=1, mode="offline-reviewed-capture-batch",
                decision="BLOCK" if code or not queue or any(x["disposition"] == "BLOCK" for x in queue) else "ESCALATE",
                rejection=code, authority="held", eligible_for_execution=False,
                requires_separate_authorization=True, current_live_state="unknown",
                evidence_confidence="matched-reviewed-historical-not-live" if evidence else "unknown",
                capture_count=count, duplicate_count=duplicates, queue=queue, evidence=evidence or {})


def _known_capture(raw: bytes, as_of: str, stale: bool) -> tuple[_Observation, dict]:
    # Both calls are pure and bounded, and happen only after full-batch pin
    # validation. Keep the original supervisor output and projector provenance.
    historical = s.supervise(raw, as_of)
    data = p.load_fixture(raw)
    projection = p.project(data, as_of)
    expected_code = "STALE_OBSERVATION" if stale else _REVIEW
    # The first projection is checked inside supervise; do not infer that the
    # independent second return has the same provenance. Bind its complete
    # JSON value to the frozen profile, and separately bind dynamic as_of.
    # Exact CI integer checks precede equality/serialization of identity data.
    if (type(projection) is not dict or type(projection["ci_evidence"]) is not list
            or any(type(ci) is not dict or type(ci["attempt"]) is not int
                   for ci in projection["ci_evidence"])
            or projection["as_of"] != datetime.fromisoformat(as_of[:-1] + "+00:00").isoformat().replace("+00:00", "Z")):
        raise ValueError("unexpected historical validation state")
    profile = {key: value for key, value in projection.items() if key != "as_of"}
    encoded = json.dumps(profile, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("utf-8")
    if sha256(encoded).hexdigest() != (_PROJECTION_STALE if stale else _PROJECTION_RECENT):
        raise ValueError("unexpected historical validation state")
    if (historical["authority"] != "held" or historical["eligible_for_execution"] is not False
            or historical["requires_separate_authorization"] is not True
            or historical["decision"] != ("BLOCK" if stale else "ESCALATE")
            or [item["code"] for item in historical["queue"]] != [expected_code]
            or historical["evidence"]["historical_acceptance"] != "recorded-owner-accepted"
            or projection["current_authority"] != "held" or projection["eligible_for_execution"] is not False
            or projection["source_issue"] != p.SOURCE or projection["delivery_id"] != p.DELIVERY
            or projection["correlation_id"] != p.DELIVERY or projection["target"] != p.TARGET
            or projection["result_sha256"] != p.RESULT_DIGEST or projection["effect_sha256"] != p.EFFECT_DIGEST
            or projection["attempt"] != {"run_id": p.RUNS["execution"][0], "run_attempt": 1}
            or type(projection["attempt"]["run_attempt"]) is not int
            or projection["historical_acceptance"] != "recorded-owner-accepted"
            or projection["mode"] != "offline-historical-reference"
            or projection["freshness"] != ("stale" if stale else "recent-historical")
            or projection["current_acceptance"] != ("unknown" if stale else "recorded-exact-head-at-observation")
            or projection["integration"] != "observed-open-draft-unmerged"
            or projection["observation_time"] != p.OBSERVED_AT
            or projection["observed_revision"] != {"head_sha": p.HEAD, "base_sha": p.BASE,
                                                    "confidence": "matched-frozen-pr-observation"}
            or projection["ci_evidence"] != data["ci"]
            or projection["retired_issue_176"]["eligible_for_execution"] is not False
            or historical["evidence"]["freshness"] != projection["freshness"]
            or historical["evidence"]["historical_acceptance_sources"] !=
                projection["provenance"]["historical_acceptance"]["sources"]
            or historical["evidence"]["accounting"] != "correlated-estimate-not-invoice"
            or projection["problems"] != (["STALE_OBSERVATION"] if stale else [])):
        raise ValueError("unexpected historical validation state")
    row = _Observation(p.SOURCE, p.DELIVERY, p.DELIVERY, p.TARGET, _CAPTURE_178, None,
        tuple(sorted((role, "Young-Consultations/" + repo, rid, 1, sha)
                     for role, (rid, sha, repo) in p.RUNS.items())),
        (p.PR_URL, p.HEAD, p.BASE),
        tuple(sorted((p.TARGET, item["run_id"], item["attempt"], item["head_sha"])
                     for item in projection["ci_evidence"])),
        p.RESULT_DIGEST, p.EFFECT_DIGEST,
        tuple(sorted((item["kind"], item["comment_id"], p.digest(item)) for item in data["journal"])),
        ("STALE_OBSERVATION",) if stale else ())
    evidence = {"capture_sha256": _CAPTURE_178, "source_material_revision": "unknown",
                "source_approval": "unknown", "capture_completeness": "unknown",
                "historical_supervisor": historical, "historical_projection": projection}
    return row, evidence


def evaluate_captures(captures: tuple[bytes, ...], as_of: str) -> dict:
    """Recognize only exact reviewed raw bytes, never claimed authenticity.

    First reject the entire invalid batch with no claimed identity or queue.
    A valid historical reference may support advisory review, never current
    approval. Ordinary unexpected exceptions fail closed; interruptions stop.
    """
    if type(captures) is not tuple or not 1 <= len(captures) <= MAX_CAPTURES:
        return _response("INVALID_BATCH")
    if any(type(raw) is not bytes for raw in captures):
        return _response("INVALID_CAPTURE_TYPE")
    if any(not 1 <= len(raw) <= MAX_CAPTURE_BYTES for raw in captures) or sum(map(len, captures)) > MAX_BATCH_BYTES:
        return _response("INVALID_CAPTURE_SIZE")
    if type(as_of) is not str or len(as_of) > 27 or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", as_of):
        return _response("INVALID_TIMESTAMP")
    try:
        now = datetime.fromisoformat(as_of[:-1] + "+00:00")
    except ValueError:
        return _response("INVALID_TIMESTAMP")
    try:
        # A set of exact bytes avoids treating a digest collision between
        # distinct inputs as dedupe. The catalog currently contains ONE digest.
        unique = set(captures)
        if any(sha256(raw).hexdigest() != _CAPTURE_178 for raw in unique) or len(unique) != 1:
            return _response("UNREVIEWED_CAPTURE")
        observed = datetime.fromisoformat(p.OBSERVED_AT[:-1] + "+00:00")
        if now < observed:
            return _response("FUTURE_OBSERVATION")
        row, evidence = _known_capture(next(iter(unique)), as_of, now - observed > timedelta(hours=24))
        return _response(queue=_rank((row,)), evidence=evidence, count=len(captures), duplicates=len(captures)-1)
    except Exception:
        return _response("EVIDENCE_EVALUATION_FAILURE")
