#!/usr/bin/env python3
"""Check the deployed multi-repository composition without exposing secret values."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

if __package__:
    from . import rollback_policy
else:
    import rollback_policy

ROOT = Path(__file__).resolve().parents[1]


def load(relative: str) -> dict[str, Any]:
    raw = (ROOT / relative).read_text(encoding="utf-8")
    if relative in {"release/release-manifest.json", "release/current-runtime.json"}:
        return rollback_policy.strict_json(raw)
    return json.loads(raw)


def activation_errors(
    raw: bytes, runtime: dict[str, Any], expected: frozenset[str]
) -> list[str]:
    """Compare the exact review scope to the source and generated runtime."""
    try:
        doc = rollback_policy.strict_json(raw.decode("utf-8"))
    except ValueError:
        return ["activation: invalid or duplicate JSON"]
    if not isinstance(doc, dict) or type(doc.get("activation_format_version")) is not int or doc["activation_format_version"] != 1:
        return ["activation: unsupported format"]
    flags = doc.get("targets")
    if not isinstance(flags, dict) or any(type(flag) is not bool for flag in flags.values()):
        return ["activation: target flags must be boolean"]
    enabled = sorted(name for name, flag in flags.items() if flag)
    if frozenset(enabled) != expected:
        return ["activation: enabled targets differ from reviewed expectation"]
    summary = runtime.get("activation")
    if not isinstance(summary, dict) or summary.get("sha256") != hashlib.sha256(raw).hexdigest() or summary.get("enabled_targets") != enabled:
        return ["activation: runtime digest or enabled list differs"]
    rows = runtime.get("targets")
    if not isinstance(rows, dict) or rows.keys() != flags.keys() or any(
        not isinstance(rows[name], dict) or rows[name].get("enabled") is not flag
        for name, flag in flags.items()
    ):
        return ["activation: runtime target flags differ"]
    return []


def safe_failure(exc: Exception) -> str:
    """Report fixed categories, never raw CLI output or response data."""
    if isinstance(exc, subprocess.CalledProcessError):
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        statuses = set(re.findall(r"(?m)^gh: [^\r\n]*\(HTTP ([1-5][0-9]{2})\)\s*$", stderr))
        if len(statuses) == 1:
            status = statuses.pop()
            category = {
                "401": "authentication rejected; check credential expiry or revocation",
                "403": "access forbidden or rate limited; check approved scope",
                "404": "resource unavailable or inaccessible",
                "429": "rate limited",
            }.get(status, "GitHub service failure" if status.startswith("5") else "API request rejected")
            return f"HTTP {status}: {category}"
        return "GitHub CLI request failed; HTTP status unavailable"
    if isinstance(exc, OSError):
        return "GitHub CLI could not be executed"
    return "invalid or unavailable GitHub evidence"


def success_guidance(runtime: dict[str, Any], *, offline: bool, candidate: bool) -> str:
    if offline:
        return "run live Runtime Preflight; offline checks only"
    if candidate:
        return "run SIM for the reviewed candidate; no REAL authorization"
    return (f"review {runtime['control_plane']['tag']} acceptance evidence; if REAL readiness is outstanding, "
            "run immutable REAL preflight before separate human approval")


def api(endpoint: str, *, token: str | None = None) -> Any:
    env = None if token is None else {**os.environ, "GH_TOKEN": token}
    completed = subprocess.run(
        ["gh", "api", "--paginate", "--slurp", endpoint],
        check=True,
        text=True,
        capture_output=True,
        env=env,
    )
    pages = json.loads(completed.stdout)
    return [item for page in pages for item in page] if all(isinstance(page, list) for page in pages) else pages


def api_one(endpoint: str, *, token: str | None = None) -> Any:
    env = None if token is None else {**os.environ, "GH_TOKEN": token}
    completed = subprocess.run(
        ["gh", "api", endpoint], check=True, text=True, capture_output=True, env=env,
    )
    return json.loads(completed.stdout)


def remote_tag_commit(tag: str) -> str:
    value = api_one(f"repos/Young-Consultations/.github/git/ref/tags/{tag}")
    obj = value.get("object") if isinstance(value, dict) else None
    for _ in range(4):
        if not isinstance(obj, dict):
            break
        if obj.get("type") == "commit" and isinstance(obj.get("sha"), str):
            return obj["sha"]
        if obj.get("type") != "tag" or not isinstance(obj.get("sha"), str):
            break
        tag_object = api_one(
            f"repos/Young-Consultations/.github/git/tags/{obj['sha']}"
        )
        obj = tag_object.get("object") if isinstance(tag_object, dict) else None
    raise ValueError("release tag does not resolve to a commit")


def named_values(
    repository: str,
    kind: str,
    audit_token: str,
    *,
    environment: str | None = None,
) -> set[str]:
    scope = (
        f"repos/{repository}/environments/{quote(environment, safe='')}"
        if environment is not None
        else f"repos/{repository}/actions"
    )
    rows = api(
        f"{scope}/{kind}?per_page=100", token=audit_token
    )
    field = "secrets" if kind == "secrets" else "variables"
    values = [item for row in rows if isinstance(row, dict) for item in row.get(field, [])]
    return {str(item.get("name")) for item in values if isinstance(item, dict)}


def organization_secret_selected_for_repository(
    repository: str,
    name: str,
    audit_token: str,
) -> bool:
    owner, separator, repository_name = repository.partition("/")
    if not separator or not owner or not repository_name:
        raise ValueError(f"invalid repository identity {repository!r}")
    encoded_name = quote(name, safe="")
    metadata = api_one(
        f"orgs/{owner}/actions/secrets/{encoded_name}",
        token=audit_token,
    )
    if (
        not isinstance(metadata, dict)
        or metadata.get("name") != name
        or not isinstance(metadata.get("visibility"), str)
    ):
        raise ValueError(
            f"organization secret {name} returned an invalid metadata response"
        )
    if metadata["visibility"] != "selected":
        return False
    rows = api(
        f"orgs/{owner}/actions/secrets/{encoded_name}/repositories?per_page=100",
        token=audit_token,
    )
    selected = {
        str(item.get("full_name")).casefold()
        for row in rows
        if isinstance(row, dict)
        for item in row.get("repositories", [])
        if isinstance(item, dict) and isinstance(item.get("full_name"), str)
    }
    return repository.casefold() in selected


def repository_variable_value(
    repository: str,
    name: str,
    audit_token: str,
) -> str:
    value = api_one(
        f"repos/{repository}/actions/variables/{quote(name, safe='')}",
        token=audit_token,
    )
    if (
        not isinstance(value, dict)
        or value.get("name") != name
        or not isinstance(value.get("value"), str)
    ):
        raise ValueError(f"repository variable {name} returned an invalid response")
    return value["value"]


def audit_result_sender_binding(audit_token: str) -> list[str]:
    policy = load("config/codex-result-trust.json")
    expected = {
        author.casefold()
        for author in policy.get("trusted_result_authors", [])
        if isinstance(author, str) and author.strip()
    }
    if not expected:
        return ["credentials: immutable trusted result-author policy is empty"]

    try:
        raw = repository_variable_value(
            "Young-Consultations/portfolio-tasks",
            "PORTFOLIO_RESULT_SENDERS",
            audit_token,
        )
    except (subprocess.CalledProcessError, OSError, json.JSONDecodeError, ValueError) as exc:
        return [
            "credentials: cannot inspect Young-Consultations/portfolio-tasks "
            f"variable PORTFOLIO_RESULT_SENDERS: {safe_failure(exc)}"
        ]

    actual = {
        value.strip().casefold()
        for value in raw.split(",")
        if value.strip()
    }
    if actual != expected:
        return [
            "credentials: Young-Consultations/portfolio-tasks variable "
            "PORTFOLIO_RESULT_SENDERS must exactly match immutable "
            "trusted_result_authors"
        ]
    return []


SOURCE_ROUTER_WORKFLOW = ".github/workflows/route-approved-task.yml"
SOURCE_ROUTER_REPOSITORY = "Young-Consultations/portfolio-tasks"
ROUTER_USES_RE = re.compile(
    r"^    uses: Young-Consultations/\.github/\.github/workflows/"
    r"codex-router\.yml@([^\s#]+)\s*$"
)


def audit_source_router_pin(expected_tag: str, audit_token: str) -> list[str]:
    """Fail closed when the deployed source still selects another control-plane release."""
    if not isinstance(expected_tag, str) or not re.fullmatch(
        r"ai-sdlc-v[0-9]+\.[0-9]+\.[0-9]+", expected_tag
    ):
        return ["source-pin: invalid attested release tag"]

    endpoint = (
        f"repos/{SOURCE_ROUTER_REPOSITORY}/contents/"
        f"{SOURCE_ROUTER_WORKFLOW}?ref=main"
    )
    try:
        body = api_one(endpoint, token=audit_token)
        if (
            not isinstance(body, dict)
            or body.get("type") != "file"
            or body.get("encoding") != "base64"
            or not isinstance(body.get("content"), str)
        ):
            raise ValueError("unexpected source workflow response")
        encoded = "".join(body["content"].split())
        source = base64.b64decode(encoded, validate=True).decode("utf-8")
    except (
        subprocess.CalledProcessError, OSError, json.JSONDecodeError,
        UnicodeError, binascii.Error, ValueError, KeyError,
    ) as exc:
        return [f"source-pin: cannot verify source workflow on main: {safe_failure(exc)}"]

    # Identify only the actual route job's reusable-workflow call. Do not
    # accept a correct ref in a comment or in an unrelated job as proof.
    lines = source.splitlines()
    job_starts = [i for i, line in enumerate(lines) if line == "  route:"]
    if len(job_starts) != 1:
        return ["source-pin: expected exactly one source route job"]
    start = job_starts[0]
    end = next((
        i for i in range(start + 1, len(lines))
        if re.match(r"^  [a-zA-Z0-9_-]+:\s*$", lines[i])
    ), len(lines))
    uses = [
        line for line in lines[start + 1:end]
        if line.startswith("    uses:")
    ]
    refs = [ROUTER_USES_RE.fullmatch(line) for line in uses]
    if len(refs) != 1 or refs[0] is None or refs[0].group(1) != expected_tag:
        return [
            "source-pin: portfolio-tasks main route job must invoke "
            f"the exact immutable {expected_tag} router; "
            "an earlier/different pin is not deployed release evidence"
        ]
    return []


PROTECTED_PUBLICATION_NAMES = {
    "secrets": {"PUBLICATION_READINESS_EVIDENCE"},
    "variables": {"PUBLICATION_POLICY_REVISION", "CODEX_AUTHORIZED_CONTROL_PLANE_SHA",
                  "PUBLICATION_CANARY_AUTHORIZATION", "PUBLICATION_CANARY_APPROVER",
                  "PUBLICATION_CANARY_PUBLISHER"},
}


def strict_scope_names(endpoint: str, kind: str, audit_token: str) -> set[str]:
    """Reject incomplete/ambiguous metadata; list names only, never values."""
    rows = api(endpoint, token=audit_token)
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing scope metadata")
    names = []
    totals = set()
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("total_count")) is not int
                or not isinstance(row.get(kind), list)):
            raise ValueError("invalid scope metadata")
        totals.add(row["total_count"])
        for item in row[kind]:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
                raise ValueError("invalid scope name")
            names.append(item["name"].upper())
    if totals != {len(names)} or len(set(names)) != len(names):
        raise ValueError("incomplete or duplicate scope metadata")
    return set(names)


def audit_protected_publication_scopes(repository: str, audit_token: str) -> list[str]:
    """Conservatively deny any repo/org fallback, including unselected org names."""
    owner = repository.split("/", 1)[0]
    failures = []
    for scope in (f"repos/{repository}/actions", f"orgs/{owner}/actions"):
        for kind, protected in PROTECTED_PUBLICATION_NAMES.items():
            try:
                names = strict_scope_names(f"{scope}/{kind}?per_page=100", kind, audit_token)
            except (subprocess.CalledProcessError, OSError, ValueError, TypeError) as exc:
                failures.append(f"credentials: cannot verify protected publication {kind} scope: {safe_failure(exc)}")
                continue
            for name in sorted(names & protected):
                failures.append(f"credentials: protected publication {kind} {name} has forbidden repository/organization fallback")
    return failures


def audit_credentials(roles: dict[str, Any], audit_token: str) -> list[str]:
    failures: list[str] = []
    for repository, expected in roles.items():
        scopes: list[tuple[str | None, dict[str, Any]]] = [(None, expected)]
        scopes.extend(
            (environment, values)
            for environment, values in expected.get("environments", {}).items()
        )
        for environment, values in scopes:
            label = (
                repository
                if environment is None
                else f"{repository} environment {environment}"
            )
            try:
                actual_secrets = named_values(
                    repository,
                    "secrets",
                    audit_token,
                    environment=environment,
                )
                actual_variables = named_values(
                    repository,
                    "variables",
                    audit_token,
                    environment=environment,
                )
            except (subprocess.CalledProcessError, OSError, json.JSONDecodeError) as exc:
                failures.append(f"credentials: cannot inspect {label}: {safe_failure(exc)}")
                continue
            for name in values.get("secrets", {}):
                if name in actual_secrets:
                    continue
                if environment is not None:
                    failures.append(f"credentials: {label} secret {name} is missing")
                    continue
                try:
                    selected_org_secret = organization_secret_selected_for_repository(
                        repository,
                        name,
                        audit_token,
                    )
                except (
                    subprocess.CalledProcessError,
                    OSError,
                    json.JSONDecodeError,
                    ValueError,
                ) as exc:
                    failures.append(
                        f"credentials: cannot verify {label} secret {name} "
                        f"through organization scope: {safe_failure(exc)}"
                    )
                    continue
                if not selected_org_secret:
                    failures.append(
                        f"credentials: {label} secret {name} is missing or is not "
                        "an organization secret restricted to this repository"
                    )
            for name in values.get("variables", {}):
                if name not in actual_variables:
                    failures.append(f"credentials: {label} variable {name} is missing")
        if any(
            "PUBLICATION_READINESS_EVIDENCE" in values.get("secrets", {})
            for values in expected.get("environments", {}).values()
        ):
            failures.extend(audit_protected_publication_scopes(repository, audit_token))
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--candidate", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--rollback-recovery", action="store_true",
                        help="report deny-only rollback recovery decision without external calls")
    args = parser.parse_args()
    if args.rollback_recovery:
        result = rollback_policy.recovery_denial()
        rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 1
    try:
        manifest = load("release/release-manifest.json")
        runtime = load("release/current-runtime.json")
        policy_errors = rollback_policy.runtime_errors(manifest, runtime)
    except (OSError, ValueError):
        policy_errors = ["rollback: release metadata missing or invalid JSON"]
    if policy_errors:
        result = rollback_policy.recovery_denial()
        result["failures"] = policy_errors
        rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 1
    roles = load("config/codex-credential-roles.json")["repositories"]
    failures: list[str] = []
    checks: list[dict[str, str]] = []

    try:
        failures.extend(activation_errors(
            (ROOT / "config/codex-activation.json").read_bytes(),
            runtime,
            frozenset({"Young-Consultations/consulting-playbook", "Young-Consultations/slugger"}),
        ))
    except OSError:
        failures.append("activation: source unavailable")
    checks.append({"boundary": "activation", "status": "PASS" if not failures else "FAIL"})
    if runtime["release_state"] != "published" and not args.candidate:
        failures.append(
            f"release: {runtime['control_plane']['tag']} is not yet published"
        )
    checks.append({
        "boundary": "release-publication",
        "status": "PASS" if runtime["release_state"] == "published" else (
            "CANDIDATE" if args.candidate else "FAIL"
        ),
    })

    if runtime["release_state"] == "published" and not args.offline:
        expected_commit = runtime["control_plane"].get("tag_commit_sha")
        try:
            actual_commit = remote_tag_commit(runtime["control_plane"]["tag"])
        except (subprocess.CalledProcessError, OSError, json.JSONDecodeError, ValueError) as exc:
            failures.append(f"release-tag: cannot resolve remote tag: {safe_failure(exc)}")
        else:
            if actual_commit != expected_commit:
                failures.append(
                    "release-tag: remote tag does not match the reviewed commit"
                )
        checks.append({
            "boundary": "remote-release-tag",
            "status": "PASS" if not any(
                value.startswith("release-tag:") for value in failures
            ) else "FAIL",
        })

    if args.candidate and runtime["release_state"] == "published":
        failures.append(
            "release: published runtime cannot use candidate mode to bypass source-pin audit"
        )

    if not args.offline:
        audit_token = os.environ.get("PREFLIGHT_AUDIT_TOKEN")
        if not audit_token:
            failures.append("credentials: PREFLIGHT_AUDIT_TOKEN is unavailable")
        else:
            failures.extend(audit_credentials(roles, audit_token))
            failures.extend(audit_result_sender_binding(audit_token))
        checks.append({
            "boundary": "credential-metadata",
            "status": "PASS" if not any(
                value.startswith("credentials:") for value in failures
            ) else "FAIL",
        })
        if not args.candidate:
            if not audit_token:
                failures.append("source-pin: audit token unavailable")
            else:
                failures.extend(audit_source_router_pin(
                    runtime["control_plane"]["tag"], audit_token
                ))
            checks.append({
                "boundary": "deployed-source-router-pin",
                "status": "FAIL" if any(
                    value.startswith("source-pin:") for value in failures
                ) else "PASS",
            })

    result = {
        "status": "PASS" if not failures else "FAIL",
        "release": runtime["control_plane"]["tag"],
        "release_state": runtime["release_state"],
        "checks": checks,
        "failures": failures,
        "next_action": success_guidance(runtime, offline=args.offline, candidate=args.candidate) if not failures else failures[0],
    }
    if not rollback_policy.legacy_manifest(manifest):
        result["rollback_policy"] = rollback_policy.deny_policy()
        result["rollback_next_action"] = rollback_policy.recovery_denial()["next_action"]
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
