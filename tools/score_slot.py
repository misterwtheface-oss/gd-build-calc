#!/usr/bin/env python
"""score_slot.py - why a guide route picked an item: candidates for one slot scored on the finished build (DAT-29 / DAT-35).

Plans one combo live, takes the Nth (0-based) gear plan it makes (its routes in order) and that finished loadout,
removes the slot's item and prints each candidate's damage gain (% more build damage, the model plan_gear uses), the
gain without its attack / cast speed, and item_value (lanes, RR, +skills, OA: the non-damage part of the score). Also prints the route's attacks and their animations.

  python tools/score_slot.py "Mage Hunter" 1 offhand "Hyrian's Bulwark|Arcanum Sigillis|Barrelsmith's Salvo"
  python tools/score_slot.py Sorcerer 1 mainhand "Mindwarp|Soulthief"
"""
import itertools, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_argv, sys.argv = sys.argv, sys.argv[:1]
import combo_dossiers as cd  # noqa: E402
sys.argv = _argv

def main():
    if len(sys.argv) < 5:
        print(__doc__); sys.exit(2)
    combo, ri, slot, names = sys.argv[1], int(sys.argv[2]), sys.argv[3], set(sys.argv[4].split("|"))
    calls, orig = [], cd.plan_gear
    def spy(goal, GW, ids, skill_paths, pets, dual=0, free=None, stars=(), main=None):
        out = orig(goal, GW, ids, skill_paths, pets, dual, free, stars, main)
        calls.append((goal, skill_paths, stars, main, out[0], pets))
        return out
    cd.plan_gear = spy
    job = next(j for j in itertools.combinations(cd.MASTERY_IDS, 2) if cd.combo_name(*j).lower() == combo.lower())
    cd.build(*job)
    goal, skill_paths, stars, main, pick, pets = calls[ri]
    attacks, glob, wps_on = cd.build_profile(skill_paths, stars, main)
    print("attacks:")
    for u, wdp, f, p in attacks:
        print(f"  {u} wdp {wdp:.2f} {p} anim {cd.anim_name(p)}")
    print("loadout:", ", ".join(f"{k} {v[0]['name']}" for k, v in pick.items()))
    base = cd.fx_add(glob, *[cd.fx_hand(cd.GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items() if sid != slot])
    st, _, _, _ = cd.hand_state(base)
    D0 = cd.build_damage(attacks, base)
    print(f"without {slot}: set {st}, +{base['aspd']:g}% attack / +{base['cspd']:g}% cast speed")
    for it in cd.DATA["items"]:
        if it["name"] not in names or not cd.GEAR_RAW.get(it["id"]) or (it["levelReq"] or 0) < 90: continue
        p = cd.GEAR_RAW[it["id"]]; r = cd.ITEMS[p]
        fx = cd.fx_hand(p, None, slot)
        att = cd.item_attacks(attacks, r, wps_on)
        D = cd.build_damage(att, cd.fx_add(base, fx))
        Dn = cd.build_damage(att, cd.fx_add(base, dict(fx, aspd=0, cspd=0)))
        sc, _ = cd.item_value(r, goal, skill_paths, job, model=True)
        print(f"  {it['name']:30s} lv{it['levelReq']:<3} gain {100 * (D - D0) / D0:7.1f}%   without its speed "
              f"{100 * (Dn - D0) / D0:7.1f}%   item_value {sc:5.1f}")

if __name__ == "__main__":
    main()
