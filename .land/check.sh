#!/bin/sh
# offline: probe.py parses and monitors.json is valid, each monitor with id, name, url and expect
set -e
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import ast, json
ast.parse(open("probe.py").read())
ms = json.load(open("monitors.json"))
for m in ms:
    assert {"id", "name", "url", "expect"} <= m.keys(), m
assert len({m["id"] for m in ms}) == len(ms), "duplicate ids"
print(len(ms), "monitors ok")
PY
