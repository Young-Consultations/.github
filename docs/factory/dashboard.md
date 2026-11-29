# SF-001 F3.2 — Offline dashboard prototype

Consumes the accepted F3.1 projector, never raw GitHub data. Five single-column
views use native Streamlit widgets with no external CSS, JavaScript, images,
custom component, collector, credentials, action controls or persistence.
All status/CI/cost claims are historical, with confidence and source links.
The explicit reference assessment time is a simulation, not a live clock.
The 24-hour threshold is the F3.1 display threshold, not runtime readiness.
Synthetic scenarios modify an in-memory copy only after the frozen reference
passes validation. A stale/conflicting or malformed observation cannot appear
as verified current acceptance; accounting unknown is not a zero-dollar cost.
Held authority is unconditional. Links are exact allowlisted source references,
not HTTP requests by the dashboard; clicking opens GitHub in the browser.

## Local preview (after obtaining the optional dependency in an isolated environment)

Do not install or run on the Pi under the current hold. From a local checkout
with the optional dependency already installed, use:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m streamlit run factory/dashboard.py \
  --server.address=127.0.0.1 --server.headless=true \
  --server.fileWatcherType=none --browser.gatherUsageStats=false
```

If launching from a checkout whose root is not on Python's import path, set
`PYTHONPATH=.` for this command. Do not expose the listener or forward it through
Tailscale; deployment and network/telemetry qualification are later gates.
`requirements-dashboard.txt` is an optional development dependency range, not
an installed or qualified deployment lock. Resolve and verify a specific
version and transitive dependencies before deployment. Streamlit may perform
framework-level local IO/network operations; zero-effect tests target the
application boundary, not a claim of sandboxing the framework/browser.

## Verification

```sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider \
  tests/test_factory_projection.py tests/test_factory_dashboard.py
```

The focused tests exercise the actual renderer against a recording UI double,
including every view and scenario, unsafe fixture content, source links and
zero application-side external effects. Optional Streamlit AppTest checks the
real widget integration when Streamlit is installed; a skip is not a pass.
A real browser/mobile viewport review is required before mobile UI acceptance.
Existing V5 workflows do not discover these tests automatically. No existing
runtime dependencies, policy, fixture, package or CI workflow changed.
