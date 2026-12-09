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
  close-unit <pr> [--spec DIR]  after a merged PR: close the issue it
                                references, label it merged; for a follow-up
                                unit, clear `needs-recheck` on the unit it
                                follows up
  pending-answers <spec> <dir>  find open question issues with new comments
                                from people with write access; write the new
                                and earlier comments to <dir>/<Q>.new.md and
                                <dir>/<Q>.earlier.md; print "<Q> <issue>"
  apply-answers <spec> <pr>     after a merged answer PR: close the issues of
                                answered questions
  recheck-scan <spec> <before> <dir>
                                find units whose requirements changed meaning
                                between <before> and HEAD (merged units and
                                units with work in progress), plus merged
                                units still waiting for a follow-up, and open
                                questions about the changed requirements;
                                write <dir>/recheck.json, <dir>/planner.md and
                                <dir>/questions.json
  recheck-mark <dir>            label the newly found units `needs-recheck`
                                and record the change in a hidden comment;
                                note the change on those open questions
  recheck-followups <spec> <dir> <summary>
                                after issue-planner: link merged units to
                                their follow-up units, or clear the label of
                                those that need none
  recheck-note <spec> <issue> <ref> <file>
                                write the requirement changes recorded on a
                                unit issue (diffs up to <ref>) to <file>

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
    "needs-recheck": ("f9d0c4", "A requirement changed after work on this unit started"),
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
    if u.get("follow_up_of"):
        f = u["follow_up_of"]
        lines += ["", f"Follow-up of {f}" + (f" (#{numbers[f]})" if numbers.get(f) else "")
                  + ": updates code that unit already merged, because its requirements changed."]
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
        # Notes about spec changes since the question was asked are context.
        earlier = comments[:last + 1] + [c for c in comments[last + 1:]
                                         if "s2m:question-changed=" in (c.get("body") or "")]
        new, skipped = [], 0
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
    """After an answer PR is merged: close answered questions' issues.
    Units whose requirements changed are found by recheck-scan on the push."""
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
    if not args.spec:
        return
    plan, _, _ = load_spec(args.spec)
    units = plan.get("units") or []
    by_key = {u.get("key"): u for u in units}
    for u in units:
        origin = by_key.get(u.get("follow_up_of"))
        if str(u.get("issue")) != n or not origin or not origin.get("issue"):
            continue
        o = str(origin["issue"])
        gh("issue", "edit", o, "--remove-label", label("needs-recheck"), write=True)
        gh("issue", "comment", o, "--body",
           f"✅ **closer** — follow-up {u['key']} (#{n}) was merged in #{args.pr}; this unit matches "
           "the current spec again.\n" + tag("agent", "closer") + "\n" + RECHECK_DONE, write=True)
        print(f"{origin['key']}: needs-recheck cleared by follow-up {u['key']}")


# ---------------------------------------------------------------- recheck
#
# A requirement "changes meaning" when its title, status, assumption texts or
# body change. Sources (hashes), links and open_blockers are bookkeeping: a
# blocker being answered only matters to units that have not started.
#
# State lives on the unit issue: the `needs-recheck` label, one hidden
# `s2m:recheck=REQ-… from=<sha> to=<sha>` comment per change, and a
# RECHECK_DONE comment when the unit matches the spec again. Only marks after
# the last RECHECK_DONE count.

RECHECK_RE = re.compile(r"s2m:recheck=([A-Z0-9,-]+) from=([0-9a-f]{7,40}) to=([0-9a-f]{7,40})")
RECHECK_DONE = tag("recheck-done", "1")


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def req_meaning(text):
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return re.sub(r"\s+", " ", text).strip()
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return text
    keep = {
        "title": fm.get("title"),
        "status": fm.get("status"),
        "assumptions": [a.get("text") if isinstance(a, dict) else a for a in fm.get("assumptions") or []],
    }
    return json.dumps(keep, sort_keys=True) + "\n" + re.sub(r"\s+", " ", m.group(2)).strip()


def changed_requirements(spec, before, after):
    """IDs of existing requirements whose meaning changed between two commits."""
    if not before or set(before) == {"0"} or git("cat-file", "-e", f"{before}^{{commit}}") is None:
        return []
    out = []
    for path in (git("diff", "--name-only", before, after, "--", f"{spec}/requirements/") or "").split():
        m = re.search(r"(REQ-\d+)\.md$", path)
        old = git("show", f"{before}:{path}")
        new = git("show", f"{after}:{path}")
        if m and old is not None and new is not None and req_meaning(old) != req_meaning(new):
            out.append(m.group(1))
    return sorted(out)


def recheck_marks(number):
    """[(reqs, from, to)] recorded on an issue since its last RECHECK_DONE."""
    comments = gh_json("api", f"repos/{repo_name()}/issues/{number}/comments", "--paginate") or []
    marks = []
    for c in comments:
        body = c.get("body") or ""
        if RECHECK_DONE in body:
            marks = []
        for m in RECHECK_RE.finditer(body):
            marks.append((m.group(1).split(","), m.group(2), m.group(3)))
    return marks


def render_changes(spec, reqs, since, until):
    paths = [os.path.join(spec, "requirements", f"{r}.md") for r in reqs]
    diff = git("diff", "--no-color", since, until, "--", *paths) or "(no textual difference)\n"
    if len(diff) > 60000:
        diff = diff[:60000] + "\n[diff truncated by the runner; read the requirement files directly]\n"
    return f"Changed requirements: {', '.join(reqs)} (from {since[:12]} to {until[:12]})\n\n```diff\n{diff}```\n"


def recheck_scan(args):
    head = (git("rev-parse", "HEAD") or "").strip()
    changed = set(changed_requirements(args.spec, args.before, head))
    plan, _, _ = load_spec(args.spec)
    units = plan.get("units") or []
    issues = unit_issues()
    active = {label(x) for x in ("in-progress", "in-review", "changes-requested")}
    entries = []
    for u in units:
        i = issues.get(u.get("key"))
        hit = sorted(changed & set(u.get("requirements") or []))
        if u.get("status") != "planned" or not i or not hit:
            continue
        if i["state"] == "CLOSED" and label("merged") in i["labels"]:
            kind = "merged"
        elif i["state"] == "OPEN" and i["labels"] & active:
            kind = "open"
        else:
            continue  # not started: it will read the current spec
        entries.append({"unit": u["key"], "title": u.get("title", ""), "issue": i["number"],
                        "kind": kind, "reqs": hit, "from": args.before, "to": head, "new": True})
    # Merged units flagged earlier whose follow-up was never planned (a lost
    # run, or a plan PR that did not merge).
    seen = {e["unit"] for e in entries}
    followed = {u.get("follow_up_of") for u in units if u.get("follow_up_of")
                and u.get("status") == "planned"
                and (issues.get(u.get("key")) or {}).get("state") != "CLOSED"}
    for u in units:
        k, i = u.get("key"), issues.get(u.get("key"))
        if (k in seen or k in followed or not i or i["state"] != "CLOSED"
                or label("needs-recheck") not in i["labels"]):
            continue
        marks = recheck_marks(i["number"])
        if marks:
            entries.append({"unit": k, "title": u.get("title", ""), "issue": i["number"], "kind": "merged",
                            "reqs": sorted({r for m in marks for r in m[0]}), "from": marks[0][1],
                            "to": head, "new": False})
    os.makedirs(args.dir, exist_ok=True)
    with open(os.path.join(args.dir, "recheck.json"), "w") as f:
        json.dump(entries, f, indent=1)
    merged = [e for e in entries if e["kind"] == "merged"]
    with open(os.path.join(args.dir, "planner.md"), "w") as f:
        for e in merged:
            f.write(f"### {e['unit']} {e['title']} (#{e['issue']})\n\n"
                    + render_changes(args.spec, e["reqs"], e["from"], head) + "\n")
    # Open questions about a changed requirement: their context may be out
    # of date, so recheck-mark adds a note with the change.
    notes = []
    for qid, (fm, path) in sorted(question_files(args.spec).items()):
        hit = sorted(changed & set(fm.get("affects") or []))
        n = issue_number(fm)
        # A question added in the same push was asked against the new text.
        asked_before = git("cat-file", "-e", f"{args.before}:{path}") is not None
        if fm.get("status") == "open" and hit and n and asked_before:
            notes.append({"question": qid, "issue": n, "reqs": hit, "from": args.before, "to": head,
                          "changes": render_changes(args.spec, hit, args.before, head)})
    with open(os.path.join(args.dir, "questions.json"), "w") as f:
        json.dump(notes, f, indent=1)
    print(f"merged={len(merged)} open={len(entries) - len(merged)} questions={len(notes)}")
    for e in entries:
        print(f"  {e['unit']} #{e['issue']} {e['kind']}: {', '.join(e['reqs'])}", file=sys.stderr)
    for q in notes:
        print(f"  {q['question']} #{q['issue']} question: {', '.join(q['reqs'])}", file=sys.stderr)


def recheck_mark(args):
    entries = json.load(open(os.path.join(args.dir, "recheck.json")))
    for e in entries:
        if not e.get("new"):
            continue
        reqs = ", ".join(e["reqs"])
        if e["kind"] == "merged":
            what = "This unit is already merged; issue-planner plans a follow-up unit if the code must change."
        else:
            what = "The implementer updates this unit's pull request to match."
        n = str(e["issue"])
        gh("issue", "edit", n, "--add-label", label("needs-recheck"), write=True)
        gh("issue", "comment", n, "--body",
           f"🔁 {reqs} changed in {e['to'][:12]} after work on this unit started. {what}\n"
           + tag("recheck", f"{','.join(e['reqs'])} from={e['from']} to={e['to']}"), write=True)
        print(f"{e['unit']}: needs-recheck ({reqs})")
    qpath = os.path.join(args.dir, "questions.json")
    for q in json.load(open(qpath)) if os.path.exists(qpath) else []:
        marker = tag("question-changed", f"{','.join(q['reqs'])} to={q['to']}")
        n = str(q["issue"])
        comments = gh_json("api", f"repos/{repo_name()}/issues/{n}/comments", "--paginate") or []
        if any(marker in (c.get("body") or "") for c in comments):
            continue  # already noted (a re-run of the same push)
        reqs = ", ".join(q["reqs"])
        gh("issue", "comment", n, "--body",
           f"🔁 {reqs} changed in {q['to'][:12]} after this question was asked, so the context "
           f"above may be out of date. The question is still open; answer it against the current "
           f"spec. If the change already answers it or makes it unnecessary, reply saying so.\n\n"
           f"<details><summary>What changed</summary>\n\n{q['changes']}\n</details>\n"
           + marker, write=True)
        print(f"{q['question']}: noted change to {reqs}")


def recheck_followups(args):
    entries = [e for e in json.load(open(os.path.join(args.dir, "recheck.json"))) if e["kind"] == "merged"]
    if not entries:
        return
    summary = open(args.summary, encoding="utf-8").read() if os.path.exists(args.summary) else ""
    plan, _, _ = load_spec(args.spec)
    units = plan.get("units") or []
    for e in entries:
        n = str(e["issue"])
        fus = [u for u in units if u.get("follow_up_of") == e["unit"] and u.get("status") == "planned"]
        if fus:
            for fu in fus:
                ref = f" (#{fu['issue']})" if fu.get("issue") else ""
                gh("issue", "comment", n, "--body",
                   f"🔁 **issue-planner** — follow-up {fu['key']}{ref} updates this unit for "
                   f"{', '.join(e['reqs'])}.\n" + tag("agent", "issue-planner"), write=True)
                print(f"{e['unit']}: follow-up {fu['key']}")
            continue
        m = re.search(rf"(?m)^- {re.escape(e['unit'])}\b[:\s—-]*(.+)$", summary.split("### Recheck", 1)[-1]) \
            if "### Recheck" in summary else None
        reason = m.group(1).strip() if m else "issue-planner planned no follow-up."
        gh("issue", "edit", n, "--remove-label", label("needs-recheck"), write=True)
        gh("issue", "comment", n, "--body",
           f"🔁 **issue-planner** — no follow-up needed for {', '.join(e['reqs'])}: {reason}\n"
           + tag("agent", "issue-planner") + "\n" + RECHECK_DONE, write=True)
        print(f"{e['unit']}: no follow-up needed")


def recheck_note(args):
    marks = recheck_marks(args.issue)
    if marks:
        reqs = sorted({r for m in marks for r in m[0]})
        text = render_changes(args.spec, reqs, marks[0][1], args.ref)
    else:
        # Labeled by hand: no recorded change, so check the whole unit.
        plan, _, _ = load_spec(args.spec)
        unit = next((u for u in plan.get("units") or [] if str(u.get("issue")) == str(args.issue)), None)
        if not unit:
            sys.exit(f"s2m_github: issue #{args.issue} is not a unit in plan.yml")
        reqs = list(unit.get("requirements") or [])
        text = (f"No change was recorded; someone asked for this unit to be checked again. "
                f"Check it against the current text of {', '.join(reqs)}.\n")
    with open(args.file, "w") as f:
        f.write(text)
    print(",".join(reqs))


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
    p = sub.add_parser("close-unit"); p.add_argument("pr", type=int); p.add_argument("--spec"); p.set_defaults(fn=close_unit)
    p = sub.add_parser("update-question-issue"); p.add_argument("path"); p.set_defaults(fn=update_question_issue)
    p = sub.add_parser("pending-answers"); p.add_argument("spec"); p.add_argument("dir"); p.set_defaults(fn=pending_answers)
    p = sub.add_parser("apply-answers"); p.add_argument("spec"); p.add_argument("pr", type=int); p.set_defaults(fn=apply_answers)
    p = sub.add_parser("recheck-scan"); p.add_argument("spec"); p.add_argument("before"); p.add_argument("dir"); p.set_defaults(fn=recheck_scan)
    p = sub.add_parser("recheck-mark"); p.add_argument("dir"); p.set_defaults(fn=recheck_mark)
    p = sub.add_parser("recheck-followups"); p.add_argument("spec"); p.add_argument("dir"); p.add_argument("summary"); p.set_defaults(fn=recheck_followups)
    p = sub.add_parser("recheck-note"); p.add_argument("spec"); p.add_argument("issue", type=int); p.add_argument("ref"); p.add_argument("file"); p.set_defaults(fn=recheck_note)
    a = ap.parse_args()
    DRY_RUN = a.dry_run
    a.fn(a)


if __name__ == "__main__":
    main()
