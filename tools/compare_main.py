#!/usr/bin/env python
"""compare_main.py - would a route deal more damage with another main attack? (DAT-30)

For every two-mastery route whose main attack is FROM (a default-attack replacer or pressed attack), plans the gear
twice with the guide's own planner: as the route stands, and with FROM's family swapped for TO plus the named
modifiers as the main attack (gear limited to the weapons the new family allows). Prints both damage figures
(build_damage on the finished loadout, the model plan_gear uses) and the gain.

  python tools/compare_main.py Cadence Forcewave "Tremor|Rending Force|Internal Trauma" [--only <combo>]
"""
import itertools, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_argv, sys.argv = sys.argv, sys.argv[:1]
import combo_dossiers as cd  # noqa: E402
sys.argv = _argv

def damage(skill_paths, stars, main, pick):
    attacks, glob, wps_on = cd.build_profile(skill_paths, stars, main)
    for sid, (it, _) in pick.items():
        r = cd.ITEMS.get(cd.GEAR_RAW[it["id"]]) or {}
        attacks = cd.item_attacks(attacks, r, wps_on)
    final = cd.fx_add(glob, *[cd.fx_hand(cd.GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items()])
    return cd.build_damage(attacks, final)

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 3:
        print(__doc__); sys.exit(2)
    frm, to, mods = args[0], args[1], set(args[2].split("|"))
    only = sys.argv[sys.argv.index("--only") + 1].lower() if "--only" in sys.argv else None
    calls, orig = [], cd.plan_gear
    def spy(goal, GW, ids, skill_paths, pets, dual=0, free=None, stars=(), main=None):
        out = orig(goal, GW, ids, skill_paths, pets, dual, free, stars, main)
        calls.append((goal, GW, ids, list(skill_paths), pets, dual, free, stars, main, out[0]))
        return out
    cd.plan_gear = spy
    rows = []
    for job in itertools.combinations(cd.MASTERY_IDS, 2):
        name = cd.combo_name(*job)
        if only and name.lower() != only: continue
        by = {s["name"]: s for c in job for s in cd.mastery_skills(c).values()}
        if frm not in by or to not in by: continue
        calls.clear()
        cd.build(*job)
        for goal, GW, ids, paths, pets, dual, free, stars, mn, pick in calls:
            if pets or not mn or (cd.skill_of(mn) or {}).get("name") != frm: continue
            fam = {mn} | {p for p in paths if (cd.skill_of(p) or {}).get("parent") == mn}
            new = [by[to]["path"]] + [by[m]["path"] for m in mods if m in by]
            paths2 = [p for p in paths if p not in fam] + [p for p in new if p not in paths]
            wk = None
            for p in new:
                k = cd.loadouts((cd.skill_of(p) or by.get(p, {})).get("weap") or set())
                if k: wk = k if wk is None else wk & k
            GW2 = wk if GW is None else (GW & wk if wk else GW)
            if GW2 is not None and not GW2:
                rows.append((name, goal, None, None, "no weapon fits both")); continue
            D1 = damage(paths, stars, mn, pick)
            pick2 = orig(goal, GW2, ids, paths2, pets, dual, free, stars, by[to]["path"])[0]
            D2 = damage(paths2, stars, by[to]["path"], pick2)
            mh = pick2.get("mainhand", ({"name": "-"},))[0]["name"]
            rows.append((name, goal, D1, D2, mh))
    for name, goal, D1, D2, mh in rows:
        lane = "/".join(sorted(goal)) if goal else "-"
        if D1 is None: print(f"{name:22s} {lane:28s} {mh}"); continue
        print(f"{name:22s} {lane:28s} {frm} {D1:9.0f}  {to} {D2:9.0f}  {100 * (D2 - D1) / D1:+6.1f}%  ({mh})")

if __name__ == "__main__":
    main()
