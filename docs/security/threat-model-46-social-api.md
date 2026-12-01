# Threat model: official-API social posting (issue #46)

Scope: `social-post.yml` and `tools/social_post.py` posting to YouTube, Instagram (Meta) and
LinkedIn per `docs/adr/0001-social-posting-official-apis.md` (sections 3, 4, 6). Date: 2026-12-01.
Status: required mitigations below; "Must hold" is the gate before any channel is enabled.

## Assets

| Asset | Impact if lost |
|---|---|
| OAuth refresh/page tokens and client secrets in the `social` environment | Attacker posts or deletes as the show on three public accounts |
| Brand accounts (YouTube channel, IG, LinkedIn org page) | Reputation damage, strikes, channel loss |
| `master` write path (`posted.json` commits, `social.json`) | Forged "already posted" skips a day, or forged text goes live |
| Self-hosted `light` runner (shared with other workflows) | Foothold on kobe, steals secrets of any job on it |

## Trust boundaries

1. Public internet (issues, forks, PRs, public Actions logs) to the repo: untrusted.
2. Repo `master` (trusted) to the `social` environment: only workflow files on `master` get secrets.
3. Content routine (reads the web, pushes `social.json`) to the posting job: its output is
   untrusted text that becomes public posts.
4. Runner host to platform APIs: tokens leave the environment only inside this job.
5. kobe scheduler to GitHub: a PAT that can dispatch workflows.

## Threats and mitigations

| # | Threat | Mitigation | In ADR |
|---|---|---|---|
| T1 | Fork or PR code runs with secrets | Only `workflow_dispatch`; no `pull_request(_target)`/`push`; env limited to `master` | yes |
| T2 | Tokens leak through public logs: Meta puts `access_token` in query strings, and `urllib` errors and tracebacks print URLs; masking misses encoded or derived values | Tokens only in `Authorization` headers or POST bodies, never in URLs; catch all exceptions and print status code plus a fixed message only; never log response bodies; `::add-mask::` every minted token before first use; no `set -x`, no `env`/`printenv` | partly (bodies, mask) |
| T3 | Another workflow's code on the shared self-hosted runner reads this job's env, files or process memory, or leaves a persistent implant | Ephemeral runner for this job, or a dedicated runner label used only by `social`; no other workflow runs fork-controlled code on that runner; tokens only in process env, never written to disk or `$GITHUB_ENV`/artifacts/cache; workspace cleaned after the job | no |
| T4 | Prompt-injected or compromised content routine posts attacker text or links to the brand | Validate `social.json` in code: length caps per channel, URL allowlist (`halimiz.derinbay.com`, the episode and YouTube links), reject others; no `@`-mention or hashtag spam beyond a cap; reject control and bidi characters; text must contain `bolum/<date>/` | partly (schema, date) |
| T5 | Over-broad scopes turn one leak into full account takeover | Least scope: YouTube `youtube.upload` plus read-only listing; Meta page token for the one Page/IG account only, publish permissions only; LinkedIn `w_organization_social` for the one org, no member scope | no |
| T6 | Duplicate or runaway posting (retry loops, queued dispatches, mis-set clock) | Idempotency step 1 to 4, `concurrency: social-post`, Istanbul date computed at runtime, Reels at most 1 per day, per-run cap of one post per channel, no retry after a post call returns an ambiguous result without re-querying | yes |
| T7 | Kobe PAT that dispatches workflows is stolen and used to spam dispatches or change inputs | Fine-grained PAT, this repo only, `actions: write` only, stored in Windows Credential Manager; `slot` is an enum; dispatch cannot choose a ref (code pins `master`) | partly |
| T8 | Workflow edited on a branch to exfiltrate secrets | Environment deployment-branch rule `master` only; `master` change goes through PR review; workflow and `tools/social_post.py` are CODEOWNERS paths | partly |
| T9 | Third-party actions or dependencies tampered | Stdlib only; `actions/checkout` pinned by commit SHA, no other actions; Renovate bumps the pin | partly |
| T10 | `issues: write` and the public `blocked` issue leak state or tokens | Issue body holds channel name and a fixed reason only; no token, id or response text; `contents: write` limited to `posted.json` paths by code | no |
| T11 | Token expiry or revocation unnoticed, silent stop | Auth check per run, expiry issue 30 days ahead for LinkedIn, rotation = re-consent, Google OAuth app set to "In production" (a "Testing" app expires refresh tokens after 7 days) | partly |
| T12 | Wrong account or audience (private/unlisted, personal profile) | First live post read back: YouTube `privacyStatus == public`, IG `REELS`, LinkedIn author = org URN; ids come from `channels.json`, code refuses a mismatch | yes |

## Residual risk

A compromised `master` write path or kobe itself defeats these controls; accepted, the repo
has one owner and no branch protection (constitution section 5). Tokens are revocable in
each console; rotation runbook = `social_auth.py` re-consent, then revoke the old grant.

## Must hold before a channel is enabled

1. T2 holds: a unit test feeds a failing request carrying a fake token and asserts the token
   string appears in no stdout, stderr or exception text.
2. T3 holds: `social-post.yml` runs on an ephemeral or dedicated runner, and no workflow that runs
   fork-controlled code shares it (state which in the PR).
3. T4 validator and its tests exist (caps, URL allowlist, character rejection).
4. T5 scopes are the minimum listed, verified on the consent screen and written in the PR.
5. `social` environment: deployment branch `master` only; secrets present only there, none at
   repo level; `enabled: false` for every channel until its checklist passes.
6. Workflow has no trigger except `workflow_dispatch`, pinned action SHAs, and
   `permissions` exactly `contents: write, issues: write`.
7. The first live post is read back (T12) and the Actions log of that run is read once for
   leaks by a second agent before the next slot runs.
8. Kobe PAT is fine-grained and scoped per T7.
