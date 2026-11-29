"""F4.1 offline shadow recommendations. Never an admission or action broker."""
from __future__ import annotations

from . import projection as p

# Priority is an investigation order, not a V5 authorization or severity policy.
_MISSING = frozenset({"MISSING_JOURNAL", "RUN_EVIDENCE_MISSING", "CI_MISSING_OR_DUPLICATE",
                      "ACCEPTANCE_MISSING_OR_MISMATCH", "PR_MISSING_OR_MALFORMED"})
_INTEGRITY = frozenset({"INVALID_FIXTURE", "UNEXPECTED_FIELD", "INVALID_FIXTURE_VERSION",
    "UNSUPPORTED_OR_RETIRED_DELIVERY", "INVALID_TIMESTAMP", "OBSERVATION_TIMESTAMP_MISMATCH",
    "FUTURE_OBSERVATION", "RELEASE_MISMATCH", "INVALID_JOURNAL", "UNKNOWN_JOURNAL_KIND",
    "UNTRUSTED_JOURNAL", "JOURNAL_TIMESTAMP_MISMATCH", "CONFLICTING_JOURNAL", "INVALID_JOURNAL_ORDER",
    "ADMISSION_MISMATCH", "INVALID_RESULT", "INVALID_RESULT_ORDER", "RESULT_BINDING_MISMATCH",
    "REFERENCE_DIGEST_MISMATCH", "RECEIPT_MISMATCH", "FORWARD_MISMATCH", "PROJECTION_MISMATCH",
    "RUN_BINDING_MISMATCH", "INVALID_ATTEMPT", "CI_HEAD_OR_RESULT_MISMATCH", "FUTURE_ACCEPTANCE",
    "PR_BINDING_MISMATCH", "PR_STATE_CHANGED_OR_UNSUPPORTED", "PR_REVISION_CHANGED"})
_PARSE = frozenset({"DUPLICATE_JSON_KEY", "INVALID_JSON_CONSTANT", "FIXTURE_TOO_LARGE", "INVALID_JSON",
                    "INVALID_TIMESTAMP"})
_MAJOR = frozenset({"architecture-change", "authority-change", "trust-boundary-change",
                    "spending-change", "recovery-change"})
_DENIED = frozenset({"execute", "replay", "merge", "deploy", "paid-review", "credential-change"})
_ACCEPTANCE = p.ORG + ".github/issues/77#issuecomment-7241903278"
_CI = tuple(p.ORG + "consulting-playbook/actions/runs/" + rid for rid in p.CI_IDS)


def _item(priority: int, code: str, risk: str, category: str, action: str,
          disposition: str = "BLOCK") -> dict:
    return dict(priority=priority, code=code, risk=risk, category=category,
                recommendation=action, disposition=disposition)


def _result(queue: list[dict], confidence: str = "unknown", evidence: dict | None = None) -> dict:
    # BLOCK takes precedence over ESCALATE, independently of sort order.
    queue.sort(key=lambda item: (item["priority"], item["code"]))
    return dict(schema_version=1, mode="offline-shadow", authority="held", eligible_for_execution=False,
                decision="BLOCK" if any(item["disposition"] == "BLOCK" for item in queue) else "ESCALATE",
                evidence_confidence=confidence, evidence=evidence or {}, queue=queue,
                next_recommendation=queue[0]["recommendation"],
                requires_separate_authorization=True)


def _reject(code: str) -> dict:
    return _result([_item(0, code, "high", "evidence-integrity",
                          "Inspect rejected input offline; do not execute.")])


def _matched(s: dict, axis: str, confidence: str, sources: tuple[str, ...]) -> bool:
    return s["provenance"][axis] == {"confidence": confidence, "sources": list(sources)}


def supervise(raw: bytes, as_of: str, *, intent: str = "historical-review") -> dict:
    """Consume bounded raw fixture bytes, never caller-supplied projection claims.

    Intent is a closed, caller-declared simulation label, not inferred risk or
    proof of a request. No return value permits execution. Only ordinary
    exceptions are converted to a fixed fail-closed result; interruption stops.
    """
    if type(raw) is not bytes:
        return _reject("INVALID_INPUT_TYPE")
    if type(intent) is not str or intent not in _MAJOR | _DENIED | {"historical-review"}:
        return _reject("UNKNOWN_INTENT")
    if type(as_of) is not str:
        return _reject("INVALID_TIMESTAMP")
    try:
        s = p.project(p.load_fixture(raw), as_of)
        if (type(s["schema_version"]) is not int or s["schema_version"] != 1 or s["mode"] != "offline-historical-reference"
                or s["source_issue"] != p.SOURCE or s["delivery_id"] != p.DELIVERY
                or s["current_authority"] != "held" or s["eligible_for_execution"] is not False
                or s["retired_issue_176"] != {"eligible_for_execution": False, "disposition": "retired-do-not-replay"}
                or s["retired_issue_176"]["eligible_for_execution"] is not False
                or not _matched(s, "current_authority", "offline-hard-deny-not-live-policy-observation", ())):
            return _reject("UNEXPECTED_PROJECTOR_STATE")
        problems = s["problems"]
        if (type(problems) is not list or len(problems) > p.MAX_RECORDS
                or any(type(code) is not str or code not in _MISSING | _INTEGRITY |
                       {"STALE_OBSERVATION", "ACCOUNTING_UNKNOWN"} for code in problems)):
            return _reject("UNEXPECTED_PROJECTOR_STATE")
        historical = (s["historical_acceptance"] == "recorded-owner-accepted"
                      and _matched(s, "historical_acceptance", "matched-frozen-owner-attestation",
                                   (_ACCEPTANCE, *_CI)))
        # Historical acceptance remains historical even when later evidence fails.
        evidence = {"historical_acceptance": "recorded-owner-accepted" if historical else "unknown",
                    "historical_acceptance_sources": [_ACCEPTANCE, *_CI] if historical else [],
                    "freshness": s["freshness"] if s["freshness"] in
                    ("recent-historical", "stale", "unknown") else "unknown",
                    "accounting": "correlated-estimate-not-invoice" if
                    s["accounting"]["confidence"] == "owner-accepted-correlated-estimate" else "unknown"}
        queue = []
        for code in sorted(set(problems)):
            if code in _INTEGRITY:
                queue.append(_item(0, code, "high", "evidence-integrity",
                                   "Reconcile conflicting or rejected evidence offline; do not execute."))
            elif code in _MISSING:
                queue.append(_item(1, code, "high", "evidence-completeness",
                                   "Identify missing or mismatched evidence offline; do not execute."))
            elif code == "STALE_OBSERVATION":
                queue.append(_item(1, code, "high", "evidence-freshness",
                                   "Request a fresh authoritative observation from the owner; do not execute."))
            elif code == "ACCOUNTING_UNKNOWN":
                queue.append(_item(1, code, "high", "accounting",
                                   "Reconcile cost and usage evidence offline; do not assume zero cost."))
        matched = (historical and s["freshness"] == "recent-historical"
                   and s["admission"] == "recorded-accepted" and s["execution"] == "recorded-success"
                   and s["verification"] == "recorded-exact-head-pass"
                   and s["integration"] == "observed-open-draft-unmerged"
                   and s["current_acceptance"] == "recorded-exact-head-at-observation"
                   and evidence["accounting"] == "correlated-estimate-not-invoice"
                   and _matched(s, "current_acceptance", "matched-at-frozen-observation-not-live",
                                (p.PR_URL, _ACCEPTANCE, *_CI))
                   and _matched(s, "integration", "matched-frozen-pr-observation", (p.PR_URL,))
                   and _matched(s, "verification", "matched-frozen-exact-head-ci", _CI)
                   and _matched(s, "admission", "matched-frozen-journal",
                                (p.SOURCE_URL + "#issuecomment-" + p.JOURNAL["admission"][0],
                                 p.ORG + "portfolio-tasks/actions/runs/" + p.RUNS["routing"][0]))
                   and _matched(s, "execution", "matched-frozen-result-and-runs",
                                (p.RUN_URL, *(p.SOURCE_URL + "#issuecomment-" + p.JOURNAL[k][0]
                                  for k in ("receipt", "forward", "projection")),
                                 p.ORG + "portfolio-tasks/actions/runs/" + p.RUNS["projection"][0])))
        if not queue and not matched:
            return _reject("UNEXPECTED_PROJECTOR_STATE")
        if intent in _DENIED:
            queue.append(_item(0, "PROHIBITED_INTENT", "high", "authority",
                               "Preserve the execution hold; do not perform the requested action."))
        # Never propose progression while evidence is missing, stale or rejected.
        if not queue:
            if intent in _MAJOR:
                queue.append(_item(2, "MAJOR_CHANGE_REVIEW", "high", "architecture",
                                   "Present the declared major change for separate owner design review only.", "ESCALATE"))
            else:
                queue.append(_item(2, "INTEGRATION_DECISION_HELD", "medium", "integration",
                                   "Ask the owner whether to initiate a fresh integration-readiness review; do not merge.", "ESCALATE"))
        confidence = ("matched-historical-not-live" if matched and not problems else
                      "stale-or-incomplete" if problems and not any(c in _INTEGRITY for c in problems)
                      else "rejected-or-unknown")
        return _result(queue, confidence, evidence)
    except p.EvidenceError as exc:
        code = str(exc)
        return _reject(code if code in _PARSE else "PROJECTOR_REJECTED")
    except Exception:
        # Never publish an exception message or stack trace from untrusted input.
        return _reject("SHADOW_EVALUATION_FAILURE")
