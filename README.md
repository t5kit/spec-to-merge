# spec-to-merge

From raw specification documents to merged pull requests, unattended.
Agents ask instead of guessing, and every answer becomes part of the spec.

> Status: early design. Nothing here is usable yet.

## How it works

1. **spec-normalizer** turns raw documents (Markdown, Word, PDF, slides) into a
   normalized, agent-friendly spec, and files questions where the source is unclear.
2. **issue-planner** breaks the spec into GitHub issues with acceptance criteria.
3. **implementer** opens a pull request per issue.
4. **reviewer** reviews against the spec and acceptance criteria, with a bounded fix loop.
5. **closer** merges approved PRs and closes the issue.

Ambiguity never blocks the whole pipeline: each doubt is classified as a
*blocker*, an *assumption* or a *nit*, and only blockers hold their own piece of work.

See [docs/design.md](docs/design.md) for the full design.

## Try it

Two ways to run an agent, kept apart on purpose:

- **Try the fictional example.** Nothing in this repository changes; the
  example is copied to a temporary directory first.

  ```sh
  scripts/run-agent.sh spec-normalizer --sample
  scripts/run-agent.sh issue-planner --sample   # runs spec-normalizer first
  scripts/run-agent.sh implementer --sample     # ...and implements one unit
  scripts/run-agent.sh reviewer --sample        # ...and runs the review loop
  scripts/run-agent.sh answer-ingest --sample   # normalize, plan, then apply fictional answers
  scripts/run-sample.sh conflict                # two units in parallel, merged, then conflict mode
  ```

- **Use your own specs.** Put your documents in the `inbox/` of *your own*
  project repository and point the agent at it. Your specs, questions and
  answers stay in that repository.

  ```sh
  scripts/run-agent.sh spec-normalizer ~/work/your-project
  ```

Never put real specifications in this repository. `run-agent.sh` refuses to
run on any directory inside it.

To run the pipeline on GitHub, see [docs/setup.md](docs/setup.md).

## License

[Apache License 2.0](LICENSE)
