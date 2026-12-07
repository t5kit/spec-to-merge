#!/usr/bin/env python3
"""List the units of a plan that are ready to implement.

This is the deterministic `ready` rule from docs/design.md §3.2. The
workflow uses it to decide which issues get the `ready` label; locally it
picks units for the implementer.

A unit is ready when:
  - its status is `planned` and it is not done,
  - it is not a parent of other units,
  - every unit in its `depends_on` is done,
  - every question in its `blocked_by`, and in the `open_blockers` of each
    of its requirements, has `status: answered`.

Usage: ready_units.py <spec-dir> [--done U-001,U-002]

Prints one unit key per line, in plan order.
"""
import argparse
import glob
import os
import sys

import yaml


def front_matter(path):
    text = open(path, encoding="utf-8").read()
    if not text.startswith("---"):
        return {}
    try:
        return yaml.safe_load(text.split("---", 2)[1]) or {}
    except yaml.YAMLError as e:
        sys.exit(f"ready_units: invalid front matter in {path}; run validate_spec.py\n{e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec")
    ap.add_argument("--done", default="", help="comma-separated unit keys already merged")
    a = ap.parse_args()

    plan_path = os.path.join(a.spec, "plan.yml")
    if not os.path.exists(plan_path):
        sys.exit(f"ready_units: {plan_path} not found")
    try:
        plan = yaml.safe_load(open(plan_path, encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        sys.exit(f"ready_units: invalid {plan_path}; run validate_spec.py\n{e}")
    units = plan.get("units") or []

    reqs = {}
    for p in glob.glob(os.path.join(a.spec, "requirements", "REQ-*.md")):
        fm = front_matter(p)
        reqs[fm.get("id")] = fm
    questions = {}
    for p in glob.glob(os.path.join(a.spec, "questions", "Q-*.md")):
        fm = front_matter(p)
        questions[fm.get("id")] = fm

    done = {k.strip() for k in a.done.split(",") if k.strip()}
    parents = {u.get("parent") for u in units if u.get("parent")}

    def answered(qid):
        return (questions.get(qid) or {}).get("status") == "answered"

    for u in units:
        key = u.get("key")
        if u.get("status") != "planned" or key in done or key in parents:
            continue
        if not all(d in done for d in u.get("depends_on") or []):
            continue
        blockers = list(u.get("blocked_by") or [])
        for r in u.get("requirements") or []:
            blockers += (reqs.get(r) or {}).get("open_blockers") or []
        if all(answered(q) for q in blockers):
            print(key)


if __name__ == "__main__":
    main()
