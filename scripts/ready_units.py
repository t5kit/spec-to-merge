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


def load_spec(spec):
    """Return (plan, requirements, questions) from a spec directory."""
    plan_path = os.path.join(spec, "plan.yml")
    if not os.path.exists(plan_path):
        sys.exit(f"ready_units: {plan_path} not found")
    try:
        plan = yaml.safe_load(open(plan_path, encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        sys.exit(f"ready_units: invalid {plan_path}; run validate_spec.py\n{e}")
    reqs = {}
    for p in glob.glob(os.path.join(spec, "requirements", "REQ-*.md")):
        fm = front_matter(p)
        reqs[fm.get("id")] = fm
    questions = {}
    for p in glob.glob(os.path.join(spec, "questions", "Q-*.md")):
        fm = front_matter(p)
        questions[fm.get("id")] = fm
    return plan, reqs, questions


def open_blockers(unit, reqs, questions):
    """Questions that still hold a unit: its blocked_by and its requirements' open_blockers."""
    blockers = list(unit.get("blocked_by") or [])
    for r in unit.get("requirements") or []:
        blockers += (reqs.get(r) or {}).get("open_blockers") or []
    return [q for q in dict.fromkeys(blockers)
            if (questions.get(q) or {}).get("status") != "answered"]


def ready_units(spec, done):
    """Keys of units that are ready, in plan order."""
    plan, reqs, questions = load_spec(spec)
    units = plan.get("units") or []
    parents = {u.get("parent") for u in units if u.get("parent")}
    out = []
    for u in units:
        key = u.get("key")
        if u.get("status") != "planned" or key in done or key in parents:
            continue
        if not all(d in done for d in u.get("depends_on") or []):
            continue
        if not open_blockers(u, reqs, questions):
            out.append(key)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec")
    ap.add_argument("--done", default="", help="comma-separated unit keys already merged")
    a = ap.parse_args()
    done = {k.strip() for k in a.done.split(",") if k.strip()}
    for key in ready_units(a.spec, done):
        print(key)


if __name__ == "__main__":
    main()
