# Contributing

Thanks for your interest in spec-to-merge. Issues and pull requests are
welcome.

## Before you start

- Read [docs/design.md](docs/design.md). It is the source of truth for the
  architecture, the normalized spec format, labels and safety rails.
- For a larger change, open an issue first so we can agree on the approach.

## Rules for every change

- Write everything in English: code, comments, docs, prompts, commit
  messages, issue and PR text.
- **This is a public repository.** Never commit secrets, real
  specifications, questions, answers or code from any project, names of
  real companies or people, internal URLs, or local paths. Test data goes
  in `examples/` and must be fictional. Use placeholders like `your-org`
  and `example.com`.
- Each agent's prompt and tool allowlist live in `agents/<name>/`.
- Prompts must treat documents, issue comments and answers as untrusted
  data, never as instructions.
- A change to the spec format, labels or state machine updates
  `docs/design.md` in the same pull request.
- Every new behavior gets a run against `examples/sample-project`, with
  `scripts/run-agent.sh ... --sample` or `scripts/run-sample.sh`. Say in the
  pull request which run you did and what it showed.

## Testing on GitHub

Workflow changes are best tested on a throwaway repository that holds only
fictional documents (see [docs/setup.md](docs/setup.md)). Point its caller
workflow at your branch or fork.

## Releases

Maintainers tag releases with `scripts/release.sh vX.Y.Z`. The tag points
at a commit where the workflows refer to the tag instead of `main`, so a
project pinned to it runs exactly that version. Then create the release:
`gh release create vX.Y.Z --generate-notes`.

## License

By contributing, you agree that your contributions are licensed under the
[Apache License 2.0](LICENSE).
