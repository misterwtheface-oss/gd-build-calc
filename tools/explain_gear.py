"""explain_gear.py - why a pair's guide routes picked their main hand (DAT-29 / DAT-31 damage model).

usage: python tools/explain_gear.py <class id a> <class id b> [--top N] [--items "Name" "Name" ...]
For each route: its attacks as the model sees them (use, % weapon damage, own flat damage, conversions), the picked
main hand, and the top main-hand candidates by score against the finished loadout less the main hand, as
(score, damage gain %, rarity, name, class). --items adds a damage-per-second breakdown per attack for named weapons.
"""
import os, sys, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combo_dossiers as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--items", nargs="*", default=[])
    o = ap.parse_args()
    calls, orig = [], C.plan_gear
    def spy(*a, **k):
        r = orig(*a, **k); calls.append((a, r)); return r
    C.plan_gear = spy
    C.build(o.a, o.b)
    rar = {i["name"]: i["rarity"] for i in C.DATA["items"]}
    for n, (a, r) in enumerate(calls):
        goal, GW, ids_, paths, pets, dual, free, stars, main = (list(a) + [None] * 9)[:9]
        if pets: print(f"== route {n}: pet route (ranks and build-wide stats only)"); continue
        att, glob, wps_on = C.build_profile(paths, stars or (), main)
        pick = r[0]
        print(f"== route {n} lanes {sorted(goal)} | attacks:",
              [(C.NODE.get(p, {}).get("name"), u, round(wdp, 2)) for u, wdp, f, p in att])
        base = C.fx_add(glob, *[C.fx_item(C.GEAR_RAW[it["id"]]) for sid, (it, _) in pick.items() if sid != "mainhand"])
        D0 = C.build_damage(att, base)
        full = C.build_damage(att, C.fx_add(base, C.fx_item(C.GEAR_RAW[pick["mainhand"][0]["id"]]))) if "mainhand" in pick else D0
        rows = []
        for i in C.DATA["items"]:
            lv = i["levelReq"] or 0
            if i["slot"] != "mainhand" or lv < 80 or lv > C.CHAR_LEVEL or not C.hands_ok(C.ITEM_KIND.get(i["cls"]), GW): continue
            p = C.GEAR_RAW.get(i["id"])
            if not p: continue
            g = 100 * (C.build_damage(C.item_attacks(att, C.ITEMS[p], wps_on), C.fx_add(base, C.fx_item(p))) - D0) / (full or 1)
            sc, _ = C.item_value(C.ITEMS[p], goal, paths, ids_, model=True)
            rows.append((round(g + sc, 1), round(g, 1), rar[i["name"]][:4], i["name"], i["cls"]))
        print("   picked:", pick.get("mainhand", [{}])[0].get("name"))
        for x in sorted(rows, reverse=True)[:o.top]: print("     ", x)
        for nm in o.items:
            xs = [i for i in C.DATA["items"] if i["name"] == nm and C.GEAR_RAW.get(i["id"])]
            if not xs: print("   (no item", nm, ")"); continue
            q = C.GEAR_RAW[max(xs, key=lambda i: i["levelReq"] or 0)["id"]]
            st = C.fx_add(base, C.fx_item(q))
            per = [(C.NODE.get(p, {}).get("name"), u, round(C.build_damage([(u, wdp, f, p)], st)))
                   for u, wdp, f, p in C.item_attacks(att, C.ITEMS[q], wps_on)]
            print(f"   {nm}: flat {C.fx_item(q)['flat']} | per attack DPS {per}")


if __name__ == "__main__":
    main()
