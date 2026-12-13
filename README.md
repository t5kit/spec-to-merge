<p align="center"><img alt="spec-to-merge: from raw spec documents to merged pull requests" src="docs/images/banner.svg" width="100%"></p>

# spec-to-merge

From raw specification documents to merged pull requests, unattended.
Agents ask instead of guessing, and every answer becomes part of the spec.

> Status: experimental. The whole pipeline runs end to end on test
> repositories, but expect rough edges. Try it on a repository that holds
> only test documents first.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/pipeline-dark.svg">
  <img alt="Pipeline: you add documents to inbox/ and answer questions; agents normalize the spec, plan issues, implement, review, and GitHub auto-merges; doubts become question issues and answers are folded back into the spec" src="docs/images/pipeline-light.svg" width="100%">
</picture>

You commit specification documents to an `inbox/` directory. A set of
Claude Code agents, run by GitHub Actions, takes them from there:

1. **spec-normalizer** turns the documents into a normalized spec in
   `spec/`, and files a question as an issue wherever the source is unclear.
2. **issue-planner** breaks the spec into units of work, one issue each,
   with acceptance criteria and dependencies.
3. **implementer** opens a pull request per unit.
4. **reviewer** reviews it against the spec and the acceptance criteria,
   with a bounded fix loop.
5. GitHub auto-merges approved PRs whose checks pass, and **closer** closes
   the issue so the next units can start.

Ambiguity never blocks the whole pipeline. Each doubt is classified as a
*blocker*, an *assumption* or a *nit*, and only blockers hold their own
piece of work. You answer questions by commenting on the issue;
**answer-ingest** folds the answer into the spec, and held work resumes.

It also keeps going when things change:

- PRs that conflict with the default branch are resolved by the
  implementer (and turned into a question when the clash is a product
  decision).
- When a requirement changes after work started (an answer, a new version
  of a document, or a spec edit), open PRs are updated and merged units get
  follow-up units.

Anything that hits a loop or budget limit is labeled `s2m:needs-human`.
See [docs/design.md](docs/design.md) for the full design.

## Try it locally

You need [Claude Code](https://claude.com/claude-code), git,
Python 3 with PyYAML, and an Anthropic API key. Every run works on a copy
of the fictional example, so nothing in this repository changes:

```sh
scripts/run-agent.sh spec-normalizer --sample
scripts/run-agent.sh issue-planner --sample   # runs spec-normalizer first
scripts/run-agent.sh implementer --sample     # ...and implements one unit
scripts/run-agent.sh reviewer --sample        # ...and runs the review loop
scripts/run-agent.sh answer-ingest --sample   # normalize, plan, then apply fictional answers
scripts/run-sample.sh conflict                # two units in parallel, merged, then conflict mode
scripts/run-sample.sh recheck                 # change requirements after work started
```

To try your own documents locally, put them in the `inbox/` of *your own*
project repository and point the agent at it:

```sh
scripts/run-agent.sh spec-normalizer ~/work/your-project
```

Never put real specifications in this repository. `run-agent.sh` refuses to
run on any directory inside it.

## Run it on GitHub

[docs/setup.md](docs/setup.md) walks through it: two GitHub Apps, a few
secrets, a config file, one caller workflow and branch protection. Inputs
are Markdown or text documents for now.

spec-to-merge does not send chat messages. Questions and anything that
needs a person are labeled issues and PRs, so GitHub notifications or a
chat integration can watch them (see "Getting notified" in setup.md).

## Cost

Every agent run is a Claude Code session billed to your Anthropic API key.
As a rough guide: the fictional test project used during development (28
requirements, 30 units including 4 follow-ups) went from raw documents to
all units merged, with about a dozen answered questions, a few conflict
resolutions and several requirement changes along the way, for about
**USD 40** in API usage with Claude Code's default model. That is roughly
USD 1–2 per unit, spec and review work included. The figure is an upper
bound: it also includes some local test runs.

Cost grows with the size of the documents and the code base, the number of
review rounds, and the model. Each run is capped by
`limits.per_run_budget_usd` (default USD 5); also set a spend limit on the
API key's workspace.

## Safety

- Agents treat documents, comments and answers as data, never as
  instructions.
- The implementer can only run the commands listed in your config.
- Branch protection and a separate reviewer App mean no agent can merge
  around the required check and review.
- Review rounds, fix attempts and per-run spend are capped. Set
  `paused: true` to stop everything.
- The implementer runs project commands while its API key is in the
  environment. Use a dedicated key with a spend limit.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately,
as described in [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
