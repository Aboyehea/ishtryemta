#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Copies search-aliases.json into worker/ishtryemta-live.js.

The site gets the alias groups inlined by build.py; the worker is a single
file deployed as-is, so the same JSON is written into it between the
SEARCH ALIASES markers. Run this after editing search-aliases.json, then
`node --check worker/ishtryemta-live.js`.

    python3 sync_search_aliases.py          # write
    python3 sync_search_aliases.py --check  # verify only, exit 1 if stale
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ALIASES = os.path.join(HERE, "search-aliases.json")
WORKER = os.path.join(HERE, "worker", "ishtryemta-live.js")
BEGIN = "// ===== SEARCH ALIASES"
END = "// ===== END SEARCH ALIASES ====="


def main():
    check_only = "--check" in sys.argv[1:]
    with open(ALIASES, encoding="utf-8") as f:
        groups = json.load(f).get("groups", [])
    literal = json.dumps(groups, ensure_ascii=False, separators=(",", ":"))
    block = (BEGIN + " — generated from search-aliases.json by "
             "sync_search_aliases.py. Do not edit by hand. =====\n"
             "const SEARCH_GROUPS = " + literal + ";\n" + END)

    with open(WORKER, encoding="utf-8") as f:
        src = f.read()
    i = src.find(BEGIN)
    j = src.find(END)
    if i < 0 or j < 0 or j < i:
        print("ERROR: alias markers not found in worker/ishtryemta-live.js")
        return 1
    j += len(END)
    current = src[i:j]
    if current == block:
        print(f"worker aliases already current ({len(groups)} groups)")
        return 0
    if check_only:
        print("STALE: worker aliases differ from search-aliases.json")
        return 1
    with open(WORKER, "w", encoding="utf-8") as f:
        f.write(src[:i] + block + src[j:])
    print(f"worker aliases updated ({len(groups)} groups, {len(block)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
