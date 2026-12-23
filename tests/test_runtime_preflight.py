import base64
import json
import subprocess
import pytest
from pathlib import Path


from scripts import generate_current_runtime, runtime_preflight


@pytest.fixture(autouse=True)
def published_preflight_fixture(request, monkeypatch):
    # Keep deployed-mode regressions independent of the current candidate state.
    if request.node.name not in {
        "test_deployed_live_runtime_fails_before_cutover_and_accepts_exact_source_pin",
        "test_published_runtime_does_not_use_candidate_bypass",
        "test_missing_audit_token_reports_failed_credential_boundary",
    }:
        return
    original = runtime_preflight.load
    def load(path):
        value = original(path)
        if path == "release/release-manifest.json":
            value.update(release_version="4.0.0", tag="ai-sdlc-v4.0.0", tag_published=True, tag_commit_sha="6e51f058bf828b0732cb1b773ba1835acaa1d5cd", previous_known_good=runtime_preflight.rollback_policy.LEGACY_PREDECESSOR)
            value.pop("rollback_policy", None)
        if path == "release/current-runtime.json":
            value.pop("rollback_policy", None)
            value["release_state"] = "published"
            value["control_plane"].update(release_version="4.0.0", tag="ai-sdlc-v4.0.0", tag_published=True,
                tag_commit_sha="6e51f058bf828b0732cb1b773ba1835acaa1d5cd")
        return value
    monkeypatch.setattr(runtime_preflight, "load", load)


def test_current_runtime_record_is_generated_from_authoritative_state():
    path = Path("release/current-runtime.json")
    assert path.read_text(encoding="utf-8") == generate_current_runtime.render()
    value = json.loads(path.read_text(encoding="utf-8"))
    manifest = json.loads(Path("release/release-manifest.json").read_text())
    assert value["release_state"] == ("published" if manifest["tag_published"] else "candidate")
    assert value["control_plane"]["tag"] == "ai-sdlc-v5.1.2"
    assert value["control_plane"]["tag_published"] is manifest["tag_published"]
    assert value["control_plane"]["tag_commit_sha"] == manifest["tag_commit_sha"]
    assert value["activation"]["enabled_targets"] == [
        "Young-Consultations/consulting-playbook",
        "Young-Consultations/slugger",
    ]


def test_published_attestation_passes_offline_and_rejects_candidate_bypass():
    manifest = json.loads(Path("release/release-manifest.json").read_text())
    if not manifest["tag_published"]:
        for args, code in ((["--offline", "--candidate"], 0), (["--offline"], 1)):
            result = subprocess.run(["python3", "scripts/runtime_preflight.py", *args],
                                    check=False, text=True, capture_output=True)
            assert result.returncode == code, result.stdout + result.stderr
            assert json.loads(result.stdout)["rollback_policy"]["real_resume_authorized"] is False
        return
    for args, code, status, publication in [
        (["--offline"], 0, "PASS", "PASS"),
        (["--offline", "--candidate"], 1, "FAIL", "PASS"),
    ]:
        result = subprocess.run(
            ["python3", "scripts/runtime_preflight.py", *args],
            check=False, text=True, capture_output=True,
        )
        assert result.returncode == code, result.stdout + result.stderr
        report = json.loads(result.stdout)
        assert report["status"] == status
        assert report["release_state"] == "published"
        assert report["checks"][1] == {"boundary": "release-publication", "status": publication}
        assert report["rollback_policy"]["real_resume_authorized"] is False

def _source_workflow(tag: str, *, extra_job: bool = False) -> dict:
    source = (
        "jobs:\n"
        + ("  unrelated:\n    uses: Young-Consultations/.github/"
           ".github/workflows/codex-router.yml@ai-sdlc-v3.1.0\n" if extra_job else "")
        + "  route:\n"
        + "    needs: prepare\n"
        + f"    uses: Young-Consultations/.github/.github/workflows/codex-router.yml@{tag}\n"
        + "  summary:\n    runs-on: ubuntu-latest\n"
    )
    return {
        "type": "file", "encoding": "base64",
        "content": base64.b64encode(source.encode("utf-8")).decode("ascii"),
    }


def test_source_router_pin_checks_exact_main_route_job(monkeypatch):
    expected_endpoint = (
        "repos/Young-Consultations/portfolio-tasks/contents/"
        ".github/workflows/route-approved-task.yml?ref=main"
    )

    def verified_api(endpoint, *, token=None):
        assert endpoint == expected_endpoint
        assert token == "audit-token"
        return _source_workflow("ai-sdlc-v3.1.0")

    monkeypatch.setattr(runtime_preflight, "api_one", verified_api)
    assert runtime_preflight.audit_source_router_pin("ai-sdlc-v3.1.0", "audit-token") == []


def test_source_router_pin_rejects_old_version_even_when_other_job_is_new(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight, "api_one",
        lambda *args, **kwargs: _source_workflow(
            "ai-sdlc-v3.0.3", extra_job=True,
        ),
    )
    errors = runtime_preflight.audit_source_router_pin(
        "ai-sdlc-v3.1.0", "audit-token"
    )
    assert len(errors) == 1
    assert errors[0].startswith("source-pin:")


def test_source_router_pin_fails_closed_on_inaccessible_or_invalid_evidence(monkeypatch):
    for value in (
        {"type": "file", "encoding": "base64", "content": "!invalid!"},
        {"type": "dir", "encoding": "base64", "content": "Z29vZA=="},
        _source_workflow("ai-sdlc-v3.1.0".replace("3.1.0", "main")),
    ):
        monkeypatch.setattr(runtime_preflight, "api_one", lambda *a, **k: value)
        # The mutable ref case must not be accepted; other malformed responses
        # also fail closed without silently treating missing evidence as PASS.
        assert runtime_preflight.audit_source_router_pin(
            "ai-sdlc-v3.1.0", "audit-token"
        )[0].startswith("source-pin:")
    monkeypatch.setattr(
        runtime_preflight, "api_one",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("not authorized")),
    )
    assert runtime_preflight.audit_source_router_pin(
        "ai-sdlc-v3.1.0", "audit-token"
    )[0].startswith("source-pin: cannot verify")


def test_deployed_live_runtime_fails_before_cutover_and_accepts_exact_source_pin(
    monkeypatch, capsys,
):
    monkeypatch.setenv("PREFLIGHT_AUDIT_TOKEN", "audit-token")
    monkeypatch.setattr(runtime_preflight, "remote_tag_commit",
                        lambda tag: "6e51f058bf828b0732cb1b773ba1835acaa1d5cd")
    monkeypatch.setattr(runtime_preflight, "audit_credentials", lambda *a: [])
    monkeypatch.setattr(runtime_preflight, "audit_result_sender_binding", lambda *a: [])
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py"])
    monkeypatch.setattr(
        runtime_preflight, "api_one",
        lambda *a, **k: _source_workflow("ai-sdlc-v3.0.3"),
    )
    assert runtime_preflight.main() == 1
    rejected = json.loads(capsys.readouterr().out)
    assert rejected["status"] == "FAIL"
    assert {"boundary": "deployed-source-router-pin", "status": "FAIL"} in rejected["checks"]
    assert any(x.startswith("source-pin:") for x in rejected["failures"])
    monkeypatch.setattr(
        runtime_preflight, "api_one",
        lambda *a, **k: _source_workflow("ai-sdlc-v4.0.0"),
    )
    assert runtime_preflight.main() == 0
    accepted = json.loads(capsys.readouterr().out)
    assert accepted["status"] == "PASS"
    assert "run immutable REAL preflight" in accepted["next_action"]
    assert "run SIM" not in accepted["next_action"]
    assert {"boundary": "deployed-source-router-pin", "status": "PASS"} in accepted["checks"]


def test_published_runtime_does_not_use_candidate_bypass(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py", "--offline", "--candidate"])
    assert runtime_preflight.main() != 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "FAIL"
    assert any("cannot use candidate mode" in x for x in report["failures"])


def test_credential_roles_cover_enabled_and_reviewed_disabled_target():
    roles = json.loads(
        Path("config/codex-credential-roles.json").read_text(encoding="utf-8")
    )["repositories"]
    assert set(roles) == {
        "Young-Consultations/.github",
        "Young-Consultations/portfolio-tasks",
        "Young-Consultations/consulting-playbook",
        "Young-Consultations/slugger",
    }
    assert "CODEX_ROUTER_TOKEN" in roles["Young-Consultations/portfolio-tasks"]["secrets"]
    assert "PORTFOLIO_APPROVERS" in roles["Young-Consultations/portfolio-tasks"]["variables"]
    consulting = roles["Young-Consultations/consulting-playbook"]
    assert "AI_SDLC_RESULT_WRITER_PRIVATE_KEY" in consulting["secrets"]
    assert "CODEX_RESULT_TOKEN" not in consulting["secrets"]
    assert "OPENAI_API_KEY" not in consulting["secrets"]
    assert "OPENAI_API_KEY" in (
        consulting["environments"]["consulting-playbook-codex"]["secrets"]
    )
    assert roles["Young-Consultations/slugger"]["environments"]["slugger-codex-production"] == consulting["environments"]["consulting-playbook-codex"]


def test_workflow_separates_release_and_audit_credential_roles():
    workflow = Path(".github/workflows/runtime-preflight.yml").read_text(encoding="utf-8")
    assert "GH_TOKEN: ${{ github.token }}" in workflow
    assert "PREFLIGHT_AUDIT_TOKEN: ${{ secrets.PREFLIGHT_AUDIT_TOKEN }}" in workflow
    assert "GH_TOKEN: ${{ secrets.PREFLIGHT_AUDIT_TOKEN }}" not in workflow


def test_deployed_workflow_rejects_non_main_dispatch_before_checkout():
    import yaml

    workflow = yaml.safe_load(Path(".github/workflows/runtime-preflight.yml").read_text())
    steps = workflow["jobs"]["preflight"]["steps"]
    guard = steps[0]
    assert guard["if"] == "${{ !inputs.candidate_mode }}"
    assert "refs/heads/main" in guard["run"]
    assert "exit 1" in guard["run"]
    assert "actions/checkout@" in steps[1]["uses"]
    assert steps[1]["with"]["ref"] == "${{ inputs.candidate_mode && github.ref || 'main' }}"


def test_credential_metadata_uses_only_the_audit_token(monkeypatch):
    observed = {}

    def fake_api(endpoint, *, token=None):
        observed["endpoint"] = endpoint
        observed["token"] = token
        return [{"secrets": [{"name": "EXAMPLE"}]}]

    monkeypatch.setattr(runtime_preflight, "api", fake_api)
    assert runtime_preflight.named_values("org/repo", "secrets", "audit-token") == {
        "EXAMPLE"
    }
    assert observed == {
        "endpoint": "repos/org/repo/actions/secrets?per_page=100",
        "token": "audit-token",
    }


def test_selected_organization_secret_verifies_exact_repository(monkeypatch):
    observed = []

    def fake_api_one(endpoint, *, token=None):
        observed.append((endpoint, token))
        return {
            "name": "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
            "visibility": "selected",
        }

    def fake_api(endpoint, *, token=None):
        observed.append((endpoint, token))
        return [{
            "repositories": [
                {"full_name": "Young-Consultations/consulting-playbook"}
            ]
        }]

    monkeypatch.setattr(runtime_preflight, "api_one", fake_api_one)
    monkeypatch.setattr(runtime_preflight, "api", fake_api)
    assert runtime_preflight.organization_secret_selected_for_repository(
        "Young-Consultations/consulting-playbook",
        "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
        "audit-token",
    )
    assert observed == [
        (
            "orgs/Young-Consultations/actions/secrets/"
            "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
            "audit-token",
        ),
        (
            "orgs/Young-Consultations/actions/secrets/"
            "AI_SDLC_RESULT_WRITER_PRIVATE_KEY/repositories?per_page=100",
            "audit-token",
        ),
    ]


def test_selected_organization_secret_rejects_different_repository(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight,
        "api_one",
        lambda *args, **kwargs: {
            "name": "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
            "visibility": "selected",
        },
    )
    monkeypatch.setattr(
        runtime_preflight,
        "api",
        lambda *args, **kwargs: [{
            "repositories": [
                {"full_name": "Young-Consultations/another-repository"}
            ]
        }],
    )
    assert not runtime_preflight.organization_secret_selected_for_repository(
        "Young-Consultations/consulting-playbook",
        "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
        "audit-token",
    )


def test_broad_organization_secret_visibility_is_not_accepted(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight,
        "api_one",
        lambda *args, **kwargs: {
            "name": "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
            "visibility": "all",
        },
    )
    monkeypatch.setattr(
        runtime_preflight,
        "api",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("selected repository list must not be queried")
        ),
    )
    assert not runtime_preflight.organization_secret_selected_for_repository(
        "Young-Consultations/consulting-playbook",
        "AI_SDLC_RESULT_WRITER_PRIVATE_KEY",
        "audit-token",
    )


def test_repository_secret_role_accepts_selected_organization_secret(monkeypatch):
    roles = {
        "Young-Consultations/consulting-playbook": {
            "secrets": {
                "AI_SDLC_RESULT_WRITER_PRIVATE_KEY": "result writer private key"
            },
            "variables": {},
        }
    }

    def fake_named_values(repository, kind, audit_token, *, environment=None):
        assert repository == "Young-Consultations/consulting-playbook"
        assert audit_token == "audit-token"
        return set()

    monkeypatch.setattr(runtime_preflight, "named_values", fake_named_values)
    monkeypatch.setattr(
        runtime_preflight,
        "organization_secret_selected_for_repository",
        lambda repository, name, audit_token: True,
    )
    assert runtime_preflight.audit_credentials(roles, "audit-token") == []


def test_repository_secret_role_rejects_wrong_organization_selection(monkeypatch):
    roles = {
        "Young-Consultations/consulting-playbook": {
            "secrets": {
                "AI_SDLC_RESULT_WRITER_PRIVATE_KEY": "result writer private key"
            },
            "variables": {},
        }
    }
    monkeypatch.setattr(
        runtime_preflight,
        "named_values",
        lambda *args, **kwargs: set(),
    )
    monkeypatch.setattr(
        runtime_preflight,
        "organization_secret_selected_for_repository",
        lambda repository, name, audit_token: False,
    )
    assert runtime_preflight.audit_credentials(roles, "audit-token") == [
        "credentials: Young-Consultations/consulting-playbook secret "
        "AI_SDLC_RESULT_WRITER_PRIVATE_KEY is missing or is not an "
        "organization secret restricted to this repository"
    ]


def test_repository_secret_role_surfaces_org_metadata_audit_failure(monkeypatch):
    roles = {
        "Young-Consultations/consulting-playbook": {
            "secrets": {
                "AI_SDLC_RESULT_WRITER_PRIVATE_KEY": "result writer private key"
            },
            "variables": {},
        }
    }
    monkeypatch.setattr(
        runtime_preflight,
        "named_values",
        lambda *args, **kwargs: set(),
    )

    def unavailable(*args, **kwargs):
        raise subprocess.CalledProcessError(403, ["gh", "api"])

    monkeypatch.setattr(
        runtime_preflight,
        "organization_secret_selected_for_repository",
        unavailable,
    )
    failures = runtime_preflight.audit_credentials(roles, "audit-token")
    assert len(failures) == 1
    assert failures[0].startswith(
        "credentials: cannot verify Young-Consultations/consulting-playbook "
        "secret AI_SDLC_RESULT_WRITER_PRIVATE_KEY through organization scope:"
    )


def test_environment_credential_metadata_uses_environment_endpoint(monkeypatch):
    observed = {}

    def fake_api(endpoint, *, token=None):
        observed["endpoint"] = endpoint
        observed["token"] = token
        return [{"secrets": [{"name": "OPENAI_API_KEY"}]}]

    monkeypatch.setattr(runtime_preflight, "api", fake_api)
    assert runtime_preflight.named_values(
        "org/repo",
        "secrets",
        "audit-token",
        environment="consulting-playbook/codex",
    ) == {"OPENAI_API_KEY"}
    assert observed == {
        "endpoint": (
            "repos/org/repo/environments/consulting-playbook%2Fcodex/"
            "secrets?per_page=100"
        ),
        "token": "audit-token",
    }


def test_credential_audit_keeps_repository_and_environment_scopes_separate(
    monkeypatch,
):
    roles = {
        "org/repo": {
            "secrets": {"REPOSITORY_TOKEN": "repository role"},
            "variables": {},
            "environments": {
                "production": {
                    "secrets": {"OPENAI_API_KEY": "environment role"},
                    "variables": {"MODEL": "environment configuration"},
                }
            },
        }
    }
    values = {
        (None, "secrets"): {"REPOSITORY_TOKEN"},
        (None, "variables"): set(),
        ("production", "secrets"): {"OPENAI_API_KEY"},
        ("production", "variables"): {"MODEL"},
    }

    def fake_named_values(repository, kind, audit_token, *, environment=None):
        assert repository == "org/repo"
        assert audit_token == "audit-token"
        return values[(environment, kind)]

    monkeypatch.setattr(runtime_preflight, "named_values", fake_named_values)
    assert runtime_preflight.audit_credentials(roles, "audit-token") == []


def test_missing_environment_secret_identifies_exact_scope(monkeypatch):
    roles = {
        "org/repo": {
            "secrets": {},
            "variables": {},
            "environments": {
                "production": {
                    "secrets": {"OPENAI_API_KEY": "environment role"},
                    "variables": {},
                }
            },
        }
    }
    monkeypatch.setattr(runtime_preflight, "named_values", lambda *args, **kwargs: set())
    assert runtime_preflight.audit_credentials(roles, "audit-token") == [
        "credentials: org/repo environment production secret "
        "OPENAI_API_KEY is missing"
    ]


def test_repository_variable_value_uses_only_audit_token(monkeypatch):
    observed = {}

    def fake_api_one(endpoint, *, token=None):
        observed["endpoint"] = endpoint
        observed["token"] = token
        return {"name": "PORTFOLIO_RESULT_SENDERS", "value": "ai-sdlc-result-writer[bot]"}

    monkeypatch.setattr(runtime_preflight, "api_one", fake_api_one)
    assert runtime_preflight.repository_variable_value(
        "Young-Consultations/portfolio-tasks",
        "PORTFOLIO_RESULT_SENDERS",
        "audit-token",
    ) == "ai-sdlc-result-writer[bot]"
    assert observed == {
        "endpoint": (
            "repos/Young-Consultations/portfolio-tasks/actions/variables/"
            "PORTFOLIO_RESULT_SENDERS"
        ),
        "token": "audit-token",
    }


def test_result_sender_binding_requires_exact_trusted_result_author(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight,
        "repository_variable_value",
        lambda *args, **kwargs: "ai-sdlc-result-writer[bot]",
    )
    assert runtime_preflight.audit_result_sender_binding("audit-token") == []


def test_result_sender_binding_rejects_missing_trusted_result_author(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight,
        "repository_variable_value",
        lambda *args, **kwargs: "mightyjoe909",
    )
    assert runtime_preflight.audit_result_sender_binding("audit-token") == [
        "credentials: Young-Consultations/portfolio-tasks variable "
        "PORTFOLIO_RESULT_SENDERS must exactly match immutable "
        "trusted_result_authors"
    ]


def test_result_sender_binding_rejects_extra_sender(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight,
        "repository_variable_value",
        lambda *args, **kwargs: "ai-sdlc-result-writer[bot],mightyjoe909",
    )
    assert runtime_preflight.audit_result_sender_binding("audit-token") == [
        "credentials: Young-Consultations/portfolio-tasks variable "
        "PORTFOLIO_RESULT_SENDERS must exactly match immutable "
        "trusted_result_authors"
    ]


def test_missing_audit_token_reports_failed_credential_boundary(
    monkeypatch, capsys,
):
    monkeypatch.delenv("PREFLIGHT_AUDIT_TOKEN", raising=False)
    manifest = json.loads(
        Path("release/release-manifest.json").read_text(encoding="utf-8")
    )
    monkeypatch.setattr(
        runtime_preflight,
        "remote_tag_commit",
        lambda tag: "6e51f058bf828b0732cb1b773ba1835acaa1d5cd",
    )
    # Exercise the published deployed mode. A missing audit token must
    # independently fail both credential metadata and source-pin verification.
    # Candidate mode is invalid for a published release and has its own test.
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py"])

    assert runtime_preflight.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert {"boundary": "credential-metadata", "status": "FAIL"} in report["checks"]
    assert {"boundary": "deployed-source-router-pin", "status": "FAIL"} in report["checks"]
    assert report["failures"] == [
        "credentials: PREFLIGHT_AUDIT_TOKEN is unavailable",
        "source-pin: audit token unavailable",
    ]


def test_remote_release_tag_resolves_lightweight_commit(monkeypatch):
    monkeypatch.setattr(
        runtime_preflight,
        "api_one",
        lambda endpoint: {"object": {"type": "commit", "sha": "a" * 40}},
    )
    assert runtime_preflight.remote_tag_commit("ai-sdlc-v3.0.0") == "a" * 40


def test_remote_release_tag_resolves_annotated_tag(monkeypatch):
    values = iter([
        {"object": {"type": "tag", "sha": "b" * 40}},
        {"object": {"type": "commit", "sha": "c" * 40}},
    ])
    monkeypatch.setattr(runtime_preflight, "api_one", lambda endpoint: next(values))
    assert runtime_preflight.remote_tag_commit("ai-sdlc-v3.0.0") == "c" * 40


@pytest.mark.parametrize("status,category", [
    (401, "authentication rejected"), (403, "access forbidden or rate limited"),
    (404, "resource unavailable or inaccessible"), (429, "rate limited"),
    (503, "GitHub service failure"),
])
def test_audit_http_failure_reports_only_safe_status(monkeypatch, status, category):
    sentinel = "DO-NOT-PRINT-credential-or-response"
    def unavailable(*args, **kwargs):
        raise subprocess.CalledProcessError(
            1, ["gh", "api", sentinel], output=sentinel,
            stderr=f"gh: {sentinel} (HTTP {status})\n",
        )
    monkeypatch.setattr(runtime_preflight.subprocess, "run", unavailable)
    errors = runtime_preflight.audit_credentials({"org/repo": {"secrets": {"X": "role"}}}, "audit-token")
    errors += runtime_preflight.audit_result_sender_binding("audit-token")
    errors += runtime_preflight.audit_source_router_pin("ai-sdlc-v4.0.0", "audit-token")
    assert len(errors) == 3
    assert all(f"HTTP {status}: {category}" in error for error in errors)
    assert all(sentinel not in error and "audit-token" not in error for error in errors)


def test_unknown_cli_failure_does_not_echo_output():
    error = subprocess.CalledProcessError(1, ["gh", "private"], stderr="network unavailable private")
    assert runtime_preflight.safe_failure(error) == "GitHub CLI request failed; HTTP status unavailable"
    assert runtime_preflight.safe_failure(OSError("private")) == "GitHub CLI could not be executed"


def test_candidate_guidance_preserves_sim_boundary():
    assert runtime_preflight.success_guidance({}, offline=False, candidate=True) == "run SIM for the reviewed candidate; no REAL authorization"

@pytest.mark.parametrize("scope", ["repos/org/repo/actions", "orgs/org/actions"])
@pytest.mark.parametrize("kind,name", [
    ("secrets", "PUBLICATION_READINESS_EVIDENCE"),
    ("variables", "PUBLICATION_POLICY_REVISION"),
    ("variables", "CODEX_AUTHORIZED_CONTROL_PLANE_SHA"),
])
def test_protected_publication_fallback_is_denied(monkeypatch, scope, kind, name):
    def fake_api(endpoint, *, token):
        assert token == "audit-token"
        field = endpoint.split("?")[0].rsplit("/", 1)[1]
        values = [{"name": name}] if endpoint.startswith(scope + "/" + kind + "?") else []
        return [{"total_count": len(values), field: values}]
    monkeypatch.setattr(runtime_preflight, "api", fake_api)
    failures = runtime_preflight.audit_protected_publication_scopes("org/repo", "audit-token")
    assert len(failures) == 1 and name in failures[0]


def test_protected_publication_scope_unavailable_or_incomplete_denies(monkeypatch):
    monkeypatch.setattr(runtime_preflight, "api", lambda *a, **k: [{"total_count": 1, "secrets": [], "variables": []}])
    failures = runtime_preflight.audit_protected_publication_scopes("org/repo", "audit-token")
    assert len(failures) == 4


def test_protected_publication_scope_clean_passes(monkeypatch):
    monkeypatch.setattr(runtime_preflight, "api", lambda *a, **k: [{"total_count": 0, "secrets": [], "variables": []}])
    assert runtime_preflight.audit_protected_publication_scopes("org/repo", "audit-token") == []

def test_v5_credential_audit_requires_protected_scope_readback(monkeypatch):
    repo = "org/repo"
    roles = {repo: {"secrets": {}, "variables": {}, "environments": {
        "protected": {"secrets": {"PUBLICATION_READINESS_EVIDENCE": "evidence"},
                      "variables": {"PUBLICATION_POLICY_REVISION": "policy",
                                    "CODEX_AUTHORIZED_CONTROL_PLANE_SHA": "release"}}
    }}}
    def names(repository, kind, audit_token, *, environment=None):
        assert repository == repo
        return set(roles[repo]["environments"]["protected"][kind]) if environment else set()
    monkeypatch.setattr(runtime_preflight, "named_values", names)
    def deny(repository, token):
        assert (repository, token) == (repo, "audit-token")
        return ["credentials: synthetic protected scope denial"]
    monkeypatch.setattr(runtime_preflight, "audit_protected_publication_scopes", deny)
    assert runtime_preflight.audit_credentials(roles, "audit-token") == ["credentials: synthetic protected scope denial"]

def test_v5_attestation_still_denies_deployed_preflight_with_v4_source(monkeypatch, capsys):
    monkeypatch.setenv("PREFLIGHT_AUDIT_TOKEN", "audit-token")
    monkeypatch.setattr(runtime_preflight, "remote_tag_commit", lambda tag: "3cce887fc393fa80ed8f79308ca9b9c7241ce622")
    monkeypatch.setattr(runtime_preflight, "audit_credentials", lambda *args: [])
    monkeypatch.setattr(runtime_preflight, "audit_result_sender_binding", lambda *args: [])
    monkeypatch.setattr(runtime_preflight, "api_one", lambda *args, **kwargs: _source_workflow("ai-sdlc-v4.0.0"))
    monkeypatch.setattr("sys.argv", ["runtime_preflight.py"])
    assert runtime_preflight.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "FAIL"
    assert any(error.startswith("source-pin:") for error in report["failures"])
    assert report["rollback_policy"]["real_resume_authorized"] is False


@pytest.mark.parametrize("fault", [
    None, "integer", "duplicate-key", "extra-enabled", "missing-enabled",
    "digest", "repeated-enabled", "row-flag", "missing-row",
])
def test_reviewed_two_target_acceptance(fault):
    import hashlib

    consulting = "Young-Consultations/consulting-playbook"
    slugger = "Young-Consultations/slugger"
    flags = {consulting: True, slugger: True}
    if fault == "integer":
        flags[slugger] = 1
    elif fault == "extra-enabled":
        flags["Young-Consultations/portfolio-tasks"] = True
    elif fault == "missing-enabled":
        flags[slugger] = False
    enabled = sorted(name for name, flag in flags.items() if flag)
    raw = json.dumps({"activation_format_version": 1, "targets": flags}).encode()
    if fault == "duplicate-key":
        raw = raw.replace(b'"targets": {', b'"targets": {"Young-Consultations/slugger": false, ', 1)
    summary = {"sha256": hashlib.sha256(raw).hexdigest(), "enabled_targets": enabled}
    rows = {name: {"enabled": flag} for name, flag in flags.items()}
    if fault == "digest":
        summary["sha256"] = "0" * 64
    elif fault == "repeated-enabled":
        summary["enabled_targets"] = enabled + [slugger]
    elif fault == "row-flag":
        rows[slugger]["enabled"] = 1
    elif fault == "missing-row":
        del rows[slugger]
    assert bool(runtime_preflight.activation_errors(
        raw, {"activation": summary, "targets": rows}, frozenset({consulting, slugger})
    )) == (fault is not None)
