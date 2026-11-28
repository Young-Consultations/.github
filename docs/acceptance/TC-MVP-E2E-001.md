# TC-MVP-E2E-001: controlled end-to-end MVP acceptance

**Status:** Approved next-MVP acceptance design
**Owner:** `Young-Consultations/.github`
**Published and attested control-plane baseline:** `ai-sdlc-v5.0.0` / `ai-sdlc-contract/v2`, with target `codex-adapter-v5.0.0`.
**Current source-consumer pin:** `ai-sdlc-v5.0.0`
**Current live acceptance state:** V5.12b accepted the specific #178 controlled delivery (run 46159064631, draft #110). V5.13 final acceptance is pending; no further REAL authority. See [5.0.0 release evidence](../releases/5.0.0.md). DEF-0125 was accepted in the historical 4.0.0 live path. The following is historical predecessor-only acceptance: REAL #154 proved the earlier initial path; REAL #156 exposed result-writer identity defect #83; REAL #159 exposed DEF-0073 and DEF-0086. Published and attested 3.0.3 at `f3229bfa4a06da963cae7c390c6075b4f6c12f7b` plus immutable `codex-adapter-v3.0.3` is the corrective composition. Deployed Runtime Preflight 36867504568 and immutable REAL readiness preflight 36867939797 passed, portfolio-tasks adopted 3.0.3 through PR #163, first #159 target run 36911342397 produced one managed draft PR #82 and source run 36911478182 projected one terminal result, and unchanged redelivery target run 36913463403 returned `duplicate-reused` for the same delivery/branch/PR before Codex with no second receiver/source visible effect. DEF-0073, DEF-0064, and DEF-0086 are resolved.
**Initial enabled target:** `Young-Consultations/consulting-playbook`

> **Historical 2.4.5 completion addendum:** REAL issue #151 exposed the 2.4.4 target publication-transport defect after successful Codex execution. The immutable repair is `codex-adapter-v2.4.5` (`4f062ca73acfc3458f0d690bf1c7687bafd0a8eb`) with conformance report SHA256 `8a7e3479a8768050b7621cec4d7663d8ab60d266291cb2d1027886200799c2fc`. Control-plane release `ai-sdlc-v2.4.5` resolves to `afe09d320268581bc83021cbfc80bf2a0f0bff91`; publication attestation merged, deployed Runtime Preflight run 36277959203 and immutable REAL preflight run 36278028013 passed, portfolio-tasks advanced to 2.4.5, and fresh issue #154 completed the live path through target run 36279165335 and managed draft PR #66. See [2.4.5 release procedure](../releases/2.4.5.md).

> **Historical 3.0.0 publication addendum:** REAL issue #156 reused the same managed draft without a second Codex execution but exposed #83: the deployed result writer could not authenticate its own durable receiver journal evidence. The corrected target is immutable `codex-adapter-v3.0.0` at `0fa11c078b248ea3201f0aa0f2912fce299a7766`, with conformance adapter revision `sha256:dc1c7706a6edfb430117999472c84defec27e498b91328c0090ea662b8209ab8` and report SHA256 `16333cad6ab38c0a799853a0ab32795525d026f98562982b697492f4b2f6ac91`. The published `ai-sdlc-v3.0.0` tag resolves to reviewed candidate merge commit `80889ca14b3bef4254d5212f7f801bf9877ddf72`. The 3.0.0 control plane binds result trust to `ai-sdlc-result-writer[bot]`, changes the required receiver secret from `CODEX_RESULT_TOKEN` to `RESULT_WRITER_PRIVATE_KEY`, and preserves payload `ai-sdlc-contract/v2`. Issue #85 established that this workflow-secret interface change is MAJOR. Publication does not yet mean live source adoption: portfolio-tasks remains on 2.4.5 until the sender allowlist, deployed preflights, and consumer pin are advanced. See [3.0.0 release procedure](../releases/3.0.0.md).

> **Historical 3.0.1 preflight-repair addendum:** Deployed 3.0.0 Runtime Preflight run
> 36370005352 passed activation, publication, and remote-tag boundaries and
> reported no source-sender mismatch, but falsely reported
> `AI_SDLC_RESULT_WRITER_PRIVATE_KEY` missing because the audit inspected only
> repository/environment secret metadata. The key is intentionally an
> organization Actions secret restricted to consulting-playbook. Published
> `ai-sdlc-v3.0.1` repairs only that metadata scope check and reuses immutable
> `codex-adapter-v3.0.0`. No new REAL execution is allowed until deployed 3.0.1 Runtime Preflight and immutable REAL preflight pass. See
> [3.0.1 release procedure](../releases/3.0.1.md).
>
> **Historical 3.0.2 receiver-compatibility addendum:** REAL #159 passed the dedicated
> result-writer token mint, App identity, and bounded delivery-prerequisite
> checks, then exposed DEF-0073 when the immutable 3.0.0 receiver forced the
> admission's `control_plane_release` to equal the receiver implementation
> release. Published `ai-sdlc-v3.0.2` replaces that accidental equality with
> an immutable receiver-owned compatibility allowlist. The enabled target is
> immutable `codex-adapter-v3.0.2` at
> `3bde0dc760088b9af21454a0f70ed498dae043a7`, pinning both credential
> preflight and receiver to 3.0.2. The policy explicitly accepts the existing
> 3.0.1 admission for #159 recovery and 3.0.2 admissions for new work after
> source cutover. Portfolio-tasks currently consumes 3.0.1. See
> [3.0.2 release procedure](../releases/3.0.2.md).
>
> **3.0.3 cross-release admission-reuse addendum:** After 3.0.2 publication,
> deployed preflights, source adoption, and successful #159 reconciliation,
> the source retained its original 3.0.1 admission but the 3.0.2 router would
> reject that binding as conflicting on unchanged retry. DEF-0086 resolves this
> by preserving exactly one trusted durable admission for the logical delivery.
> Published `ai-sdlc-v3.0.3` resolves exactly to reviewed PR #104 merge commit
> `f3229bfa4a06da963cae7c390c6075b4f6c12f7b`. Exact same-release reuse remains unconditional; predecessor
> reuse is allowed only by immutable target-bound policy and must be accepted
> by the pinned receiver compatibility policy. The matching target is immutable
> `codex-adapter-v3.0.3` at
> `f11852c7f563df16ea4afa9ab75bf766242e7327`. Portfolio-tasks now consumes
> 3.0.3 through reviewed PR #163, and the required #159 terminal/redelivery
> acceptance sequence has completed. See
> [3.0.3 release procedure](../releases/3.0.3.md).
>
## Historical 3.1.0 post-tag publication and pending REAL acceptance

The immutable control-plane `ai-sdlc-v3.1.0` tag resolves to reviewed
merge commit `e9d11fc99fee73d247c93699f058ed64786bd4c0`;
publication-attestation PR #114 records the same commit in `main`. The
registered `codex-adapter-v3.1.0` target resolves to
`4f15841efcba4883770b5e32c0582f733d73eb91`; its 29-case target
report SHA-256 is
`f0a73ed1298e68beb2956c50488dc191fafb28b7b1cce74618e8fb488f076606`.

The [post-tag deterministic SIM run 39079058442](https://github.com/Young-Consultations/.github/actions/runs/39079058442)
passed with zero prohibited real effects; REAL-readiness was skipped. The
current 3.1.0 SIM binds `candidate_release: 3.1.0`, the immutable target
adapter/receiver 3.1.0 identity, one trusted source admission, primary
managed-draft publication, recovered reuse without another Codex call,
receiver idempotency, and conflicting-result fail-closed evidence.
`ai-sdlc-contract/v2` is unchanged.

**Do not infer REAL acceptance from publication, static conformance or SIM.**
The source-consumer remains on 3.0.3 until a separately reviewed 3.1.0
repin. Before any new-delivery REAL acceptance, the merged attestation,
deployed Runtime Preflight, independently verified source pin, no-cost REAL
readiness preflight, and consulting-playbook stale content-baseline defect
[#93](https://github.com/Young-Consultations/consulting-playbook/issues/93)
assessment remain required. Never re-dispatch finalized terminal failure
[issue #111](https://github.com/Young-Consultations/.github/issues/111)
as a test. The detailed 3.0.3 receiver SIM and REAL recovery sequences below
are **historical** DEF-0086 acceptance, not a current 3.1.0 live procedure
or permission to replay that delivery.

## Purpose

The mode definitions and approval boundaries remain applicable. The version-specific
3.0.x and 3.1.0 procedures below are retained as historical evidence, not a
request to replay an earlier delivery or migrate the current source backward.
For current release identity and accepted scope, use [5.0.0](../releases/5.0.0.md).


> **Historical 2.4.3 operating addendum:** At that stage, the 2.4.2 repair release was the published
> rollback baseline. The planned REAL gate required 2.4.3 and
> additionally requires one-action approval, the self-pinned router bundle, one
> activation snapshot, router-owned admission, complete comment pagination,
> the generated current-runtime record, and a passing deployed Runtime
> Preflight. The state sequence remains `PROPOSED -> APPROVED -> ADMITTED ->
> DISPATCHED -> TARGET_TERMINAL -> RECEIVED -> PROJECTED`; rejection,
> reconciliation, and quarantine remain fail-closed outcomes.

`TC-MVP-E2E-001` proves the approved-portfolio-issue-to-correlated-draft-PR path without creating a second orchestration engine. It has two modes that share the same contract identities, admission semantics, target boundary, result semantics, receiver rules, source projection, and idempotency expectations.

The modes differ only at explicit effect/provider boundaries:

- `TC-MVP-E2E-001-SIM` replaces Codex and publication effects with deterministic fakes and is safe for repeatable CI.
- `TC-MVP-E2E-001-REAL` uses the deployed source, router, target, Codex, draft-publication, receiver, and source-projection path under an explicit human gate.

Passing SIM is required before REAL, but SIM never satisfies REAL acceptance or MVP completion.

## Historical compatibility correction

The published `ai-sdlc-v2.3.2` unit remains immutable. While replacing a simplified SIM receiver with the actual receiver implementation, DEF-0032 exposed a retry contradiction: a correct target returns `draft-pr-created` on the first successful delivery and `duplicate-reused` when the same managed draft is discovered on redelivery, while the published receiver rejected every non-identical second result for a delivery.

The approved correction preserves both intended rules by distinguishing canonical-result identity from stable visible-effect identity. `draft-pr-created -> duplicate-reused` is accepted as an idempotent no-op only when it represents the same delivery, target, correlation, managed branch/PR, validation result, test result, and failure category. Every other non-identical result remains ambiguous and fails closed.

This correction was introduced through PR #54 and published in
`ai-sdlc-v2.4.0`. The history explains why SIM exercises the receiver's
redelivery behavior; it is not the current release gate. The 3.0.2 receiver-compatibility and #159 recovery sequence is historical. Current V5 evidence is recorded in [5.0.0](../releases/5.0.0.md).

## Shared architecture

Both modes preserve this logical path:

`portfolio task -> revision-bound human approval -> canonical task -> organization router -> target-owned adapter -> execution provider -> target validation -> draft publication/result -> organization receiver -> portfolio result projection`

The control plane must not impersonate a target or bypass source approval. In particular, the enabled `consulting-playbook` adapter independently enforces `Young-Consultations/consulting-playbook` as its target identity.

## TC-MVP-E2E-001-SIM

SIM is deterministic evidence for the shared target/result semantics without paid Codex or uncontrolled GitHub mutation.

The SIM harness shall:

1. resolve the sole enabled target from the current activation state;
2. resolve that target's immutable adapter commit from the current registry;
3. run the exact target-owned adapter from that immutable commit;
4. inject deterministic fake Codex and publication effects at the target's existing effect/provider seam;
5. preserve canonical `execution-input/v2` and `execution-result/v2` semantics;
6. pass target-produced results through the 3.0.3 control-plane receiver implementation with an in-memory journal/forwarding effect seam while preserving the immutable target adapter's reviewed 3.0.3 receiver pin and compatibility policy;
7. exercise successful implement behavior, managed-draft reuse, equivalent `draft-pr-created -> duplicate-reused` receiver no-op behavior, and conflicting duplicate-result rejection;
8. assert zero real Codex, branch, commit, push, PR, merge, release, deployment, production, or secret-output effects;
9. emit machine-readable release-comparison evidence for the 3.0.3 validation
   harness with `published_baseline: 3.0.2` and
   `candidate_release: 3.0.3`, record the exact `codex-adapter-v3.0.3`
   identity, keep `real_acceptance_satisfied: false`, and record the
   published 3.0.3 control-plane tag identity after attestation.

For retry evidence, `duplicate-reused` is accepted without another source projection only when it describes the same stable managed-draft effect as the prior successful result. A different branch, pull request, validation/test outcome, failure category, or any other non-approved result transition remains ambiguous and fails closed.

SIM may run on pull requests and by manual dispatch. It is deterministic compatibility evidence, not production-readiness evidence, and cannot substitute for the live acceptance run.

## TC-MVP-E2E-001-REAL

REAL proves the deployed integration that SIM cannot prove, including human approval provenance, GitHub event routing, credentials, real Codex execution, real target validation, draft publication, receiver delivery, source projection, and redelivery behavior.

### Human gate and trigger ownership

REAL must **not** be initiated by a control-plane workflow that fabricates or applies source approval. `portfolio-tasks/.github/workflows/route-approved-task.yml` requires the `status:approved` label event to be performed by an authorized human and rejects bot actors. That source-owned gate is part of the acceptance evidence, not an inconvenience to route around.

Therefore the REAL acceptance mechanism is intentionally split into:

1. a non-mutating `.github` REAL preflight;
2. the existing human-owned `portfolio-tasks` approval action, which triggers the canonical production-shaped route;
3. post-run evidence review of the existing router, target, receiver, source projection, and managed draft PR.

No alternate control-plane dispatch path is permitted.

### REAL preflight

Before the human approval action, the acceptance workflow shall fail closed unless:

- the selected current control-plane release has been reviewed, published, and attested on `main`, and the source route pins that exact release;
- the published 2.4.4 tag remains unchanged as immutable historical evidence and is not treated as an execution-safe rollback for cost-bearing implementation;
- `consulting-playbook` is the sole enabled target;
- the registry identifies the exact current immutable consulting adapter commit and passing report digest as recorded in [the release record](../releases/5.0.0.md); protected executor authorization and independent current-content provenance must satisfy the selected release's reviewed policy;
- fresh `TC-MVP-E2E-001-SIM` evidence passes and explicitly does not claim REAL acceptance;
- the selected task is harmless, deterministic, documentation-only where permitted, and within target policy;
- the intended publication boundary is draft-only;
- required source, router, target, publication, and receiver credentials have been human-reviewed and are available through their existing owners;
- `AI_SDLC_RESULT_WRITER_PRIVATE_KEY` is an organization Actions secret with `selected` visibility restricted to the enabled consulting target; Runtime Preflight proves that exact storage-scope binding without reading the value; the App is installed only on `portfolio-tasks`; and the immutable target invokes the reviewed release-bound receiver interface, which accepts only `RESULT_WRITER_PRIVATE_KEY` to mint a fresh short-lived installation token;
- the result-delivery token authenticates as reviewed `ai-sdlc-result-writer[bot]`, distinct from every admission author; `portfolio-tasks` repository variable `PORTFOLIO_RESULT_SENDERS` exactly equals that immutable result-author allowlist; and the source reserves the credential-probe dispatch event for no-op capability verification.
- the receiver compatibility policy is bound to the exact immutable receiver bundle; the target's reviewed cross-release reuse set must be a subset of that receiver allowlist; unsupported release combinations remain fail-closed.

The organization REAL preflight itself performs no Codex invocation, branch creation, commit, push, PR creation, result forwarding, source mutation, merge, release, deployment, settings change, or production operation. After dispatch and before any cost-bearing Codex invocation, the selected target must run the control-plane-owned result-credential capability preflight. That bounded preflight creates and deletes one marker comment on the source issue to prove issue-write/cleanup access and GitHub-authored identity, then emits the dedicated no-op repository-dispatch event to prove forwarding access. No probe comment may remain afterward.

### Historical evidence and completed 3.0.3 coordination

The earlier 2.4.5, 3.0.0, 3.0.1, and 3.0.2 sequences remain immutable evidence.

Published 3.0.2 repaired DEF-0073, passed deployed Runtime Preflight
36640642872 and immutable REAL preflight 36640734704, and was adopted by
portfolio-tasks. Source reconciliation run 36666315992 then cleared #159's
queued state while preserving its original trusted 3.0.1 admission and logical
delivery/correlation identity
`task-b72eaf2503fc3d27c82f8921e8cfbfff`.

That state exposed DEF-0086 before another Codex call: the 3.0.2 router would
regenerate current-release admission evidence and reject the preserved
predecessor admission.

Completed sequence:

1. the 3.0.3 publication-attestation PR merged;
2. deployed Runtime Preflight 36867504568 passed;
3. immutable REAL readiness preflight 36867939797 passed;
4. portfolio-tasks adopted 3.0.3 through reviewed PR #163;
5. unchanged #159 preserved its original trusted 3.0.1 admission and stable
   logical delivery;
6. target/receiver run 36911342397 produced one corrected terminal result and
   source run 36911478182 projected it exactly once; and
7. unchanged reroute 36913373900 plus target/receiver run 36913463403 returned
   `duplicate-reused` for the same branch and PR #82 before Codex, with no
   second receiver/source visible effect.

#100 / DEF-0073, #83 / DEF-0064, and #103 / DEF-0086 are resolved by the
preserved REAL evidence.


### Historical REAL execution procedure (completed; do not repeat)

The following records the already completed #159 procedure, not instructions to reapply approval today. At that stage, after 3.0.3 publication attestation, deployed Runtime Preflight, immutable REAL
preflight, and portfolio source repin to 3.0.3 are green:

1. use existing portfolio issue #159 without modifying its body;
2. verify its single durable admission remains bound to
   `ai-sdlc-v3.0.1`, delivery/correlation
   `task-b72eaf2503fc3d27c82f8921e8cfbfff`, source
   `Young-Consultations/portfolio-tasks#159`, and target
   `Young-Consultations/consulting-playbook`;
3. an authorized human reapplies the unchanged approval action;
4. the 3.0.3 router proves exactly one trusted durable admission, reuses the
   predecessor admission through the target-bound compatibility policy, and
   dispatches immutable `codex-adapter-v3.0.3`;
5. the target independently revalidates caller, contract, target, task type,
   mode, deterministic branch ownership, draft-only policy, and all bounded
   cost-bearing prerequisites before Codex;
6. target execution, validation/tests, and managed draft publication complete,
   then the 3.0.3 receiver accepts the preserved 3.0.1 admission;
7. portfolio-tasks receives exactly one correlated terminal projection;
8. reapply the unchanged approval for the same logical delivery;
9. the target finds the existing managed draft and returns
   `duplicate-reused` before Codex; and
10. verify there is no second Codex execution, branch, managed draft, receiver
    forwarding effect, or source terminal projection.


### REAL evidence

The acceptance record must preserve links or immutable identities for:

- source issue and exact approved revision;
- task ID, delivery ID, attempt identity where available, and correlation ID;
- selected published control-plane tag and attested commit, exact immutable target adapter and reviewed receiver pin; current V5 identities are recorded in [the release evidence](../releases/5.0.0.md); preserve predecessor identities for historical recovery only;
- enabled target and registered immutable adapter commit;
- portfolio admission/router workflow run;
- target workflow run;
- managed draft PR;
- target validation/test status;
- canonical result/receiver evidence;
- source issue terminal projection proving the correlated result reached the source exactly once;
- duplicate/redelivery evidence proving the unchanged logical delivery returns
  `duplicate-reused` before Codex and creates no second receiver/source effect;
- confirmation that no merge, release, deployment, settings, or production operation occurred.

Sensitive values and issue content not required for audit must be omitted or redacted.

## Acceptance decision

`TC-MVP-E2E-001-SIM` passes only when its deterministic compatibility evidence is green, the exact immutable target adapter and published receiver semantics were exercised, the equivalent retry produces no second visible effect, and every prohibited real-effect counter is zero.

`TC-MVP-E2E-001-REAL` requires the reviewed published release, deployed preflight, immutable REAL readiness, exact source adoption, separate human approval, and the live evidence relevant to the intended scenario. The historical #159 sequence established managed-draft reuse without a second executor call; the 4.0.0 #171 sequence established DEF-0125 current-content execution and one correlated draft/result. Neither proves every other scenario, and neither authorizes replay. V5 #178 establishes one fresh controlled delivery; terminal-failure prevention and managed-draft reuse are supported by offline regression evidence for this release, not a new live replay. See [5.0.0](../releases/5.0.0.md) for current acceptance evidence and limits. Final V5.13 owner acceptance remains separate.

The MVP must not be reported accepted based on SIM, an unpublished candidate, REAL preflight, dispatch acknowledgement, or draft-PR creation alone.
