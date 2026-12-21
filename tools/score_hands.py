#!/usr/bin/env python
"""score_hands.py - a route's finished loadout with its hands swapped: the picked hands against two-handers, pistol
pairs and one-hander + shield, damage gain over no weapon (the model plan_gear uses). Checks whether the planner, which
picks the main hand before the off-hand, misses a pair that beats a two-hander (dual pistols, WPS builds).

  python tools/score_hands.py Apostate            (every route of the combo)
  python tools/score_hands.py Apostate 2 [top]    (route 2; top = candidates per hand, default 6)
"""
import itertools, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_argv, sys.argv = sys.argv, sys.argv[:1]
import combo_dossiers as cd  # noqa: E402
sys.argv = _argv

def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(2)
    combo = sys.argv[1]
    only = int(sys.argv[2]) if len(sys.argv) > 2 else None
    top = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    calls, orig = [], cd.plan_gear
    def spy(goal, GW, ids, skill_paths, pets, dual=0, free=None, stars=(), main=None, crafts=True):
        out = orig(goal, GW, ids, skill_paths, pets, dual, free, stars, main, crafts)
        if crafts: calls.append((GW, skill_paths, stars, main, out[0], pets, dual))
        return out
    cd.plan_gear = spy
    job = next(j for j in itertools.combinations(cd.MASTERY_IDS, 2) if cd.combo_name(*j).lower() == combo.lower())
    cd.build(*job)
    items = [it for it in cd.DATA["items"] if cd.GEAR_RAW.get(it["id"]) and (it["levelReq"] or 0) >= 90]
    kind = lambda it: cd.ITEM_KIND.get(it["cls"])
    for ri, (GW, skill_paths, stars, main, pick, pets, dual) in enumerate(calls):
        if only is not None and ri != only or pets: continue
        attacks, glob, wps_on = cd.build_profile(skill_paths, stars, main)
        base = cd.fx_add(glob, *[cd.fx_hand(cd.GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items()
                                 if sid not in ("mainhand", "offhand")])
        D0 = cd.build_damage(attacks, base)
        def dmg(mh, oh=None):
            att, fx = attacks, [cd.fx_hand(cd.GEAR_RAW[mh["id"]], None, "mainhand")]
            att = cd.item_attacks(att, cd.ITEMS[cd.GEAR_RAW[mh["id"]]], wps_on)
            if oh:
                fx.append(cd.fx_hand(cd.GEAR_RAW[oh["id"]], None, "offhand"))
                att = cd.item_attacks(att, cd.ITEMS[cd.GEAR_RAW[oh["id"]]], wps_on)
            return 100 * (cd.build_damage(att, cd.fx_add(base, *fx)) - D0) / D0 if D0 > 0 else 0
        ok = lambda it: GW is None or kind(it) in GW
        mains = [it for it in items if it["slot"] == "mainhand" and ok(it)]
        best = lambda xs, f: sorted(((f(x), x) for x in xs), key=lambda t: -t[0])[:top]
        mh, oh = pick.get("mainhand", (None,))[0], pick.get("offhand", (None,))[0]
        print(f"route {ri}: picked {mh and mh['name']} / {oh and oh['name']}: "
              f"{dmg(mh, oh) if mh else 0:.1f}%  (dual flags {dual:#x}, weapons {sorted(GW) if GW else 'any'})")
        two = best([x for x in mains if kind(x) in cd.TWO_KEYS], dmg)
        if two: print("  two-handers: " + ", ".join(f"{x['name']} {v:.1f}%" for v, x in two[:3]))
        if dual & 0x40:
            pis = [v for _, v in best([x for x in mains if kind(x) == "Ranged1h"], dmg)]
            pairs = sorted(((dmg(a, b), a, b) for a in pis for b in pis if a is not b), key=lambda t: -t[0])[:3]
            if pairs: print("  pistol pairs: " + ", ".join(f"{a['name']} + {b['name']} {v:.1f}%" for v, a, b in pairs))
        shields = [it for it in items if kind(it) == "Shield"]
        ones = [v for _, v in best([x for x in mains if kind(x) in cd.ONE_KEYS], dmg)]
        sh = sorted(((dmg(a, b), a, b) for a in ones[:3] for b in shields), key=lambda t: -t[0])[:2]
        if sh and (GW is None or "Shield" in GW):
            print("  one-hander + shield: " + ", ".join(f"{a['name']} + {b['name']} {v:.1f}%" for v, a, b in sh))

if __name__ == "__main__":
    main()
