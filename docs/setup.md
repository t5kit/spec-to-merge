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
2. Copy the name, description and permissions from
   [`spec-to-merge-bot.json`](../github-apps/spec-to-merge-bot.json). Leave
   webhooks off. Pick a unique name, for example `your-org-s2m-bot`.
3. Create it, note the **App ID** and the **slug** (the name in the App's
   URL), and generate a **private key**.
4. Repeat with
   [`spec-to-merge-reviewer.json`](../github-apps/spec-to-merge-reviewer.json).
5. Install both Apps on the target repository only.

The reviewer App has no write access to contents, so it cannot change code
or merge, even if a review is misled by text in a pull request.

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

## 3. Add the config and the workflow

1. Create `.spec-to-merge.yml` at the repository root. Start from
   [examples/sample-project/.spec-to-merge.yml](../examples/sample-project/.spec-to-merge.yml)
   and set `commands` to your project's setup and test commands. These are
   the only commands the implementer can run, and `check` defines what
   "checks passed" means.
2. Copy [templates/workflows/spec-to-merge.yml](../templates/workflows/spec-to-merge.yml)
   to `.github/workflows/spec-to-merge.yml`.
3. Copy [templates/spec/](../templates/spec/) to `spec/` (or the `spec_dir`
   you configured), and create an `inbox/` directory.

## 4. Protect the default branch

In **Settings → General**, enable **Allow auto-merge**.

In **Settings → Branches** (or Rulesets), for the default branch:

- Require a pull request before merging, with **1 approving review**.
- Require status checks to pass: add **`pr / s2m-check`** (it appears after
  the first pull request runs).
- Do not allow bypassing the above, so no agent can merge around them.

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

## Stopping everything

Set `paused: true` in `.spec-to-merge.yml` and push. Every job checks this
first and does nothing while it is set.

## Not yet available

- Applying answers to questions automatically (answer ingest) and Slack
  notifications. For now, edit the question file's `## Answer`, set
  `status: answered`, and push; the next runs treat it as binding.
- Detecting changes to already-implemented requirements (`needs-recheck`).
