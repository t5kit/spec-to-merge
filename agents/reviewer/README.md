# reviewer

Reviews one implementer pull request against the unit's acceptance criteria
and the spec, as described in
[docs/design.md §3.4](../../docs/design.md#34-reviewer-pr--approve--request-changes).

| File | Purpose |
|---|---|
| `prompt.md` | System prompt appended to Claude Code's default prompt |
| `tools.txt` | Read-only tools; no edits, no shell |

## Inputs and outputs

The runner passes in everything the reviewer needs, so the reviewer never
runs code and cannot change anything:

- the diff against the PR base (`--base`),
- the PR description (`--pr-body`),
- the round and the limit (`--round`, `limits.max_review_rounds`),
- the result of `scripts/run-checks.sh` (`--checks passed|failed|not-run`),
- from round 2, earlier reviews and fix summaries (`--history`, repeated).

The final message is the review body. Its hidden
`<!-- s2m:verdict=approve|request-changes unit=U-xxx round=N -->` line is
the verdict. The workflow approves only when the verdict is `approve` and the
checks passed; otherwise it runs the implementer in fix mode
(`--review-file`) until the round limit, then applies `needs-human`.

## Running locally

On the fictional example, the whole loop runs on one temporary copy:
spec-normalizer, issue-planner, implementer on the first ready unit, then
checks, review and fixes until approval or the round limit.

```sh
scripts/run-agent.sh reviewer --sample
```

Summaries, reviews and check logs are saved in `<copy>.out/`.

On your own project repository, with the change committed on a branch:

```sh
checks="$(scripts/run-checks.sh <target-dir> checks.log)"
scripts/run-agent.sh reviewer <target-dir> --unit U-001 --base main \
  --checks "$checks" --round 1 --pr-body pr-body.md
```
