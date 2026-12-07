# spec-normalizer

Turns raw documents in the inbox into the normalized spec format described in
[docs/design.md §4](../../docs/design.md#4-normalized-spec-format-b), and
files questions for doubts (§5).

| File | Purpose |
|---|---|
| `prompt.md` | System prompt appended to Claude Code's default prompt |
| `tools.txt` | Tool allowlist and permission rules |

## What the agent does and does not do

- Reads the inbox and the existing spec, writes only under the spec directory.
- Writes requirement, question, glossary and `sources.yml` files.
- Prints a summary that is used as the PR body.
- Does **not** open PRs, post GitHub questions or send Slack messages. A
  workflow step does that from the files and the summary, so the agent needs
  no network or GitHub access. New question files have `github: ""` until
  that step posts them and fills in the link.

## Running locally

Try it on the fictional example (copied to a temporary directory first) and
check the result against
[examples/sample-project/expected.md](../../examples/sample-project/expected.md):

```sh
scripts/run-agent.sh spec-normalizer --sample
```

Run it on your own project repository (it must be outside spec-to-merge):

```sh
scripts/run-agent.sh spec-normalizer <target-dir> [inbox-path] [spec-path]
```

Requires the `claude` CLI and either a logged-in session or
`ANTHROPIC_API_KEY`. `S2M_MAX_BUDGET_USD` caps the spend per run (default 5).

## Current limits

- Reads Markdown and plain text only. Other formats are reported as skipped
  (see the open question on binary inputs in the design doc).
