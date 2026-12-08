#!/usr/bin/env python3
"""Deterministic GitHub glue for the spec-to-merge workflows.

Every GitHub write the pipeline makes goes through here, never through an
agent. All commands call the `gh` CLI, which must be authenticated with the
right GitHub App token (GH_TOKEN). Run from the target repository root.

Commands:
  ensure-labels                 create the pipeline labels if missing
  post-questions <spec>         open an issue for every question file whose
                                `github` is empty, and write the link back
  sync-issues <spec>            create or update one issue per unit in
                                plan.yml, write issue numbers back, close
                                issues of cancelled units
  sync-labels <spec>            apply `ready` / `needs-answer` by the fixed
                                rule (scripts/ready_units.py), close parents
                                whose children are all closed
  unit-of-issue <number>        print the unit key of a unit issue
  review-round <pr> <login>     print the next review round for a PR
                                (reviews by <login> so far + 1)
  history <pr> <login> <dir>    write earlier reviews by <login> and fix
                                summaries into <dir>, oldest first; print paths
  update-question-issue <file>  rewrite the posted issue of a question file
                                (title and body), e.g. after renumbering
  close-unit <pr>               after a merged PR: close the issue it
                                references, label it merged
  pending-answers <spec> <dir>  find open question issues with new comments
                                from people with write access; write the new
                                and earlier comments to <dir>/<Q>.new.md and
                                <dir>/<Q>.earlier.md; print "<Q> <issue>"
  apply-answers <spec> <pr>     after a merged answer PR: close the issues of
                                answered questions, label units whose
                                requirements changed `needs-recheck`

Options: --dry-run prints the gh calls that would change something.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ready_units import load_spec, open_blockers, ready_units  # noqa: E402

DRY_RUN = False

LABELS = {
    "unit": ("0e8a16", "A unit of work planned by spec-to-merge"),
    "question": ("d876e3", "A question from a spec-to-merge agent"),
    "spec": ("c5def5", "Spec change by spec-to-merge"),
    "ready": ("0e8a16", "Dependencies done and no open blockers"),
    "in-progress": ("fbca04", "An agent is working on it"),
    "in-review": ("1d76db", "Pull request open and under review"),
    "needs-answer": ("d93f0b", "Held by an open blocker question"),
    "changes-requested": ("e99695", "Reviewer requested changes"),
    "needs-human": ("b60205", "Loop or budget limit hit, or an agent gave up"),
    "needs-recheck": ("f9d0c4", "A later answer may invalidate this"),
    "merged": ("5319e7", "Implemented and merged"),
}


def config():
    path = ".spec-to-merge.yml"
    c = yaml.safe_load(open(path)) if os.path.exists(path) else {}
    return c or {}


def prefix():
    return str((config().get("labels") or {}).get("prefix", "s2m:"))


def label(name):
    return prefix() + name


def gh(*args, write=False, input_text=None):
    """Run gh. Writes are skipped (and printed) in dry-run mode."""
    if write and DRY_RUN:
        print("dry-run: gh " + " ".join(args), file=sys.stderr)
        return ""
    r = subprocess.run(["gh", *args], capture_output=True, text=True, input=input_text)
    if r.returncode != 0:
        sys.exit(f"s2m_github: gh {' '.join(args[:3])} failed: {r.stderr.strip()}")
    return r.stdout


def gh_json(*args):
    out = gh(*args)
    return json.loads(out) if out.strip() else None


def tag(name, value):
    return f"<!-- s2m:{name}={value} -->"


# ---------------------------------------------------------------- labels

def ensure_labels(_args):
    existing = {l["name"] for l in gh_json("label", "list", "--limit", "200", "--json", "name") or []}
    for name, (color, desc) in LABELS.items():
        if label(name) not in existing:
            gh("label", "create", label(name), "--color", color, "--description", desc, write=True)


# ---------------------------------------------------------------- questions

def question_issue(text):
    """Front matter, issue title and issue body for a question file."""
    parts = text.split("---", 2)
    fm = yaml.safe_load(parts[1]) or {}
    question = parts[2].split("## Answer")[0].replace("## Question", "", 1).strip()
    first = next((l for l in question.splitlines() if l.strip()
                  and not l.startswith(("❓", "**", ">"))), fm["id"])
    title = f"❓ {fm['id']} · {fm.get('class')}: {first.strip()[:90]}"
    body = "\n".join([
        question, "",
        "---",
        f"Answer by commenting on this issue. Affects: {', '.join(fm.get('affects') or []) or 'the whole project'}.",
        tag("agent", fm.get("asked_by", "unknown")), tag("question", fm["id"]),
    ])
    return fm, title, body


def post_questions(args):
    for path in sorted(glob.glob(os.path.join(args.spec, "questions", "Q-*.md"))):
        text = open(path, encoding="utf-8").read()
        fm, title, body = question_issue(text)
        if fm.get("github") or fm.get("status") != "open":
            continue
        labels = [label("question")]
        url = gh("issue", "create", "--title", title, "--body-file", "-",
                 "--label", ",".join(labels), write=True, input_text=body).strip()
        url = url or f"(dry-run link for {fm['id']})"
        new_text = re.sub(r'(?m)^github:.*$', f'github: "{url}"', text, count=1)
        open(path, "w", encoding="utf-8").write(new_text)
        print(f"{fm['id']} -> {url}")


# ---------------------------------------------------------------- unit issues

def render_unit(u, numbers, reqs):
    lines = [
        "🗂️ **issue-planner** — unit " + u["key"], "",
        (u.get("summary") or "").strip(), "",
        "### Requirements",
    ]
    for r in u.get("requirements") or []:
        lines.append(f"- {r} {(reqs.get(r) or {}).get('title', '')}".rstrip())
    crit = u.get("acceptance_criteria") or []
    if crit:
        lines += ["", "### Acceptance criteria"] + [f"- [ ] {c}" for c in crit]
    deps = u.get("depends_on") or []
    if deps:
        lines += ["", "### Depends on"] + [
            f"- {d}" + (f" (#{numbers[d]})" if numbers.get(d) else "") for d in deps]
    if u.get("parent"):
        p = u["parent"]
        lines += ["", f"Part of {p}" + (f" (#{numbers[p]})" if numbers.get(p) else "")]
    if u.get("notes"):
        lines += ["", "### Notes", str(u["notes"]).strip()]
    lines += ["", tag("agent", "issue-planner"), tag("unit", u["key"])]
    return "\n".join(lines)


def write_issue_number(plan_path, key, number):
    """Set `issue:` of one unit in plan.yml without reformatting the file."""
    text = open(plan_path, encoding="utf-8").read()
    m = re.search(rf"(?m)^(\s*)-\s+key:\s*{re.escape(key)}\s*$", text)
    if not m:
        sys.exit(f"s2m_github: unit {key} not found in {plan_path}")
    start = m.end()
    nxt = re.search(r"(?m)^\s*-\s+key:", text[start:])
    end = start + nxt.start() if nxt else len(text)
    block = text[start:end]
    if re.search(r"(?m)^\s*issue:", block):
        block = re.sub(r"(?m)^(\s*issue:).*$", rf"\g<1> {number}", block, count=1)
    else:
        block = block.rstrip("\n") + f"\n{m.group(1)}  issue: {number}\n"
    open(plan_path, "w", encoding="utf-8").write(text[:start] + block + text[end:])


def sync_issues(args):
    plan, reqs, _ = load_spec(args.spec)
    plan_path = os.path.join(args.spec, "plan.yml")
    units = plan.get("units") or []
    numbers = {u["key"]: u.get("issue") for u in units}
    # First pass: create missing issues so every unit has a number.
    for u in units:
        if u.get("status") == "planned" and not numbers.get(u["key"]):
            url = gh("issue", "create", "--title", f"🗂️ {u['title']}",
                     "--body-file", "-", "--label", label("unit"),
                     write=True, input_text=render_unit(u, numbers, reqs)).strip()
            if url:
                numbers[u["key"]] = int(url.rstrip("/").split("/")[-1])
                write_issue_number(plan_path, u["key"], numbers[u["key"]])
            print(f"{u['key']} -> {url or 'dry-run'}")
    # Second pass: refresh bodies (dependency links), close cancelled units.
    for u in units:
        n = numbers.get(u["key"])
        if not n:
            continue
        if u.get("status") == "cancelled":
            gh("issue", "close", str(n), "--reason", "not planned", "--comment",
               "🗂️ **issue-planner** — unit cancelled: its requirements were superseded or removed.\n"
               + tag("agent", "issue-planner"), write=True)
            continue
        gh("issue", "edit", str(n), "--title", f"🗂️ {u['title']}", "--body-file", "-",
           write=True, input_text=render_unit(u, numbers, reqs))


def unit_issues():
    """Map unit key -> issue dict for every unit issue (open or closed)."""
    issues = gh_json("issue", "list", "--label", label("unit"), "--state", "all",
                     "--limit", "500", "--json", "number,state,labels,body") or []
    out = {}
    for i in issues:
        m = re.search(r"s2m:unit=(U-\d+)", i.get("body") or "")
        if m:
            i["labels"] = {l["name"] for l in i["labels"]}
            out[m.group(1)] = i
    return out


def sync_labels(args):
    plan, reqs, questions = load_spec(args.spec)
    units = plan.get("units") or []
    issues = unit_issues()
    done = {k for k, i in issues.items() if i["state"] == "CLOSED"}
    ready = set(ready_units(args.spec, done))
    busy = {label(x) for x in ("in-progress", "in-review", "needs-human", "changes-requested")}
    for u in units:
        i = issues.get(u["key"])
        if not i or i["state"] == "CLOSED":
            continue
        n, has = str(i["number"]), i["labels"]
        children = [c for c in units if c.get("parent") == u["key"] and c.get("status") == "planned"]
        if children:
            if all(c["key"] in done for c in children):
                gh("issue", "close", n, "--comment",
                   "✅ **closer** — all sub-units are merged.\n" + tag("agent", "closer"), write=True)
            continue
        blocked = bool(open_blockers(u, reqs, questions))
        if u["key"] in ready and label("ready") not in has and not (has & busy):
            gh("issue", "edit", n, "--add-label", label("ready"), "--remove-label", label("needs-answer"), write=True)
        if u["key"] not in ready and label("ready") in has:
            gh("issue", "edit", n, "--remove-label", label("ready"), write=True)
        if blocked and label("needs-answer") not in has and not (has & busy):
            gh("issue", "edit", n, "--add-label", label("needs-answer"), write=True)
        if not blocked and label("needs-answer") in has:
            gh("issue", "edit", n, "--remove-label", label("needs-answer"), write=True)


def unit_of_issue(args):
    body = gh_json("issue", "view", str(args.number), "--json", "body")["body"] or ""
    m = re.search(r"s2m:unit=(U-\d+)", body)
    if not m:
        sys.exit(f"s2m_github: issue #{args.number} is not a unit issue")
    print(m.group(1))


# ---------------------------------------------------------------- reviews

def reviews_by(pr, login):
    repo = gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").strip()
    data = gh_json("api", f"repos/{repo}/pulls/{pr}/reviews", "--paginate") or []
    return [r for r in data if (r.get("user") or {}).get("login") == login
            and "s2m:verdict=" in (r.get("body") or "")]


def review_round(args):
    # Only requests for changes use up rounds: an approval that is dismissed
    # by a later push (a conflict resolution) does not.
    print(sum(r.get("state") == "CHANGES_REQUESTED" for r in reviews_by(args.pr, args.login)) + 1)


def history(args):
    os.makedirs(args.dir, exist_ok=True)
    repo = gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").strip()
    items = [(r["submitted_at"], "review", r["body"]) for r in reviews_by(args.pr, args.login)]
    comments = gh_json("api", f"repos/{repo}/issues/{args.pr}/comments", "--paginate") or []
    items += [(c["created_at"], "fix", c["body"]) for c in comments
              if "s2m:agent=implementer" in (c.get("body") or "")]
    for idx, (_, kind, body) in enumerate(sorted(items), 1):
        path = os.path.join(args.dir, f"{idx:02d}-{kind}.md")
        open(path, "w", encoding="utf-8").write(body)
        print(path)


def update_question_issue(args):
    """Rewrite the title and body of an already posted question (after it
    was renumbered)."""
    fm, title, body = question_issue(open(args.path, encoding="utf-8").read())
    m = re.search(r"/issues/(\d+)", str(fm.get("github") or ""))
    if not m:
        print(f"{fm['id']}: not posted yet; nothing to update")
        return
    gh("issue", "edit", m.group(1), "--title", title, "--body-file", "-", write=True, input_text=body)
    gh("issue", "comment", m.group(1), "--body",
       f"🔢 This question was renumbered to {fm['id']}, because another unit filed a "
       f"different question under the same number in parallel. Answers here still apply.\n"
       + tag("agent", "implementer"), write=True)
    print(f"{fm['id']} -> issue #{m.group(1)} updated")


# ---------------------------------------------------------------- answers

WRITE_PERMISSIONS = {"admin", "maintain", "write"}
ANSWER_TAG = tag("agent", "answer-ingest")


def repo_name():
    return gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").strip()


def question_files(spec):
    """Map question ID -> (front matter, path)."""
    out = {}
    for path in glob.glob(os.path.join(spec, "questions", "Q-*.md")):
        fm = question_issue(open(path, encoding="utf-8").read())[0]
        out[fm["id"]] = (fm, path)
    return out


def issue_number(fm):
    m = re.search(r"/issues/(\d+)", str(fm.get("github") or ""))
    return int(m.group(1)) if m else None


def render_comments(comments):
    return "\n\n".join(
        f"--- comment by @{c['user']['login']} at {c['created_at']} ({c['html_url']}) ---\n{c.get('body') or ''}"
        for c in comments)


def pending_answers(args):
    """Questions whose issue has comments from writers that answer-ingest
    has not looked at yet: those after its last reply."""
    repo = repo_name()
    os.makedirs(args.dir, exist_ok=True)
    allowed = {}

    def can_write(login):
        if login not in allowed:
            perm = gh_json("api", f"repos/{repo}/collaborators/{login}/permission") or {}
            allowed[login] = perm.get("permission") in WRITE_PERMISSIONS
        return allowed[login]

    for qid, (fm, _) in sorted(question_files(args.spec).items()):
        n = issue_number(fm)
        if fm.get("status") != "open" or not n:
            continue
        if gh_json("api", f"repos/{repo}/issues/{n}").get("state") != "open":
            continue
        comments = gh_json("api", f"repos/{repo}/issues/{n}/comments", "--paginate") or []
        last = max((i for i, c in enumerate(comments) if ANSWER_TAG in (c.get("body") or "")), default=-1)
        earlier, new, skipped = comments[:last + 1], [], 0
        for c in comments[last + 1:]:
            user = c.get("user") or {}
            if user.get("type") == "Bot" or "s2m:agent=" in (c.get("body") or ""):
                continue
            if can_write(user.get("login", "")):
                new.append(c)
            else:
                skipped += 1
        if skipped:
            print(f"{qid}: ignored {skipped} comment(s) from people without write access", file=sys.stderr)
        if not new:
            continue
        open(os.path.join(args.dir, f"{qid}.new.md"), "w", encoding="utf-8").write(render_comments(new))
        open(os.path.join(args.dir, f"{qid}.earlier.md"), "w", encoding="utf-8").write(
            render_comments(earlier) or "(none)")
        print(qid, n)


def apply_answers(args):
    """After an answer PR is merged: close answered questions' issues and
    flag units whose requirements changed meaning."""
    pr = gh_json("pr", "view", str(args.pr), "--json", "body,mergedAt")
    if not pr.get("mergedAt"):
        sys.exit(f"s2m_github: PR #{args.pr} is not merged")
    repo = repo_name()
    for qid, (fm, _) in sorted(question_files(args.spec).items()):
        n = issue_number(fm)
        if fm.get("status") not in ("answered", "withdrawn") or not n:
            continue
        if gh_json("api", f"repos/{repo}/issues/{n}").get("state") != "open":
            continue
        gh("issue", "close", str(n), "--reason", "completed", "--comment",
           f"✅ **answer-ingest** — {qid} is {fm['status']}; the spec was updated in #{args.pr}.\n" + ANSWER_TAG,
           write=True)
        print(f"{qid}: closed issue #{n}")
    changed = set()
    for m in re.finditer(r"s2m:result=answered question=Q-\d+ changed=([A-Z0-9,-]*)", pr.get("body") or ""):
        changed |= {r for r in m.group(1).split(",") if r}
    if not changed:
        return
    plan, _, _ = load_spec(args.spec)
    issues = unit_issues()
    started = {label(x) for x in ("in-progress", "in-review", "changes-requested", "merged")}
    for u in plan.get("units") or []:
        hit = sorted(changed & set(u.get("requirements") or []))
        i = issues.get(u.get("key"))
        if not hit or not i or not (i["state"] == "CLOSED" or i["labels"] & started):
            continue
        if label("needs-recheck") in i["labels"]:
            continue
        gh("issue", "edit", str(i["number"]), "--add-label", label("needs-recheck"), write=True)
        gh("issue", "comment", str(i["number"]), "--body",
           f"🔁 **answer-ingest** — an answer changed {', '.join(hit)} (#{args.pr}). "
           "Work already done for this unit may need to be redone.\n" + ANSWER_TAG, write=True)
        print(f"{u['key']}: needs-recheck ({', '.join(hit)})")


def close_unit(args):
    pr = gh_json("pr", "view", str(args.pr), "--json", "body,mergedAt,number")
    if not pr.get("mergedAt"):
        sys.exit(f"s2m_github: PR #{args.pr} is not merged")
    m = re.search(r"(?mi)^Refs #(\d+)", pr.get("body") or "")
    if not m:
        print(f"PR #{args.pr} references no issue; nothing to close")
        return
    n = m.group(1)
    gh("issue", "edit", n, "--add-label", label("merged"),
       "--remove-label", ",".join(label(x) for x in ("in-review", "in-progress", "ready", "changes-requested")),
       write=True)
    gh("issue", "close", n, "--reason", "completed", "--comment",
       f"✅ **closer** — implemented in #{args.pr}.\n" + tag("agent", "closer"), write=True)


def main():
    global DRY_RUN
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ensure-labels").set_defaults(fn=ensure_labels)
    for name, fn in (("post-questions", post_questions), ("sync-issues", sync_issues),
                     ("sync-labels", sync_labels)):
        p = sub.add_parser(name)
        p.add_argument("spec")
        p.set_defaults(fn=fn)
    p = sub.add_parser("unit-of-issue"); p.add_argument("number", type=int); p.set_defaults(fn=unit_of_issue)
    p = sub.add_parser("review-round"); p.add_argument("pr", type=int); p.add_argument("login"); p.set_defaults(fn=review_round)
    p = sub.add_parser("history"); p.add_argument("pr", type=int); p.add_argument("login"); p.add_argument("dir"); p.set_defaults(fn=history)
    p = sub.add_parser("close-unit"); p.add_argument("pr", type=int); p.set_defaults(fn=close_unit)
    p = sub.add_parser("update-question-issue"); p.add_argument("path"); p.set_defaults(fn=update_question_issue)
    p = sub.add_parser("pending-answers"); p.add_argument("spec"); p.add_argument("dir"); p.set_defaults(fn=pending_answers)
    p = sub.add_parser("apply-answers"); p.add_argument("spec"); p.add_argument("pr", type=int); p.set_defaults(fn=apply_answers)
    a = ap.parse_args()
    DRY_RUN = a.dry_run
    a.fn(a)


if __name__ == "__main__":
    main()
