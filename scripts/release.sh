#!/usr/bin/env bash
# Tag a release that target repositories can pin to.
#
# Usage: scripts/release.sh vX.Y.Z
#
# The workflows on the default branch call each other, and fetch the
# scripts and prompts, at "main". A tag must point at a commit where they
# use the tag instead, or a project pinned to the tag would still run
# whatever is on main. This script makes that commit on top of the current
# origin/main (it is not added to any branch), tags it, and pushes the tag.
# Create the GitHub release from the tag afterwards (gh release create).
set -euo pipefail

version="${1:-}"
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
  echo "usage: scripts/release.sh vX.Y.Z" >&2; exit 2; }

cd "$(git rev-parse --show-toplevel)"
[[ -z "$(git status --porcelain)" ]] || {
  echo "release: the working tree is not clean" >&2; exit 1; }
git fetch -q origin main --tags
if git rev-parse -q --verify "refs/tags/$version" >/dev/null; then
  echo "release: $version already exists" >&2; exit 1
fi

start="$(git symbolic-ref -q --short HEAD || git rev-parse HEAD)"
trap 'git checkout -q "$start"' EXIT
git checkout -q --detach origin/main

# Sub-workflow calls: ".../s2m-xxx.yml@main" -> "@vX.Y.Z".
# tools-ref defaults: "default: main" right after "tools-ref:" -> the tag.
for f in .github/workflows/s2m*.yml; do
  python3 - "$f" "$version" <<'EOF'
import re, sys
path, version = sys.argv[1], sys.argv[2]
s = open(path).read()
s = re.sub(r"(uses: \S+/\.github/workflows/s2m[\w-]*\.yml)@main\b", r"\1@" + version, s)
s = re.sub(r"(tools-ref:\n(?:[ \t]+\w[^\n]*\n)*?[ \t]+default: )main\b", r"\g<1>" + version, s)
open(path, "w").write(s)
EOF
done

if grep -n -E "s2m[a-z-]*\.yml@main|default: main" .github/workflows/s2m*.yml; then
  echo "release: some references to main were not rewritten (above)" >&2
  exit 1
fi

git commit -q -am "Release $version: pin workflows to $version"
git tag -a "$version" -m "spec-to-merge $version"
git push -q origin "$version"
echo "Tagged $version ($(git rev-parse --short HEAD)). Next: gh release create $version --generate-notes"
