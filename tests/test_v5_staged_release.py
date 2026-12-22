"""Offline structural verification of the non-deployable v5 overlay."""
import hashlib
import json
import shutil
import subprocess
import tempfile

import pytest
from pathlib import Path
from unittest.mock import patch

from scripts import generate_current_runtime, rollback_policy, runtime_preflight, validate_release

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "release/staged-v5"
TARGET = "Young-Consultations/consulting-playbook"
OVERLAY = STAGE / "overlay"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def prior_bytes(path):
    return subprocess.check_output(["git", "show", "8f76240caf48c4e4a0c38abd1e6bb23d2500bba6:" + path], cwd=ROOT)


def prior(path):
    return json.loads(prior_bytes(path))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_attested_binding_does_not_authorize_adoption():
    binding = load(STAGE / "binding.json")
    manifest = load(OVERLAY / "release/release-manifest.json")
    registry = load(OVERLAY / "config/codex-repositories.json")
    report_path = STAGE / "evidence/target-report.json"
    report = load(report_path)
    pin = load(STAGE / "evidence/target-pin.json")
    assert binding["status"] == "ATTESTED_PUBLICATION_BLOCKED_ADOPTION"
    assert binding["control_plane"]["resolved_commit_sha"] == "3cce887fc393fa80ed8f79308ca9b9c7241ce622"
    assert binding["control_plane"]["reviewed_tree_sha"] == "e1070f69f575ec72314fde937edf7762c69e5dab"
    assert binding["adapter"]["resolved_tag_commit_sha"] == binding["adapter"]["reviewed_merge_commit"]
    assert binding["production_readiness_claim"] is False
    assert binding["activation_requested"] is False
    assert manifest["release_version"] == "5.0.0"
    assert manifest["tag_published"] is False and manifest["tag_commit_sha"] is None
    assert manifest["rollback_policy"] == rollback_policy.deny_policy()
    assert "previous_known_good" not in manifest
    entry = registry["repositories"][TARGET]
    evidence = entry["conformance"]
    assert evidence["adapter_commit_sha"] == binding["adapter"]["reviewed_merge_commit"]
    assert evidence["adapter_ref"] == binding["adapter"]["proposed_tag"]
    assert evidence["report_sha256"] == binding["adapter"]["report_sha256"] == digest(report_path)
    raw = report_path.read_bytes()
    assert hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == binding["adapter"]["report_git_blob_sha"]
    revision = pin["adapter_revision"]
    pin["adapter_revision"] = None
    assert revision == "sha256:" + hashlib.sha256(
        json.dumps(pin, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert revision == report["adapter_revision"] == binding["adapter"]["conformance_revision"]
    assert report["production_readiness_claim"] is False
    assert report["activation_requested"] is False
    assert report["adapter_tag_published"] is False
    assert report["activation_evidence_sufficient"] is True
    assert len(report["scenario_results"]) == 29
    assert all(r["result"] == "pass" for r in report["scenario_results"])
    assert all(v == 0 for v in report["effect_traps"].values())
    assert report["failures"] == []


def test_overlay_preserves_disabled_targets_and_protected_roles():
    active = prior("config/codex-repositories.json")
    staged = load(OVERLAY / "config/codex-repositories.json")
    assert set(active["repositories"]) == set(staged["repositories"])
    for repo in active["repositories"]:
        if repo != TARGET:
            assert staged["repositories"][repo] == active["repositories"][repo]
    assert not (OVERLAY / "config/codex-activation.json").exists()
    enabled = prior("config/codex-activation.json")["targets"]
    assert [repo for repo, value in enabled.items() if value] == [TARGET]
    assert staged["repositories"][TARGET]["idempotency"]["reusable_admission_releases"] == ["ai-sdlc-v5.0.0"]
    compat = load(OVERLAY / "config/codex-result-receiver-compatibility.json")
    assert compat["receiver_release"] == "ai-sdlc-v5.0.0"
    assert compat["accepted_admission_releases"] == ["ai-sdlc-v5.0.0"]
    roles = load(OVERLAY / "config/codex-credential-roles.json")["repositories"][TARGET]
    env = roles["environments"]["consulting-playbook-codex"]
    assert "PUBLICATION_READINESS_EVIDENCE" in env["secrets"]
    assert "PUBLICATION_READINESS_EVIDENCE" not in roles["secrets"]
    assert {"PUBLICATION_POLICY_REVISION", "CODEX_AUTHORIZED_CONTROL_PLANE_SHA"} <= env["variables"].keys()
    assert not ({"PUBLICATION_POLICY_REVISION", "CODEX_AUTHORIZED_CONTROL_PLANE_SHA"} & roles["variables"].keys())
    assert "PUBLICATION_CANARY_AUTHORIZATION" not in env["variables"]


def test_structural_overlay_in_temporary_checkout_only():
    # No network, no tags, no write to the real repository, no candidate-ready claim.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for path in (".github/workflows", "config", "contracts", "actions", "tests/fixtures/mvp-v2"):
            shutil.copytree(ROOT / path, root / path)
        # Historical V5.0 overlay must use its exact, single-target activation bytes.
        (root / "config/codex-activation.json").write_bytes(prior_bytes("config/codex-activation.json"))
        for path in ("README.md", "pyproject.toml", "release/release-manifest.json", "release/current-runtime.json"):
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, dest)
        for src in OVERLAY.rglob("*"):
            if src.is_file():
                dest = root / src.relative_to(OVERLAY)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        assert validate_release.validate(root) == []
        assert "publishable release must declare tag_published true" in validate_release.validate(root, require_publishable=True)
        with patch.object(generate_current_runtime, "ROOT", root):
            assert generate_current_runtime.render() == (root / "release/current-runtime.json").read_text(encoding="utf-8")
    assert prior("release/release-manifest.json")["tag"] == "ai-sdlc-v5.0.0"
    assert prior("release/release-manifest.json")["tag_published"] is True

@pytest.fixture
def staged_root(tmp_path):
    for path in (".github/workflows", "config", "contracts", "actions", "tests/fixtures/mvp-v2"):
        shutil.copytree(ROOT / path, tmp_path / path)
    (tmp_path / "config/codex-activation.json").write_bytes(prior_bytes("config/codex-activation.json"))
    shutil.copyfile(ROOT / "README.md", tmp_path / "README.md")
    for src in OVERLAY.rglob("*"):
        if src.is_file():
            dest = tmp_path / src.relative_to(OVERLAY)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    return tmp_path


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


@pytest.mark.parametrize("fault", [
    "missing", "unknown", "candidate", "resume-true", "resume-zero",
    "extra", "null", "list", "legacy", "duplicate-key", "runtime-missing",
    "runtime-mismatch", "runtime-legacy", "runtime-identity",
    "publication-zero", "publication-sha-missing", "runtime-publication-zero",
    "runtime-sha-missing",
])
def test_invalid_rollback_metadata_fails_all_validation_modes(staged_root, fault):
    mp = staged_root / "release/release-manifest.json"
    rp = staged_root / "release/current-runtime.json"
    manifest, runtime = load(mp), load(rp)
    if fault == "missing":
        del manifest["rollback_policy"]
    elif fault == "unknown":
        manifest["rollback_policy"]["state"] = "safe"
    elif fault == "candidate":
        manifest["rollback_policy"]["candidate"] = {"release_version": "2.4.4"}
    elif fault == "resume-true":
        manifest["rollback_policy"]["real_resume_authorized"] = True
    elif fault == "resume-zero":
        manifest["rollback_policy"]["real_resume_authorized"] = 0
    elif fault == "extra":
        manifest["rollback_policy"]["approved"] = True
    elif fault == "null":
        manifest["rollback_policy"] = None
    elif fault == "list":
        manifest["rollback_policy"] = []
    elif fault == "legacy":
        manifest["previous_known_good"] = rollback_policy.LEGACY_PREDECESSOR
    elif fault == "runtime-missing":
        del runtime["rollback_policy"]
    elif fault == "runtime-mismatch":
        runtime["rollback_policy"]["real_resume_authorized"] = True
    elif fault == "runtime-legacy":
        runtime["previous_known_good"] = rollback_policy.LEGACY_PREDECESSOR
    elif fault == "runtime-identity":
        runtime["control_plane"]["release_version"] = "4.0.0"
    elif fault == "publication-zero":
        manifest["tag_published"] = 0
    elif fault == "publication-sha-missing":
        del manifest["tag_commit_sha"]
    elif fault == "runtime-publication-zero":
        runtime["control_plane"]["tag_published"] = 0
    elif fault == "runtime-sha-missing":
        del runtime["control_plane"]["tag_commit_sha"]
    write_json(mp, manifest)
    write_json(rp, runtime)
    if fault == "duplicate-key":
        raw = mp.read_text()
        mp.write_text(raw.replace('"rollback_policy": {', '"rollback_policy": null, "rollback_policy": {'))
    for mode in ({}, {"require_candidate_ready": True}, {"require_publishable": True}):
        assert any(x.startswith("rollback:") for x in validate_release.validate(staged_root, **mode))
    if not fault.startswith("runtime-"):
        with patch.object(generate_current_runtime, "ROOT", staged_root), pytest.raises(ValueError):
            generate_current_runtime.render()


def test_legacy_v4_exception_is_exact_and_not_resume_authority():
    manifest = load(ROOT / "release/release-manifest.json")
    runtime = load(ROOT / "release/current-runtime.json")
    manifest.update(release_version="4.0.0", tag=rollback_policy.LEGACY_TAG, tag_published=True, tag_commit_sha=rollback_policy.LEGACY_SHA, previous_known_good=rollback_policy.LEGACY_PREDECESSOR)
    manifest.pop("rollback_policy")
    runtime["control_plane"].update(release_version="4.0.0", tag=rollback_policy.LEGACY_TAG, tag_published=True, tag_commit_sha=rollback_policy.LEGACY_SHA)
    runtime["release_state"] = "published"
    runtime.pop("rollback_policy")
    assert rollback_policy.legacy_manifest(manifest)
    assert rollback_policy.runtime_errors(manifest, runtime) == []
    assert "rollback_policy" not in runtime
    manifest["tag_commit_sha"] = "0" * 40
    assert rollback_policy.manifest_errors(manifest)
    assert rollback_policy.recovery_denial()["rollback_policy"]["real_resume_authorized"] is False


def test_historical_candidate_remains_coherent_but_current_preflight_denies_old_scope(staged_root, monkeypatch, capsys):
    # Verify frozen V5.0 activation against the exact historical scope, not against today's deployment.
    raw = (staged_root / "config/codex-activation.json").read_bytes()
    runtime = load(staged_root / "release/current-runtime.json")
    assert runtime_preflight.activation_errors(raw, runtime, frozenset({TARGET})) == []
    # Current V5.1 admission must reject the historical single-target scope before any external call.
    monkeypatch.setattr(runtime_preflight, "ROOT", staged_root)
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py", "--offline", "--candidate"])
    with patch.object(runtime_preflight.subprocess, "run", side_effect=AssertionError("external call")):
        assert runtime_preflight.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "FAIL"
    assert report["failures"] == ["activation: enabled targets differ from reviewed expectation"]
    assert report["rollback_policy"] == rollback_policy.deny_policy()
    assert "hold new implementation dispatch" in report["rollback_next_action"]


def test_preflight_rejects_tampered_policy_before_external_calls(staged_root, monkeypatch, capsys):
    path = staged_root / "release/current-runtime.json"
    runtime = load(path)
    runtime["rollback_policy"]["real_resume_authorized"] = True
    write_json(path, runtime)
    monkeypatch.setattr(runtime_preflight, "ROOT", staged_root)
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py", "--candidate"])
    with patch.object(runtime_preflight.subprocess, "run", side_effect=AssertionError("external call")):
        assert runtime_preflight.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "FAIL"
    assert report["failures"][0].startswith("rollback:")


@pytest.mark.parametrize("candidate", [False, True])
def test_rollback_recovery_request_denies_without_external_calls(staged_root, candidate, monkeypatch, capsys):
    monkeypatch.setattr(runtime_preflight, "ROOT", staged_root if candidate else ROOT)
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py", "--rollback-recovery"])
    with patch.object(runtime_preflight.subprocess, "run", side_effect=AssertionError("external call")):
        assert runtime_preflight.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["rollback_policy"] == rollback_policy.deny_policy()
    assert "REAL resume denied" in report["failures"][0]

@pytest.mark.parametrize("fault", ["adapter-sha", "report-digest", "pin-blob", "report-bytes", "pin-bytes", "registry-sha"])
def test_candidate_ready_rejects_tampered_adapter_binding(tmp_path, fault):
    stage = tmp_path / "release/staged-v5"
    shutil.copytree(STAGE, stage)
    registry = prior("config/codex-repositories.json")["repositories"]
    binding_path = stage / "binding.json"
    binding = load(binding_path)
    assert validate_release.v5_adapter_binding_errors(tmp_path, registry) == []
    if fault == "adapter-sha":
        binding["adapter"]["resolved_tag_commit_sha"] = "0" * 40
    elif fault == "report-digest":
        binding["adapter"]["report_sha256"] = "0" * 64
    elif fault == "pin-blob":
        binding["adapter"]["pin_git_blob_sha"] = "0" * 40
    elif fault == "report-bytes":
        path = stage / "evidence/target-report.json"
        path.write_bytes(path.read_bytes() + b" ")
    elif fault == "pin-bytes":
        path = stage / "evidence/target-pin.json"
        path.write_bytes(path.read_bytes() + b" ")
    elif fault == "registry-sha":
        registry[TARGET]["conformance"]["adapter_commit_sha"] = "0" * 40
    write_json(binding_path, binding)
    assert validate_release.v5_adapter_binding_errors(tmp_path, registry)

@pytest.mark.parametrize("fault", ["missing", "wrong-sha", "wrong-tag", "missing-tree", "wrong-status", "readiness", "activation"])
def test_published_control_binding_rejects_tampering(tmp_path, fault):
    stage = tmp_path / "release/staged-v5"
    stage.mkdir(parents=True)
    path = stage / "binding.json"
    binding = load(STAGE / "binding.json")
    manifest = prior("release/release-manifest.json")
    write_json(path, binding)
    assert validate_release.v5_control_binding_errors(tmp_path, manifest) == []
    if fault == "missing":
        path.unlink()
    else:
        if fault == "wrong-sha":
            binding["control_plane"]["resolved_commit_sha"] = "0" * 40
        elif fault == "wrong-tag":
            binding["control_plane"]["proposed_tag"] = "ai-sdlc-v4.0.0"
        elif fault == "missing-tree":
            del binding["control_plane"]["reviewed_tree_sha"]
        elif fault == "wrong-status":
            binding["status"] = "BLOCKED_UNPUBLISHED_CONTROL_PLANE"
        elif fault == "readiness":
            binding["production_readiness_claim"] = True
        elif fault == "activation":
            binding["activation_requested"] = True
        write_json(path, binding)
    assert validate_release.v5_control_binding_errors(tmp_path, manifest)
