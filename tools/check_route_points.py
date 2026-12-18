#!/usr/bin/env python
"""check_route_points.py - every guide route spends the whole skill-point budget (DAT-26).

Reads dossiers.js (plans[i].split: per mastery the bar level and skill ranks point_split / Preview build buy) and
compares each route's total with combo_dossiers.SKILL_POINTS (level 100 on Ultimate, every quest point). Lists any
route under or over the budget. Exit 1 on any.

  python tools/check_route_points.py
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.argv = sys.argv[:1]
import combo_dossiers as cd  # noqa: E402

src = open(os.path.join(ROOT, "dossiers.js"), encoding="utf-8").read()
D = json.loads(src[src.index("{"):src.rindex("}") + 1])
bad = n = 0
for key, c in D["combos"].items():
    routes = (c.get("tc") or {}).get("routes") or []
    for i, p in enumerate(c.get("plans") or []):
        if not p or not p.get("split"): continue
        n += 1
        spent = sum(x["bar"] + x["skills"] for x in p["split"])
        if spent != cd.SKILL_POINTS:
            bad += 1
            name = routes[i]["name"] if i < len(routes) else f"route {i}"
            print(f"{c['name']} / {name}: {spent} of {cd.SKILL_POINTS}  "
                  + ", ".join(f"{x['t']} bar {x['bar']} + {x['skills']}" for x in p["split"]))
print(f"{n} routes, {bad} off the {cd.SKILL_POINTS}-point budget")
sys.exit(1 if bad else 0)
