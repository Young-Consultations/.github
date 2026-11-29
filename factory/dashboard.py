"""Read-only Streamlit presentation for the accepted frozen reference delivery.

Run with the documented localhost/telemetry-disabled flags. No collector,
credential access, external action, raw fixture display, or persistent cache.
"""
import stat
from pathlib import Path

from factory import projection as p

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/factory/v5-delivery-178.json"
REFERENCE_TIME = "2026-11-28T20:21:39Z"
STALE_TIME = "2026-12-01T20:21:39Z"
VIEWS = ("Attention", "Delivery", "Quality", "Operations", "Identity")
SCENARIOS = ("Frozen reference", "Stale observation", "Missing receipt", "Conflicting receipt",
             "Changed PR + stale observation", "Unknown accounting", "Altered observation timestamp")
# No URL assembled from unvalidated input. Links navigate only on user click.
PERMISSIONS_URL = p.ORG + ".github/blob/300fdb7fd7710e7c0fbc53b175675e2779934797/docs/factory/observer-permissions.md"
ARCHITECTURE_URL = p.ORG + ".github/blob/300fdb7fd7710e7c0fbc53b175675e2779934797/docs/factory/architecture.md"
ALLOWED_LINKS = frozenset({p.PR_URL, p.SOURCE_URL, p.RUN_URL, p.RELEASE_URL, PERMISSIONS_URL,
    ARCHITECTURE_URL, p.ORG + ".github/issues/77#issuecomment-7241903278",
    p.ORG + ".github/issues/77#issuecomment-7241840119"}
    | {p.SOURCE_URL + "#issuecomment-" + cid for cid, _ in p.JOURNAL.values()}
    | {p.ORG + repo + "/actions/runs/" + rid for rid, _, repo in p.RUNS.values()}
    | {p.ORG + "consulting-playbook/actions/runs/" + rid for rid in p.CI_IDS})


def snapshot_for(scenario: str) -> tuple[dict, str]:
    """Return the accepted projection and separate scenario application status."""
    as_of = STALE_TIME if scenario in ("Stale observation", "Changed PR + stale observation",
                                      "Altered observation timestamp") else REFERENCE_TIME
    if scenario not in SCENARIOS:
        return p.project(None, as_of), "Unknown scenario; not applied."
    try:
        if not stat.S_ISREG(FIXTURE.lstat().st_mode):
            raise p.EvidenceError("NOT_REGULAR_FIXTURE")
        with FIXTURE.open("rb") as file:
            data = p.load_fixture(file.read(p.MAX_BYTES + 1))
    except (OSError, p.EvidenceError):
        snapshot = p.project(None, as_of)
        snapshot["problems"] = ["LOCAL_FIXTURE_UNAVAILABLE_OR_INVALID"]
        return snapshot, "Fixture unavailable or invalid; no synthetic mutation applied."
    # First validate the reference. Never mutate unvalidated fixture structure or
    # let a synthetic mutation conceal a pre-existing evidence problem.
    reference = p.project(data, REFERENCE_TIME)
    if reference["problems"]:
        return (p.project(data, as_of),
                "Reference evidence has problems; no synthetic mutation applied. Selected assessment time still applies.")
    if scenario == "Missing receipt":
        data["journal"] = [row for row in data["journal"] if row["kind"] != "receipt"]
    elif scenario == "Conflicting receipt":
        from copy import deepcopy
        row = deepcopy(next(row for row in data["journal"] if row["kind"] == "receipt"))
        row["marker"]["effect_sha256"] = "0" * 64
        data["journal"].append(row)
    elif scenario == "Changed PR + stale observation":
        data["pr"]["head_sha"] = "a" * 40  # deliberately synthetic, never linked
    elif scenario == "Unknown accounting":
        del data["accounting"]
    elif scenario == "Altered observation timestamp":
        data["observed_at"] = "2026-12-01T20:21:38Z"
    if scenario == "Frozen reference":
        status = "Frozen reference; no synthetic mutation."
    elif scenario == "Stale observation":
        status = "Simulated assessment time applied; no fixture mutation."
    else:
        status = "Synthetic fixture mutation applied in memory."
    return p.project(data, as_of), status


def _value(st, label, value):
    st.caption(label)
    st.text("Unknown" if value is None else str(value))


def _links(st, urls):
    for url in dict.fromkeys(urls):
        if url in ALLOWED_LINKS:
            # All strings are exact allowlisted constants, not interpolated raw input.
            st.markdown(f"[Inspect source: {url.split('github.com/Young-Consultations/')[-1]}]({url})")


def _claim(st, snapshot, key, label):
    proof = snapshot["provenance"][key]
    _value(st, label, snapshot[key])
    _value(st, "Evidence confidence", proof["confidence"])
    _links(st, proof["sources"])


def _revision(st, label, revision):
    st.subheader(label)
    if revision is None:
        st.text("Unknown")
        return
    for key in ("head_sha", "base_sha", "confidence"):
        _value(st, key, revision[key])
    if "source_url" in revision:
        _links(st, [revision["source_url"]])


def render(st, snapshot: dict, view: str):
    """Present only the accepted projector's output, never raw observations."""
    st.warning("Execution authority: HELD. Read-only historical simulation. No live authorization or telemetry.")
    _value(st, "Simulated assessment time (UTC)", snapshot["as_of"])
    _value(st, "Bound observation time (UTC)", snapshot["observation_time"])
    _value(st, "Freshness relative to simulation (24-hour threshold)", snapshot["freshness"])
    _value(st, "Overall evidence confidence", snapshot["confidence"])
    _claim(st, snapshot, "current_acceptance", "Acceptance evidence at simulated assessment")
    if snapshot["problems"]:
        st.error("Evidence problems present; do not treat this view as readiness.")
        for problem in snapshot["problems"]:
            st.text(problem)
    else:
        st.info("No problems in this frozen reference at the simulated time; not proof of current readiness.")
    if view == "Attention":
        st.header("Attention")
        _value(st, "Safe next action", snapshot["safe_next_action"])
        _claim(st, snapshot, "historical_acceptance", "Historical acceptance")
        _links(st, [p.SOURCE_URL, p.PR_URL])
        st.caption("Source navigation only; these links do not imply verified evidence.")
    elif view == "Delivery":
        st.header("Delivery")
        for key in ("source_issue", "target", "delivery_id", "correlation_id", "control_plane_sha", "adapter_sha"):
            _value(st, key, snapshot[key])
        attempt = snapshot["attempt"]
        _value(st, "Execution run / attempt", None if attempt is None else f"{attempt['run_id']} / {attempt['run_attempt']}")
        for key, label in (("admission", "Admission"), ("execution", "Execution"),
                           ("historical_acceptance", "Historical owner acceptance"), ("integration", "Integration")):
            _claim(st, snapshot, key, label)
        _revision(st, "Reviewed revision", snapshot["reviewed_revision"])
        _revision(st, "Observed revision (fixture claim)", snapshot["observed_revision"])
    elif view == "Quality":
        st.header("Quality")
        _claim(st, snapshot, "verification", "Verification")
        _value(st, "Result digest", snapshot["result_sha256"])
        _value(st, "Visible effect digest", snapshot["effect_sha256"])
        if not snapshot["ci_evidence"]:
            st.text("Exact-head CI evidence: Unknown")
        for row in snapshot["ci_evidence"]:
            _value(st, "Exact-head CI run / attempt", f"{row['run_id']} / {row['attempt']}")
            _value(st, "CI revision", row["head_sha"])
            _value(st, "Recorded conclusion", row["conclusion"])
            _links(st, [row["url"]])
        st.subheader("Metrics (no measured baseline)")
        for key, val in snapshot["metrics"].items():
            _value(st, key.replace("_", " "), val)
    elif view == "Operations":
        st.header("Operations")
        _claim(st, snapshot, "current_authority", "Authority")
        _value(st, "Eligible for execution", snapshot["eligible_for_execution"])
        _value(st, "Retired issue #176", snapshot["retired_issue_176"]["disposition"])
        _value(st, "Pi health / deployment / delivery drain", None)
        st.text("No collector, deployment, or paid execution in this prototype.")
        accounting = snapshot["accounting"]
        _value(st, "Historical estimated USD (not invoice)", accounting["estimated_usd"])
        _value(st, "Observed provider requests", accounting["provider_requests"])
        _value(st, "CLI invocations", accounting["cli_invocations"])
        _value(st, "Invoice verified", accounting["invoice_verified"])
        _value(st, "Accounting confidence", accounting["confidence"])
        if "source_url" in accounting:
            _links(st, [accounting["source_url"]])
    elif view == "Identity":
        st.header("Identity")
        st.text("Observer: permission design only. Installation and grants not verified.")
        st.text("Live GitHub authentication: not used by this application.")
        st.text("PAT migration: not performed. No secret or token access.")
        st.caption("Candidate read-only observer scope: .github, portfolio-tasks, consulting-playbook.")
        _links(st, [PERMISSIONS_URL, ARCHITECTURE_URL])
    else:
        st.error("Unknown view; no action authorized.")


def main():
    # Optional, isolated UI dependency; existing runtime need not import it.
    import streamlit as st
    st.set_page_config(page_title="Software Factory", layout="centered")
    st.title("Software Factory")
    st.caption("SF-001 F3.2 | Offline demonstration, not a deployed factory")
    scenario = st.selectbox("Historical / synthetic evidence scenario", SCENARIOS)
    st.caption("Frozen reference is historical; all other scenarios are simulated in memory.")
    view = st.selectbox("View", VIEWS)
    snapshot, status = snapshot_for(scenario)
    _value(st, "Scenario application", status)
    render(st, snapshot, view)


if __name__ == "__main__":
    main()
