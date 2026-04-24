#!/usr/bin/env bash
# Active skill: list this user's commits across one repo since a date.
# Reads JSON args from stdin: { "since": "yesterday", "path": "." }
set -euo pipefail

args="$(cat)"
since="$(printf '%s' "$args" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("since") or "yesterday")')"
path="$(printf '%s' "$args" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("path") or ".")')"

if ! git -C "$path" rev-parse --git-dir >/dev/null 2>&1; then
  echo "ERROR: not a git repository: $path" >&2
  exit 1
fi

author="$(git -C "$path" config user.email)"
echo "=== commits by $author in $path since '$since' ==="
git -C "$path" log --since="$since" --author="$author" --oneline --no-merges || true

echo
echo "=== current branch & status ==="
git -C "$path" status --short --branch | head -20

echo
echo "=== files changed since '$since' ==="
git -C "$path" log --since="$since" --author="$author" --name-only --pretty=format: \
  | sort -u | grep -v '^$' | head -30 || true
