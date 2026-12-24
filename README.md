# .github

See the [Young Consultations AI-SDLC vision](docs/VISION.md) for the
authoritative organization and control-plane intent and boundaries.
Read the [approved requirements baseline](docs/requirements/README.md) and then
the [next-MVP software architecture](docs/architecture/README.md) before
changing control-plane behavior.

The router, reusable interface, schemas, target-capability registry, and Python
package are released as one immutable compatibility unit. Current activation in
`config/codex-activation.json` is mutable control-plane state and is not part of
that consumer compatibility unit. See [release, upgrade,
deprecation, and rollback procedures](docs/releases.md).

## Current published baseline (2026-12-23)

The published control-plane tag `ai-sdlc-v5.1.2` resolves to
`218229b9c330af45d4bfe27764d2fe8d624d8f0b`. The current
[runtime record](release/current-runtime.json) and [activation policy](config/codex-activation.json)
identify exactly two enabled targets: consulting-playbook and Slugger. Their
immutable `codex-adapter-v5.1.2` commits are respectively
`2c3ba084056ae100aaa4bacda9bdf33139b41973` and
`ede0e79bcb137c4e5d5c319a046317a1d212a73a`. Portfolio source routing is pinned
to the same control-plane release. Mutable activation is distinct from release identity.

The [December 23 owner closeout](https://github.com/Young-Consultations/.github/issues/129#issuecomment-8012446794)
accepts SF-001 Core v1.0 and Slugger enablement. Slugger verify-only portfolio
[#185](https://github.com/Young-Consultations/portfolio-tasks/issues/185) passed;
REAL [#186](https://github.com/Young-Consultations/portfolio-tasks/issues/186)
produced an authenticated managed draft. Workflow and technical success do not
establish intent satisfaction or merge acceptance: original Slugger #122 and
independently corrected draft #123 remain unmerged. Portfolio #178 remains the
sole trusted implementation capture within its existing V5 trust domain. No
additional execution, replay, release, merge, deployment or target change is
authorized by this record. Rollback remains deny-only.

The historical `ai-sdlc-v5.0.0` tag resolves to reviewed PR #126 merge
`3cce887fc393fa80ed8f79308ca9b9c7241ce622`; its immutable consulting adapter
`codex-adapter-v5.0.0` resolves to `e4328a6ddde2da6e691b8127b01863b659a5537b`.
See the [V5.0.0 release record](docs/releases/5.0.0.md) for release-specific
publication, source migration, readiness and #178 acceptance evidence. The
[staged V5 runbook](release/staged-v5/README.md) is historical, not a sequence
to repeat.

The historical [`ai-sdlc-v4.0.0` release](docs/releases/4.0.0.md) resolves
to reviewed PR #116 merge commit `6e51f058bf828b0732cb1b773ba1835acaa1d5cd`.
The historical v4 manifest/runtime attested that immutable tag separately. Its target is
`codex-adapter-v4.0.0` at `84964d3ba099630cd5c6101e598bfca5433c74c5`, with report
SHA-256 `1eba66061a253c821110c274fdaebfd6442b0ca4fa4acb4f9761c250a6c9c13b`.
Deployment, source migration and DEF-0125 live acceptance are complete for the
sole enabled consulting target. See the [historical V4 evidence](docs/releases/4.0.0.md).
Runtime Preflight recovery is documented in [the release runbook](docs/releases.md#runtime-preflight-credential-recovery).

The historical attested [`ai-sdlc-v3.1.0` release](docs/releases/3.1.0.md) was
reviewed in
[PR #113](https://github.com/Young-Consultations/.github/pull/113)
and published at commit
`e9d11fc99fee73d247c93699f058ed64786bd4c0`.
Its separate publication-attestation PR #114 records this exact tag identity;
publication does **not** establish deployed Runtime Preflight or REAL acceptance.

The compatible immutable target `codex-adapter-v3.1.0` resolves to
`4f15841efcba4883770b5e32c0582f733d73eb91`, with a tagged
29-scenario conformance report SHA-256
`f0a73ed1298e68beb2956c50488dc191fafb28b7b1cce74618e8fb488f076606`.
The 3.1.0 release checks trusted terminal-result journal evidence **before**
cost-bearing execution and permits prior managed-draft effects only through
ownership-verified reuse. The existing `ai-sdlc-contract/v2` payloads remain
unchanged.

Portfolio PR #169 previously migrated the source to `ai-sdlc-v4.0.0`; PR #177 superseded that pin with V5. Historical
3.1.0 and 3.0.3 evidence below is not current deployment authority. Never
replay finalized failed deliveries, including source #167 or #170.

For historical evidence, [published 3.0.3](docs/releases/3.0.3.md) at
`f3229bfa4a06da963cae7c390c6075b4f6c12f7b` repaired
cross-release trusted admission reuse (DEF-0086). Its target adapter was
`codex-adapter-v3.0.3` at
`f11852c7f563df16ea4afa9ab75bf766242e7327`, with report SHA-256
`a739cd3dde3c05121fbfc5360495880e265b76448b504936b8583b5efa972ec8`.
Its historical deployed Runtime Preflight 36867504568, immutable REAL readiness
preflight 36867939797 and REAL #159 retry acceptance establish that
**previous specific admission-reuse path only**, not 3.1.0 REAL readiness or
resolution of the later terminal-failure replay defect.

## AI-SDLC contract validation

This repository publishes `ai-sdlc-contracts`, a small Python library backed
directly by the canonical schemas in [`contracts/`](contracts/). Install it in
CI with `python -m pip install .`, then validate mappings without network calls:

```python
from ai_sdlc_contracts import validate_task

validate_task(payload)
```

The equivalent CLI commands are:

```console
python -m ai_sdlc_contracts validate-task payload.json
python -m ai_sdlc_contracts validate-input payload.json
python -m ai_sdlc_contracts validate-result payload.json
```

Set `AI_SDLC_CONTRACT_DIR` only when an installation needs to use a separately
deployed canonical contract directory. Validation is exact: callers must supply
the closed v2 vocabulary, and the package does not normalize aliases or build
source tasks.

## Verification sequence

The deterministic organization conformance oracle is pinned in
`config/mvp-conformance-pin.json` to
`Young-Consultations/.github@e27b8a541afbd27b4be5606a19ffa43637ad312a`.
It verifies the exact shared schema/fixture identities and a non-recursive digest
of the target workflow, adapter, and harness before running every
`TC-MVP-CI-001` scenario through the real `.github` adapter seam. Deterministic
effect adapters trap Codex, branch, commit, push, pull-request, merge, release,
deployment, production, and secret-output effects and write a versioned JSON
report. The report is target conformance evidence only: it does not contain its
own commit SHA, claim production readiness, request activation, create a tag, or
change mutable activation state. The registry separately binds an eventual
immutable adapter tag to its reviewed commit and the report digest.
Static wrapper checks prove only the exact dispatch and receiver interfaces;
idempotency is accepted only from the executable report against the pinned
adapter. Source comments and keyword presence are not behavioral evidence.

```console
python scripts/run_tc_mvp_ci_001.py --report .ai-sdlc/conformance/tc-mvp-ci-001.json
```

[`AI-SDLC Contract Tests`](.github/workflows/ai-sdlc-contract-tests.yml) is the
canonical, read-only verification gate for shared schemas and examples, the
Python validation library, organization router behavior, registry contracts,
integration boundaries, and static contract security checks. It replaces the
workflow formerly displayed as `Router contract tests`; because the display
name and filename changed, branch protection must be updated after merge to
require the new `AI-SDLC Contract Tests` job checks.

The historical 2.3.2 recovery release introduced the separate publishability gate:

```console
python scripts/validate_release.py --require-publishable
```

It fails unless every target is bound to an immutable `codex-adapter-v*`
tag/commit with a digest-verified complete adapter report and the receiver has
a reviewed non-empty journal-author policy. The default live
target verifier reports disabled targets as `not-evaluated` and exits nonzero;
disabled or skipped work cannot create a false organization-wide PASS.

Production-path verification proceeds in this order:

1. **AI-SDLC Contract Tests**
2. **Router smoke test**
3. Registered target-repository execution
4. Full ChatGPT-to-draft-PR end-to-end tests

The contract workflow performs no dispatch, Codex execution, issue mutation,
branch creation, or pull-request publication. The router smoke test remains a
separate execution-level test. The organization control plane does not execute
target changes. Its registered `codex-execute.yml` target adapter remains disabled; consult the
current registry for its immutable compatibility identity. Its target-only credentials
must remain isolated from router and receiver credentials.

The reusable router defaults to canonical `execution_mode: implement` for
production calls. The smoke workflow explicitly sends `execution_mode: verify`,
which tells a conforming target to finish after authorization and read-only
validation. A successful verification intentionally invokes no Codex runtime,
does not require repository changes, and creates neither a branch nor a pull
request.

## Platform and execution ownership

`Young-Consultations/.github` is the organization AI-SDLC platform repository.
It owns the canonical schemas, shared Python validator, immutable
target-capability registry, mutable target activation state, organization
router, result-receiver boundary, and contract tests. It validates and routes
work but does not execute repository changes. `consulting-playbook` and `slugger` are the only enabled targets, with immutable
V5.1.2 adapter evidence. `.github` and `portfolio-tasks` remain disabled.

The four registered target repositories—`.github`, `portfolio-tasks`,
`consulting-playbook`, and `slugger`—own their `codex-execute.yml` workflows.
Those workflows consume `execution-input/v2`, perform verification or Codex
implementation in the target repository, and emit `execution-result/v2`.
The only target entry point is `workflow_dispatch` with exactly two required
string inputs, `execution_input_json` and `concurrency_group`.

## Delivery guarantee

The control plane uses at-least-once delivery plus target-side idempotency. The
guarantee is exactly-once externally visible publication effects for one
canonical `delivery_id`: at most one managed deterministic branch and one open
managed draft PR. It intentionally does not claim transactional exactly-once
Codex execution.

## Current MVP path

The sole supported organization path is approved `task-contract/v2` admission
through [`codex-router.yml`](.github/workflows/codex-router.yml), target-owned
`execution-input/v2` handling, and canonical `execution-result/v2` return through
[`codex-result-receiver.yml`](.github/workflows/codex-result-receiver.yml). The receiver validates the authenticated caller and canonical result against the
router-owned admission journal on the source issue, records a digest-only durable receipt, deduplicates
by delivery ID, and forwards one validated `repository_dispatch` projection. It
loads trusted journal-author identities from
[`config/codex-result-trust.json`](config/codex-result-trust.json) through a
self-pinned composite action in the same immutable control-plane release;
each enabled V5 target supplies only the dedicated
`RESULT_WRITER_PRIVATE_KEY`; the receiver mints a fresh short-lived
`ai-sdlc-result-writer` installation token scoped to `portfolio-tasks` and
passes only that token to its immutable action. It never uses the
caller-associated reusable-workflow context to select policy content.
The current reviewed author lists are explicit policy, not permissive defaults.
Both enabled targets' registry entries record immutable passing adapter evidence;
`.github` and `portfolio-tasks` remain disabled. See the [next-MVP path
audit](docs/next-mvp-path-audit.md).
