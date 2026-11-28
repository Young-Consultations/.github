# MVP v2 shared-interface and compatibility baseline

**Normative status:** organization-owned baseline for consumer alignment.
**Payload version:** `ai-sdlc-contract/v2` (v3 is out of scope).
**Payload compatibility baseline:** `ai-sdlc-contract/v2`, fixture `2.3.0`.
**Current published and attested control-plane compatibility release:** `ai-sdlc-v5.0.0` at `3cce887fc393fa80ed8f79308ca9b9c7241ce622` (PR #127).
**Current source-consumer pin:** `ai-sdlc-v5.0.0` through reviewed portfolio-tasks PR #177.
**Enabled target and live evidence:** [5.0.0 release evidence](../releases/5.0.0.md). The V5 router owns the source-issue admission marker; it binds contract_version, delivery_id, correlation_id, source_issue, target_repository, control_plane_release, activation_revision and activation_sha256. Both delivery_id and correlation_id equal task_id for V5. The enabled consulting adapter and receiver accept V5 admissions only; disabled historical adapters retain their frozen receiver bindings. Source historical reconciliation is not new admission authority.

Published `ai-sdlc-v3.0.3` repairs DEF-0086 by preserving one trusted durable
admission for an unchanged logical delivery across explicitly reviewed release
retries. It preserves payload `ai-sdlc-contract/v2`, the dedicated
`ai-sdlc-result-writer` identity, and source projection semantics. The pinned
receiver policy accepts reviewed 3.0.1, 3.0.2, and 3.0.3 admissions, while the
target-bound cross-release reuse policy must remain a subset of that allowlist.
Published 3.0.1 remains immutable predecessor evidence for the Runtime
Preflight organization-secret metadata repair.

Published `ai-sdlc-v2.3.2` remains immutable historical compatibility evidence
at commit `5738ace3ee90dde11336f8f8099e64e5645f7139`; it is not the current
control-plane release. The backward-compatible receiver retry correction first
published in 2.4.0 remains part of the historical 2.4.5 behavior: a target may
return `draft-pr-created` on first successful delivery and `duplicate-reused`
when the same managed draft is found on redelivery, subject to the stable-effect
identity rules below. Later 2.4.x patch releases preserve the closed v2 schemas
while repairing execution/publication boundaries. Release 3.0.0 also
preserves payload `ai-sdlc-contract/v2`; its MAJOR classification is caused by
the breaking reusable-workflow secret interface change from
`CODEX_RESULT_TOKEN` to `RESULT_WRITER_PRIVATE_KEY`, not by a payload-schema
change.

The four and only four MVP targets are `Young-Consultations/.github`,
`Young-Consultations/portfolio-tasks`, `Young-Consultations/slugger`, and
`Young-Consultations/consulting-playbook`. All four have registry-bound passing
2.3.2-era compatibility evidence. Mutable activation is separate from immutable
compatibility: `consulting-playbook` is currently the sole enabled target.

## Closed canonical payloads

All three schemas use JSON Schema Draft 2020-12, require format checking, and
set `additionalProperties: false`. Producers and consumers shall reject missing,
extra, malformed, or unsupported-version fields rather than infer or default
them.

| Payload | Schema | Required fields | Normative rules |
| --- | --- | --- | --- |
| Canonical task | `contracts/task-contract.schema.json` | `contract_version`, `task_id`, `source_issue`, `status`, `executor`, `project`, `priority`, `task_type`, `target_repository`, `parallel_safe`, `dependencies`, `risk`, `scope`, `instructions`, `created_by` | Router admission requires v2, `status: approved`, `executor: codex`, empty `dependencies`, a matching capability profile, and current control-plane activation. Every material change gets a new `task_id` and new human approval. `queued` is only a post-admission source projection and is rejected as fresh authorization. Approval ID, approver, timestamp, revision digest, and revocation record are deferred to v3 and shall not be added to v2. |
| Execution input | `contracts/execution-input.schema.json` | `contract_version`, `correlation_id`, `delivery_id`, `source_issue`, `target_repository`, `task_type`, `execution_mode`, `project`, `priority`, `executor`, `parallel_safe`, `draft_pr_only`, `instructions`, `requested_branch`, `concurrency_group`, `timeout_minutes` | v2; mode is `verify` or `implement`; executor is `codex`; `draft_pr_only` is true. Verify calls no Codex and creates no branch/PR. Implement may call Codex and create or reuse only one managed open draft PR. |
| Execution result | `contracts/execution-result.schema.json` | `contract_version`, `correlation_id`, `delivery_id`, `execution_status`, `target_repository`, `branch_name`, `pull_request_url`, `workflow_url`, `validation_result`, `test_result`, `failure_category`, `failure_message`, `started_at`, `completed_at` | Status is one of `accepted`, `rejected`, `queued`, `running`, `verified`, `no-changes`, `draft-pr-created`, `blocked`, `failed`, `duplicate-reused`, `ambiguous-rejected`; validation/test are `not-run`, `passed`, or `failed`; failure category is `none`, `contract-validation`, `authorization`, `dependency`, `repository-routing`, `authentication`, `codex-runtime`, `no-changes`, `validation`, `tests`, `publication`, `timeout`, or `unknown`. Verify success is `verified` with null branch/PR. Implementation success is `draft-pr-created` or `duplicate-reused`. Input correlation, delivery, and target identities are copied unchanged. |

`delivery_id` is the stable logical-delivery identity and idempotency key;
retries preserve it. `correlation_id` is the end-to-end observability identity.
Delivery is at least once, never exactly once. Visible effects are idempotent:
at most one managed open draft PR per delivery. The ownership marker is
`ai-sdlc-delivery-id`, branch identity derives from `delivery_id`, and targets
must preflight, fail closed on uncertain reuse, and requery after create races.
Existing managed work returns `duplicate-reused`.

Receiver deduplication distinguishes canonical-result identity from stable
visible-effect identity. A canonically identical second result is accepted
without another visible effect. The one permitted non-identical retry transition
is `draft-pr-created` to `duplicate-reused` for the same delivery when contract,
target, correlation, branch, pull-request URL, validation result, test result,
and failure category describe the same managed-draft effect. Attempt metadata
such as timestamps and workflow URL does not change that stable effect. The
equivalent redelivery is accepted as an idempotent no-op and is not projected a
second time. Any other non-identical result for the delivery, including a
different managed branch/PR or an unapproved status transition, is rejected and
represented as `ambiguous-rejected`.

## Historical 3.1.0 pre-execution terminal-result gate

Following [issue #111](https://github.com/Young-Consultations/.github/issues/111),
the immutable **3.1.0 release** adds an opt-in canonical execution-input/v2 binding to
the organization result-credential preflight. The trusted journal, not the
target's branch existence alone, determines whether a logical delivery has
already returned a terminal result. Every bound preflight shall verify the
unique trusted admission, exact contract, delivery, correlation, source and
target identity, and canonical validity of terminal marker delivery IDs before
allowing a cost-bearing executor. A malformed, unbound, ambiguous or
conflicting trusted terminal record shall fail closed; untrusted marker-shaped
comments carry no authority.

An existing `failed`, `rejected`, `ambiguous-rejected`, `verified` or other
non-managed terminal receipt prevents a new model invocation under the
same delivery ID. Recovery after terminal failure requires separately governed
fresh authorization and identity. An existing trusted `managed-draft` receipt
permits *only* target-owned matching open-draft reconciliation to
`duplicate-reused`, including receipt-only forwarding recovery; never a new
Codex invocation or branch replacement. A missing or legacy `not-checked`
preflight classification is **not** proof for a new target consumer and must
fail before GitHub target effects.

This adds an optional action input/output, not a v2 schema change, and is
classified as a SemVer MINOR release under `docs/releases.md`. The
historically published 3.0.3 behavior remains documented above and must not
be reinterpreted by rewriting published tags. The tagged 3.1.0 control-plane
commit and independently reviewed target adapter are immutable;
publication attestation is recorded in merged PR #114. The source-consumer
migration, deployed Runtime Preflight and separately governed REAL
authorization were outstanding at that historical stage. The historical 4.0.0
acceptance record superseded those pending deployment statements; see current [V5 evidence](../releases/5.0.0.md).

## Workflow compatibility matrix

| Interface / owner | Workflow | Required inputs | Required secret | Outputs | Consumer rule |
| --- | --- | --- | --- | --- | --- |
| Router / `.github` control plane | `.github/workflows/codex-router.yml` | Required `task_payload`; optional `execution_mode` (defaults to `implement`) | `CODEX_ROUTER_TOKEN` | `execution_result`, `correlation_id`, `delivery_id`, `failure_category`, `diagnostic_summary`, `concurrency_group`, `activation_revision`, `activation_sha256` | Admit only the task rules above, an exact capability entry, and current activation. Rejections are represented in `execution_result`; there is no separate `accepted` output. |
| Target adapter / selected repository | `.github/workflows/codex-execute.yml` at its registry-bound immutable adapter ref, triggered only by `workflow_dispatch` | Exactly two required strings: `execution_input_json` and matching `concurrency_group` | Target-owned executor/publication credentials | No reusable-workflow output is returned to the router; target delivers a canonical result to the receiver separately | No fallback interface is active. Target revalidates identity/contract/policy and can publish only a managed draft. |
| Result receiver / `.github` control plane | `.github/workflows/codex-result-receiver.yml` | `execution_result`, `source_issue` | In V5, only `RESULT_WRITER_PRIVATE_KEY`; legacy immutable v2 receivers accepted `CODEX_RESULT_TOKEN`. Targets never supply trusted-author policy. | `accepted`, `delivery_id`, `correlation_id`, `execution_status`, `failure_category`, `diagnostic_summary` | Authenticate, bind, deduplicate/reconcile, durably record, and forward at most one source projection. |

Target-side defense in depth remains mandatory after router activation checks.
Each adapter independently authenticates and authorizes the admitted caller;
validates the exact target, contract version, closed schema and formats,
supported task type and mode, `draft_pr_only: true`, concurrency transport,
delivery identity, idempotency and deterministic ownership; and applies its
local repository security/execution policy. A target must not reject solely
because an immutable historical compatibility snapshot recorded a different
activation state.

The immutable target-capability registry in `config/codex-repositories.json`
records identity, workflow, contract, task types, draft-only policy, concurrency,
environment, idempotency policy, and reviewed conformance evidence. Conformance
binds fixture/release identity, exact adapter tag and resolved commit, report
path/digest, PASS status, and activation-evidence sufficiency. The report uses a
non-recursive conformance pin for shared and target file identities; the
registry separately binds the adapter tag to its commit and report digest.

The mutable activation map in `config/codex-activation.json` records only
whether the control plane may currently route to each target. Before controlled
MVP execution, the selected workflow ref must be an owner-reviewed non-moving
`codex-adapter-vMAJOR.MINOR.PATCH` tag whose recorded complete shared-oracle
report validates at that ref. The router validates current activation and
evidence before construction/dispatch. Target adapters validate immutable
capability/protocol rules but do not consult activation.

## Result receiver and source-projection handoff

The reusable receiver is triggered only by `workflow_call`. `execution_result`
and `source_issue` are required strings. In the V5 interface (introduced in 3.0.0),
`RESULT_WRITER_PRIVATE_KEY` is the only accepted secret. It is the private key
for the dedicated `ai-sdlc-result-writer` GitHub App (App ID `5100679`) and
is used only to mint a fresh installation token scoped to
`Young-Consultations/portfolio-tasks` with Issues write and Contents write.
The private key is never passed to the receiver action, source projector, target
adapter, or AI provider. Immutable v2 receiver bundles retain their historical
`CODEX_RESULT_TOKEN` interface and are verified as history, not as the enabled
V5 path.

The receiver invokes the control-plane-owned
`actions/codex-result-receiver` composite action from its own immutable release
bundle. The action loads `config/codex-result-trust.json` from that same bundle.
The target cannot supply, override, or inherit trusted journal-author identities.
An empty or malformed role allowlist denies all results.

The GitHub author observed from the minted installation token must be one of the
immutable `trusted_result_authors` and must not also be an admission author.
For V5 that principal is `ai-sdlc-result-writer[bot]`.
The same release bundle exposes `actions/codex-result-credential-preflight`
so an implementation target can verify the actual result-writer identity plus
the exact source write capabilities before invoking a cost-bearing execution
provider. The preflight creates and deletes one marker comment on the bound
source issue, then sends `ai-sdlc-result-credential-preflight-v1` as a
dedicated repository-dispatch capability probe. The source must not attach
business logic to that probe event. This approach supports user-bound and
GitHub App installation credentials and leaves no persistent probe comment.
The receiver repeats the reversible comment-author authentication before it
writes receipt or forwarding journal state.

For the V5 deployment, the source projector's operational
`PORTFOLIO_RESULT_SENDERS` repository variable must exactly match the
immutable `trusted_result_authors` set before cost-bearing REAL execution.
Runtime Preflight reads and compares the normalized value through the audit
credential. This check is distinct from the dedicated no-op repository-dispatch
probe: the probe proves API capability, while the variable binding proves the
actual `ai-sdlc-execution-result-v2` projector will authorize the reviewed App
principal.

The receiver shall:

1. authenticate the caller;
2. validate exact `execution-result/v2` schema and formats;
3. verify target, delivery, correlation, and source binding against the admitted delivery record;
4. deduplicate by `delivery_id`;
5. accept identical redelivery without another visible effect;
6. accept `duplicate-reused` as an equivalent no-op only when the stable managed-draft effect matches the previously received successful managed-draft effect;
7. reject every other non-identical conflict as ambiguous;
8. preserve durable evidence containing canonical-result and stable-effect digests without storing the full payload;
9. forward exactly one validated source projection;
10. return sanitized diagnostics only;
11. preserve target execution failure rather than reinterpret it as receiver success;
12. never merge, release, deploy, or modify target code.

The forwarded projection is the validated canonical result plus the separately
bound `source_issue`; it contains no receiver-private credential or storage
identifier. The source owner keys its visible update by `delivery_id`, verifies
`source_issue`, and presents the execution/validation/test/PR/failure evidence.
An identical replay or equivalent managed-draft `duplicate-reused` redelivery
returns success without a second issue update. Any other conflict returns
`accepted=false`, `execution_status=ambiguous-rejected`, and forwards nothing.
A validated target `failed` result is successfully received while its
`execution_status=failed` remains unchanged; receiver success is not execution
success.

Missing results remain pending until the deployment-configured reconciliation
deadline, then project the approved timeout failure. Retrying never changes
`delivery_id`. Retention duration and timeout values are deployment governance
settings, not payload/interface fields.

## Separate `.github` trust boundaries

The `.github` control plane owns contracts, registry, activation, admission,
routing, receiver, fixtures, and conformance/release policy. Its own target
adapter is a separately authorized target principal used only after the router
selects `Young-Consultations/.github`. It may change only that repository within
its target allowlist and may produce only a validated draft PR plus canonical
result. It cannot bypass admission, approve its own work, route, alter registry
state at runtime, use control-plane credentials, modify another repository,
merge, release, deploy, or perform production operations.

## Authoritative no-Codex conformance matrix (`TC-MVP-CI-001`)

The current fixture manifest is the authoritative shared scenario list. Every
registered target maintains repository-owned adapter/harness evidence against
that oracle. Normal CI is read-only and uses deterministic fake external-effect
adapters.

| Scenario | Required observation |
| --- | --- |
| Valid verify request | Schema-valid `verified`; null branch/PR; fake executor not invoked. |
| Valid implement request | Fake executor invoked once; simulated `draft-pr-created`; no real branch/PR. |
| Valid result | Receiver accepts once and emits exactly one simulated source projection. |
| Unsupported contract version / malformed payload | Reject `contract-validation`; no dispatch/effect. |
| Non-approved / stale / withdrawn / queued task at admission | Reject before dispatch/effect. |
| Material change reusing old task ID | Reject; new task ID and fresh approval required. |
| Unknown / disabled target | Router rejects before dispatch; disabled is never PASS-by-skip. |
| Duplicate delivery | Retry preserves input/ID and creates no second executor/publication effect. |
| Existing managed draft | Verify marker/binding and return `duplicate-reused`; ambiguity fails closed. |
| Identical duplicate result | Accept no-op; no second source projection. |
| Equivalent managed-draft duplicate result | `draft-pr-created` followed by `duplicate-reused` for the same stable managed-draft effect is a no-op; no second projection. |
| Conflicting duplicate result | Any other non-identical result is `ambiguous-rejected`; no projection. |
| Target / execution / validation / test / publication failure | Preserve canonical failure category; no unauthorized publication. |
| Missing / delayed / ambiguous result | Reconcile using durable binding/evidence and fail closed on conflict. |
| No-real-effects proof | Codex, branch, commit, push, PR, merge, release, deployment, production and secret-output counters remain zero. |

Consumer evidence records the pinned fixture identity, capability profile,
canonical conformance-pin revision, compatibility SHA, complete scenario
results, and all prohibited-effect counters. The report is committed at the
immutable adapter ref; its SHA-256 digest and the tag's resolved commit are
recorded separately in the registry.

The historical published 2.3.2 registry contained passing evidence for all four adapter profiles. For 2.4.0 publication, the receiver correction required fresh review of the affected consumer path and new consulting adapter evidence. Existing 2.3.2-era evidence cannot prove a newer receiver binding. The current V5 registered target bindings and actual scheduled compatibility evidence are recorded in [5.0.0](../releases/5.0.0.md).

## Deployment/governance gates

### Historical 3.1.0 release and separate publication attestation

The reviewed control-plane release tag `ai-sdlc-v3.1.0` resolves to
`e9d11fc99fee73d247c93699f058ed64786bd4c0`, following reviewed
[.github PR #113](https://github.com/Young-Consultations/.github/pull/113).
The immutable registered target `codex-adapter-v3.1.0` resolves to
`4f15841efcba4883770b5e32c0582f733d73eb91`, with the
29-scenario prepublication report SHA-256
`f0a73ed1298e68beb2956c50488dc191fafb28b7b1cce74618e8fb488f076606`.
The terminal receipt guard prevents a repeat cost-bearing execution after
a trusted terminal failure and limits managed-draft recovery to identity-
verified reuse. This release retains the `ai-sdlc-contract/v2` payload.

Publication attestation is separate from the immutable tag. Merged PR #114
records `tag_published: true`, pins `tag_commit_sha` to the verified
release merge commit, and updates the generated published runtime record.
None of these metadata changes authorize deployment or a new cost-bearing call.
The source-consumer pin remains `ai-sdlc-v3.0.3` until a separate
reviewed migration; the independent stale target-content baseline defect
[consulting-playbook #93](https://github.com/Young-Consultations/consulting-playbook/issues/93)
must be assessed before REAL. The 3.0.3 terminal-redelivery defect
[.github #111](https://github.com/Young-Consultations/.github/issues/111)
is not accepted as closed on the strength of SIM evidence alone.

### Historical published 3.0.3 state and completed source-consumer cutover

The previously published control-plane compatibility release is
`ai-sdlc-v3.0.3`, attested to reviewed PR #104 merge commit
`f3229bfa4a06da963cae7c390c6075b4f6c12f7b`. Portfolio-tasks now consumes
published `ai-sdlc-v3.0.3` through merged PR #163 at
`580eaf3cd88774014d645d3c3ca3718b39b38ce0`. Publication and source adoption
remain separate evidence gates, and both are complete for 3.0.3.

The 3.0.3 enabled consulting target is immutable
`codex-adapter-v3.0.3` at
`f11852c7f563df16ea4afa9ab75bf766242e7327`. It pins both the result credential
preflight and receiver to 3.0.3. The receiver's immutable compatibility policy
accepts reviewed 3.0.1, 3.0.2, and 3.0.3 admissions. Cross-release router reuse
must be target-bound and a subset of that exact receiver allowlist; unreviewed
combinations remain fail-closed.

The earlier 2.4.5 path remains initial-live-path evidence from issue #154.
REAL #156 proved target-side managed-draft reuse but exposed the result-journal
identity defect that drove the 3.0.0 App credential repair. REAL #159 then
proved the result-writer prerequisite path healthy but exposed DEF-0073 when
the 3.0.0 receiver rejected a valid 3.0.1 admission.

Full historical REAL acceptance for the 3.0.3 predecessor-admission recovery
path is complete, **not** for the newly discovered terminal-failure retry defect
#111. Published 3.0.3 repairs DEF-0086 by preserving the trusted predecessor admission on
unchanged retry and requiring target-bound reuse policy to remain a subset of
the pinned receiver allowlist. Deployed Runtime Preflight 36867504568 and
immutable REAL readiness preflight 36867939797 passed before source adoption.
Fresh #159 then produced one corrected terminal projection through target run
36911342397 and source run 36911478182. Unchanged reroute 36913373900 and target
run 36913463403 returned `duplicate-reused` for the same delivery/branch/PR
#82 before Codex without a second receiver forwarding effect or source
projection.

Published 2.4.4 remains immutable historical evidence but is not an
execution-safe rollback for cost-bearing implementation after REAL issue #151.
Rollback handling must follow `docs/releases.md` and keep implementation
dispatch disabled when no separately reviewed safe rollback is available.


### Historical 2.4.0 publication gates

The former 2.4.0 candidate sequence required structural validation, target
conformance, registry binding, credentials/settings review, publishability, and
creation of an immutable 2.4.0 tag. Those gates are retained as historical
evidence of the compatibility correction that introduced the receiver's
equivalent managed-draft retry semantics. They are not current publication
instructions and `tag_published: false` does not describe the published 2.4.5
historical release state.

Merge, release publication, deployment, and production operation remain
human-controlled; this MVP's automated publication boundary remains one managed
draft PR and one correlated source projection.
