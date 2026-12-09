#!/usr/bin/env python3
"""Check that a spec directory follows the normalized spec format.

Checks (docs/design.md §4):
  - every requirement, question and decision file has valid YAML front
    matter, the required fields, and an ID matching its file name;
  - cross references exist: open_blockers, assumption questions, related,
    question `affects`;
  - an answered question has a non-empty `## Answer` section and is in no
    requirement's open_blockers;
  - sources.yml, plan.yml and feedback.yml (when present) are valid and
    consistent: unique unit keys, existing parents and dependencies, no
    dependency cycles, criteria cite a requirement of their unit;
  - with --coverage: every active requirement is in a planned unit or
    listed as unplanned. Only issue-planner and the plan workflow pass it:
    right after spec-normalizer adds requirements, they are not planned
    yet, and that is not an error.

Agents run this before finishing, the sample runner runs it after every
agent, and the workflow runs it as a required check on spec PRs.

Usage: validate_spec.py <spec-dir> [--coverage]
Exit status 0 when the spec is valid, 1 otherwise (problems on stdout).
"""
import glob
import os
import re
import sys

import yaml

ID_PATTERNS = {"requirements": r"REQ-\d{3,}", "questions": r"Q-\d{3,}", "decisions": r"DEC-\d{3,}"}
REQUIRED = {
    "requirements": ["id", "title", "status", "sources", "assumptions", "open_blockers", "related"],
    "questions": ["id", "class", "status", "asked_by", "affects", "github"],
    "decisions": ["id"],
}
ENUMS = {
    ("requirements", "status"): {"active", "superseded", "removed"},
    ("questions", "class"): {"blocker", "assumption"},
    ("questions", "status"): {"open", "answered", "withdrawn"},
}

problems = []


def problem(where, msg):
    problems.append(f"{where}: {msg}")


def load_yaml(path, text=None):
    try:
        if text is None:
            text = open(path, encoding="utf-8").read()
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        line = f" (line {mark.line + 1})" if mark else ""
        problem(path, f"invalid YAML{line}: {getattr(e, 'problem', e)}. "
                      "Quote values that start with a quote, contain ': ' or ' #', "
                      "or use a '>' block for long text.")
        return None


def front_matter(path):
    text = open(path, encoding="utf-8").read()
    parts = text.split("---", 2)
    if not text.startswith("---") or len(parts) < 3:
        problem(path, "missing YAML front matter between '---' lines")
        return None
    fm = load_yaml(path, parts[1])
    if fm is not None and not isinstance(fm, dict):
        problem(path, "front matter is not a mapping")
        return None
    return fm


def as_list(value):
    return value if isinstance(value, list) else []


def load_kind(spec, kind):
    out = {}
    for path in sorted(glob.glob(os.path.join(spec, kind, "*.md"))):
        name = os.path.basename(path)[:-3]
        if not re.fullmatch(ID_PATTERNS[kind], name):
            continue  # templates and notes are ignored
        fm = front_matter(path)
        if fm is None:
            continue
        for field in REQUIRED[kind]:
            if field not in fm:
                problem(path, f"missing field '{field}'")
        if fm.get("id") != name:
            problem(path, f"id '{fm.get('id')}' does not match the file name")
        for (k, field), allowed in ENUMS.items():
            if k == kind and field in fm and fm[field] not in allowed:
                problem(path, f"{field} '{fm[field]}' is not one of {sorted(allowed)}")
        out[name] = (fm, path)
    return out


def check_plan(spec, reqs, questions, coverage):
    path = os.path.join(spec, "plan.yml")
    if not os.path.exists(path):
        return
    plan = load_yaml(path)
    if plan is None:
        return
    units = as_list(plan.get("units"))
    keys = [u.get("key") for u in units if isinstance(u, dict)]
    if len(keys) != len(set(keys)):
        problem(path, "unit keys are not unique")
    by_key = {u.get("key"): u for u in units if isinstance(u, dict)}
    parents = {u.get("parent") for u in by_key.values() if u.get("parent")}
    for key, u in by_key.items():
        where = f"{path} {key}"
        if u.get("status") not in ("planned", "cancelled"):
            problem(where, f"status '{u.get('status')}' is not planned or cancelled")
        for ref in as_list(u.get("depends_on")) + ([u["parent"]] if u.get("parent") else []):
            if ref not in by_key:
                problem(where, f"refers to unknown unit {ref}")
        fu = u.get("follow_up_of")
        if fu is not None and (fu not in by_key or fu == key):
            problem(where, f"follow_up_of refers to unknown unit {fu}")
        for q in as_list(u.get("blocked_by")):
            if q not in questions:
                problem(where, f"blocked_by unknown question {q}")
        unit_reqs = set(as_list(u.get("requirements")))
        for r in unit_reqs:
            if r not in reqs:
                problem(where, f"unknown requirement {r}")
        criteria = as_list(u.get("acceptance_criteria"))
        if key in parents and criteria:
            problem(where, "parent unit must have no acceptance criteria")
        for c in criteria:
            cited = set(re.findall(r"REQ-\d+", str(c)))
            if not cited:
                problem(where, f"criterion cites no requirement: {str(c)[:60]}")
            elif not cited <= unit_reqs:
                problem(where, f"criterion cites {sorted(cited - unit_reqs)} not listed in the unit")
    # cycles
    state = {}

    def visit(k, trail):
        if state.get(k) == 1:
            problem(path, "dependency cycle: " + " -> ".join(trail + [k]))
            return
        if state.get(k) == 2 or k not in by_key:
            return
        state[k] = 1
        for d in as_list(by_key[k].get("depends_on")):
            visit(d, trail + [k])
        state[k] = 2

    for k in by_key:
        visit(k, [])
    if not coverage:
        return
    planned = {r for k, u in by_key.items()
               if u.get("status") == "planned" and k not in parents
               for r in as_list(u.get("requirements"))}
    # A follow-up may cite a superseded or removed requirement: its job can be
    # to take out what an earlier unit built for it.
    planned_not_followup = {r for k, u in by_key.items()
                            if u.get("status") == "planned" and k not in parents and not u.get("follow_up_of")
                            for r in as_list(u.get("requirements"))}
    unplanned = {x.get("requirement") for x in as_list(plan.get("unplanned")) if isinstance(x, dict)}
    for rid, (fm, _) in reqs.items():
        if fm.get("status") == "active" and rid not in planned | unplanned:
            problem(path, f"active requirement {rid} is in no planned unit and not unplanned")
        if fm.get("status") in ("superseded", "removed") and rid in planned_not_followup:
            problem(path, f"{fm.get('status')} requirement {rid} is still in a planned unit")


def main():
    args = sys.argv[1:]
    coverage = "--coverage" in args
    args = [a for a in args if a != "--coverage"]
    if len(args) != 1 or args[0].startswith("-"):
        sys.exit(__doc__)
    spec = args[0].rstrip("/")
    if not os.path.isdir(spec):
        sys.exit(f"validate_spec: no such directory: {spec}")

    reqs = load_kind(spec, "requirements")
    questions = load_kind(spec, "questions")
    load_kind(spec, "decisions")

    for rid, (fm, path) in reqs.items():
        for s in as_list(fm.get("sources")):
            if not isinstance(s, dict) or not s.get("path") or not s.get("sha256") or not s.get("location"):
                problem(path, "each source needs path, sha256 and location")
        for q in as_list(fm.get("open_blockers")):
            if q not in questions:
                problem(path, f"open_blockers refers to unknown question {q}")
            elif questions[q][0].get("class") != "blocker":
                problem(path, f"open_blockers lists {q}, which is not a blocker")
            elif questions[q][0].get("status") == "answered":
                problem(path, f"open_blockers lists {q}, which is answered; apply the answer and remove it")
        for a in as_list(fm.get("assumptions")):
            if not isinstance(a, dict) or not a.get("id") or not a.get("text"):
                problem(path, "each assumption needs id and text")
            elif a.get("question") and a["question"] not in questions:
                problem(path, f"assumption {a['id']} refers to unknown question {a['question']}")
        for r in as_list(fm.get("related")):
            if r not in reqs:
                problem(path, f"related refers to unknown requirement {r}")
    for qid, (fm, path) in questions.items():
        for r in as_list(fm.get("affects")):
            if r not in reqs:
                problem(path, f"affects unknown requirement {r}")
        if fm.get("status") == "answered":
            body = open(path, encoding="utf-8").read().split("---", 2)[-1]
            m = re.search(r"(?ms)^## Answer\s*$(.*?)(?=^## |\Z)", body)
            if not m or not m.group(1).strip():
                problem(path, "answered, but the '## Answer' section is empty")

    src_path = os.path.join(spec, "sources.yml")
    if os.path.exists(src_path):
        src = load_yaml(src_path)
        if src is not None:
            for s in as_list((src or {}).get("sources")):
                for r in as_list(s.get("requirements")) if isinstance(s, dict) else []:
                    if r not in reqs:
                        problem(src_path, f"{s.get('path')} lists unknown requirement {r}")

    fb_path = os.path.join(spec, "feedback.yml")
    if os.path.exists(fb_path):
        fb = load_yaml(fb_path)
        if fb is not None:
            ids = []
            for e in as_list((fb or {}).get("feedback")):
                if not isinstance(e, dict):
                    problem(fb_path, "each entry must be a mapping")
                    continue
                ids.append(e.get("id"))
                if e.get("requirement") not in reqs:
                    problem(fb_path, f"{e.get('id')} refers to unknown requirement {e.get('requirement')}")
                if e.get("status") not in ("open", "applied", "declined"):
                    problem(fb_path, f"{e.get('id')} has status '{e.get('status')}'")
            if len(ids) != len(set(ids)):
                problem(fb_path, "feedback ids are not unique")

    check_plan(spec, reqs, questions, coverage)

    if problems:
        print(f"{len(problems)} problem(s) in {spec}:")
        for p in problems:
            print(f"- {p}")
        sys.exit(1)
    print(f"{spec}: OK ({len(reqs)} requirements, {len(questions)} questions)")


if __name__ == "__main__":
    main()
