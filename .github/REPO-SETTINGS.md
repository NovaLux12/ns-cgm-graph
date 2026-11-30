# Repository settings that are NOT in git

Recorded so a rebuild is a checklist rather than an archaeology exercise.

## What this repo is

One program that turns Nightscout readings into one SVG. Its failure mode is
**looking right while being wrong** — a chart is read at a glance, so an
invented line or a stale trace is taken as fact. Every design decision below
follows from that.

## Branch protection — main

Deliberately NOT enabled, and why:

- Weekly Dependabot PRs and small agent-authored fixes would each need a second
  human. There is one maintainer.
- CI is the real gate, and it has already earned its keep: it caught a 3.12-only
  f-string that a local 3.14 accepted.

If that changes:

```bash
gh api -X PUT repos/NovaLux12/ns-cgm-graph/branches/main/protection --input - <<'JSON'
{
  "required_status_checks": {"strict": true, "contexts": ["ci (3.9)", "ci (3.10)",
    "ci (3.11)", "ci (3.12)", "ci (3.13)"]},
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null
}
JSON
```

`strict: true` matters more than reviews: it stops a branch merging that was
green against a stale `main`.

## Merge policy

Squash only, delete branch on merge. No merge commits — they would put
intermediate states on `main` that CI never saw as a unit.

## Labels

Identical set to `ns-reports`, so one cross-repo filter works:

- `area:*` — where in the program; drives triage.
- `upstream:*` — root cause is elsewhere (CareLink, Nightscout itself).
- `data-quality` — a plausible-looking untrue chart. The worst class here.
- `regression`, `verified-live`, `needs-reproduction`, `release-blocker`.

## Releases

Tags are `vX.Y.Z`. `.github/workflows/release.yml` builds sdist + wheel and
takes the body from the matching `CHANGELOG.md` section. **Cut a release only
when CI on `main` is green** — the workflow triggers on a tag push and does not
check the commit itself.
