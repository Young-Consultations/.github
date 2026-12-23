import json
import shutil
import subprocess
from pathlib import Path
import pytest
from scripts import rollback_policy, validate_release
ROOT=Path(__file__).resolve().parents[1]

def test_current_paired_binding_verifies():
    manifest=json.loads((ROOT/"release/release-manifest.json").read_text())
    registry=json.loads((ROOT/"config/codex-repositories.json").read_text())["repositories"]
    assert validate_release.v512_binding_errors(ROOT, registry, manifest)==[]

@pytest.mark.parametrize("fault", ["report", "pin", "tag", "registry", "activation", "resume", "tree", "correlated_adapter_drift", "predecessor_reuse"])
def test_paired_binding_tamper_denied(tmp_path, fault):
    stage=tmp_path/"release/staged-v5.1.2"
    shutil.copytree(ROOT/"release/staged-v5.1.2",stage)
    manifest=json.loads((ROOT/"release/release-manifest.json").read_text())
    registry=json.loads((ROOT/"config/codex-repositories.json").read_text())["repositories"]
    path=stage/"binding.json"
    b=json.loads(path.read_text())
    if fault=="report": (stage/"evidence/slugger-report.json").write_bytes(b"{}")
    elif fault=="pin": (stage/"evidence/consulting-pin.json").write_bytes(b"{}")
    elif fault=="tag": b["adapters"]["consulting"]["proposed_tag"]="codex-adapter-v5.0.0"
    elif fault=="registry": registry["Young-Consultations/slugger"]["conformance"]["adapter_commit_sha"]="0"*40
    elif fault=="activation": b["activation_requested"]=True
    elif fault=="resume": b["adapters"]["slugger"]["resolved_tag_commit_sha"]="0"*40
    elif fault=="tree": b["adapters"]["slugger"]["reviewed_tree_sha"]="0"*40
    elif fault=="correlated_adapter_drift":
        registry["Young-Consultations/slugger"]["conformance"]["adapter_commit_sha"]="0"*40
        b["adapters"]["slugger"]["resolved_tag_commit_sha"]="0"*40
        b["adapters"]["slugger"]["reviewed_merge_commit"]="0"*40
    elif fault=="predecessor_reuse": registry["Young-Consultations/slugger"]["idempotency"]["reusable_admission_releases"].append("ai-sdlc-v5.1.1")
    path.write_text(json.dumps(b))
    assert validate_release.v512_binding_errors(tmp_path, registry, manifest)

@pytest.mark.parametrize("version,tag", [("5.0.0","ai-sdlc-v5.0.0"),("5.1.0","ai-sdlc-v5.1.0"),("5.1.1","ai-sdlc-v5.1.1"),("5.1.2","ai-sdlc-v5.1.2")])
def test_v5_deny_only_identity_remains_exact(version,tag):
    m={"release_version":version,"tag":tag,"tag_published":False,"tag_commit_sha":None,"rollback_policy":rollback_policy.deny_policy()}
    assert rollback_policy.manifest_errors(m)==[]
    m["rollback_policy"]["real_resume_authorized"]=True
    assert rollback_policy.manifest_errors(m)
    m["rollback_policy"]=rollback_policy.deny_policy()
    m["tag"]="ai-sdlc-v5.2.0"
    assert rollback_policy.manifest_errors(m)


@pytest.mark.parametrize("fault", ["event", "head", "tree", "runs", "post_merge", "merge", "correlated_commit", "status", "readiness", "activation", "candidate_mode"])
def test_published_pr_ci_attestation_denies_tamper(tmp_path, fault):
    manifest=json.loads((ROOT/"release/release-manifest.json").read_text())
    if not manifest["tag_published"]:
        pytest.skip("publication attestation not present at immutable candidate")
    registry=json.loads((ROOT/"config/codex-repositories.json").read_text())["repositories"]
    stage=tmp_path/"release/staged-v5.1.2"
    shutil.copytree(ROOT/"release/staged-v5.1.2",stage)
    path=stage/"binding.json"
    b=json.loads(path.read_text())
    control=b["control_plane"]
    ci=control["reviewed_pr_ci"]
    if fault=="event": ci["event"]="push"
    elif fault=="head": ci["head_commit_sha"]="0"*40
    elif fault=="tree": ci["head_tree_sha"]="0"*40
    elif fault=="runs": ci["runs"]=ci["runs"][:-1]
    elif fault=="post_merge": control["post_merge_ci_url"]=ci["runs"][0]
    elif fault=="merge": control["resolved_commit_sha"]="0"*40
    elif fault=="correlated_commit":
        control["resolved_commit_sha"]="0"*40
        manifest["tag_commit_sha"]="0"*40
    elif fault=="status": b["status"]="READY"
    elif fault=="readiness": b["production_readiness_claim"]=True
    elif fault=="activation": b["activation_requested"]=True
    elif fault=="candidate_mode": manifest["tag_published"]=False
    path.write_text(json.dumps(b))
    assert validate_release.v512_binding_errors(tmp_path,registry,manifest)


def test_v51_evidence_and_tag_remain_historical():
    sha = subprocess.check_output(["git", "rev-parse", "refs/tags/ai-sdlc-v5.1.0^{commit}"], cwd=ROOT, text=True).strip()
    assert sha == "cc86d370e9db713f804bac6902fb4597f2f3e592"
    for name in ("binding.json", "evidence/consulting-pin.json", "evidence/consulting-report.json", "evidence/slugger-pin.json", "evidence/slugger-report.json"):
        path = "release/staged-v5.1/" + name
        assert (ROOT/path).read_bytes() == subprocess.check_output(["git", "show", "4cfc7e27e3712de321daf257d209ec350578089c:" + path], cwd=ROOT)


def test_v512_published_tag_is_exact_reviewed_candidate_and_controls_remain_frozen():
    manifest = json.loads((ROOT/"release/release-manifest.json").read_text())
    if not manifest["tag_published"]:
        pytest.skip("publication attestation not present at immutable candidate")
    tag = "ai-sdlc-v5.1.2"
    sha = subprocess.check_output(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", f"refs/tags/{tag}^{{tree}}"], cwd=ROOT, text=True).strip()
    assert sha == manifest["tag_commit_sha"] == "218229b9c330af45d4bfe27764d2fe8d624d8f0b"
    binding = json.loads((ROOT/"release/staged-v5.1.2/binding.json").read_text())
    assert tree == binding["control_plane"]["reviewed_tree_sha"] == "2b9273adf737d2bf6fac6870347085ac6191b055"
    frozen = json.loads(subprocess.check_output(["git", "show", f"{sha}:release/release-manifest.json"], cwd=ROOT, text=True))
    assert frozen["tag_published"] is False and frozen["tag_commit_sha"] is None
    assert {**frozen, "tag_published": True, "tag_commit_sha": sha} == manifest
    for path in (
        "config/codex-activation.json",
        "config/codex-repositories.json",
        "config/codex-credential-roles.json",
        "config/codex-result-trust.json",
        "config/codex-result-receiver-compatibility.json",
    ):
        assert (ROOT/path).read_bytes() == subprocess.check_output(["git", "show", f"{sha}:{path}"], cwd=ROOT)


def test_v511_historical_tag_and_evidence_remain_exact():
    sha = subprocess.check_output(["git", "rev-parse", "refs/tags/ai-sdlc-v5.1.1^{commit}"], cwd=ROOT, text=True).strip()
    assert sha == "c026690af4f83e29ccb546af46e5b7b2d0872b81"
    for name in ("binding.json", "evidence/consulting-pin.json", "evidence/consulting-report.json", "evidence/slugger-pin.json", "evidence/slugger-report.json"):
        path = "release/staged-v5.1.1/" + name
        assert (ROOT/path).read_bytes() == subprocess.check_output(["git", "show", "4bd0d9ec7a93515dbfb2d2cc13392a8668be932b:" + path], cwd=ROOT)
