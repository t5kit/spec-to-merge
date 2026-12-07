# implementer

Implements one unit from `spec/plan.yml`, tests first, as described in
[docs/design.md §3.3](../../docs/design.md#33-implementer-issue--pr).

| File | Purpose |
|---|---|
| `prompt.md` | System prompt appended to Claude Code's default prompt |
| `tools.txt` | Tool allowlist, deny rules, and the `{commands}` placeholder |

## What the agent does and does not do

- Reads the unit, its requirements, answers and the existing code; writes
  tests for every acceptance criterion, then the implementation.
- Runs only the commands listed under `commands.setup` and `commands.check`
  in the target repository's `.spec-to-merge.yml`. No git, no other shell.
- In fix mode (`--review-file`), resolves the reviewer's required changes
  and answers each one under **Review response**.
- May not edit `spec/` (except new question files and feedback entries),
  `.github/` or the config file.
- Prints a summary used as the PR body. Its hidden `s2m:result` line is
  `implemented`, `blocked` or `failed`; the workflow commits and opens the
  PR, or applies `needs-answer` / `needs-human`.

## Running locally

On the fictional example (spec-normalizer and issue-planner run first on the
same temporary copy, then the first ready unit is implemented):

```sh
scripts/run-agent.sh implementer --sample
```

On your own project repository, after `spec/plan.yml` exists:

```sh
python3 scripts/ready_units.py <target-dir>/spec      # units that can start
scripts/run-agent.sh implementer <target-dir> --unit U-001 [--issue 12]
```

Implementation runs cost more than the other agents; raise
`S2M_MAX_BUDGET_USD` if a unit is cut off.
