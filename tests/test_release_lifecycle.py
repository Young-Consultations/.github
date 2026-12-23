import json
import subprocess
from pathlib import Path

from scripts import validate_release

ROOT = Path(__file__).resolve().parents[1]


def test_current_published_release_is_structurally_coherent():
    assert validate_release.validate() == []


def test_attestation_passes_publication_and_rejects_candidate_gate():
    assert validate_release.validate() == []
    published = json.loads((ROOT / "release/release-manifest.json").read_text())["tag_published"]
    if published:
        assert validate_release.validate(require_publishable=True) == []
        assert "candidate readiness requires an unpublished release without a tag commit" in validate_release.validate(require_candidate_ready=True)
    else:
        assert validate_release.validate(require_candidate_ready=True) == []
        assert "publishable release must declare tag_published true" in validate_release.validate(require_publishable=True)


def test_historical_v5_tag_is_exact_reviewed_candidate_and_remains_unmodified():
    manifest = json.loads(subprocess.check_output(["git", "show", "8f76240caf48c4e4a0c38abd1e6bb23d2500bba6:release/release-manifest.json"], cwd=ROOT, text=True))
    binding = json.loads((ROOT / "release/staged-v5/binding.json").read_text())
    sha = subprocess.check_output(["git", "rev-parse", "refs/tags/ai-sdlc-v5.0.0^{commit}"], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "refs/tags/ai-sdlc-v5.0.0^{tree}"], cwd=ROOT, text=True).strip()
    assert sha == manifest["tag_commit_sha"] == binding["control_plane"]["resolved_commit_sha"] == "3cce887fc393fa80ed8f79308ca9b9c7241ce622"
    assert tree == binding["control_plane"]["reviewed_tree_sha"] == "e1070f69f575ec72314fde937edf7762c69e5dab"
    frozen = json.loads(subprocess.check_output(
        ["git", "show", f"{sha}:release/release-manifest.json"], cwd=ROOT, text=True))
    assert frozen["tag_published"] is False and frozen["tag_commit_sha"] is None
    assert frozen["rollback_policy"]["real_resume_authorized"] is False
    assert {**frozen, "tag_published": True, "tag_commit_sha": sha} == manifest
    for path in ("config/codex-activation.json", "config/codex-repositories.json",
                 "config/codex-credential-roles.json", "config/codex-result-receiver-compatibility.json"):
        assert subprocess.check_output(["git", "show", f"{sha}:{path}"], cwd=ROOT) == subprocess.check_output(["git", "show", "8f76240caf48c4e4a0c38abd1e6bb23d2500bba6:" + path], cwd=ROOT)


def test_published_release_requires_trusted_journal_authors(monkeypatch):
    original_load = validate_release.load_json

    def without_result_authors(path):
        document = original_load(path)
        if path.name == "codex-result-trust.json":
            document["trusted_result_authors"] = []
        return document

    monkeypatch.setattr(validate_release, "load_json", without_result_authors)
    assert "release readiness must name trusted authors for every journal role" in (
        validate_release.validate(require_publishable=True)
    )


def test_mvp_fixture_targets_match_attested_published_manifest():
    manifest = json.loads((ROOT / "release/release-manifest.json").read_text(encoding="utf-8"))
    fixture = json.loads((ROOT / "tests/fixtures/mvp-v2/manifest.json").read_text(encoding="utf-8"))
    assert manifest["release_version"] == "5.1.1"
    if manifest["tag_published"]:
        assert len(manifest["tag_commit_sha"]) == 40
    else:
        assert manifest["tag_commit_sha"] is None
    assert "immutable_reference" not in fixture
    assert "immutable_reference" not in manifest
    assert sorted(fixture["targets"]) == manifest["supported_targets"]


def test_mutable_router_reference_is_rejected(tmp_path):
    for path in (
        "release/release-manifest.json", "contracts/contract-version.txt",
        "config/codex-repositories.json", "config/codex-activation.json",
        "pyproject.toml", "README.md",
    ):
        destination = tmp_path / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / path).read_bytes())
    workflow = tmp_path / ".github/workflows/caller.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text(
        "uses: Young-Consultations/.github/.github/workflows/codex-router.yml@main\n",
        encoding="utf-8",
    )
    assert any("mutable organization workflow ref" in error for error in validate_release.validate(tmp_path))


def test_legacy_v4_predecessor_is_historical_identity_not_rollback_authority():
    manifest = json.loads(subprocess.check_output(["git", "show", "c29cdade8e38e8b5b6ec3a831b9dc3be24266981:release/release-manifest.json"], cwd=ROOT, text=True))
    assert manifest["previous_known_good"] == {
        "release_version": "2.4.4",
        "commit_sha": "adb57508762168b3410f52e8a7b0151078c6e9b9",
    }
    sha = manifest["previous_known_good"]["commit_sha"]
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode()


def test_historical_published_3_0_3_tag_is_immutable_and_preserves_3_0_2():
    manifest = json.loads(subprocess.check_output(
        ["git", "show", "ai-sdlc-v3.1.0:release/release-manifest.json"], cwd=ROOT, text=True))
    assert "immutable_reference" not in manifest
    assert manifest["tag"] == "ai-sdlc-v3.1.0"
    assert manifest["tag_published"] is False
    assert manifest["tag_commit_sha"] is None
    historical_tag = "ai-sdlc-v3.0.3"
    historical_sha = "f3229bfa4a06da963cae7c390c6075b4f6c12f7b"
    result = subprocess.run(
        ["git", "rev-list", "-n", "1", historical_tag],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == historical_sha
    current = subprocess.run(
        ["git", "rev-list", "-n", "1", manifest["tag"]],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert current.returncode == 0, current.stderr
    assert current.stdout.strip() == "e9d11fc99fee73d247c93699f058ed64786bd4c0"
    predecessor = subprocess.run(
        ["git", "rev-list", "-n", "1", "ai-sdlc-v3.0.2"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert predecessor.returncode == 0, predecessor.stderr
    assert predecessor.stdout.strip() == "eae81af30eb8f1e2cf51a30b1e5a6d7dbd76bc6e"


def test_manifest_paths_cannot_escape_the_repository(tmp_path):
    errors = []
    assert validate_release.safe_manifest_json_path(
        tmp_path, "../outside.json", "current_runtime", errors
    ) is None
    assert errors == ["current_runtime must be a safe repository-relative JSON path"]


def test_legacy_v4_release_records_historical_recovery_of_3_0_3():
    manifest = json.loads(subprocess.check_output(["git", "show", "c29cdade8e38e8b5b6ec3a831b9dc3be24266981:release/release-manifest.json"], cwd=ROOT, text=True))
    assert manifest["release_version"] == "4.0.0"
    assert manifest["previous_known_good"]["release_version"] == "2.4.4"
    assert manifest["recovery_of"] == "3.0.3"
