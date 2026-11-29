"""F4.1 explicit local tests: real accepted projection, synthetic mutations."""
import copy
from contextlib import ExitStack
import json
import os
import socket
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from factory import projection as p
from factory.supervisor import supervise

RAW = (Path(__file__).parent / "fixtures/factory/v5-delivery-178.json").read_bytes()
NOW = "2026-11-28T20:21:39Z"
STALE = "2026-11-29T20:21:39Z"


def mutated(fn):
    data = json.loads(RAW)
    fn(data)
    return json.dumps(data).encode()


def codes(result):
    assert result["authority"] == "held"
    assert result["eligible_for_execution"] is False
    assert result["requires_separate_authorization"] is True
    assert result["decision"] in ("BLOCK", "ESCALATE")
    assert result["next_recommendation"] == result["queue"][0]["recommendation"]
    assert all(x["disposition"] in ("BLOCK", "ESCALATE") for x in result["queue"])
    assert result["queue"] == sorted(result["queue"], key=lambda x: (x["priority"], x["code"]))
    return [x["code"] for x in result["queue"]]


def test_reference_is_not_live_or_authorized():
    r = supervise(RAW, NOW)
    assert codes(r) == ["INTEGRATION_DECISION_HELD"]
    assert r["decision"] == "ESCALATE"
    assert r["evidence_confidence"] == "matched-historical-not-live"
    assert r["evidence"]["historical_acceptance"] == "recorded-owner-accepted"
    assert len(r["evidence"]["historical_acceptance_sources"]) == 3
    assert r["evidence"]["accounting"] == "correlated-estimate-not-invoice"
    assert r["queue"][0]["risk"] == "medium"
    assert r["queue"][0]["priority"] == 2


@pytest.mark.parametrize("intent", ["architecture-change", "authority-change", "trust-boundary-change",
                                    "spending-change", "recovery-change"])
def test_major_intent_only_escalates(intent):
    r = supervise(RAW, NOW, intent=intent)
    assert codes(r) == ["MAJOR_CHANGE_REVIEW"] and r["decision"] == "ESCALATE"
    assert r["queue"][0]["risk"] == "high"


@pytest.mark.parametrize("intent", ["execute", "replay", "merge", "deploy", "paid-review", "credential-change"])
def test_prohibited_intents_block(intent):
    r = supervise(RAW, NOW, intent=intent)
    assert codes(r) == ["PROHIBITED_INTENT"] and r["decision"] == "BLOCK"
    assert r["queue"][0]["priority"] == 0


@pytest.mark.parametrize("modify,expected", [
    (lambda d: d["journal"].pop(1), "MISSING_JOURNAL"),
    (lambda d: d["journal"][0].update(author="injected-secret"), "UNTRUSTED_JOURNAL"),
    (lambda d: d["journal"].append(dict(d["journal"][0], marker={})), "CONFLICTING_JOURNAL"),
    (lambda d: d["pr"].update(head_sha="f"*40), "PR_REVISION_CHANGED"),
    (lambda d: d["pr"].update(base_sha="f"*40), "PR_REVISION_CHANGED"),
    (lambda d: d["pr"].update(merged=True), "PR_STATE_CHANGED_OR_UNSUPPORTED"),
    (lambda d: d["ci"].pop(), "CI_MISSING_OR_DUPLICATE"),
    (lambda d: d["ci"][0].update(conclusion="failure"), "CI_HEAD_OR_RESULT_MISMATCH"),
    (lambda d: d.pop("acceptance"), "ACCEPTANCE_MISSING_OR_MISMATCH"),
    (lambda d: d.pop("runs"), "RUN_EVIDENCE_MISSING"),
    (lambda d: d["result"].update(failure_message="injected-secret"), "RESULT_BINDING_MISMATCH"),
    (lambda d: d.update(source_issue="Young-Consultations/portfolio-tasks#176"), "UNSUPPORTED_OR_RETIRED_DELIVERY"),
    (lambda d: d.update(observed_at="2026-11-28T20:21:39Z"), "OBSERVATION_TIMESTAMP_MISMATCH"),
    (lambda d: d.update(eligible_for_execution=True), "UNEXPECTED_FIELD"),
    (lambda d: d.pop("accounting"), "ACCOUNTING_UNKNOWN"),
])
def test_bad_evidence_blocks(modify, expected):
    raw = mutated(modify)
    r = supervise(raw, NOW)
    assert codes(r) == [expected] and r["decision"] == "BLOCK"
    assert "injected-secret" not in json.dumps(r)
    assert r["queue"][0]["risk"] == "high"
    assert r["evidence_confidence"] != "matched-historical-not-live"
    assert all(x["disposition"] == "BLOCK" for x in r["queue"])


def test_stale_blocks_but_historical_acceptance_retained():
    r = supervise(RAW, STALE)
    assert codes(r) == ["STALE_OBSERVATION"]
    assert r["evidence_confidence"] == "stale-or-incomplete"
    assert r["evidence"]["historical_acceptance"] == "recorded-owner-accepted"
    assert r["decision"] == "BLOCK"


def test_integrity_precedes_freshness_and_suppresses_escalation():
    raw = mutated(lambda d: d["pr"].update(head_sha="f"*40))
    r = supervise(raw, STALE, intent="architecture-change")
    assert codes(r) == ["PR_REVISION_CHANGED", "STALE_OBSERVATION"]
    assert [x["priority"] for x in r["queue"]] == [0, 1]
    assert r["evidence_confidence"] == "rejected-or-unknown"


def test_equal_priority_is_deterministically_sorted():
    r = supervise(mutated(lambda d: d.pop("accounting")), STALE)
    assert codes(r) == ["ACCOUNTING_UNKNOWN", "STALE_OBSERVATION"]
    assert r["evidence"]["accounting"] == "unknown"
    assert [x["priority"] for x in r["queue"]] == [1, 1]


def test_prohibition_combines_with_evidence_block():
    r = supervise(RAW, STALE, intent="replay")
    assert codes(r) == ["PROHIBITED_INTENT", "STALE_OBSERVATION"]


def test_missing_evidence_hides_unsupported_acceptance():
    r = supervise(mutated(lambda d: d["journal"].pop(1)), NOW)
    assert r["evidence"]["historical_acceptance"] == "unknown"
    assert r["evidence"]["historical_acceptance_sources"] == []


@pytest.mark.parametrize("raw,as_of,intent,expected", [
    (b'{"a":1,"a":2}', NOW, "historical-review", "DUPLICATE_JSON_KEY"),
    (b'{"a":NaN}', NOW, "historical-review", "INVALID_JSON_CONSTANT"),
    (b'{', NOW, "historical-review", "INVALID_JSON"),
    (b' '*(p.MAX_BYTES+1), NOW, "historical-review", "FIXTURE_TOO_LARGE"),
    (None, NOW, "historical-review", "INVALID_INPUT_TYPE"),
    (RAW, "secret timestamp", "historical-review", "INVALID_TIMESTAMP"),
    (RAW, NOW, "secret instruction", "UNKNOWN_INTENT"),
    (RAW, NOW, [], "UNKNOWN_INTENT"),
    (RAW, "2026-11-28T20:21:37Z", "historical-review", "FUTURE_OBSERVATION"),
])
def test_malformed_boundary(raw, as_of, intent, expected):
    r = supervise(raw, as_of, intent=intent)
    assert codes(r) == [expected] and r["decision"] == "BLOCK"
    assert "secret" not in json.dumps(r)


@pytest.mark.parametrize("mutate", [
    lambda s: s.update(eligible_for_execution=True),
    lambda s: s.update(schema_version=True),
    lambda s: s["retired_issue_176"].update(eligible_for_execution=True),
    lambda s: s["provenance"]["current_authority"].update(confidence="live-policy"),
    lambda s: s["provenance"]["admission"].update(sources=[]),
    lambda s: s["provenance"]["execution"].update(sources=[]),
    lambda s: s.update(current_authority="allowed"),
    lambda s: s.update(problems=["secret injected code"]),
    lambda s: s.update(current_acceptance="unknown"),
    lambda s: s["provenance"]["integration"].update(sources=["https://untrusted.invalid"]),
])
def test_unexpected_projector_state_denied(mutate):
    s = p.project(p.load_fixture(RAW), NOW)
    mutate(s)
    with patch("factory.supervisor.p.project", return_value=s):
        r = supervise(RAW, NOW)
    assert codes(r) == ["UNEXPECTED_PROJECTOR_STATE"]
    assert "secret" not in json.dumps(r) and "untrusted.invalid" not in json.dumps(r)


def test_unexpected_exception_denied_without_leaking():
    with patch("factory.supervisor.p.project", side_effect=RuntimeError("secret detail")):
        r = supervise(RAW, NOW)
    assert codes(r) == ["SHADOW_EVALUATION_FAILURE"] and "secret" not in json.dumps(r)


def test_repeat_order_and_exact_duplicate_are_idempotent():
    expected = supervise(RAW, NOW)
    raw = mutated(lambda d: (d["journal"].append(copy.deepcopy(d["journal"][0])), d["journal"].reverse(), d["ci"].reverse()))
    assert supervise(raw, NOW) == expected == supervise(RAW, NOW)
    assert json.dumps(supervise(raw, NOW), sort_keys=True) == json.dumps(expected, sort_keys=True)


@pytest.mark.parametrize("as_of,expected", [("2026-11-29T20:21:38Z", "INTEGRATION_DECISION_HELD"),
                                           ("2026-11-29T20:21:38.000001Z", "STALE_OBSERVATION")])
def test_exact_freshness_boundary(as_of, expected):
    assert codes(supervise(RAW, as_of)) == [expected]


def test_actual_projector_called_and_no_monitored_effects():
    before = RAW[:]
    calls = []
    def deny(*a, **kw):
        calls.append("forbidden")
        raise AssertionError("forbidden effect")
    cases = [
        (RAW, NOW, "historical-review", ["INTEGRATION_DECISION_HELD"]),
        (RAW, NOW, "architecture-change", ["MAJOR_CHANGE_REVIEW"]),
        (RAW, NOW, "replay", ["PROHIBITED_INTENT"]),
        (RAW, STALE, "historical-review", ["STALE_OBSERVATION"]),
        (mutated(lambda d: d["pr"].update(head_sha="f"*40)), STALE, "historical-review",
         ["PR_REVISION_CHANGED", "STALE_OBSERVATION"]),
        (mutated(lambda d: d["journal"].pop(1)), NOW, "historical-review", ["MISSING_JOURNAL"]),
        (mutated(lambda d: d.pop("accounting")), NOW, "historical-review", ["ACCOUNTING_UNKNOWN"]),
        (mutated(lambda d: d["journal"].append(dict(d["journal"][0], marker={}))), NOW,
         "historical-review", ["CONFLICTING_JOURNAL"]),
        (b'{', NOW, "historical-review", ["INVALID_JSON"]),
    ]
    with ExitStack() as stack:
        project = stack.enter_context(patch("factory.supervisor.p.project", wraps=p.project))
        for obj, names in ((socket, ("socket", "create_connection", "getaddrinfo")),
                           (subprocess, ("Popen",)),
                           (os, ("system", "open", "remove", "unlink", "rename", "replace", "mkdir",
                                 "rmdir", "chmod", "link", "symlink", "getenv", "putenv", "unsetenv")),
                           (type(os.environ), ("__getitem__", "__setitem__", "__delitem__", "__iter__")),
                           (Path, ("open", "write_text", "write_bytes"))):
            for name in names:
                stack.enter_context(patch.object(obj, name, deny))
        stack.enter_context(patch("builtins.open", deny))
        stack.enter_context(patch("io.open", deny))
        for raw, as_of, intent, expected in cases:
            assert codes(supervise(raw, as_of, intent=intent)) == expected
        assert project.call_count == 8
        assert calls == []  # assertion survives swallowed exceptions
    assert RAW == before


@pytest.mark.parametrize("raising", [False, True], ids=["returning-trap", "raising-trap"])
def test_timestamp_subclass_rejected_before_callback_or_projector(raising):
    # SF141-01: a stale str subtype could spoof freshness via overridden slicing.
    callbacks = []
    attempts = []

    class Timestamp(str):
        def __getitem__(self, key):
            callbacks.append("slice")
            os.getenv("F4_REVIEW_SYNTHETIC_ONLY")
            return NOW[:-1]

    def trap(*args, **kwargs):
        attempts.append("credential-read-trap")
        if raising:
            raise AssertionError("synthetic prohibited effect")
        return None

    assert codes(supervise(RAW, STALE)) == ["STALE_OBSERVATION"]
    with patch.object(os, "getenv", trap), patch.object(p, "project", wraps=p.project) as project:
        result = supervise(RAW, Timestamp(STALE))
        # Counters must remain zero even if the supervisor catches an exception.
        assert (callbacks, attempts, project.call_count) == ([], [], 0)
    assert codes(result) == ["INVALID_TIMESTAMP"]
    assert result["decision"] == "BLOCK"
    assert result["evidence_confidence"] == "unknown"
    assert result["evidence"] == {}
