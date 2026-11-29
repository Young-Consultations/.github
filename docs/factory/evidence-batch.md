# SF-001 F4.5b: Offline reviewed-capture gateway

Status: local experiment; independent review, publication and integration held.
Design: [F4.5a](https://github.com/Young-Consultations/.github/issues/129#issuecomment-7259485356).
Baseline: `aab4fc9a967de0a0b1136b66d4642a7a4bba2827`.

## Public boundary

`factory.evidence_batch.evaluate_captures(captures: tuple[bytes, ...], as_of: str) -> dict`
accepts one to eight exact `bytes` values in an exact tuple, each 1..65536
bytes, total at most 512 KiB. Reference time is an exact `str`, ASCII UTC
`YYYY-MM-DDTHH:MM:SS[.ffffff]Z` (one to six optional fractional digits).
No default clock, caller validator, registry, digest assertion or projected
input. Shape/type/size/time checks precede pin validation; every distinct raw
value must match the one code-owned catalog entry before any collaborator call.
Unknown encodings, reserialized JSON, changed bytes, synthetic data, forged
provenance and unsupported/retired sources all reject as unreviewed captures.
No claimed source, queue or partial accepted evidence is returned on rejection.
The gate does not parse unknown bytes merely to classify why they were rejected.

The single approved historical capture is the exact existing fixture
`tests/fixtures/factory/v5-delivery-178.json`, Git blob
`c677d2efc7ce1c1798a4066da36d4dd3d9ec59c6`, raw SHA256
`2239f2c07ee0145ee44dd8dfd66fb425b52843388e09f90af501ae668674093d`.
The pin proves equality to reviewed bytes, not provider authentication, live
state or completeness. Identical bytes deduplicate; even a semantically
equivalent reserialization is not another approved observation. Multiple
distinct byte strings are not accepted by the single-entry catalog.

For the known capture the gateway invokes unchanged F4.1 `supervise` and
unchanged F3.1 `project` (via `load_fixture`) to retain the exact supervisor
result and full projector provenance. This repeats bounded projection once
rather than changing either accepted API. SF45B-01: before exposing the second
projection, independently bind its entire canonical JSON value (excluding
`as_of`) to the reviewed recent/stale frozen profile digest. Validate normalized
`as_of` separately, require exact integer CI attempts before equality, and
compare historical acceptance sources and accounting summary. These output pins
are derived from the exact accepted projector and fixture; they are a narrow
single-reference consistency guard, not a new authentication mechanism. A
profile change requires review. Any mismatch rejects the entire batch with
unknown confidence and empty evidence/queue. Source material revision, source
approval and capture completeness remain `unknown`; current live state remains
`unknown`. Source/target/correlation, run/attempt, PR head/base, CI and both
result/effect digests come from the frozen validation profile. The original
observation time is used; a future reference inconsistency rejects globally.
Exactly 24 hours is recent-historical; greater age blocks while retaining
historical acceptance. The top-level ESCALATE is only a historical advisory
review recommendation, never approval of the historical draft for integration.
A recognized stale capture still has matched historical bytes, not fresh trust.
The nested original outputs are historical; the public gateway always returns
`authority=held`, `eligible_for_execution=false`,
`requires_separate_authorization=true`. Unexpected ordinary evaluation failures
return a fixed sanitized BLOCK; process interruption propagates.

## Private grouping/ranking seam

The frozen internal observation type and `_rank` accept already-bound facts
constructed by the gateway; direct test calls use inert test-only identities.
These helpers are not authentication or public ingestion interfaces. Python
private naming is a convention, not a security sandbox. No test observations
are added to the trusted catalog. Future consumers must use the public gate.

Group by source and delivery, retain correlation, target, capture digest,
material revision (unknown for #178), role/repo/run/attempt/code revision,
PR identity/head/base, CI identity/head/attempt, exact result and visible
effect digests, and journal role/physical ID/content digest. Repeated identical
observations and repeated reads of the same physical journal record collapse.
Distinct physical markers for the same role or conflicting records for one ID
block. Distinct captures or changed facts within a delivery conflict; the
same delivery on different sources, multiple deliveries on one source, or
execution run reuse across deliveries block both affected groups. Exact
integer attempt validation precedes deduplication, so Python `True == 1`
cannot hide invalid attempts. The seam does not infer supersession, even for
equal visible effect with changed exact result or a higher attempt/revision.
Retired #176 and no-replay #167/#170 remain denied. Test-only verification
failures, gaps and stale observations are provided as explicit normalized
problem codes; the seam does not itself authenticate or calculate them for a
second real delivery. It assumes normalized internal attempt and CI sequences.

P0 identity/integrity/conflict/retired/future/failed verification precedes P1
missing/stale/accounting-unknown, then P2 historical review. Order by priority,
source, delivery; reason codes by severity then lexical order. P2 advice is
deferred if any blocker exists. No action, persistence, durable recovery,
exactly-once semantics, general evidence parser, live collector, permission
changes, or second real capture is implemented. Unknown raw input causes a
whole-batch denial, not a partially prioritized queue. This is deliberately
more conservative than V5 managed-draft effect equivalence: equivalence does
not grant a new attempt or revision authorization.

## Local verification

From a workspace containing the exact accepted dependencies and these three
additions, with the existing pytest/jsonschema environment:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q -p no:cacheprovider tests/test_factory_projection.py tests/test_factory_supervisor.py tests/test_factory_evidence_batch.py
```

Tests include historical parity and freshness boundaries, byte pin rejection,
all-or-nothing mixed batches, hostile input types and callback counters,
identity/attempt/revision/CI/result/effect/physical journal conflicts, duplicate
handling, permutations, failure/interrupt behavior and scoped effect traps.
Ordinary existing hosted CI does not select these focused test files.
Fresh-process consistency means identical recomputation with the same input
and explicit reference time, not persistent recovery. The complete V5 runtime
suite is outside this slice. A second independently reviewed compatible actual
capture and a qualified read-only observer remain prerequisites for real
multi-delivery evidence claims. All V5 operational restrictions remain in force.
