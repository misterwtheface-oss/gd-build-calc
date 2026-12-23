"""Compare the app's skill tooltips (tools/tip_dump.py) with in-game transcriptions.

python tools/tip_compare.py <app_tips.json> <game_dir> [--out report.md]
<game_dir> holds game_<Mastery>.json: [{index, file, skill, lines: [...], colors: {...}}], one per screenshot of a
rank-1 tooltip ('Next Level : 1', level-2 character, no gear). Lines are matched as normalised text; the report lists,
per skill, the game lines the app lacks and the app lines the game does not show.
"""
import argparse, glob, json, os, re

APP_META = re.compile(r"^(Rank \d+ / \d+|.* · (Active|Passive|Modifier|Transmuter|Toggle|Summon|Buff|Proc|Attack|Aura|"
                      r"Skill|Exclusive).*)")
GAME_SKIP = re.compile(r"^(Next Level ?: ?\d+|Requires \d+ additional points? in .*|Current Level ?: ?\d+)$", re.I)


def norm(s):
    s = s.replace("—", "-").replace("–", "-").replace("’", "'").replace(" ", " ")
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s.lower()


def is_desc(s):
    return len(s) > 90 or s.count(" ") > 14


NUM = re.compile(r"-?\d+(?:\.\d+)?")


def shape(s):
    """A line with its numbers blanked: lines of the same shape differ only in values."""
    return NUM.sub("#", norm(s))


def kind(s):
    """The damage / stat words after the numbers ('fire damage', 'burn damage over # seconds')."""
    return re.sub(r"^[^a-z]*", "", shape(s))


def ratios(g, a):
    """Per-number ratio game / app; an Elemental flat value prints per element in game (the app's total / 3)."""
    gv, av = [float(x) for x in NUM.findall(g)], [float(x) for x in NUM.findall(a)]
    if len(gv) != len(av): return None
    if re.search(r"\belemental damage$", norm(a)): av = [x / 3 for x in av]
    return [round(x / y, 2) for x, y in zip(gv, av) if y and not re.match(r"^\d+(\.\d+)? seconds?$", str(x))]


def diff(g, n):
    gl = [x for x in g["lines"] if not GAME_SKIP.match(x.strip())]
    al = [x for x in n["lines"][1:] if not APP_META.match(x)]
    gset, aset = {norm(x) for x in gl}, {norm(x) for x in al}
    same_desc = lambda x, ys: is_desc(x) and any(norm(x)[:60] == norm(y)[:60] for y in ys)
    g_only = [x for x in gl if norm(x) not in aset and not same_desc(x, al)]
    a_only = [x for x in al if norm(x) not in gset and not same_desc(x, gl)]
    pairs = []
    for x in list(g_only):          # a game line and an app line of the same shape differ in values only
        y = next((y for y in a_only if shape(y) == shape(x)), None)
        if y is not None:
            pairs.append((x, y)); g_only.remove(x); a_only.remove(y)
    for x in list(g_only):          # same words, only a leading '+' apart (a modifier's signed basics)
        y = next((y for y in a_only if norm(y).lstrip("+") == norm(x).lstrip("+")), None)
        if y is not None:
            pairs.append((x, y)); g_only.remove(x); a_only.remove(y)
    return g_only, a_only, pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("app")
    ap.add_argument("game_dir")
    ap.add_argument("--out")
    a = ap.parse_args()
    app = json.load(open(a.app, encoding="utf-8"))
    rows = []                                   # (mastery, game entry, app node or None, g_only, a_only, pairs)
    for f in sorted(glob.glob(os.path.join(a.game_dir, "game_*.json"))):
        m = re.search(r"game_(\w+)\.json$", f).group(1)
        nodes = {norm(n["name"]): n for n in app.get(m, [])}
        for g in json.load(open(f, encoding="utf-8")):
            if not g.get("skill"): continue
            n = nodes.get(norm(g["skill"]))
            rows.append((m, g, n) + (diff(g, n) if n else ([], [], [])))
    # the character's own bonuses (attributes at level 2, no gear) scale each damage kind by one factor in game
    from collections import Counter
    per_kind = {}
    for *_, pairs in rows:
        for x, y in pairs:
            r = [v for v in (ratios(x, y) or []) if v != 1.0]
            if r: per_kind.setdefault(kind(y), Counter()).update(r)
    factor = {k: c.most_common(1)[0][0] for k, c in per_kind.items() if c.most_common(1)[0][1] >= 2}
    ok = lambda x, y: (ratios(x, y) is not None and all(v == 1.0 or abs(v - factor.get(kind(y), -9)) <= 0.04
                                                        for v in ratios(x, y)))
    out, clean, scaled = [], 0, 0
    cur = None
    for m, g, n, g_only, a_only, pairs in rows:
        if m != cur: out.append(f"\n## {m}"); cur = m
        if not n:
            out.append(f"- **{g['skill']}** (shot {g['index']}): not in the app"); continue
        sign = [(x, y) for x, y in pairs if shape(x) != shape(y)]
        vals = [(x, y) for x, y in pairs if shape(x) == shape(y) and not ok(x, y)]
        scaled += sum(1 for x, y in pairs if shape(x) == shape(y) and ok(x, y))
        if not (g_only or a_only or sign or vals):
            clean += 1; continue
        out.append(f"- **{g['skill']}** (shot {g['index']})")
        for x in g_only: out.append(f"  - game only: {x}")
        for x in a_only: out.append(f"  - app only: {x}")
        for x, y in sign: out.append(f"  - sign: game `{x}` / app `{y}`")
        for x, y in vals: out.append(f"  - value: game `{x}` / app `{y}`")
    fac = "\n".join(f"- {k}: x{v}" for k, v in sorted(factor.items()))
    head = (f"# Tooltip review: app vs game (rank 1)\n\n{len(rows)} game tooltips; {clean} match once the character's "
            f"own bonuses are factored out ({scaled} lines differ only by those). Factors read off the pairs (game / "
            f"app; flat Elemental shown per element in game):\n{fac}\n")
    txt = head + "\n".join(out) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt)
        print(head)
    else:
        print(txt)


if __name__ == "__main__":
    main()
