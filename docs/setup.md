# Setting up spec-to-merge in your repository

> Status: early. Try it on a test repository first.

This guide installs the pipeline into **your project repository** (the
target repository). Your specs, questions and answers stay there; nothing
is sent to the spec-to-merge repository.

## 1. Create the two GitHub Apps

The pipeline acts through two Apps (see the design doc, §3.6): one that
writes, and one that only reviews.

Create each App from its manifest in [`github-apps/`](../github-apps/):

1. Open **Settings → Developer settings → GitHub Apps → New GitHub App** for
   your account or organization.
2. Copy the name, description, homepage URL and repository permissions from
   [`spec-to-merge-bot.json`](../github-apps/spec-to-merge-bot.json). Pick a
   unique name, for example `your-org-s2m-bot`. Leave the callback URL
   empty, **uncheck Webhook → Active**, and choose **Only on this account**.
3. Create it. Note the **App ID** and the **slug**: the last part of the
   App's settings URL, `github.com/settings/apps/<slug>`.
4. Open **Credentials → Key pairs** (on older screens, **Private keys** at
   the bottom of **General**) and generate a private key. A `.pem` file is
   downloaded. Do not use **Client secrets**.
5. Open **Install App** and install it on the target repository only
   (**Only select repositories**).
6. Repeat with
   [`spec-to-merge-reviewer.json`](../github-apps/spec-to-merge-reviewer.json).

The reviewer App needs **Contents: Read and write**, because GitHub counts
an approval toward required reviews only from reviewers with write access.
The workflows never use that access: the reviewer token is created after
the reviewer agent has finished and is scoped down to reading code and
writing reviews. If you change an App's permissions later, accept the
change under **Settings → Applications → Installed GitHub Apps → Review
request** for that App.

## 2. Add secrets and variables

In the target repository, **Settings → Secrets and variables → Actions**:

| Kind | Name | Value |
|---|---|---|
| Secret | `ANTHROPIC_API_KEY` | An API key with a spend limit you are comfortable with |
| Secret | `S2M_BOT_APP_ID` | Bot App ID |
| Secret | `S2M_BOT_PRIVATE_KEY` | Bot App private key (the whole PEM file) |
| Secret | `S2M_REVIEWER_APP_ID` | Reviewer App ID |
| Secret | `S2M_REVIEWER_PRIVATE_KEY` | Reviewer App private key |
| Variable | `S2M_BOT_APP_SLUG` | Bot App slug |
| Variable | `S2M_REVIEWER_APP_SLUG` | Reviewer App slug |

With the GitHub CLI, keep the private keys out of your shell history and
your repositories:

```sh
gh secret set S2M_BOT_PRIVATE_KEY      -R your-org/your-repo < path/to/bot.private-key.pem
gh secret set S2M_REVIEWER_PRIVATE_KEY -R your-org/your-repo < path/to/reviewer.private-key.pem
gh secret set ANTHROPIC_API_KEY        -R your-org/your-repo   # prompts for the value
```

The `.pem` files are not needed after this; you can generate new keys at
any time. Never commit them. Prefer a dedicated API key with a short
expiry and a workspace spend limit.

## 3. Add the config and the workflow

1. Create `.spec-to-merge.yml` at the repository root. Start from
   [examples/sample-project/.spec-to-merge.yml](../examples/sample-project/.spec-to-merge.yml)
   and set `commands` to your project's setup and test commands. These are
   the only commands the implementer can run, and `check` defines what
   "checks passed" means.
2. Copy [templates/workflows/spec-to-merge.yml](../templates/workflows/spec-to-merge.yml)
   to `.github/workflows/spec-to-merge.yml`. It only forwards events to the
   pipeline's entry point, so later spec-to-merge versions do not need a
   new copy. If you set `labels.prefix`, set `label-prefix` in it too.
   It calls `@main`, so you get every change as soon as it lands. To stay
   on a release instead, replace `@main` with a tag from the
   [releases page](https://github.com/t5kit/spec-to-merge/releases), for
   example `@v0.1.0`; the whole pipeline then runs that version.
3. Copy [templates/spec/](../templates/spec/) to `spec/` (or the `spec_dir`
   you configured), and create an `inbox/` directory.

## 4. Protect the default branch

In **Settings → General**, enable **Allow auto-merge**.

Branch protection and auto-merge on private repositories need a paid
GitHub plan; on a free plan, test with a public repository that holds only
fictional documents.

In **Settings → Branches** (or Rulesets), for the default branch:

- Require a pull request before merging, with **1 approving review**.
- Require status checks to pass: add **`s2m / pr / s2m-check`** (it appears
  after the first pull request runs).
- Do not let the Apps bypass the above, so no agent can merge around them.
  Optionally add **Repository admin** to the bypass list with **For pull
  requests only**: an admin (or a coding assistant working as one) can then
  merge pull requests the agents never review, such as changes to
  `.github/`, with `gh pr merge --admin`. Apps are never repository admins,
  and direct pushes stay blocked.

The bot App cannot approve its own pull requests; the reviewer App (or a
human) provides the approval.

## 5. Put documents in the inbox

Commit Markdown or text documents to `inbox/` on the default branch. Then:

1. **spec-normalizer** opens a spec PR and files questions as issues
   labeled `s2m:question`. The PR merges once `s2m-check` passes and the
   reviewer App approves it.
2. **issue-planner** opens a plan PR and creates one issue per unit
   (`s2m:unit`). Units whose dependencies are done and that have no open
   blockers get `s2m:ready`.
3. **implementer** picks up each `s2m:ready` issue and opens a PR.
4. **reviewer** reviews it. Changes requested → the implementer fixes and
   pushes, up to `limits.max_review_rounds`.
5. When approved and checks pass, GitHub auto-merges; **closer** closes the
   issue and the next units become ready.

Anything that hits a limit gets `s2m:needs-human`.

## Answering questions

Agents post each question as an issue labeled `s2m:question`. To answer,
comment on the issue in plain words; picking a numbered option ("1") is
enough. Only comments from people with write access to the repository
count.

answer-ingest replies on the issue. If the answer is clear, it updates the
spec in a pull request that merges on its own, and the issue closes when
it is merged; units held by the question then start. If the answer leaves
something open, it asks a follow-up question in the same issue.

## Stopping everything

Set `paused: true` in `.spec-to-merge.yml` and merge that change. Every job
checks this first and does nothing while it is set.

Because the default branch is protected, that change needs a pull request.
To stop at once, disable the workflow instead, and enable it again later:

```sh
gh workflow disable spec-to-merge.yml -R your-org/your-repo
gh workflow enable  spec-to-merge.yml -R your-org/your-repo
```

## Changing the spec after work started

Requirements can change after units were built: through an answer, a new
version of an inbox document, or a pull request that edits `spec/`. Every
push to the default branch is checked for requirements whose meaning
changed (design §8):

- an open implementer PR on such a requirement is updated by the
  implementer and reviewed again;
- a merged unit gets a follow-up unit that changes the code, planned by
  issue-planner and merged like any other unit.

Both get the `needs-recheck` label until they match the spec again. Open
questions about a changed requirement get a comment showing the change; if
the change already settles one, say so on the issue and it closes like any
answered question.

## Getting notified

spec-to-merge does not send chat messages. Everything that needs a person
is a GitHub issue or pull request with a label (default prefix `s2m:`):

| Label | Meaning |
|---|---|
| `s2m:question` | An agent asked a question. Blockers hold their work until answered. |
| `s2m:needs-answer` | A unit or PR waits for an answer. |
| `s2m:needs-human` | The pipeline stopped on this one: a loop or budget limit was hit, or an agent gave up. |

Watch the repository on GitHub, or connect a chat integration that can
filter by label. For example, with the GitHub app for Slack:

```
/github subscribe your-org/your-repo issues +label:"s2m:question"
/github subscribe your-org/your-repo issues pulls +label:"s2m:needs-human"
```

Answer on GitHub; answers written elsewhere are not read.
