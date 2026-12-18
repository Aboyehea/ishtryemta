#!/usr/bin/env python3
"""Give every partner their own private link to the partner-facing page.

Run:  python3 partner_keys.py

For each partner in partners.json that has no key_sha256, this makes a random
key, stores only its SHA-256 hash in partners.json, and prints the private
link ONCE. The key itself is never written to the repo, so a lost link is
replaced by deleting that partner's key_sha256 and running this again.
"""
import hashlib
import io
import json
import os
import secrets

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "partners.json")
SITE = "https://ishtryemta.com/partner.html?k="

with io.open(PATH, encoding="utf-8") as f:
    data = json.load(f)

made = 0
for p in data.get("partners") or []:
    if p.get("key_sha256"):
        continue
    key = secrets.token_hex(12)
    p["key_sha256"] = hashlib.sha256(key.encode()).hexdigest()
    made += 1
    print("%-14s %s" % (p.get("slug") or "?", SITE + key))

if made:
    with io.open(PATH, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print("\n%d key(s) created. Run python3 build.py and commit partners.json." % made)
else:
    print("Every partner already has a key. Delete a partner's key_sha256 to replace theirs.")
