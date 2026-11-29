"""F4.5b: public pin gate and private inert grouping mechanics, no live trust."""
import itertools
import json
import os
import socket
import subprocess
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from factory import evidence_batch as b, projection as p, supervisor as s

RAW = (Path(__file__).parent / "fixtures/factory/v5-delivery-178.json").read_bytes()
NOW = "2026-11-28T20:21:39Z"
STALE = "2026-11-29T20:21:38.000001Z"


def held(r):
    assert r["authority"] == "held" and r["eligible_for_execution"] is False
    assert r["requires_separate_authorization"] is True
    assert r["current_live_state"] == "unknown"
    assert r["decision"] in ("BLOCK", "ESCALATE")
    assert r == json.loads(json.dumps(r))


def rejected(r, code):
    held(r)
    assert r["decision"] == "BLOCK" and r["rejection"] == code
    assert r["queue"] == [] and r["evidence"] == {}
    assert r["evidence_confidence"] == "unknown"
    assert r["capture_count"] == r["duplicate_count"] == 0


@pytest.mark.parametrize("when,decision", [(NOW, "ESCALATE"), (p.OBSERVED_AT, "ESCALATE"),
    ("2026-11-29T20:21:38Z", "ESCALATE"), (STALE, "BLOCK"), ("9999-12-31T23:59:59Z", "BLOCK")])
def test_exact_capture_parity(when, decision):
    r = b.evaluate_captures((RAW,), when)
    held(r)
    assert r["rejection"] is None and r["decision"] == decision
    assert r["evidence_confidence"] == "matched-reviewed-historical-not-live"
    e = r["evidence"]
    assert e["historical_supervisor"] == s.supervise(RAW, when)
    assert e["historical_projection"] == p.project(p.load_fixture(RAW), when)
    assert e["source_material_revision"] == e["source_approval"] == e["capture_completeness"] == "unknown"
    assert e["historical_projection"]["historical_acceptance"] == "recorded-owner-accepted"
    assert r["queue"][0]["codes"] == [e["historical_supervisor"]["queue"][0]["code"]]
    assert r["queue"][0]["priority"] == (1 if decision == "BLOCK" else 2)


@pytest.mark.parametrize("count", [1, 2, 3, 8])
def test_exact_duplicates(count):
    with patch.object(s, "supervise", wraps=s.supervise) as spy:
        r = b.evaluate_captures((RAW,) * count, NOW)
        assert spy.call_count == 1
    held(r)
    assert r["capture_count"] == count and r["duplicate_count"] == count - 1
    assert len(r["queue"]) == 1


def change(path, value):
    data = json.loads(RAW)
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return json.dumps(data).encode()


@pytest.mark.parametrize("bad", [b'{}', b'{', b'{"x":1,"x":2}', b'{"x":NaN}', b'['*1000,
    b'{"kind":"synthetic-batch","observations":[{"delivery_id":"S01","verification":"pass"}]}',
    RAW+b'\n', RAW.replace(b'178', b'176', 1), RAW.decode().encode('utf-16'),
    RAW.decode().encode('utf-32'), b'{"trusted":true,"secret":"do-not-echo"}',
    b'{"capture_sha256":"'+b._CAPTURE_178.encode()+b'","authenticated":true}',
    change(("source_issue",), "Young-Consultations/portfolio-tasks#167"),
    change(("source_issue",), "Young-Consultations/portfolio-tasks#170"),
    change(("source_issue",), "Young-Consultations/portfolio-tasks#176"),
    change(("observed_at",), NOW), change(("pr", "head_sha"), "a"*40),
    change(("pr", "base_sha"), "b"*40), change(("runs", "execution", "attempt"), 2),
    change(("runs", "execution", "attempt"), True), change(("journal", 1, "comment_id"), "0"),
    change(("journal", 1, "marker", "result_sha256"), "a"*64),
    change(("journal", 1, "marker", "effect_sha256"), "b"*64),
    change(("ci", 0, "head_sha"), "b"*40), change(("acceptance", "author"), "forged")])
def test_unknown_whole_batch_rejected_before_collaborators(bad):
    with patch.object(s, "supervise", wraps=s.supervise) as sup, patch.object(p, "project", wraps=p.project) as proj, patch.object(p, "load_fixture", wraps=p.load_fixture) as load:
        for batch in ((bad,), (bad, RAW), (RAW, bad)):
            result = b.evaluate_captures(batch, NOW)
            rejected(result, "UNREVIEWED_CAPTURE")
            assert "do-not-echo" not in json.dumps(result)
        assert (sup.call_count, proj.call_count, load.call_count) == (0, 0, 0)


@pytest.mark.parametrize("batch,code", [((), "INVALID_BATCH"), ([RAW], "INVALID_BATCH"),
    ((RAW,)*9, "INVALID_BATCH"), ((RAW, None), "INVALID_CAPTURE_TYPE"),
    ((bytearray(RAW),), "INVALID_CAPTURE_TYPE"), ((b'',), "INVALID_CAPTURE_SIZE"),
    ((b'x'*(65536+1),), "INVALID_CAPTURE_SIZE"), ((b'x'*65536,)*8, "UNREVIEWED_CAPTURE")])
def test_bounds(batch, code):
    rejected(b.evaluate_captures(batch, NOW), code)


@pytest.mark.parametrize("time", [None, 1, "", "secret", "2026-11-28T20:21:39+00:00", "2026-02-30T00:00:00Z",
    "2026-11-28T20:21:60Z", "2026-11-28T20:21:39.0000001Z", "２０２６-11-28T20:21:39Z", "x"*10000])
def test_invalid_time(time):
    rejected(b.evaluate_captures((RAW,), time), "INVALID_TIMESTAMP")


def test_future_no_claims():
    with patch.object(s, "supervise", wraps=s.supervise) as sup:
        rejected(b.evaluate_captures((RAW,), "2026-11-28T20:21:37Z"), "FUTURE_OBSERVATION")
        assert sup.call_count == 0


def test_hostile_types_zero_callbacks():
    attempts = []
    def trap(*a, **kw):
        attempts.append(1)
        os.getenv("SYNTHETIC_TRAP_ONLY")
        raise AssertionError("callback")
    class Tuple(tuple):
        __len__ = __iter__ = __getitem__ = __hash__ = trap
    class Bytes(bytes):
        __len__ = __hash__ = __eq__ = __getitem__ = trap
    class Time(str):
        __len__ = __hash__ = __eq__ = __getitem__ = trap
    with patch.object(os, "getenv", trap), patch.object(s, "supervise", wraps=s.supervise) as spy:
        rejected(b.evaluate_captures(Tuple((RAW,)), NOW), "INVALID_BATCH")
        rejected(b.evaluate_captures((Bytes(RAW),), NOW), "INVALID_CAPTURE_TYPE")
        rejected(b.evaluate_captures((RAW,), Time(NOW)), "INVALID_TIMESTAMP")
        assert spy.call_count == 0
    assert attempts == []


def test_invalid_batch_fixed_precedence():
    for batch in itertools.permutations((RAW, None, b'')):
        rejected(b.evaluate_captures(batch, "bad"), "INVALID_CAPTURE_TYPE")


def test_effect_traps_on_actual_public_paths():
    attempts = []
    def deny(*a, **kw):
        attempts.append(1)
        raise AssertionError("effect")
    cases = [((RAW,), NOW), ((RAW, RAW), STALE), ((RAW,), "2026-11-28T20:21:37Z"),
             ((RAW, b'{}'), NOW), ((RAW,), "invalid"), ((b'{}',), NOW), ((), NOW)]
    expected = [b.evaluate_captures(batch, t) for batch, t in cases]
    with ExitStack() as stack:
        for obj, names in ((socket, ("socket", "create_connection", "getaddrinfo")),
            (subprocess, ("Popen",)), (os, ("system", "open", "remove", "unlink", "rename", "replace", "mkdir", "rmdir", "chmod", "link", "symlink", "getenv", "putenv", "unsetenv")),
            (type(os.environ), ("__getitem__", "__setitem__", "__delitem__", "__iter__")),
            (Path, ("open", "write_text", "write_bytes"))):
            for name in names:
                stack.enter_context(patch.object(obj, name, deny))
        stack.enter_context(patch("builtins.open", deny))
        stack.enter_context(patch("io.open", deny))
        for (batch, t), wanted in zip(cases, expected):
            assert b.evaluate_captures(batch, t) == wanted
    assert attempts == []


@pytest.mark.parametrize("error", [RuntimeError("secret"), ValueError("secret"), AssertionError("secret")])
def test_sanitized_collaborator_failure(error):
    with patch.object(s, "supervise", side_effect=error):
        result = b.evaluate_captures((RAW,), NOW)
    rejected(result, "EVIDENCE_EVALUATION_FAILURE")
    assert "secret" not in json.dumps(result)


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_interruption_propagates(error):
    with patch.object(s, "supervise", side_effect=error), pytest.raises(error):
        b.evaluate_captures((RAW,), NOW)


@pytest.mark.parametrize("field,value", [("authority", "allowed"), ("eligible_for_execution", True),
    ("requires_separate_authorization", False), ("decision", "ALLOW"), ("queue", []), ("evidence", {})])
def test_unexpected_supervisor_result(field, value):
    forged = s.supervise(RAW, NOW)
    forged[field] = value
    with patch.object(s, "supervise", return_value=forged):
        rejected(b.evaluate_captures((RAW,), NOW), "EVIDENCE_EVALUATION_FAILURE")


def test_unexpected_projector_result():
    real = p.project(p.load_fixture(RAW), NOW)
    real["attempt"] = {"run_id": p.RUNS["execution"][0], "run_attempt": True}
    with patch.object(s, "supervise", return_value=s.supervise(RAW, NOW)), patch.object(p, "project", return_value=real):
        rejected(b.evaluate_captures((RAW,), NOW), "EVIDENCE_EVALUATION_FAILURE")


# The following values are inert test-only internal rows, not captures,
# authenticated identities, or alternate catalog entries.
def row(source="TEST-A", delivery="D-A", **kw):
    defaults = dict(source=source, delivery=delivery, correlation=delivery, target="TEST-TARGET",
        capture_digest="test-capture-"+delivery, material_revision="test-revision-1",
        attempts=(("execution", "TEST-TARGET", "run-"+source+"-"+delivery, 1, "code-rev-1"),),
        pr_revision=("test-pr", "head-1", "base-1"), ci=(("TEST-TARGET", "ci-1", 1, "head-1"),),
        result_digest="test-result-1", effect_digest="test-effect-1", markers=(("receipt", "marker-1", "body-1"),))
    return b._Observation(**(defaults | kw))


@pytest.mark.parametrize("field,value,reason", [
    ("correlation", "D-B", "IDENTITY_CONFLICT"), ("target", "TEST-OTHER", "IDENTITY_CONFLICT"),
    ("material_revision", "test-revision-2", "MATERIAL_REVISION_CONFLICT"),
    ("attempts", (("execution", "TEST-TARGET", "run-1", 2, "code-rev-1"),), "ATTEMPT_CONFLICT"),
    ("pr_revision", ("test-pr", "head-2", "base-1"), "PR_REVISION_CONFLICT"),
    ("pr_revision", ("test-pr", "head-1", "base-2"), "PR_REVISION_CONFLICT"),
    ("ci", (("TEST-TARGET", "ci-1", 2, "head-1"),), "CI_CONFLICT"),
    ("result_digest", "test-result-2", "RESULT_CONFLICT"), ("effect_digest", "test-effect-2", "EFFECT_CONFLICT"),
    ("markers", (("receipt", "marker-1", "body-2"),), "JOURNAL_CONFLICT"),
    ("capture_digest", "different-capture", "CAPTURE_CONFLICT")])
def test_same_delivery_conflicts(field, value, reason):
    a = row()
    c = replace(a, **{field:value})
    q = b._rank((a, c))
    assert q == b._rank((c, a))
    assert len(q) == 1 and q[0]["priority"] == 0 and q[0]["disposition"] == "BLOCK"
    assert reason in q[0]["codes"] and "CAPTURE_CONFLICT" in q[0]["codes"]


def test_source_and_cross_source_id_conflict():
    a = row()
    q = b._rank((a, row("TEST-B", "D-A", capture_digest="other"), row("TEST-A", "D-B")))
    by_key = {(x["source_issue"],x["delivery_id"]):x for x in q}
    assert by_key[("TEST-A","D-A")]["codes"] == ["IDENTITY_CONFLICT", "SOURCE_HISTORY_CONFLICT"]
    assert by_key[("TEST-B","D-A")]["codes"] == ["IDENTITY_CONFLICT"]
    assert by_key[("TEST-A","D-B")]["codes"] == ["SOURCE_HISTORY_CONFLICT"]
    assert all(x["priority"] == 0 for x in q)


def test_marker_repeat_vs_physical_multiplicity():
    a = row()
    same = replace(a, markers=a.markers*2)
    assert b._rank((a,a,same)) == b._rank((a,))
    different = replace(a, markers=a.markers+(("receipt","marker-2","body-1"),))
    assert b._rank((different,))[0]["codes"] == ["JOURNAL_CONFLICT"]
    changed = replace(a, markers=a.markers+(("receipt","marker-1","body-2"),))
    assert b._rank((changed,))[0]["codes"] == ["JOURNAL_CONFLICT"]


@pytest.mark.parametrize("attempt", [True, 0, -1])
def test_internal_invalid_attempt(attempt):
    a = row(attempts=(("execution", "TEST-TARGET", "run-1", attempt, "code-rev-1"),))
    assert b._rank((a,))[0]["codes"] == ["ATTEMPT_CONFLICT"]


def test_internal_multiple_attempts_and_ci():
    a = row()
    a = replace(a, attempts=a.attempts+(("execution", "TEST-TARGET", "run-1", 2, "code-rev-1"),),
        ci=a.ci+(("TEST-TARGET", "ci-1", 2, "head-1"),))
    assert b._rank((a,))[0]["codes"] == ["ATTEMPT_CONFLICT", "CI_CONFLICT"]


def test_group_permutations_and_combined_blockers():
    a = row("TEST-A", "D-A", problems=("STALE_OBSERVATION", "ACCOUNTING_UNKNOWN"))
    c = replace(a, result_digest="new-result", problems=("VERIFICATION_FAILED",))
    rows = (a, a, c, row("TEST-B", "D-B", problems=("VERIFICATION_MISSING",)),
        row("TEST-C", "D-C", problems=("STALE_OBSERVATION",)), row("TEST-D", "D-D"))
    q = b._rank(rows)
    assert [x["priority"] for x in q] == [0,1,1,2]
    assert q[0]["codes"] == ["CAPTURE_CONFLICT", "RESULT_CONFLICT", "VERIFICATION_FAILED", "ACCOUNTING_UNKNOWN", "STALE_OBSERVATION"]
    assert q[-1]["recommendation"].startswith("Defer")
    assert all(b._rank(order) == q for order in itertools.permutations(rows))
    assert b._rank((rows[-1],))[0]["disposition"] == "ESCALATE"


@pytest.mark.parametrize("source", ["Young-Consultations/portfolio-tasks#167", "Young-Consultations/portfolio-tasks#170", "Young-Consultations/portfolio-tasks#176"])
def test_internal_retired_policy(source):
    # Deny test only, not a catalog entry or assertion of evidence.
    assert b._rank((row(source),))[0]["codes"] == ["RETIRED_SOURCE"]


def test_private_unknown_code_rejects():
    with pytest.raises(ValueError):
        b._rank((row(problems=("ALLOW",)),))


def test_invalid_boolean_attempt_cannot_disappear_during_dedupe():
    a = row()
    run = a.attempts[0]
    ci = a.ci[0]
    forged = replace(a, attempts=(run[:3]+(True,)+run[4:],), ci=(ci[:2]+(True,)+ci[3:],))
    assert a == forged  # Python value equality is weaker than identity typing.
    for rows in ((a,forged), (forged,a)):
        codes = b._rank(rows)[0]["codes"]
        assert "ATTEMPT_CONFLICT" in codes and "CI_CONFLICT" in codes


def test_execution_run_alias_across_deliveries():
    a = row()
    other = row("TEST-B", "D-B", attempts=a.attempts)
    q = b._rank((a,other))
    assert q == b._rank((other,a))
    assert all(x["codes"] == ["ATTEMPT_CONFLICT"] for x in q)


# SF45B-01: the validated first projection cannot vouch for an inconsistent
# second projection. Both recent and stale historical evidence must fail closed.
@pytest.mark.parametrize("when", [NOW, STALE], ids=["recent", "stale"])
@pytest.mark.parametrize("fault", [
    "missing-provenance", "unknown-verification-provenance",
    "contradictory-authority-provenance", "unknown-admission",
    "unknown-verification", "changed-reviewed-head", "boolean-ci-attempt",
])
def test_second_projection_consistency(fault, when):
    genuine = p.project(p.load_fixture(RAW), when)
    # Decode a separate ordinary JSON object; first projection remains genuine.
    forged = json.loads(json.dumps(genuine))
    if fault == "missing-provenance":
        forged.pop("provenance")
    elif fault == "unknown-verification-provenance":
        forged["provenance"]["verification"].update(confidence="unknown", sources=[])
    elif fault == "contradictory-authority-provenance":
        forged["provenance"]["current_authority"].update(confidence="live-policy", sources=[])
    elif fault == "unknown-admission":
        forged["admission"] = "unknown"
    elif fault == "unknown-verification":
        forged["verification"] = "unknown"
    elif fault == "changed-reviewed-head":
        forged["reviewed_revision"]["head_sha"] = "a" * 40
    else:
        forged["ci_evidence"][0]["attempt"] = True
    with patch.object(p, "project", side_effect=[genuine, forged]) as spy:
        result = b.evaluate_captures((RAW,), when)
    assert spy.call_count == 2
    rejected(result, "EVIDENCE_EVALUATION_FAILURE")


@pytest.mark.parametrize("fault", ["reference-time", "extra-field", "reviewed-base",
    "accounting", "float-ci-attempt", "schema-bool", "wrong-admission-source",
    "ci-tuple", "historical-source-disagreement", "historical-accounting-disagreement"])
def test_frozen_projection_profile_and_summary(fault):
    genuine = p.project(p.load_fixture(RAW), NOW)
    second = json.loads(json.dumps(genuine))
    summary = s.supervise(RAW, NOW)
    if fault == "reference-time":
        second["as_of"] = STALE
    elif fault == "extra-field":
        second["unexpected"] = "must-not-echo"
    elif fault == "reviewed-base":
        second["reviewed_revision"]["base_sha"] = "a" * 40
    elif fault == "accounting":
        second["accounting"]["invoice_verified"] = True
    elif fault == "float-ci-attempt":
        second["ci_evidence"][0]["attempt"] = 1.0
    elif fault == "schema-bool":
        second["schema_version"] = True
    elif fault == "wrong-admission-source":
        second["provenance"]["admission"]["sources"] = []
    elif fault == "ci-tuple":
        second["ci_evidence"] = tuple(second["ci_evidence"])
    elif fault == "historical-source-disagreement":
        summary["evidence"]["historical_acceptance_sources"] = []
    else:
        summary["evidence"]["accounting"] = "unknown"
    with patch.object(s, "supervise", return_value=summary), patch.object(p, "project", return_value=second):
        result = b.evaluate_captures((RAW,), NOW)
    rejected(result, "EVIDENCE_EVALUATION_FAILURE")
    assert "must-not-echo" not in json.dumps(result)
