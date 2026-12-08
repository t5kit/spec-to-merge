# answer-ingest

Applies human answers to the spec, as described in
[docs/design.md §5](../../docs/design.md#when-an-answer-arrives).

| File | Purpose |
|---|---|
| `prompt.md` | System prompt appended to Claude Code's default prompt |
| `tools.txt` | Tool allowlist and permission rules |

## What the agent does and does not do

- Reads one question, the new comments on its issue, and the spec.
- Decides whether the comments answer the question: `answered`, `unclear`
  (writes a follow-up question) or `none`.
- When answered: records the answer in the question file, applies it to the
  affected requirements (removes blockers, confirms or replaces
  assumptions), writes a decision for blockers, and files new questions for
  new doubts.
- Prints a summary. The workflow posts it on the question issue and, for
  answers, opens a spec PR with it.
- Does **not** read GitHub itself. The workflow passes in only comments from
  people with write access to the repository, and checks afterwards that
  the agent changed only the files it may change.

## Running locally

On the fictional example: the sample runner runs spec-normalizer and
issue-planner first, then answers the first matching question with an
answer from `examples/sample-project/answers.yml`:

```sh
scripts/run-agent.sh answer-ingest --sample
```

On your own project repository:

```sh
scripts/run-agent.sh answer-ingest <target-dir> --question Q-008 --answers comments.md
```

`comments.md` holds the comments as plain text (author, link, body). Treat
it like the workflow does: only answers from people allowed to decide.
