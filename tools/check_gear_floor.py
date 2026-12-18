#!/usr/bin/env python
"""check_gear_floor.py - guide loadouts below max level (DAT-18 / DAT-23).

Reads dossiers.js (plans[i].load) and counts every loadout item under its slot's level floor (combo_dossiers.LEVEL_FLOOR:
94, relics 90), split into the ones kept on purpose (no higher copy exists and it modifies one of the build's skills) and
fallbacks (no max-level piece fit the attribute points), by slot. --list prints each fallback. Exit 1 when the fallback
count exceeds --max (default: no limit).

  python tools/check_gear_floor.py [--list] [--max N]
  python tools/check_gear_floor.py --only Apostate --list   # one combo / mastery, planned live (no dossiers.js rebuild)
"""
import argparse, itertools, json, os, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_argv, sys.argv = sys.argv, sys.argv[:1]
import combo_dossiers as cd  # noqa: E402
sys.argv = _argv

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--max", type=int)
    ap.add_argument("--only", help="plan one combo / single mastery live instead of reading dossiers.js")
    a = ap.parse_args()
    if a.only:
        jobs = [j for j in [(x, y) for x, y in itertools.combinations(cd.MASTERY_IDS, 2)] + [(x,) for x in cd.MASTERY_IDS]
                if (cd.combo_name(*j) if len(j) == 2 else cd.mname(j[0])).lower() == a.only.lower()]
        doss = {"live": {str(j): cd.build(*j) for j in jobs}}
    else:
        t = open(os.path.join(cd.APP, "dossiers.js"), encoding="utf-8").read()
        doss = json.loads(t[t.index("{"):t.rstrip().rstrip(";").rindex("}") + 1])
    items = {i["id"]: i for i in cd.DATA["items"]}
    total = kept = 0
    fall, empty = Counter(), Counter()
    slots = [s["id"] for s in cd.DATA["slots"]]
    trees = {c: cd.mastery_skills(c) for c in cd.MASTERY_IDS}
    for grp in [g for g in ("combos", "single", "live") if g in doss]:
        for D in doss[grp].values():
            by = {s["name"]: s for c in D["ids"] for s in trees[c].values()}
            for r, R in zip(D["tc"]["routes"], D["plans"]):
                recs = {q for n in R["skills"] + (R.get("extra") or []) if n in by for q, _ in cd.chain(by[n]["path"])}
                load = R.get("load") or {}
                two = cd.ITEM_KIND.get(items.get(load.get("mainhand"), {}).get("cls")) in cd.TWO_KEYS
                for s in slots:
                    if s not in load and not (s == "offhand" and two):
                        empty[s] += 1
                for sid, iid in load.items():
                    it = items.get(iid)
                    if not it: continue
                    total += 1
                    f = cd.LEVEL_FLOOR.get(it["slot"], 94)
                    if (it["levelReq"] or 0) >= f: continue
                    if cd.NAME_TOP.get(it["name"], 0) < f and cd.modifies_skill(cd.GEAR_RAW.get(iid), recs):
                        kept += 1; continue
                    fall[sid] += 1
                    if a.list:
                        print(f"{D['name']} | {r['name']} | {sid}: {it['name']} ({it['levelReq']})")
    n = sum(fall.values())
    print(f"{total} loadout items; {kept} below the floor kept on purpose (no higher copy, modifies a build skill); {n} fallbacks"
          + (": " + ", ".join(f"{k} {v}" for k, v in fall.most_common()) if n else "")
          + (f"; empty slots: " + ", ".join(f"{k} {v}" for k, v in empty.most_common()) if empty else ""))
    if a.max is not None and n > a.max:
        sys.exit(1)

if __name__ == "__main__":
    main()
