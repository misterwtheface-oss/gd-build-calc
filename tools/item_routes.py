#!/usr/bin/env python
"""item_routes.py - which guide routes equip an item, by slot and lane (DAT-38).

usage: python tools/item_routes.py "<item name>" [<dossiers.js>]   (defaults to ./dossiers.js; an older copy:
       git show HEAD:dossiers.js > old.js)
Prints the count of two-mastery routes carrying the item, then each route: combo, route number, damage types, slot.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

def load(path):
    s = open(path, encoding="utf-8").read()
    return json.loads(s[s.index("{"):s.rstrip().rstrip(";").rindex("}") + 1])

def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(2)
    name = sys.argv[1].lower()
    D = load(sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "dossiers.js"))
    d = load(os.path.join(ROOT, "data.js"))
    ids = {i["id"] for i in d["items"] if i["name"].lower() == name}
    rows, total = [], 0
    for key, dz in D["combos"].items():
        for i, p in enumerate(dz.get("plans") or []):
            total += 1
            for sid, iid in (p.get("load") or {}).items():
                if iid in ids: rows.append((dz["name"], f"route {i + 1}", "/".join(p.get("types") or []), sid))
    print(f"{sys.argv[1]}: {len(rows)} of {total} routes")
    for r in rows: print("  " + " | ".join(r))

if __name__ == "__main__":
    main()
