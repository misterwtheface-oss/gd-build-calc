#!/usr/bin/env python
"""check_route_weapons.py - every guide route's skills against the weapons its gear loadout equips (UX-11).

Reads dossiers.js (plans[i].load) and the trees' weapon needs (combo_dossiers.mastery_skills: record weapon flags and
hand-state mask) and applies the app's skillQualifies() rule (Skill::IsQualifyingWeapons: no listed type, or either
hand holds one; Skill::QualifyingHandState: the dual / hand-state mask). Lists any route skill the loadout switches
off (route skills and the suggested fill), any route running two main attacks or weapon pool skills
beside a main attack that is not a default-attack replacer, and any route whose guide reports a weapon clash between its own skills, and (DAT-19) any route whose text names a
were-form (Wereraven, Werewolf) beside a default-attack replacer or weapon pool skill. Exit 1 on any.

  python tools/check_route_weapons.py
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.argv = sys.argv[:1]
import combo_dossiers as cd  # noqa: E402

WF = {"WeaponMelee_Sword": "Sword", "WeaponMelee_Axe": "Axe", "WeaponMelee_Mace": "Mace", "WeaponMelee_Dagger": "Dagger",
      "WeaponMelee_Scepter": "Scepter", "WeaponHunting_Ranged1h": "Ranged1h", "WeaponHunting_Ranged2h": "Ranged2h",
      "WeaponMelee_Sword2h": "Sword2h", "WeaponMelee_Axe2h": "Axe2h", "WeaponMelee_Mace2h": "Mace2h",
      "WeaponMelee_Spear2h": "Spear2h", "WeaponArmor_Shield": "Shield", "WeaponArmor_Offhand": "Offhand"}
MELEE1H = {"WeaponMelee_Sword", "WeaponMelee_Axe", "WeaponMelee_Mace", "WeaponMelee_Dagger", "WeaponMelee_Scepter"}
PISTOL, RIFLE = "WeaponHunting_Ranged1h", "WeaponHunting_Ranged2h"

def qualifies(s, mh, oh):
    """Same rule as app.js skillQualifies()."""
    if s["weap"] and not ({WF.get(mh), WF.get(oh)} & s["weap"]):
        return False
    h = s["hands"]
    if not h:
        return True
    dm, dr = mh in MELEE1H and oh in MELEE1H, mh == oh == PISTOL
    r2, any_r = mh == RIFLE, (mh == oh == PISTOL) or mh in (PISTOL, RIFLE)
    if h & 0xc4 == 0xc4: return any_r
    if h & 0x44 == 0x44: return dr or r2
    if h & 0x41 == 0x41: return dm or dr
    if h & 0x22 == 0x22: return oh == "WeaponArmor_Shield" and mh not in (PISTOL, RIFLE)
    return (dm if h & 1 else True) and (dr if h & 0x40 else True)

def is_spam(s, names, by):
    """A press-constantly attack with its taken modifiers' cooldown (combo_dossiers.one_each), not a modifier."""
    taken = {by[n]["path"] for n in names if n in by}
    if s["parent"] in taken: return False
    kids = sum(cd.top(cd.rec(k).get("skillCooldownTime")) for k in s["children"] if k in taken)
    return s["role"] == "default attack" or (s["role"] == "attack" and cd.is_main(max(0, (s["cd"] or 0) + kids), s["dur"]))

def main():
    t = open(os.path.join(cd.APP, "dossiers.js"), encoding="utf-8").read()
    doss = json.loads(t[t.index("{"):t.rstrip().rstrip(";").rindex("}") + 1])
    items = {i["id"]: i for i in cd.DATA["items"]}
    trees = {c: cd.mastery_skills(c) for c in cd.MASTERY_IDS}
    bad = 0
    for grp in ("combos", "single"):
        for D in doss[grp].values():
            by = {s["name"]: s for c in D["ids"] for s in trees[c].values()}
            for r, R in zip((D["tc"] or {}).get("routes", []), D["plans"]):
                mh = items.get(R["load"].get("mainhand"), {}).get("cls")
                oh = items.get(R["load"].get("offhand"), {}).get("cls")
                names = list(dict.fromkeys(R["skills"] + R.get("extra", [])))   # what Preview build loads: route + fill
                off = [n for n in names if n in by and not qualifies(by[n], mh, oh)]
                spam = [n for n in names if n in by and is_spam(by[n], names, by)]
                wps = [n for n in names if n in by and by[n]["role"] == "WPS"]
                no_wps = [n for n in spam if by[n]["role"] == "attack"] and wps   # WPS fire only from the default attack
                clash = any(s["k"] == "gear" and "Weapon clash" in s["say"] for s in R["guide"]["secs"])
                form = cd.route_plan({c: trees[c] for c in D["ids"]}, D["ids"], r)["_alts"]["form"]
                if off or clash or form or len(spam) > 1 or no_wps:
                    bad += 1
                    print(f"{D['name']} | {r['name']} | {mh} / {oh} | switched off: {', '.join(off) or '-'}"
                          + (f" | {len(spam)} main attacks: {', '.join(spam)}" if len(spam) > 1 else "")
                          + (f" | from the fill: {', '.join(n for n in off + spam + wps if n not in R['skills'])}"
                             if any(n not in R["skills"] for n in off + spam + wps) else "")
                          + (f" | weapon pool skills beside {', '.join(spam)}: {', '.join(wps)}" if no_wps else "")
                          + (" | weapon clash in the route" if clash else "")
                          + (f" | were-form beside weapon attacks, dropped: {', '.join(form)}" if form else ""))
    print(f"{bad} route(s) with weapon problems")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
