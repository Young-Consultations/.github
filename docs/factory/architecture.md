# SF-001 — Accepted factory architecture direction

**Status:** Owner accepted D1–D6 on 2026-11-28; target design only, not
runtime authority. [Proposal][proposal] and [owner decision][decision] are the
authoritative design records. This isolated experiment does not amend the
active V5 ADRs or control-plane repository boundaries. Formal successor ADR
publication and boundary changes require their own compatible release work.

| Decision | Accepted direction |
| --- | --- |
| D1 | Human establishes objectives, major architecture, trust and operating boundaries; delegated routine engineering within policy. |
| D2 | GitHub-native authoritative engineering records and execution; Pi-first persistent supervision and mobile operations. |
| D3 | Scope GitHub App installation tokens by role/repository; migrate away from runtime PATs; preserve local `GITHUB_TOKEN` when appropriate. |
| D4 | ChatGPT and Codex primary engineering agents; independent review context and deterministic verification. Copilot second reviewer for significant changes when available and within approved limits. |
| D5 | Evidence-driven, read-only-first dashboard; separate execution, acceptance, integration and authority. |
| D6 | Progressive, bounded delegation; zero new execution authority in offline/shadow stages. |

## Boundaries and alternatives

Keep GitHub Issues/Projects, Actions, PRs, required checks, artifacts and
releases as authoritative. Pi Python supervisor (eventually systemd, Streamlit,
Tailscale, isolated credentials) polls bounded snapshots; its cache never
creates approval. Begin atomic JSON; transactional SQLite claims/outbox before
external autonomous effects. Prefer this deterministic broker over an autonomous
LLM with broad credentials, another hosted orchestration service or per-task
human approval as the eventual default. No general-purpose runner on the
credential-bearing Pi. Slugger and Personal Ops remain separate.

The future policy engine decides ALLOW, ESCALATE or BLOCK. A model may propose,
not grant, authority. Major interface/architecture, trust, budget, authority or
recovery changes escalate; uncertain/missing/stale prerequisites block; routine
work can proceed only inside a qualified delegation. Independent exact-head/base
verification and required checks precede integration; unresolved material
findings block. Use Copilot selectively, at most once per exact head within
approved total budget, or record unavailability and use an approved independent
review alternative. Do not enable automatic review. No new paid budget exists.

## V5 compatibility obligations

Current V5 admission trusts the human author; delegated actor and revision-bound
provenance require a compatible successor architecture, not substituted human
identity or additional fields in closed v2 payloads. Current protected publisher
readiness binds the exact token fingerprint, incompatible with rotating App
tokens. Design stable App/installation/repository and policy/release/workflow/
environment/receiver binding, verified permissions and freshness before any
publisher migration. Preserve immutable releases, result-writer isolation,
terminal journal, retired #176, disabled targets, DEF-0105 and deny-only rollback.
The offline package must never be imported by the existing production router,
receiver or adapter. It has no runtime integration or installed wheel entrypoint.

## F2/F3.1 offline experiment

One frozen historical delivery, portfolio #178, normalized from the four source
journal comments, exact PR/CI observations and owner acceptance record. The pure
projection checks exact identities and canonical digests; source authors/URLs
are compared with frozen reviewed references, not independently authenticated
by the offline tool. It is deliberately NOT a general V5 receiver, authorization
service, live dashboard, or proof of current permissions. No live credential or
network access. Reference `as_of` is explicit; 24-hour freshness is a prototype
presentation threshold, not V5 readiness. Old history stays history; changed
head or stale/missing/conflicting data cannot establish current acceptance.
No metrics baseline invented; estimated cost differs from invoice.

```sh
python -m pytest -q tests/test_factory_projection.py
python -m factory tests/fixtures/factory/v5-delivery-178.json --as-of 2026-11-28T20:21:39Z
python -m factory tests/fixtures/factory/v5-delivery-178.json --as-of 2026-11-28T20:21:39Z --format json
```

Status codes: 0 complete supported historical snapshot (still held), 1 evidence
problem, 2 malformed/oversized/unreadable input or invalid reference timestamp.
Only local fixture read and stdout output; no file writes by the application.
The CLI is dashboard-ready, not the later Streamlit view. Tests are explicitly
local: current Contract Tests workflow lists specific tests and does not run
this test automatically. Do not claim otherwise.

[proposal]: https://github.com/Young-Consultations/.github/issues/129#issuecomment-7244831321
[decision]: https://github.com/Young-Consultations/.github/issues/129#issuecomment-7245107307
