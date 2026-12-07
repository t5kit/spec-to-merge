# issue-planner

Breaks the normalized spec into units of work, one GitHub issue and one PR
each, as described in [docs/design.md §3.2](../../docs/design.md#32-issue-planner-b--issues)
and the plan file format in §4.

| File | Purpose |
|---|---|
| `prompt.md` | System prompt appended to Claude Code's default prompt |
| `tools.txt` | Tool allowlist and permission rules |

## What the agent does and does not do

- Reads `spec/`, writes only `spec/plan.yml` and new question files.
- Reconciles with an existing plan: unit keys and issue numbers stay stable.
- Prints a summary that is used as the PR body.
- Does **not** create issues or apply labels. A workflow step does that from
  `plan.yml`, writes issue numbers back, and applies `ready` by a fixed rule
  (dependencies merged, no open blockers).

## Running locally

On the fictional example (spec-normalizer runs first on the same temporary
copy), then check against
[examples/sample-project/expected.md](../../examples/sample-project/expected.md):

```sh
scripts/run-agent.sh issue-planner --sample
```

On your own project repository, after spec-normalizer has written `spec/`:

```sh
scripts/run-agent.sh issue-planner <target-dir>
```
