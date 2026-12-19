#!/usr/bin/env python
"""check_hand_census.py - hand setups of the guide loadouts (DAT-32 / DAT-35).

Reads dossiers.js (plans[i].load) and counts each route loadout's hand setup: two-hander, one-hander + shield, + caster
off-hand, dual melee, dual pistols, or a one-hander alone. --ref <git rev> compares against dossiers.js at that revision
and lists every route whose setup or main / off-hand item changed.

  python tools/check_hand_census.py [--ref HEAD] [--list]
"""
import argparse, json, os, subprocess, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_argv, sys.argv = sys.argv, sys.argv[:1]
import combo_dossiers as cd  # noqa: E402
sys.argv = _argv

def parse(t):
    return json.loads(t[t.index("{"):t.rstrip().rstrip(";").rindex("}") + 1])

def setups(doss):
    out = {}
    for grp in ("combos", "single"):
        for D in doss.get(grp, {}).values():
            for r, R in zip((D["tc"] or {}).get("routes", []), D["plans"]):
                load = R.get("load") or {}
                mh, oh = cd.GEAR_IDS.get(load.get("mainhand"), {}), cd.GEAR_IDS.get(load.get("offhand"), {})
                mk, ok = cd.ITEM_KIND.get(mh.get("cls")), cd.ITEM_KIND.get(oh.get("cls"))
                kind = ("two-hander" if mk in cd.TWO_KEYS else "dual pistols" if mk == ok == "Ranged1h"
                        else "dual melee" if ok in cd.ONE_KEYS else "+ shield" if ok == "Shield"
                        else "+ caster off-hand" if ok == "Offhand" else "one-hander alone" if mk else "no weapon")
                out[(D["name"], r["name"])] = (kind, mh.get("name"), oh.get("name"))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", help="git revision of dossiers.js to compare against")
    ap.add_argument("--list", action="store_true", help="list every route's setup")
    a = ap.parse_args()
    now = setups(parse(open(os.path.join(cd.APP, "dossiers.js"), encoding="utf-8").read()))
    print("now: " + ", ".join(f"{k} {v}" for k, v in Counter(x[0] for x in now.values()).most_common()))
    if a.list:
        for k, v in sorted(now.items()): print(f"  {k[0]} | {k[1]}: {v[0]} ({v[1]} / {v[2]})")
    if a.ref:
        t = subprocess.run(["git", "show", f"{a.ref}:dossiers.js"], cwd=cd.APP, capture_output=True, text=True,
                           encoding="utf-8").stdout
        old = setups(parse(t))
        print(f"{a.ref}: " + ", ".join(f"{k} {v}" for k, v in Counter(x[0] for x in old.values()).most_common()))
        for k in sorted(set(now) | set(old)):
            if now.get(k) != old.get(k):
                o, n = old.get(k, ("-",) * 3), now.get(k, ("-",) * 3)
                print(f"  {k[0]} | {k[1]}: {o[0]} ({o[1]} / {o[2]}) -> {n[0]} ({n[1]} / {n[2]})")

if __name__ == "__main__":
    main()
