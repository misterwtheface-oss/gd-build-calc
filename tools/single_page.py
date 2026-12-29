"""Single-mastery page (DAT-49, DAT-50; layout docs/SINGLE_PAGE_SPEC.md, D-047, D-053).

Builds the deterministic sections of each mastery's page from the unit packets (docs/units/<mastery>/<unit>.json)
and merges the hand-written prose (docs/single/<mastery>.prose.json) into it:
  1 Lane presence (facts)  2 Overview (prose)  3 Skill categories (facts)  4 Mastery combo briefs (prose + facts table)
  5 Devotions, 6 Gear (placeholders)
Writes docs/single/<mastery>.md and the app's copy singles.js (window.GD_SINGLES, read by app.js dossierHTML).

usage:
  python tools/single_page.py build [--only <Mastery>]   # every page (or one) -> md + singles.js
  python tools/single_page.py brief <Mastery>            # session input: page facts + every unit write-up (JSON)
  python tools/single_page.py check [--only <Mastery>]   # prose missing / stale / over length; exit 1 on stale or long
"""
import argparse, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import combo_dossiers as C   # one copy of the lane map, mastery ids and record weapon flags

APP = C.APP
UNITS = os.path.join(APP, "docs", "units")
OUT = os.path.join(APP, "docs", "single")
LANES = C.LANES
ELEMENTAL = ["Fire", "Cold", "Lightning"]
MAIN_CD = C.MAIN_CD
# prose length caps (characters), checked by `check` (D-053 (6))
CAPS = {"primaries": 700, "packages": 700, "lends": 500, "combo": 450}
PROSE_KEYS = ("primaries", "packages", "lends")


def jload(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def type_lanes(t):
    """A packet type name (hit or DoT) -> the lane(s) it belongs to; Elemental is Fire, Cold and Lightning."""
    if t == "Elemental": return list(ELEMENTAL)
    if t == "Acid": return ["Acid/Poison"]
    return [C.LANE[t]] if t in C.LANE else []


def side_lanes(side):
    """identity side {hits: 'Weapon + Fire + Retaliation', dots: [...]} -> (lanes, weapon, retaliation)."""
    if not side: return set(), False, False
    parts = [p.strip() for p in (side.get("hits") or "").split("+") if p.strip()]
    lanes = {l for p in parts if p not in ("Weapon", "Retaliation") for l in type_lanes(p)}
    lanes |= {l for d in side.get("dots") or [] for l in type_lanes(d)}
    return lanes, "Weapon" in parts, "Retaliation" in parts


def ordered(ls):
    return [l for l in LANES if l in ls]


def ident(lanes, weapon=False, retal=False):
    """Lane set as the page names it: Weapon first, then lanes in the fixed order, Retaliation last."""
    xs = (["Weapon"] if weapon else []) + ordered(lanes) + (["Retaliation"] if retal else [])
    return " + ".join(xs) if xs else "-"


# ------------------------------------------------------------------ weapon needs (record flags, combo_dossiers)
FAM = {"Sword": "m1", "Axe": "m1", "Mace": "m1", "Dagger": "m1", "Scepter": "m1", "Ranged1h": "r1", "Ranged2h": "r2",
       "Sword2h": "m2", "Axe2h": "m2", "Mace2h": "m2", "Spear2h": "m2", "Shield": "sh", "Offhand": "oh"}
NEED_WORDS = [  # family set -> label (first match wins)
    ({"m1", "m2"}, "melee weapon"), ({"m2", "r2"}, "two-handed weapon"), ({"m2", "sh"}, "two-handed melee or shield"),
    ({"m2", "r2", "sh"}, "two-handed weapon or shield"), ({"r1", "r2"}, "ranged weapon"), ({"m1"}, "one-handed melee"),
    ({"m2"}, "two-handed melee"), ({"sh"}, "shield"), ({"oh"}, "caster off-hand"), ({"r2"}, "two-handed ranged")]
HAND_WORDS = {0x1: "dual wield (melee)", 0x41: "dual wield", 0x40: "dual pistols", 0x44: "dual pistols or two-handed ranged",
              0xc4: "ranged weapon", 0x22: "shield", 0x34: "shield"}


def need_label(weap, hands):
    if hands:
        return HAND_WORDS.get(hands, "dual wield" if hands & 0x41 else "special hand setup")
    fams = {FAM[w] for w in weap if w in FAM}
    for fs, word in NEED_WORDS:
        if fams == fs: return word
    return " or ".join(sorted(fams))


# ------------------------------------------------------------------ units
def load_units(cid):
    """Every unit packet of one mastery, with its write-up, category and lane sets."""
    name = C.mname(cid)
    folder = os.path.join(UNITS, name.lower())
    ms = {s["name"]: s for s in C.mastery_skills(cid).values()}
    units = []
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".json") or fn.endswith((".brief.json", ".writeup.json")) or fn == "drafts.json":
            continue
        P = jload(os.path.join(folder, fn))
        wp = os.path.join(folder, fn[:-5] + ".writeup.json")
        units.append(unit_model(P, jload(wp) if os.path.exists(wp) else None, ms))
    return units


def unit_model(P, W, ms):
    I, b = P.get("identity") or {}, P["nodes"][0]
    sides = I.get("sides") or {}
    base_l, base_w, base_r = side_lanes(sides.get("base"))
    full_l, full_w, full_r = side_lanes(sides.get("withSupports"))
    # which supporting node adds a lane the base lacks (shown as "Lightning with Intensify")
    added = {}
    for n in P["nodes"][1:]:
        d = n.get("laneDelta") or {}
        for t in (d.get("adds") or []) + (d.get("alsoDeals") or []):
            for l in type_lanes(t):
                if l not in base_l: added.setdefault(l, []).append(n["name"])
    # supporting nodes that add a type the base lacks: the second lane line leads with them
    bs = sides.get("base") or {}
    base_types = {p.strip() for p in (bs.get("hits") or "").split("+")} | set(bs.get("dots") or [])
    # (a node whose added type is new; else one dealing in the lane of a new type: Laceration's Physical is the
    # Internal Trauma Blade Arc gains)
    fs = sides.get("withSupports") or {}
    new = ({p.strip() for p in (fs.get("hits") or "").split("+")} | set(fs.get("dots") or [])) - base_types
    new_l = {l for t in new for l in type_lanes(t)}
    nd = lambda n: ((n.get("laneDelta") or {}).get("adds") or []) + ((n.get("laneDelta") or {}).get("alsoDeals") or [])
    mods = [n for n in P["nodes"][1:] if n.get("role") != "transmuter"]
    changers = [n["name"] for n in mods if any(t not in base_types for t in nd(n))] \
        or [n["name"] for n in mods if new_l & {l for t in nd(n) for l in type_lanes(t)}]
    trans = []
    for tn, side in (I.get("withTransmuter") or {}).items():
        l, w, r = side_lanes(side)
        trans.append(dict(n=tn, lanes=l, weapon=w, retal=r, name=(side or {}).get("name") or ident(l, w, r),
                          swap=(I.get("transmuterSwap") or {}).get(tn)))
    # ownership comes from the packet (identity.owners, unit_packets.owners_of, D-055): lane -> the nodes that give it;
    # an effect the base does not give itself is shown "with <node>" (it reaches the skill only while that node is
    # taken: Field Command boosts all damage with Squad Tactics, War Cry lowers every resistance with Terrify)
    O = I.get("owners") or {}
    OB, OL = O.get("boosts") or {}, O.get("lowers") or {}
    via = lambda v: [] if b["name"] in v else list(v)
    SPECIAL = ("All", "All (pets)", "Retaliation")
    bl = set(OB)
    boost_by = {l: via(v) for l, v in OB.items() if l not in SPECIAL and via(v)}
    rr = {l for l in OL if l != "All"}
    rr_all, rr_all_by = "All" in OL, via(OL.get("All") or [])
    rr_by = {l: via(v) for l, v in OL.items() if l != "All" and via(v)}
    # each flat / debuff cut with its value, for the cut-competition notes (rr_compete)
    rr_list = []
    for n in P["nodes"]:
        for x in (n.get("rr") or []) + ((n.get("laneDelta") or {}).get("rr") or []):
            if isinstance(x, dict):
                rr_list.append(dict(t=x.get("type"), kind=x.get("kind"), v=x.get("value"), node=n["name"], base=n is b))
    owners = {"all": OB.get("All") or [], "pets": OB.get("All (pets)") or [], "retal": OB.get("Retaliation") or []}
    own_by = lambda k: via(owners[k])
    pet = str(I.get("dealtBy", "")).startswith("pet")
    split = str(I.get("dealtBy", "")).startswith("split")   # Reap Spirit: the cast hit is yours, the spirits are pets
    rec = C.SK.get("records/skills/" + b["record"], {})
    # needs: the record weapon / hand flags of the base and every node of the unit
    needs = []
    for n in P["nodes"]:
        s = ms.get(n["name"])
        if s and (s["weap"] or s.get("hands")):
            needs.append(dict(label=need_label(s["weap"], s.get("hands")), n=n["name"], base=n is b))
    # a transmuter that moves the cooldown across the main-attack line (D-042 (3)); a modifier's cooldown cut does not
    # change what the skill is (user 2026-12-29: Shadow Strike with Nidalla's Justifiable Ends stays a cooldown)
    cross = []
    for n in P["nodes"][1:]:
        if n.get("role") != "transmuter": continue
        cd = (n.get("laneDelta") or {}).get("cooldown")
        if cd and cd.get("crosses"):
            cross.append(dict(n=n["name"], before=cd["before"], after=cd["after"], toMain=cd["after"] <= MAIN_CD))
    full = sides.get("withSupports") or sides.get("base") or {}
    u = dict(n=P["unit"], name=full.get("name") or ident(full_l | base_l, base_w or full_w, base_r or full_r), role=b["role"], cd=b.get("cooldown") or 0, lasts=b.get("lasts") or 0, main=b.get("main"),
             base=base_l, lanes=full_l | base_l, weapon=base_w or full_w, retal=base_r or full_r, added=added,
             trans=trans, boosts={x for x in bl if x not in ("All", "All (pets)", "Retaliation")}, boostBy=boost_by,
             boostAll=bool(owners["all"]), boostPets=bool(owners["pets"]), boostRetal=bool(owners["retal"]),
             allBy=own_by("all"), petsBy=own_by("pets"), retalBy=own_by("retal"),
             rr=rr, rrAll=rr_all, rrBy=rr_by, rrAllBy=rr_all_by, rrList=rr_list, baseName=bs.get("name") if base_l or base_w or base_r else "", changers=changers,
             pet=pet, split=split, ttl=rec.get("spawnObjectsTimeToLive"), needs=needs, cross=cross,
             exclusive=bool(ms.get(P["unit"], {}).get("exclusive")),
             types=O.get("types") or {}, hash=P.get("hash"), writeup=W)
    u["cat"], u["sub"], u["note"] = categorize(u)
    u["places"] = placements(u)
    return u


SUB_LABEL = {
    "main": "Main attacks", "transmuter": "Main attacks", "substitute": "Default attack substitutes",
    "wps": "Weapon Pool Skills",
    "attack": "Cooldown and lingering attacks", "debuff": "Debuffs", "buff": "Timed buffs", "summon": "Summons (your own bonuses)",
    "pet-cd": "Summons on a cooldown (pet bonuses)", "transform": "Transformations", "utility": "Utility",
    "passive": "Passives", "toggle": "Toggles and auras", "proc": "Procs and triggered buffs", "pet": "Pets (pet bonuses)",
}
CATS = [("primary", "Primary skills", ["main", "substitute", "wps"]),
        ("active", "Active cooldowns", ["attack", "debuff", "buff", "summon", "pet-cd", "transform", "utility"]),
        ("passive", "Passive effects", ["passive", "toggle", "proc", "pet"])]


def categorize(u):
    """Category by what the skill costs in the rotation, not its game label (D-047, D-053 (1))."""
    r, deals = u["role"], bool(u["lanes"])
    if r == "default attack": return "primary", "substitute", ""
    if r == "WPS": return "primary", "wps", ""
    if r == "attack" and deals:
        if u["main"]: return "primary", "main", ""
        if any(x["toMain"] for x in u["cross"]): return "primary", "transmuter", ""
        return "active", "attack", ""
    if r == "attack": return "active", "utility", ""
    if r == "debuff": return "active", "debuff", ""
    if r == "timed buff": return "active", "buff", ""
    if r == "transform": return "active", "transform", ""
    if r == "summon":
        if u["pet"] and not u["ttl"]: return "passive", "pet", "stays until killed: no rotation upkeep"
        note = "the cast's hit takes your bonuses, the summoned pets take pet bonuses" if u["split"] else ""
        note = "; ".join(x for x in (f"lasts {u['ttl']:g}s" if u["ttl"] else "", note) if x)
        return "active", "pet-cd" if u["pet"] or u["split"] else "summon", note
    if r in ("passive", "toggle", "proc"): return "passive", r, ""
    return "active", "utility", ""


def placements(u):
    """Where a skill is listed in the skill categories. A transmuter or modifier that moves the cooldown across the
    main-attack line changes what the skill is, so it is listed in both places, the changed one tagged "with X"
    (Forcewave: a cooldown attack, and a main attack with Tremor; Blade Arc: a main attack, and a cooldown with Clean
    Sweep). Each place: (category, group, the nodes that make it so, its cooldown)."""
    to = [x for x in u["cross"] if x["toMain"]]
    away = [x for x in u["cross"] if not x["toMain"]]
    if u["sub"] == "transmuter":
        return [("primary", "main", [x["n"] for x in to], 0), ("active", "attack", [], u["cd"])]
    if u["sub"] == "main" and away:
        return [("primary", "main", [], 0), ("active", "attack", [x["n"] for x in away], max(x["after"] for x in away))]
    return [(u["cat"], u["sub"], [], u["cd"] if u["cat"] == "active" else 0)]


def node_adds(u):
    """[(node, [types it adds that the base does not deal])] in the order of the full lane name, transmuters left out
    (they have lines of their own)."""
    T = u.get("types") or {}
    order = [p.strip() for p in u["name"].split("+")]
    base_t = {p.strip() for p in (u["baseName"] or "").split("+")}
    tm = {t["n"] for t in u["trans"]}
    out = {}
    for t, owners in T.items():
        if t in base_t or u["n"] in owners: continue
        for n in owners:
            if n not in tm: out.setdefault(n, []).append(t)
    rank = lambda t: order.index(t) if t in order else len(order)
    return sorted(((n, sorted(ts, key=rank)) for n, ts in out.items()), key=lambda x: rank(x[1][0]))


def lane_lines(u, via):
    """The lanes of one listing, a line per change: the base skill, then "with <nodes>" for what its supporting nodes
    add, then "with <transmuter>" for each transmuter that re-types it. A transmuter that changes what the skill is
    (a listing of its own, placements()) is left off the other listing."""
    moved = {x["n"] for x in u["cross"]}
    full, base = u["name"] if u["lanes"] or u["retal"] or u["weapon"] else "", u["baseName"]
    if via:
        ts = [t for t in u["trans"] if t["n"] in via and t["lanes"] and t["name"] not in (base, full)]
        if ts: return [dict(w=[], lanes=t["name"]) for t in ts]
    w = [n for n in u["changers"] if n not in via]
    if via and u["changers"] and not w: base = ""   # the listing's own node makes the change (Nidalla's Justifiable Ends)
    L = [dict(w=[], lanes=base)] if base else []
    # each supporting node's line names only the types it adds (identity.owners.types, D-055): Cadence, "with Fighting
    # Form: + Bleeding", "with Deadly Momentum: + Internal Trauma"
    adds = node_adds(u) if base and full and full != base and not via else []
    if adds:
        L += [dict(w=[n], lanes="+ " + " + ".join(ts)) for n, ts in adds]
    elif full and full != base: L.append(dict(w=w if base else [], lanes=full))
    for t in u["trans"]:
        if t["lanes"] and t["n"] not in moved and t["name"] not in (base, full):
            L.append(dict(w=[t["n"]], lanes=swap_text(t, u) or t["name"]))
    return L


def swap_text(t, u):
    """A transmuter is a replacement (user 2026-12-29): what it drops and gains against the unit with its other
    supports, the rest untouched (identity.transmuterSwap): "replaces Aether with Cold" (Gravechill)."""
    sw = t.get("swap") or {}
    order = [p.strip() for p in u["name"].split("+")]
    rank = lambda x: order.index(x) if x in order else len(order)
    dots = {"Internal Trauma", "Burn", "Frostburn", "Electrocute", "Poison", "Vitality Decay", "Bleeding"}
    d = sorted(sw.get("drops") or [], key=rank)
    g = sorted(sw.get("gains") or [], key=lambda x: (x in dots, x))   # hits first, then their damage over time
    if d and g: return f"replaces {' + '.join(d)} with {' + '.join(g)}"
    if g: return "+ " + " + ".join(g)
    if d: return "drops " + " + ".join(d)
    return ""


def options(u):
    """A primary's lane-set options: with its supports, and each transmuter that changes the lanes. A primary that is
    only one with a transmuter (Forcewave + Tremor) is offered with that transmuter only."""
    if u["sub"] == "transmuter":
        to = {x["n"] for x in u["cross"] if x["toMain"]}
        ts = [t for t in u["trans"] if t["n"] in to]
        return [dict(n=u["n"], via=t["n"], lanes=t["lanes"] or u["lanes"], weapon=t["weapon"] or u["weapon"],
                     name=t["name"]) for t in ts] \
            or [dict(n=u["n"], via=", ".join(sorted(to)), lanes=u["lanes"], weapon=u["weapon"], name=u["name"])]
    out = [dict(n=u["n"], via=None, lanes=u["lanes"], weapon=u["weapon"], name=u["name"])]
    for t in u["trans"]:
        if t["lanes"] and t["name"] != u["name"]:
            out.append(dict(n=u["n"], via=t["n"], lanes=t["lanes"], weapon=t["weapon"], name=t["name"]))
    return out


# ------------------------------------------------------------------ section 1: lane presence
def presence(units):
    deal = {l: [] for l in LANES}
    boost = {l: [] for l in LANES}
    rr = {l: [] for l in LANES}
    for u in units:
        for l in ordered(u["lanes"]):
            on = []
            if l not in u["base"] and u["added"].get(l): on = u["added"][l]
            deal[l].append(dict(n=u["n"], on=on, pet=u["pet"]))
        for t in u["trans"]:
            for l in ordered(t["lanes"] - u["lanes"]):
                deal[l].append(dict(n=u["n"], on=[t["n"]], pet=u["pet"]))
        for l in u["boosts"]: boost[l].append(dict(n=u["n"], on=u["boostBy"].get(l, [])))
        for l in ordered(u["rr"]): rr[l].append(dict(n=u["n"], on=u["rrBy"].get(l, [])))
    lanes = [dict(lane=l, deals=deal[l], boosts=boost[l], rr=rr[l]) for l in LANES if deal[l] or boost[l] or rr[l]]
    wpn = [u["n"] for u in units if u["weapon"]]
    needs = {}
    for u in units:
        for x in u["needs"]:
            needs.setdefault(x["label"], []).append(u["n"] if x["base"] else f"{u['n']} ({x['n']})")
    other = []
    pets = [u for u in units if u["pet"]]
    pb = [dict(n=u["n"], on=u["petsBy"]) for u in units if u["boostPets"]]
    if pets or pb:
        other.append(dict(k="Pet", deals=[dict(n=u["n"], lanes=ident(u["lanes"])) for u in pets], boosts=pb))
    rd, rb = [u["n"] for u in units if u["retal"]], [dict(n=u["n"], on=u["retalBy"]) for u in units if u["boostRetal"]]
    if rd or rb:
        other.append(dict(k="Retaliation", deals=[dict(n=n, lanes="") for n in rd], boosts=rb))
    ex = [u["n"] for u in units if u["exclusive"]]
    if ex: other.append(dict(k="Exclusive (one at a time)", deals=[dict(n=n, lanes="") for n in ex], boosts=[]))
    return dict(weapon=dict(skills=wpn, needs=[dict(label=k, skills=v) for k, v in needs.items()]),
                lanes=lanes, all=dict(boosts=[dict(n=u["n"], on=u["allBy"]) for u in units if u["boostAll"]],
                                      rr=[dict(n=u["n"], on=u["rrAllBy"]) for u in units if u["rrAll"]]), other=other)


# ------------------------------------------------------------------ section 3: skill categories
def by_node(by, extra=()):
    """Lanes reached only through a supporting node, grouped by node: [{w: [nodes], lanes: [...]}]; extra = more
    (label, nodes) pairs ("all damage", ["Squad Tactics"])."""
    g = {}
    for l in ordered(by): g.setdefault(tuple(by[l]), []).append(l)
    for lab, w in extra:
        if w: g.setdefault(tuple(w), []).append(lab)
    return [dict(w=list(k), lanes=v) for k, v in g.items()]


def boosts_with(u):
    return by_node(u["boostBy"], (("all damage", u["allBy"]), ("pets", u["petsBy"]), ("retaliation", u["retalBy"])))


def categories(units):
    out = []
    for k, head, subs in CATS:
        groups = []
        for s in subs:
            xs = [(u, via, cd) for u in units for (pk, ps, via, cd) in u["places"] if pk == k and ps == s]
            if not xs: continue
            groups.append(dict(k=s, label=SUB_LABEL[s], items=[dict(
                n=u["n"], via=via, lines=lane_lines(u, via),
                boosts=ordered(u["boosts"] - set(u["boostBy"])) + (["all damage"] if u["boostAll"] and not u["allBy"] else [])
                + (["pets"] if u["boostPets"] and not u["petsBy"] else [])
                + (["retaliation"] if u["boostRetal"] and not u["retalBy"] else []),
                boostsWith=boosts_with(u),
                rr=ordered(u["rr"] - set(u["rrBy"])), rrAll=u["rrAll"] and not u["rrAllBy"],
                rrWith=by_node(u["rrBy"], (("every", u["rrAllBy"]),)), cd=cd,
                lasts=u["lasts"] if k == "active" and not u["ttl"] else 0,
                # a "with X" listing takes X's weapon need when X has one (Tremor: two-handed melee)
                needs=sorted({x["label"] for x in u["needs"] if x["n"] in via}
                             or {x["label"] for x in u["needs"] if x["base"]}), note=u["note"], pet=u["pet"],
                exclusive=u["exclusive"]) for u, via, cd in xs]))
        out.append(dict(k=k, label=head, groups=groups))
    return out


# ------------------------------------------------------------------ section 4: combo tables
def supporters(units, for_substitute):
    """The skills of one tree that can back another tree's primary, one entry per skill: the lanes it deals (players'
    own damage: pets take pet bonuses, not gear's +%), boosts or lowers resistance for. Primaries compete and are left
    out, except weapon pool skills behind a default attack substitute (they fire from it)."""
    out = []
    for u in units:
        if u["cat"] == "primary" and not (u["sub"] == "wps" and for_substitute): continue
        how = dict(deals=set() if u["pet"] else set(u["lanes"]), boosts=set(u["boosts"]), lowers=set(u["rr"]))
        by = dict(deals={l: u["added"][l] for l in u["lanes"] - u["base"] if u["added"].get(l)},
                  boosts=u["boostBy"], lowers=u["rrBy"])
        if any(how.values()) or u["boostAll"] or u["rrAll"]:
            out.append(dict(n=u["n"], how=how, by=by, all=dict(boosts=u["boostAll"], lowers=u["rrAll"]),
                            allBy=dict(boosts=u["allBy"], lowers=u["rrAllBy"]), rrList=u["rrList"],
                            cat=u["cat"], sub=u["sub"]))
    return out


def backing(o_lanes, s):
    """What one supporting skill shares with a primary's lanes: all shared lanes, and per kind of support. A boost to
    all damage or a cut to every resistance backs every lane of the option (user 2026-12-29)."""
    parts = {k: set(o_lanes) if s["all"].get(k) else o_lanes & v for k, v in s["how"].items()}
    return set().union(*parts.values()), parts, s["all"]


def how_text(parts, al=None, s=None):
    """'deals Physical + Bleeding; lowers Physical resistance with Break Morale': a lane a supporting node gives is
    named with that node (it reaches the skill only while the node is taken, user 2026-12-29)."""
    al = al or {}
    by = (s or {}).get("by") or {}
    alby = (s or {}).get("allBy") or {}
    words = {"deals": "deals {}", "boosts": "boosts {}", "lowers": "lowers {} resistance"}
    whole = {"boosts": "boosts all damage", "lowers": "lowers every resistance"}
    out = []
    for k, v in parts.items():
        if not v: continue
        if al.get(k):
            out.append(whole[k] + (f" with {' or '.join(alby[k])}" if alby.get(k) else "")); continue
        g = {}
        for l in ordered(v): g.setdefault(tuple(by.get(k, {}).get(l) or ()), []).append(l)
        for w, ls in sorted(g.items(), key=lambda x: len(x[0])):
            out.append(words[k].format(" + ".join(ls)) + (f" with {' or '.join(w)}" if w else ""))
    return "; ".join(out)


def combo(A_units, B_units, a, b, top=6):
    """One partner block: each primary option of either tree scored by the partner's skills that share two or more
    of its lanes (D-053 (3)); gear focus = per lane of the primary, how many skills of the pair deal it."""
    rows = []
    trees = ((a, A_units, b, B_units),)   # this page's mastery leads; the pair guide covers the partner leading
    for own, OU, oth, PU in trees:
        dealers = [u for u in OU + PU if u["lanes"] and not u["pet"] and u["cat"] != "primary"]
        for u in OU:
            if u["cat"] != "primary" or u["sub"] == "wps": continue
            for o in options(u):
                if len(o["lanes"]) < 2: continue
                sub = u["sub"] == "substitute"
                back = []
                for s in supporters(PU, sub):
                    if any(s["all"].values()): continue   # backs every option: listed once per pair (universal())
                    sh, parts, al = backing(o["lanes"], s)
                    if len(sh) >= 2:
                        back.append(dict(n=s["n"], how=how_text(parts, al, s), shared=ordered(sh), cat=s["cat"], k=len(sh),
                                         d=len(parts["deals"])))
                if not back: continue
                back.sort(key=lambda x: (-x["k"], -x["d"], x["n"]))
                wps = [w for w in OU + PU if w["sub"] == "wps" and not w["pet"]] if sub else []
                focus = sorted(((l, 1 + sum(1 for d in dealers + wps if l in d["lanes"])) for l in o["lanes"]),
                               key=lambda x: (-x[1], LANES.index(x[0])))
                row = dict(t=own, n=o["n"], via=o["via"], sub=u["sub"], lanes=o["name"], width=len(o["lanes"]),
                           best=back[0]["k"], backers=back[:4], more=max(0, len(back) - 4),
                           nDeal=sum(1 for x in back if x["d"]), names={x["n"] for x in back},
                           focus=[f"{l} {n}" for l, n in focus])
                # a transmuter variant backed by no skill a kept variant of the same unit lacks adds nothing
                same = lambda r, s: r["n"] == s["n"] and s["names"] <= r["names"] and s["best"] <= r["best"]
                if any(same(r, row) for r in rows): continue
                rows = [r for r in rows if not same(row, r)] + [row]
    rows.sort(key=lambda r: (-r["best"], -r["nDeal"], -len(r["backers"]) - r["more"], -r["width"], r["n"]))
    for r in rows: r.pop("names")
    return rows[:top]


def universal(A_units, B_units, a, b):
    """Skills that boost all damage or lower every resistance back every primary option of the other tree (user
    2026-12-29); listed once per pair instead of on every row."""
    out = []
    for own, OU in ((b, B_units),):   # the partner's, backing this page's mastery
        for s in supporters(OU, False):
            if any(s["all"].values()):
                out.append(dict(t=own, n=s["n"], how=how_text({k: {"x"} for k in ("boosts", "lowers") if s["all"][k]},
                                                              s["all"], s)))
    return out


def rr_compete(A_units, B_units):
    """Flat resistance cuts of one kind do not add up (PROCEDURAL_MAP section 4: per lane max(type, Total), the highest
    of a kind counts); a debuff's lowered resistance adds to them. One note per case where two skills of the pair give
    a flat cut to the same lane, the larger named (user 2026-12-29: a skill for every lane matters only where no
    stronger, narrower one already fills the role)."""
    src = []
    for side, US in ((0, A_units), (1, B_units)):
        for u in US:
            for x in u["rrList"]:
                if x["kind"] == "flat":
                    src.append(dict(n=u["n"], node=x["node"], base=x["base"], t=x["t"], v=x["v"], side=side))
    both = lambda xs: len({x["side"] for x in xs}) > 1   # a note only where the partner's cut meets this tree's
    name = lambda x: x["n"] if x["base"] else f"{x['n']} with {x['node']}"
    alls = sorted([x for x in src if x["t"] == "All"], key=lambda x: -x["v"])
    notes = []
    if len(alls) > 1 and both(alls):
        notes.append("Flat cuts to every resistance do not add up: " + " and ".join(f"{name(x)} ({x['v']:g})" for x in alls)
                     + f"; only the larger counts ({name(alls[0])}).")
    for t in sorted({x["t"] for x in src if x["t"] != "All"}):
        ts = sorted([x for x in src if x["t"] == t], key=lambda x: -x["v"])
        top_all = alls[0] if alls else None
        if not both(ts + ([top_all] if top_all else [])): continue
        win = ts[0] if not top_all or ts[0]["v"] >= top_all["v"] else top_all
        rest = [x for x in ts + ([top_all] if top_all else []) if x is not win]
        notes.append(f"On {t}, flat resistance cuts do not add up: {name(win)} ({win['v']:g}) counts over "
                     + ", ".join(f"{name(x)} ({x['v']:g})" for x in rest) + ".")
    return notes


def compete(A_units, B_units, A, B):
    """Who competes for the primary attack in a pair (D-053 (4))."""
    notes = []
    sa = [u["n"] for u in A_units if u["sub"] == "substitute"]
    sb = [u["n"] for u in B_units if u["sub"] == "substitute"]
    if sa and sb:
        notes.append(f"Default attack substitutes compete: only one replaces the default attack ({', '.join(sa)} from "
                     f"{A}; {', '.join(sb)} from {B}).")
    wa = [u["n"] for u in A_units if u["sub"] == "wps"]
    wb = [u["n"] for u in B_units if u["sub"] == "wps"]
    if wa and wb:
        notes.append(f"Weapon pool skills of both trees share the one default attack's roll ({len(wa)} from {A}, "
                     f"{len(wb)} from {B}); they back a substitute, they do not compete with it.")
    elif (wa or wb) and not (sa or sb):
        notes.append(f"{A if wa else B}'s weapon pool skills need a default attack and neither tree has a substitute: "
                     "they fire only from the plain default attack.")
    return notes


# ------------------------------------------------------------------ page assembly
def facts_hash(page):
    keep = {k: page[k] for k in ("presence", "categories")}
    keep["combos"] = [{k: c[k] for k in ("b", "rows", "every", "compete")} for c in page["combos"]]
    return hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def prose_path(name):
    return os.path.join(OUT, C.slug(name) + ".prose.json")


def build_page(cid, cache):
    A = C.mname(cid)
    U = cache[cid]
    page = dict(a=cid, A=A, presence=presence(U), categories=categories(U), combos=[])
    for b in C.MASTERY_IDS:
        if b == cid: continue
        page["combos"].append(dict(b=b, B=C.mname(b), name=C.combo_name(*sorted((cid, b))),
                                   rows=combo(U, cache[b], cid, b), every=universal(U, cache[b], cid, b), compete=compete(U, cache[b], A, C.mname(b)) + rr_compete(U, cache[b])))
    page["facts"] = facts_hash(page)
    pp = prose_path(A)
    P = jload(pp) if os.path.exists(pp) else {}
    page["overview"] = P.get("overview")
    for c in page["combos"]:
        c["prose"] = (P.get("combos") or {}).get(c["B"])
    page["prose"] = dict(facts=P.get("facts"), draft=P.get("draft"), signed=P.get("signed"),
                         stale=bool(P) and P.get("facts") != page["facts"])
    page["placeholders"] = ["Devotions", "Gear"]
    return page


def md(page):
    A, L = page["A"], []
    w = L.append
    tname = lambda c: A if c == page["a"] else C.mname(c)
    w(f"# {A} - single mastery\n")
    w(f"*Single-mastery page (DAT-49, docs/SINGLE_PAGE_SPEC.md). Facts sections generated by `tools/single_page.py` "
      f"from the unit packets (facts {page['facts']}); prose from `docs/single/{C.slug(A)}.prose.json`"
      + (" - **prose written against older facts, recheck**" if page["prose"]["stale"] else "") + ".*\n")
    P = page["presence"]
    w("## Lane presence\n")
    w("### Weapons\n")
    w(f"- **Weapon damage** (takes on the weapon's and gear's flat damage): {', '.join(P['weapon']['skills']) or 'none'}")
    for x in P["weapon"]["needs"]: w(f"- **Needs {x['label']}:** {', '.join(x['skills'])}")
    w("\n### Damage types\n")
    won = lambda xs: ", ".join(x["n"] + (f" (with {' or '.join(x['on'])})" if x["on"] else "") for x in xs)
    w("| Lane | Deals | Boosts | Lowers resistance |\n|---|---|---|---|")
    for r in P["lanes"]:
        d = ", ".join(x["n"] + (f" (with {' or '.join(x['on'])})" if x["on"] else "") + (" (pet)" if x["pet"] else "")
                      for x in r["deals"])
        bo = ", ".join(x["n"] + (f" (with {' or '.join(x['on'])})" if x["on"] else "") for x in r["boosts"])
        w(f"| **{r['lane']}** | {d or '-'} | {bo or '-'} | {won(r['rr']) or '-'} |")
    if P["all"]["boosts"] or P["all"]["rr"]:
        w("\n**All damage:** " + "; ".join(x for x in (
            P["all"]["boosts"] and "boosted by " + won(P["all"]["boosts"]),
            P["all"]["rr"] and "every resistance lowered by " + won(P["all"]["rr"])) if x))
    if P["other"]:
        w("\n### Other\n")
        for o in P["other"]:
            ds = ", ".join(x["n"] + (f" ({x['lanes']})" if x["lanes"] else "") for x in o["deals"])
            w(f"- **{o['k']}:** {ds or '-'}" + (f"; boosted by {won(o['boosts'])}" if o["boosts"] else ""))
    w("\n## Overview\n")
    O = page["overview"] or {}
    for k, head in (("primaries", "Primary skill options"), ("packages", "Supported packages"), ("lends", "Lanes it can lend")):
        w(f"**{head}.** {O.get(k) or '*(prose pending)*'}\n")
    w("## Skill categories\n")
    for cat in page["categories"]:
        w(f"### {cat['label']}\n")
        for g in cat["groups"]:
            w(f"**{g['label']}**\n")
            for x in g["items"]:
                bits = [(f"with {', '.join(l['w'])}: " if l["w"] else "") + l["lanes"] for l in x["lines"]]
                if x["boosts"]: bits.append("boosts " + ", ".join(x["boosts"]))
                for g in x["boostsWith"]: bits.append(f"with {' or '.join(g['w'])}: boosts " + ", ".join(g["lanes"]))
                if x["rr"]: bits.append("lowers " + ", ".join(x["rr"]) + " resistance")
                if x["rrAll"]: bits.append("lowers every resistance")
                for g in x["rrWith"]: bits.append(f"with {' or '.join(g['w'])}: lowers " + ", ".join(g["lanes"]) + " resistance")
                if x["cd"]: bits.append(f"cooldown {x['cd']:g}s")
                if x["lasts"]: bits.append(f"lasts {x['lasts']:g}s")
                if x["needs"]: bits.append("needs " + ", ".join(x["needs"]))
                if x["note"]: bits.append(x["note"])
                if x["exclusive"]: bits.append("Exclusive")
                w(f"- **{x['n']}**" + (f" (with {', '.join(x['via'])})" if x["via"] else "")
                  + (f" - {'; '.join(bits)}" if bits else ""))
            w("")
    w("## Mastery combo briefs\n")
    for c in page["combos"]:
        w(f"### {c['name']} ({A} + {c['B']})\n")
        w((c["prose"] or "*(prose pending)*") + "\n")
        for n in c["compete"]: w(f"- {n}")
        if c["every"]:
            w(f"- Backs every {A} option: " + "; ".join(f"{x['n']} ({tname(x['t'])}, {x['how']})" for x in c["every"]))
        if c["compete"] or c["every"]: w("")
        if c["rows"]:
            w("| Primary | Its lanes | Backing from the other tree (shared lanes) | Gear focus (skills dealing each lane) |\n|---|---|---|---|")
            for r in c["rows"]:
                back = "; ".join(f"{x['n']} ({x['how']})" for x in r["backers"]) \
                    + (f"; +{r['more']} more" if r["more"] else "")
                w(f"| {r['n']}{' + ' + r['via'] if r['via'] else ''} ({tname(r['t'])}) | {r['lanes']} | {back} | {', '.join(r['focus'])} |")
        else:
            w(f"No {A} primary is backed on two or more lanes by {c['B']}.")
        w(f"\nGuide: [{c['name']}](../dossiers/{C.slug(c['name'])}.md)\n")
    w("## Devotions\n\n*(placeholder: to be designed)*\n")
    w("## Gear\n\n*(placeholder: to be designed)*\n")
    return "\n".join(L) + "\n"


def all_units():
    return {c: load_units(c) for c in C.MASTERY_IDS}


def find_cid(name):
    for c in C.MASTERY_IDS:
        if C.mname(c).lower() == name.lower(): return c
    sys.exit(f"no mastery named {name}")


def cmd_build(only):
    cache = all_units()
    os.makedirs(OUT, exist_ok=True)
    pages = {}
    for c in C.MASTERY_IDS:
        page = build_page(c, cache)
        pages[c] = page
        if only and C.mname(c).lower() != only.lower(): continue
        with open(os.path.join(OUT, C.slug(page["A"]) + ".md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(md(page))
    js = json.dumps(pages, separators=(",", ":"), ensure_ascii=False)
    with open(os.path.join(APP, "singles.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"window.GD_SINGLES = {js};\n")
    stale = [p["A"] for p in pages.values() if p["prose"]["stale"]]
    print(f"wrote {1 if only else len(pages)} single page(s) to docs/single and singles.js"
          + (f"; prose stale: {', '.join(stale)}" if stale else ""))


def cmd_brief(name):
    """Everything a prose session needs, in one JSON: the spec's section briefs, the page facts, the helper facts
    for the overview (own-tree packages, lanes outside every primary), and every unit write-up (D-053 (7))."""
    cache = all_units()
    cid = find_cid(name)
    page = build_page(cid, cache)
    U = cache[cid]
    prim = [dict(n=o["n"], via=o["via"], sub=u["sub"], lanes=o["name"])
            for u in U if u["cat"] == "primary" and u["sub"] != "wps" for o in options(u)]
    packages = []
    for u in U:
        if u["cat"] != "primary" or u["sub"] == "wps": continue
        for o in options(u):
            back = []
            for s in supporters([x for x in U if x["n"] != u["n"]], u["sub"] == "substitute"):
                sh, parts, al = backing(o["lanes"], s)
                if len(sh) >= (2 if len(o["lanes"]) > 1 else 1):
                    back.append(dict(n=s["n"], how=how_text(parts, al, s)))
            packages.append(dict(primary=o["n"] + (f" + {o['via']}" if o["via"] else ""), lanes=o["name"], backing=back))
    in_prim = set().union(*[o["lanes"] for u in U if u["cat"] == "primary" for o in options(u)] or [set()])
    lends = [dict(lane=r["lane"], deals=[x["n"] for x in r["deals"]],
                  boosts=[x["n"] + (f" (with {', '.join(x['on'])})" if x["on"] else "") for x in r["boosts"]], rr=r["rr"])
             for r in page["presence"]["lanes"] if r["lane"] not in in_prim]
    units = []
    for u in U:
        Wr = u["writeup"] or {}
        units.append(dict(unit=u["n"], category="; ".join(SUB_LABEL[s] + (f" (with {', '.join(v)})" if v else "")
                                                         for _, s, v, _ in u["places"]),lanes=u["name"] if u["lanes"] or u["retal"] else "",
                          text=(Wr.get("primary") or {}).get("text"),
                          supports=[dict(node=s["node"], text=s["text"]) for s in Wr.get("supports") or []]))
    spec = open(os.path.join(APP, "docs", "SINGLE_PAGE_SPEC.md"), encoding="utf-8").read()
    m = re.search(r"## Prose briefs.*?(?=\n## )", spec, re.S)
    out = dict(mastery=page["A"], facts=page["facts"], proseFile=os.path.relpath(prose_path(page["A"]), APP).replace("\\", "/"),
               caps=CAPS, briefs=m.group(0) if m else None,
               overviewFacts=dict(primaries=prim, packages=packages, lendCandidates=lends),
               page={k: page[k] for k in ("presence", "categories")},
               combos=[{k: c[k] for k in ("B", "name", "rows", "every", "compete")} for c in page["combos"]],
               units=units)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_check(only, path=None):
    cache = all_units()
    bad = 0
    for c in C.MASTERY_IDS:
        A = C.mname(c)
        if only and A.lower() != only.lower(): continue
        page = build_page(c, cache)
        pp = path or prose_path(A)
        if not os.path.exists(pp):
            print(f"{A}: prose pending"); continue
        P = jload(pp)
        msg = []
        if P.get("facts") != page["facts"]: msg.append(f"stale (prose {P.get('facts')}, facts {page['facts']})"); bad = 1
        O = P.get("overview") or {}
        for k in PROSE_KEYS:
            if not O.get(k): msg.append(f"overview.{k} missing")
            elif len(O[k]) > CAPS[k]: msg.append(f"overview.{k} {len(O[k])} > {CAPS[k]}"); bad = 1
        for cb in page["combos"]:
            t = (P.get("combos") or {}).get(cb["B"])
            if not t: msg.append(f"combo {cb['B']} missing")
            elif len(t) > CAPS["combo"]: msg.append(f"combo {cb['B']} {len(t)} > {CAPS['combo']}"); bad = 1
        print(f"{A}: " + ("; ".join(msg) if msg else f"ok (draft {P.get('draft')}{', signed off' if P.get('signed') else ''})"))
    sys.exit(bad)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "brief", "check"])
    ap.add_argument("mastery", nargs="?")
    ap.add_argument("--only")
    ap.add_argument("--file", help="check: validate this prose file instead of docs/single/<mastery>.prose.json (drafts)")
    a = ap.parse_args()
    if a.cmd == "build": cmd_build(a.only or a.mastery)
    elif a.cmd == "brief":
        if not a.mastery: sys.exit("brief needs a mastery name")
        cmd_brief(a.mastery)
    else:
        if a.file and not (a.only or a.mastery): sys.exit("check --file needs a mastery name")
        cmd_check(a.only or a.mastery, a.file)
