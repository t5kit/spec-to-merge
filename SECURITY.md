# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Report them
privately through GitHub:
[Security → Report a vulnerability](https://github.com/t5kit/spec-to-merge/security/advisories/new).

Useful reports include, for example:

- a way for text in a document, issue comment or answer to make an agent
  act on it as an instruction (prompt injection) and do something outside
  its role;
- a way for an agent to run a command that is not in `commands`, to read
  secrets, or to merge without the required check and review;
- a workflow that exposes a token or secret.

You will get a reply as soon as possible. Please give us a reasonable time
to fix the problem before sharing it.

## Supported versions

Fixes go to `main` and to the next release. Older releases are not
patched.

## Known limitation

The implementer runs the project's own commands while its Anthropic API key
is in the environment, so code it writes could read the key. Use a
dedicated key with a spend limit (see docs/design.md, §9).
