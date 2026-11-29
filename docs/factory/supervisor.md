# SF-001 F4.1 — Offline deterministic shadow supervisor

**Status:** Experimental, advisory-only. No change to active V5 policy. F3.2
browser qualification and dashboard integration are deferred, not waived. PR
#131 remains draft and SFUI-05 open. This slice uses only the accepted F3.1
projector and fixture, not the unmerged dashboard or a live observer.

## Hypothesis and boundary

One pure Python function, `factory.supervisor.supervise(raw, as_of, intent=...)`,
can turn the existing frozen delivery evidence into a prioritized decision queue
without adding authority, model calls, third-party dependencies, credentials,
network, persistence, or effects. It accepts bounded raw JSON bytes (64 KiB
limit inherited from the projector) and an explicit simulation reference time.
It invokes the real projector internally; callers cannot supply a projected
snapshot as proof. Inputs are never changed. Output is JSON-ready data only.

The scope is **one frozen historical delivery (#178)** and synthetic variants.
This is not a general multi-delivery planner, risk inference from free text,
current policy check, live GitHub authentication, or runtime authorization.
`as_of` is a simulation, not an assertion of current freshness. Priority is the
order of investigation, not an approved incident severity or V5 policy. The
projector short-circuits on its first invalid evidence field, so the queue only
contains blockers actually observed by that projector; it does not claim an
exhaustive inventory of underlying faults. Historical matched evidence remains
historical even if a subsequent observation is stale or rejected.

## Decision rules

| Priority | Condition | Disposition | Recommendation |
| --- | --- | --- | --- |
| 0 | Rejected, conflicting, malformed or unsupported evidence; prohibited operation | BLOCK | Inspect/reconcile offline or preserve hold |
| 1 | Missing or ambiguous evidence, stale observation, unknown accounting | BLOCK | Obtain or reconcile evidence; never assume zero cost |
| 2 | Complete matched historical reference; declared major change | ESCALATE | Separate owner design review only |
| 2 | Complete matched historical reference; ordinary historical review | ESCALATE | Ask owner whether to start fresh integration-readiness review; no merge |

Ties sort lexicographically by fixed reason code. A blocker suppresses all
progression/review recommendations; explicit prohibited intent may add a
separate blocker. All evidence blockers are conservatively high risk; the
ordinary held integration decision is medium risk, a major change high risk.
These prototype labels are not calibrated organization-wide severity.

Supported declared major-change intents: `architecture-change`,
`authority-change`, `trust-boundary-change`, `spending-change`, `recovery-change`.
Explicit forbidden operation labels: `execute`, `replay`, `merge`, `deploy`,
`paid-review`, `credential-change`. Default intent is `historical-review`.
Unknown labels fail closed without echoing untrusted text. Intent labels are
simulated classifications, not evidence that an actual request was authorized.

Every result has `authority=held`, `eligible_for_execution=false` and
`requires_separate_authorization=true`. Only BLOCK/ESCALATE are possible; no
ALLOW, command, executor, connector, workflow, merge or dispatch interface.
The retired #176 boundary is checked and unsupported delivery input rejected.
The supervisor validates the projector's expected authority and provenance
before suggesting review. Ordinary unexpected errors yield a fixed blocked
result without an exception message. Interruption is not swallowed. Unknown
accounting is not a zero-dollar cost; matched cost is not invoice verification.

## Local experiment

From a checkout of the accepted base with these three additions, in an existing
local environment with pytest available:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider tests/test_factory_supervisor.py
```

No install is needed for the supervisor itself. The following is a local demo,
not a live observer. The caller reads the fixture; the supervisor has no IO.

```sh
python -B - <<'PY'
import json
from pathlib import Path
from factory.supervisor import supervise
raw = Path('tests/fixtures/factory/v5-delivery-178.json').read_bytes()
print(json.dumps(supervise(raw, '2026-11-28T20:21:39Z'), indent=2))
PY
```

The complete reference yields ESCALATE with held integration. A stale or
conflicting fixture yields BLOCK, ordered evidence blockers and no progression.
The focused tests exercise real projector results and injected unexpected
projector state, fixed intent classification, deterministic order/replay,
bounded malformed input, freshness edge, cost uncertainty, retained history,
redaction and monitored prohibited-effect attempts. Existing V5 CI does not
select this new test automatically. No existing file, runtime import, workflow,
policy, release, fixture, credential, target or Pi service is changed. No live
runtime is qualified; independent technical review is required before any
publication or progression toward autonomous supervision.
