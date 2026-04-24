#!/usr/bin/env bash
# Active skill: fetch weather from wttr.in.
# Reads JSON args from stdin, expects { "city": "..." }.
set -euo pipefail

args="$(cat)"
city="$(printf '%s' "$args" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("city","").strip())')"

if [[ -z "$city" ]]; then
  echo "ERROR: missing 'city' arg" >&2
  exit 1
fi

curl --silent --fail --max-time 15 "https://wttr.in/${city// /+}?format=3"
