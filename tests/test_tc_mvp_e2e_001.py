from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from scripts import run_tc_mvp_e2e_001 as e2e


def _target_root() -> Path:
    raw = os.environ.get(e2e.TARGET_ROOT_ENV)
    if not raw:
        pytest.skip("immutable consulting-playbook adapter checkout not available")
    root = Path(raw)
    if not root.is_dir():
        pytest.skip("immutable consulting-playbook adapter checkout not available")
    return root


def test_sim_passes_without_real_effects(tmp_path: Path) -> None:
    target_root = _target_root()
    report = tmp_path / "sim.json"
    assert e2e.run_sim(report, target_root) == []
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["test_id"] == "TC-MVP-E2E-001-SIM"
    assert payload["published_baseline"] == "5.0.0"
    assert payload["candidate_release"] == "5.1.2"
    assert e2e.TARGET_RECEIVER_RELEASE == "5.1.2"
    manifest = json.loads((e2e.ROOT / "release/release-manifest.json").read_text(encoding="utf-8"))
    assert payload["candidate_tag_published"] is manifest["tag_published"]
    assert payload["execution_provider"] == "fake"
    assert payload["dispatch_provider"] == "fake-in-process-target"
    assert payload["target"] == e2e.REAL_TARGET
    assert payload["shared_router_path"] is True
    assert payload["shared_target_adapter_path"] is True
    assert payload["shared_receiver_path"] is True
    assert payload["router_validation_result"] == "passed"
    assert payload["task_id"] == payload["delivery_id"] == payload["correlation_id"]
    assert payload["source_issue"]
    assert payload["control_plane_commit"]
    assert payload["sim_passed"] is True
    assert payload["real_acceptance_satisfied"] is False
    assert payload["primary_execution_status"] == "draft-pr-created"
    assert payload["duplicate_execution_status"] == "duplicate-reused"
    assert payload["first_receiver_receipt"] == "accepted"
    assert payload["duplicate_receiver_receipt"] == "accepted-duplicate"
    assert payload["receiver_forward_count"] == 1
    assert payload["conflicting_duplicate_result"] == "ambiguous-rejected"
    assert payload["primary_fake_effect_calls"] == {
        "discover_calls": 1,
        "codex_calls": 1,
        "validation_calls": 1,
        "publication_calls": 1,
    }
    assert payload["duplicate_fake_effect_calls"] == {
        "discover_calls": 1,
        "codex_calls": 0,
        "validation_calls": 0,
        "publication_calls": 0,
    }
    assert all(value == 0 for value in payload["effect_traps"].values())
    assert payload["failures"] == []


def test_control_plane_minor_candidate_requires_matching_receiver_pin() -> None:
    target_root = _target_root()
    assert e2e.TARGET_RECEIVER_RELEASE == "5.1.2"
    assert e2e._target_receiver_pin_errors(target_root) == []


def test_real_preflight_workflow_uses_current_control_plane_release_tag() -> None:
    source = Path(".github/workflows/tc-mvp-e2e-001.yml").read_text(encoding="utf-8")
    assert "ref: refs/tags/ai-sdlc-v5.1.2" in source
    assert "immutable ai-sdlc-v5.1.2 evidence" in source


def test_target_identity_mismatch_fails_before_adapter_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_root = _target_root()
    imported = False

    def forbidden_import(root: Path):
        nonlocal imported
        imported = True
        raise AssertionError("mismatched target must never be imported")

    monkeypatch.setattr(e2e, "_target_identity_errors", lambda root: ["identity mismatch"])
    monkeypatch.setattr(e2e, "_load_target_adapter", forbidden_import)
    errors = e2e.run_sim(tmp_path / "sim.json", target_root)
    assert "identity mismatch" in errors
    assert imported is False


def test_target_identity_git_failure_is_actionable(monkeypatch: pytest.MonkeyPatch) -> None:
    target_root = _target_root()
    original = e2e._git_output

    def failing_git(args: list[str], cwd: Path = e2e.ROOT):
        if cwd == target_root and args == ["rev-parse", "HEAD"]:
            return None, "git unavailable"
        return original(args, cwd)

    monkeypatch.setattr(e2e, "_git_output", failing_git)
    assert e2e._target_identity_errors(target_root) == [
        "target checkout identity cannot be read: git unavailable"
    ]


def test_publication_identity_compares_tag_with_attested_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = "1" * 40
    monkeypatch.setattr(e2e, "_load", lambda path: {"tag_commit_sha": expected})
    monkeypatch.setattr(e2e, "_git_output", lambda args, cwd=e2e.ROOT: (expected, None))
    assert e2e._control_plane_release_identity_errors() == []

    actual = "0" * 40
    monkeypatch.setattr(e2e, "_git_output", lambda args, cwd=e2e.ROOT: (actual, None))
    assert e2e._control_plane_release_identity_errors() == [
        f"published tag ai-sdlc-v5.1.2 resolves to {actual}, not attested commit {expected}"
    ]


def test_publication_identity_rejects_missing_attestation_before_tag_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(e2e, "_load", lambda path: {"tag_commit_sha": None})

    def forbidden_git(*args, **kwargs):
        raise AssertionError("tag lookup must not run without a valid attestation")

    monkeypatch.setattr(e2e, "_git_output", forbidden_git)
    assert e2e._control_plane_release_identity_errors() == [
        "published release must record a valid immutable tag commit SHA "
        "before tag identity can be verified"
    ]


def test_real_preflight_passes_for_published_release_when_identity_is_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_root = _target_root()
    monkeypatch.setattr(e2e, "_real_release_errors", lambda: [])
    monkeypatch.setattr(e2e, "_target_identity_errors", lambda root: [])
    monkeypatch.setattr(e2e, "_target_receiver_pin_errors", lambda root: [])

    missing = tmp_path / "missing.json"
    errors = e2e.run_real_preflight(missing, target_root)
    assert "SIM evidence is missing" in errors

    report = tmp_path / "sim.json"
    assert e2e.run_sim(report, target_root) == []
    payload = json.loads(report.read_text(encoding="utf-8"))
    attested_commit = "1" * 40
    payload["control_plane_commit"] = attested_commit
    report.write_text(json.dumps(payload), encoding="utf-8")
    original_load = e2e._load

    def published_manifest(path):
        value = original_load(path)
        if path == e2e.RELEASE_MANIFEST:
            value = dict(value)
            value["tag_commit_sha"] = attested_commit
        return value

    monkeypatch.setattr(e2e, "_load", published_manifest)
    assert e2e.run_real_preflight(report, target_root) == []


def test_sim_cannot_claim_real_acceptance(tmp_path: Path) -> None:
    target_root = _target_root()
    report = tmp_path / "sim.json"
    assert e2e.run_sim(report, target_root) == []
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["real_acceptance_satisfied"] = True
    report.write_text(json.dumps(payload), encoding="utf-8")
    assert "SIM evidence incorrectly claims REAL acceptance" in e2e.run_real_preflight(
        report, target_root
    )


def test_real_preflight_requires_full_shared_path_evidence(tmp_path: Path) -> None:
    target_root = _target_root()
    report = tmp_path / "sim.json"
    assert e2e.run_sim(report, target_root) == []
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["shared_router_path"] = False
    report.write_text(json.dumps(payload), encoding="utf-8")
    assert (
        "SIM evidence did not exercise the shared router, target, and receiver paths"
        in e2e.run_real_preflight(report, target_root)
    )


def test_real_preflight_rejects_tampered_effect_evidence(tmp_path: Path) -> None:
    target_root = _target_root()
    report = tmp_path / "sim.json"
    assert e2e.run_sim(report, target_root) == []
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["effect_traps"]["real_pull_requests_created"] = 1
    report.write_text(json.dumps(payload), encoding="utf-8")
    assert "SIM evidence does not prove zero prohibited real effects" in e2e.run_real_preflight(
        report, target_root
    )


def test_real_preflight_rejects_stale_control_plane_evidence(tmp_path: Path) -> None:
    target_root = _target_root()
    report = tmp_path / "sim.json"
    assert e2e.run_sim(report, target_root) == []
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["control_plane_commit"] = "0" * 40
    report.write_text(json.dumps(payload), encoding="utf-8")
    assert (
        "SIM evidence does not match the attested immutable control plane/REAL target/adapter"
        in e2e.run_real_preflight(report, target_root)
    )


@pytest.mark.parametrize("fault", [None, "missing", "extra", "nonboolean", "duplicate", "unknown"])
def test_exact_two_target_activation_scope(tmp_path, monkeypatch, fault):
    slugger = "Young-Consultations/slugger"
    flags = {
        "Young-Consultations/.github": False,
        e2e.REAL_TARGET: True,
        "Young-Consultations/portfolio-tasks": False,
        slugger: True,
    }
    if fault == "missing":
        flags.pop(slugger)
    elif fault == "extra":
        flags["Young-Consultations/portfolio-tasks"] = True
    elif fault == "nonboolean":
        flags[slugger] = 1
    elif fault == "unknown":
        flags["Young-Consultations/not-registered"] = False
    raw = json.dumps({"activation_format_version": 1, "targets": flags})
    if fault == "duplicate":
        raw = raw.replace('"Young-Consultations/slugger": true',
                          '"Young-Consultations/slugger": true, "Young-Consultations/slugger": true')
    path = tmp_path / "activation.json"
    path.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(e2e, "ACTIVATION", path)
    assert bool(e2e._activation_errors()) is (fault is not None)
