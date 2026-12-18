"""compare_gear_picks.py - every guide route's weapon picks in two dossiers.js files (DAT-29 / DAT-31).

usage: python tools/compare_gear_picks.py <before dossiers.js> [<after dossiers.js>]   (after defaults to ./dossiers.js;
       a saved copy: git show HEAD~1:dossiers.js > old.js)
Prints the number of routes whose main hand / off-hand changed, weapon rarity counts, one-hander vs two-hander counts
with the mean attacks per second, then each changed pick.
"""
import json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combo_dossiers as C

ITEMS = {i["id"]: i for i in C.DATA["items"]}


def load(p):
    s = open(p, encoding="utf8").read(); d = json.loads(s[s.find("{"):s.rfind("}") + 1])
    return {(D["name"], n): pl.get("load") or {} for D in d["combos"].values() for n, pl in enumerate(D.get("plans") or [])}


def main(a, b):
    B, A = load(a), load(b)
    cnt, rows = collections.Counter(), []
    rar = {"before": collections.Counter(), "after": collections.Counter()}
    hands = {"before": collections.Counter(), "after": collections.Counter()}
    aps = {"before": [], "after": []}
    for k in A:
        for side, L in (("before", B.get(k, {})), ("after", A[k])):
            for sl in ("mainhand", "offhand"):
                it = ITEMS.get(L.get(sl))
                if it: rar[side][it["rarity"]] += 1
            it = ITEMS.get(L.get("mainhand"))
            if it:
                hands[side]["2h" if "2h" in it["cls"] else "1h"] += 1
                v = C.weapon_aps(C.ITEMS[C.GEAR_RAW[it["id"]]])
                if v: aps[side].append(v)
        for sl in ("mainhand", "offhand"):
            b_, a_ = ITEMS.get(B.get(k, {}).get(sl)), ITEMS.get(A[k].get(sl))
            if (b_ or {}).get("name") != (a_ or {}).get("name"):
                cnt[sl] += 1
                rows.append((k[0], sl, b_ and f'{b_["name"]} ({b_["rarity"]} {b_["levelReq"]})',
                             a_ and f'{a_["name"]} ({a_["rarity"]} {a_["levelReq"]})'))
    print("routes", len(A), "| weapon changes", dict(cnt))
    for side in ("before", "after"):
        m = sum(aps[side]) / len(aps[side]) if aps[side] else 0
        print(f"{side}: rarity {dict(rar[side])} | main hands {dict(hands[side])} | mean attacks per second {m:.3f}")
    for r in rows: print(" | ".join(str(x) for x in r))


if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "dossiers.js")
