#!/usr/bin/env python3
"""Fix question ID clashes in the middle of a merge.

Two units that run in parallel can each file a new question under the same
free number (both see Q-019 as the next one). Merging the default branch
into one of their PRs then stops with an add/add conflict on
<spec>/questions/Q-019.md.

Run this while that merge is in progress (MERGE_HEAD exists). For every
add/add conflict on a question file it:

  - keeps the default branch's file at the original path (it is merged
    already);
  - moves this branch's question to the next free number, rewriting its
    `id` and every mention of the old ID inside it;
  - rewrites the old ID in the other files only this branch changed;
  - stages the results.

Files that are still conflicted, or that both sides changed, may mention
the old ID with either meaning, so they are left alone and reported for the
implementer to check.

It prints one line per renumbered question, and one per file to check:
  renumbered <old id> <new id> <new path>
  check <path> <old id> <new id>

Usage: renumber_questions.py <spec-dir>
"""
import os
import re
import subprocess
import sys


def git(*args, check=True):
    return subprocess.run(["git", *args], check=check, capture_output=True, text=True).stdout


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    spec = sys.argv[1].rstrip("/")
    qdir = f"{spec}/questions"

    # Unmerged entries: "<mode> <sha> <stage>\t<path>". add/add means stages
    # 2 and 3 without a common ancestor (stage 1).
    stages = {}
    for line in git("ls-files", "-u").splitlines():
        meta, path = line.split("\t", 1)
        stages.setdefault(path, set()).add(meta.split()[2])
    clashes = sorted(p for p, s in stages.items()
                     if s == {"2", "3"} and re.fullmatch(rf"{re.escape(qdir)}/Q-\d+\.md", p))
    if not clashes:
        return

    def used_numbers():
        nums = set()
        for name in os.listdir(qdir):
            m = re.fullmatch(r"Q-(\d+)\.md", name)
            if m:
                nums.add(int(m.group(1)))
        return nums

    base = git("merge-base", "HEAD", "MERGE_HEAD").strip()
    changed_here = [p for p in git("diff", "--name-only", base, "HEAD").splitlines()
                    if os.path.isfile(p)]
    changed_there = set(git("diff", "--name-only", base, "MERGE_HEAD").splitlines())
    still_conflicted = set(stages) - set(clashes)
    width = max(3, *(len(re.search(r"Q-(\d+)", p).group(1)) for p in clashes))

    for path in clashes:
        old_id = os.path.basename(path)[:-3]
        ours = git("show", f":2:{path}")
        theirs = git("show", f":3:{path}")
        new_num = max(used_numbers() | {int(old_id[2:])}) + 1
        new_id = f"Q-{new_num:0{width}d}"
        new_path = f"{qdir}/{new_id}.md"
        pattern = re.compile(rf"\b{re.escape(old_id)}\b")

        with open(path, "w", encoding="utf-8") as f:
            f.write(theirs)
        with open(new_path, "w", encoding="utf-8") as f:
            f.write(pattern.sub(new_id, ours))
        git("add", path, new_path)

        print("renumbered", old_id, new_id, new_path)
        for other in changed_here:
            if other == path:
                continue
            text = open(other, encoding="utf-8", errors="surrogateescape").read()
            if not pattern.search(text):
                continue
            if other in still_conflicted or other in changed_there:
                print("check", other, old_id, new_id)
                continue
            with open(other, "w", encoding="utf-8", errors="surrogateescape") as f:
                f.write(pattern.sub(new_id, text))
            git("add", other)


if __name__ == "__main__":
    main()
