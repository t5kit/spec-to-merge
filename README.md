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

## License

[Apache License 2.0](LICENSE)
