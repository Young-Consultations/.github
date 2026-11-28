# SF-001 — Candidate read-only observer permissions

Design inventory only; no App registration, installation or permission grant.
Limit initial selected repositories to `Young-Consultations/.github`,
`portfolio-tasks`, `consulting-playbook`. No Slugger or Pi evidence access needed
for first reference slice. GitHub App identity/endpoint support, scope and
negative access tests remain F2 live work.

| Data | Candidate REST GET endpoint (repo prefix omitted) | Candidate permission |
| --- | --- | --- |
| Repo identity/default ref | `/repos/{owner}/{repo}`, `/branches/{branch}` | Metadata read; Contents read for branch |
| Source task and journal | `/issues/{n}`, `/issues/{n}/comments` | Issues read |
| PR identity/review | `/pulls/{n}`, `/pulls/{n}/reviews`, `/pulls/{n}/comments` | Pull requests read |
| Exact-head checks | `/commits/{sha}/check-runs`, `/commits/{sha}/status` | Checks read, Commit statuses read (only if status endpoint used) |
| Workflow evidence | `/actions/runs/{id}`, `/actions/runs/{id}/jobs` | Actions read |
| Immutable release evidence | `/contents/{path}?ref={sha}`, `/git/refs/tags/{tag}`, `/releases/tags/{tag}` | Contents read |

Start with the smallest actual endpoint subset needed for #178 (issue/comments,
PR, Actions runs, pinned release record); do not request unused Checks or Commit
statuses permission merely because listed. Permissions may differ by API and
repository visibility; verify each with installation token later against
[GitHub endpoint permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps).
Projects, org audits, rulesets, secrets/variables metadata, logs and artifact
contents are not first-slice requirements. No write/admin/bypass permissions.

Future collector: allowlist repos/paths/endpoints, GET only, validate returned
repo/actor/ref, bound pages and response size, honor rate limits and backoff,
record retrieval time and evidence gaps. No raw prompts, secret values, token
fingerprints, private keys or protected readiness material in cache/dashboard.
Use narrowly scoped installation tokens minted just in time in collector only;
never expose tokens to UI/model/test subprocess. Verify expiry, revocation,
wrong-repository denial and write denial with safe tests before live adoption.
Separate observer from later publisher/router/result writer/integrator roles.
No runtime PAT migration or key creation in this experiment.
