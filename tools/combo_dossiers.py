#!/usr/bin/env python
"""combo_dossiers.py - one dossier per Grim Dawn combination class (DAT-4, PLAN C4b).

Reads the shipped skill trees (data.js: tree membership, modifier -> base links, exclusive flags) and the
game records (../_gd_extract/data/tables/skills.json), plus the extract's gear and devotion models
(data/model/gear_edges.json, mastery_edges.json). For each of the 45 mastery pairs it writes
docs/dossiers/<slug>.md: where the two trees overlap as a build - damage lanes, the few hotbar skills
versus the always-on ones, debuffs, conversions, weapons, gear, devotions. Every skill line cites its record.

  python tools/combo_dossiers.py                 # all 45
  python tools/combo_dossiers.py --only Ritualist # one (sample)
  python tools/combo_dossiers.py --dump 06        # print one mastery's classified skills (debug)
"""
import argparse, itertools, json, os, re, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
EXT = os.path.join(os.path.dirname(APP), "_gd_extract")
OUT = os.path.join(APP, "docs", "dossiers")

def jload(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

SK = jload(os.path.join(EXT, "data", "tables", "skills.json"))
TEXT = jload(os.path.join(EXT, "data", "text_en.json"))
ME = jload(os.path.join(EXT, "data", "model", "mastery_edges.json"))
GE = jload(os.path.join(EXT, "data", "model", "gear_edges.json"))
_js = open(os.path.join(APP, "data.js"), encoding="utf-8").read()
DATA = json.loads(_js[_js.index("{"):_js.rstrip().rstrip(";").rindex("}") + 1])
TREE = DATA["skilltree"]["classes"]

def rec(p):
    return SK.get(p) or SK.get((p or "").lower()) or {}

def top(v):
    """Value at the skill's top manual rank (arrays are per rank)."""
    if isinstance(v, list):
        nums = [x for x in v if isinstance(x, (int, float))]
        return nums[-1] if nums else 0
    return v if isinstance(v, (int, float)) else 0

# ---------------------------------------------------------------- damage-type vocabulary (game words)
# field token -> (hit name, DoT name). Life = Vitality in the game's field names.
DT = {
    "Physical": ("Physical", "Internal Trauma"), "Pierce": ("Pierce", None), "Fire": ("Fire", "Burn"),
    "Cold": ("Cold", "Frostburn"), "Lightning": ("Lightning", "Electrocute"), "Poison": ("Acid", "Poison"),
    "Life": ("Vitality", "Vitality Decay"), "Aether": ("Aether", None), "Chaos": ("Chaos", None),
    "Bleeding": ("Bleeding", "Bleeding"), "Elemental": ("Elemental", None),
}
# the lane a DoT belongs to (gear and devotions talk in these)
LANE = {"Physical": "Physical", "Internal Trauma": "Physical", "Pierce": "Pierce", "Fire": "Fire", "Burn": "Fire",
        "Cold": "Cold", "Frostburn": "Cold", "Lightning": "Lightning", "Electrocute": "Lightning",
        "Acid": "Acid/Poison", "Poison": "Acid/Poison", "Vitality": "Vitality", "Vitality Decay": "Vitality",
        "Aether": "Aether", "Chaos": "Chaos", "Bleeding": "Bleeding", "Elemental": "Elemental"}
RE_DMG = re.compile(r"^offensive(Slow)?(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)"
                    r"(Min|Max|Modifier)$")
RE_RR = re.compile(r"^offensive(Total|Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)"
                   r"(?:Resistance)?Reduction(Absolute|Percent)Min$")
RE_CONV = re.compile(r"^conversionInType(\d*)$")
CONV_NAME = {"Physical": "Physical", "Pierce": "Pierce", "Fire": "Fire", "Cold": "Cold", "Lightning": "Lightning",
             "Poison": "Acid", "Life": "Vitality", "Aether": "Aether", "Chaos": "Chaos", "Bleeding": "Bleeding",
             "Elemental": "Elemental"}
DEF_RES = re.compile(r"^defensive(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)$")
DEBUFFS = [  # field -> plain label (enemy debuffs other than resist reduction)
    ("offensiveTotalDamageReductionPercentMin", "-% enemy damage"),
    ("offensiveSlowOffensiveAbilityMin", "-enemy Offensive Ability"),
    ("offensiveSlowDefensiveAbilityMin", "-enemy Defensive Ability"),
    ("offensiveSlowAttackSpeedMin", "-enemy attack speed"),
    ("offensiveSlowRunSpeedMin", "-enemy move speed"),
    ("offensiveSlowTotalSpeedMin", "-enemy total speed"),
    ("offensiveFumbleMin", "fumble (miss) chance"),
    ("offensiveProjectileFumbleMin", "projectile fumble"),
    ("offensiveStunMin", "stun"), ("offensiveFreezeMin", "freeze"), ("offensiveKnockdownMin", "knockdown"),
    ("offensiveConfusionMin", "confuse"), ("offensiveFearMin", "fear"), ("offensiveTrapMin", "trap"),
    ("offensiveSleepMin", "sleep"), ("offensiveTauntMin", "taunt"), ("offensivePetrifyMin", "petrify"),
    ("offensiveDisruptionMin", "skill disruption"),
]
DEB_UNIT = {"-% enemy damage": "%", "-enemy attack speed": "%", "-enemy move speed": "%", "-enemy total speed": "%",
            "fumble (miss) chance": "%", "projectile fumble": "%", "stun": "s", "freeze": "s", "knockdown": "s",
            "confuse": "s", "fear": "s", "trap": "s", "sleep": "s", "petrify": "s", "skill disruption": "s"}
WEAPONS = [("Sword", "1h sword"), ("Axe", "1h axe"), ("Mace", "1h mace"), ("Dagger", "dagger"),
           ("Scepter", "scepter"), ("Ranged1h", "pistol"), ("Ranged2h", "rifle/crossbow"),
           ("Sword2h", "2h sword"), ("Axe2h", "2h axe"), ("Mace2h", "2h mace"), ("Spear2h", "2h spear"),
           ("Shield", "shield"), ("Offhand", "caster off-hand")]
WEAPON_FAMILY = {"Sword": "melee 1h", "Axe": "melee 1h", "Mace": "melee 1h", "Dagger": "melee 1h",
                 "Scepter": "melee 1h", "Ranged1h": "ranged 1h", "Ranged2h": "ranged 2h", "Sword2h": "melee 2h",
                 "Axe2h": "melee 2h", "Mace2h": "melee 2h", "Spear2h": "melee 2h"}

# ---------------------------------------------------------------- role of a tree node (record Class)
def role_of(cls, eff_cls, has_cd):
    c = cls or eff_cls or ""
    if re.search(r"Transmuter", c): return "transmuter"
    if c in ("Skill_Modifier", "Skill_ProjectileModifier"): return "modifier"
    if "PetModifier" in c: return "pet modifier"
    if re.search(r"SpawnPet", c): return "summon"
    if "Shapeshift" in c: return "transform"
    if c.startswith("Skill_WPAttack"): return "WPS"
    if c.startswith("Skill_WeaponPool"): return "default attack"
    if re.search(r"Toggled", c): return "toggle"
    if re.search(r"OnHit|OnCrit|OnLife|OnKill|PassiveOn", c): return "proc"
    if c in ("Skill_Passive", "Skill_BuffRadius") or (eff_cls or "") in ("Skill_Passive",): return "passive"
    if re.search(r"Debuf", c): return "debuff"
    if re.search(r"Buff|Immobilize", c) and not re.search(r"^Skill_Attack(?!Buff)", c): return "timed buff"
    if c.startswith("SkillSecondary_"): return "attached"
    if re.search(r"Attack|Dispel", c): return "attack"
    return "other"

HOTBAR = {"attack", "debuff", "timed buff", "summon", "transform", "default attack"}
GLOBAL_ROLES = {"passive", "toggle", "timed buff", "proc"}
BUFF_ROLES = {"passive", "toggle", "timed buff"}  # their % bonuses lift the whole character

def chain(path, depth=0, seen=None):
    """The node record plus records it reaches on the player side (buff / modified skill chain)."""
    seen = seen if seen is not None else set()
    if not path or path in seen or depth > 5: return []
    seen.add(path)
    r = rec(path)
    if not r: return []
    out = [(path, r)]
    for f in ("buffSkillName", "modifiedSkillName", "skillChainName"):
        v = r.get(f)
        if isinstance(v, str): out += chain(v, depth + 1, seen)
    return out

def analyse(path):
    recs = chain(path)
    hit, dot, pct, rr, deb, conv, weap = set(), set(), set(), [], [], [], set()
    debv = {}
    weapon_pct = 0
    cd = mana = dur = 0
    for p, r in recs:
        is_debuf = "Debuf" in str(r.get("Class", "")) or "debuf" in p.lower()
        for f, v in r.items():
            m = RE_DMG.match(f)
            if m and top(v):
                slow, tok, kind = m.groups()
                h, d = DT[tok]
                if kind == "Modifier":
                    pct.add(d if slow and d else h)
                elif slow:
                    dot.add(d or h)
                else:
                    hit.add(h)
                continue
            m = RE_RR.match(f)
            if m and top(v):
                t = m.group(1).replace("Total", "All").replace("Life", "Vitality").replace("Poison", "Acid")
                kind = "flat" if m.group(2) == "Absolute" else "%"
                rr.append((t, kind, top(v), p))
                continue
            m = DEF_RES.match(f)
            if m and is_debuf and top(v) < 0:          # a debuff that lowers the enemy's resistance
                rr.append((CONV_NAME[m.group(1)].replace("Acid", "Acid"), "flat (debuff)", -top(v), p))
        for f, lbl in DEBUFFS:
            if top(r.get(f)):
                deb.append(lbl)
                debv[lbl] = max(debv.get(lbl, 0), top(r.get(f)))
        if top(r.get("weaponDamagePct")): weapon_pct = max(weapon_pct, top(r.get("weaponDamagePct")))
        for k in range(0, 3):
            sfx = "" if k == 0 else str(k + 1)
            a, b, pc = r.get("conversionInType" + sfx), r.get("conversionOutType" + sfx), top(r.get("conversionPercentage" + sfx))
            if a and b and pc:
                conv.append((CONV_NAME.get(a, a), CONV_NAME.get(b, b), pc))
        for f, lbl in WEAPONS:
            if r.get(f) == 1: weap.add(f)
        cd = cd or top(r.get("skillCooldownTime"))
        mana = mana or top(r.get("skillManaCost"))
        dur = dur or top(r.get("skillActiveDuration"))
    rr = sorted({(t, k, v, p) for t, k, v, p in rr}, key=lambda x: (x[0], x[1]))
    return dict(hit=hit, dot=dot, pct=pct, rr=rr, deb=sorted(set(deb)), debv=debv, conv=conv, weap=weap,
                weapon_pct=weapon_pct, cd=cd, mana=mana, dur=dur)

# ---------------------------------------------------------------- pets (pets.json: abilities + summonedBy)
PETS = jload(os.path.join(EXT, "data", "tables", "pets.json"))
PET_ABILITIES = defaultdict(set)   # summon skill path -> the pets' own class skill records
PET_SKILL_OWNER = {}               # pet skill record -> summon skill path
for _pp, _pr in PETS.items():
    for _sb in _pr.get("summonedBy") or []:
        for _ab in _pr.get("abilities") or []:
            ap_ = _ab.get("path") or ""
            if re.search(r"/playerclass\d+/pets/", ap_) and "/modifier_" not in ap_:
                PET_ABILITIES[_sb["path"]].add(ap_)
                PET_SKILL_OWNER.setdefault(ap_, _sb["path"])

def pet_profile(paths):
    hit, dot, rr, deb = set(), set(), [], set()
    for p in paths:
        a = analyse(p)
        hit |= a["hit"]; dot |= a["dot"]; rr += a["rr"]; deb |= set(a["deb"])
    return dict(lanes=lanes_from(hit | dot), rr=rr, deb=sorted(deb))

def lanes_from(types):
    out = set()
    for t in types:
        l = LANE[t]
        out |= {"Fire", "Cold", "Lightning"} if l == "Elemental" else {l}
    return out

CHILD_ROLES = {"modifier", "transmuter", "pet modifier", "attached"}

# ---------------------------------------------------------------- per-mastery skill model
def mastery_skills(cid):
    nodes = [n for n in TREE[cid]["nodes"] if not n.get("masteryBar") and n.get("name")]
    out = {}
    for n in nodes:
        r = rec(n["skill"])
        a = analyse(n["skill"])
        eff = n["skill"]
        eff_cls = None
        for p, rr_ in chain(n["skill"]):
            if rr_.get("skillTier") is not None:
                eff_cls = rr_.get("Class"); break
        role = role_of(r.get("Class"), eff_cls, a["cd"])
        dmg = a["hit"] or a["dot"] or a["pct"] or a["weapon_pct"]
        if re.match(r"Skill_Attack(Buff|ProjectileDebuf)", r.get("Class") or ""):
            role = "debuff" if (a["rr"] or a["deb"]) else "attack"   # curses vs drain-style attacks
        if role == "attack" and not dmg and not a["rr"] and not a["deb"]:
            role = "timed buff"                                      # e.g. a link/shield with no damage
        out[n["skill"]] = dict(name=n["name"], path=n["skill"], role=role, cls=r.get("Class"), tier=n.get("tier", 1),
                               parent=n.get("requires"), exclusive=bool(n.get("exclusive")), x=n["x"], y=n["y"],
                               pet=None, **a)
    # unresolved children: a pet modifier belongs to the summon whose pet carries its petSkillName (pets.json
    # abilities -> summonedBy); any other modifier sits on its base's row (nearest base to the left).
    bases = [s for s in out.values() if s["role"] not in CHILD_ROLES]
    for s in out.values():
        if s["parent"] or s["role"] not in CHILD_ROLES:
            continue
        ps = rec(s["path"]).get("petSkillName")
        if ps and ps in PET_SKILL_OWNER and PET_SKILL_OWNER[ps] in out:
            s["parent"] = PET_SKILL_OWNER[ps]
            continue
        left = [b for b in bases if abs(b["y"] - s["y"]) <= 35 and b["x"] < s["x"]]
        if left:
            s["parent"] = max(left, key=lambda b: b["x"])["path"]
    # what a summon's pets deal (their own class skills), and what a pet modifier adds to them
    for s in out.values():
        if s["role"] == "summon":
            s["pet"] = pet_profile(PET_ABILITIES.get(s["path"], []))
        elif s["role"] == "pet modifier":
            ps = rec(s["path"]).get("petSkillName")
            s["pet"] = pet_profile([ps] if ps else [])
    for s in out.values():
        par = out.get(s["parent"])
        s["global"] = s["role"] in GLOBAL_ROLES or bool(par and s["role"] in CHILD_ROLES and par["role"] in GLOBAL_ROLES)
        # a buff/aura/passive (or a modifier on one) adds its flat damage to every attack: a boost, not a hit
        s["buff"] = s["role"] in BUFF_ROLES or bool(par and s["role"] in CHILD_ROLES and par["role"] in BUFF_ROLES)
    for s in out.values():
        s["children"] = []
    for s in out.values():
        if s["parent"] and s["parent"] in out:
            out[s["parent"]]["children"].append(s["path"])
    return out

def lanes_of(s):
    """Lanes a skill puts damage into (hit, DoT, or a local % bonus on an attack)."""
    ls = set() if s.get("buff") else lanes_from(s["hit"] | s["dot"])
    if not s.get("global", s["role"] in GLOBAL_ROLES):
        ls |= lanes_from(s["pct"])
    return ls

def amps_of(s):
    out = lanes_from(s["pct"]) if s.get("global", s["role"] in GLOBAL_ROLES) else set()
    return out | (lanes_from(s["hit"] | s["dot"]) if s.get("buff") else set())

def rr_lanes(t):
    """Lanes a resistance reduction of type t pays into."""
    if t == "All": return set(LANES)
    if t == "Elemental": return {"Fire", "Cold", "Lightning"}
    return {LANE.get(t, t)}

LANES = ["Physical", "Pierce", "Fire", "Cold", "Lightning", "Acid/Poison", "Vitality", "Aether", "Chaos", "Bleeding"]
GEAR_LANE = {"Acid/Poison": "Acid/Poison", "Elemental": "Elemental (F/C/L)"}
DOT_OF = {"Physical": "Internal Trauma", "Fire": "Burn", "Cold": "Frostburn", "Lightning": "Electrocute",
          "Acid/Poison": "Poison", "Vitality": "Vitality Decay", "Bleeding": "Bleeding"}
MASTERY_IDS = sorted(TREE)

def combo_name(a, b):
    lo, hi = sorted((a, b))
    nm = TEXT.get(f"tagSkillClassName{lo}{hi}", "")
    m = re.match(r"\[ms\](.*?)\[fs\]", nm)
    return m.group(1) if m else nm

def mname(cid):
    return TREE[cid]["name"]

def family(ms, s):
    """A base skill with its modifiers: their lanes, plus the lane a modifier's conversion turns them into."""
    kids = [ms[c] for c in s["children"]]
    lanes = set(lanes_of(s)).union(*[lanes_of(k) for k in kids]) if kids else set(lanes_of(s))
    for k in kids + [s]:
        for fr, to, pc in k["conv"]:
            if LANE.get(fr) in lanes or (fr == "Physical" and s["weapon_pct"]):
                lanes |= lanes_from({to})
    return kids, lanes

def conv_kid(ms, s, lane):
    """The modifier whose conversion is what puts this family into the lane, if any."""
    for k in (ms[c] for c in s["children"]):
        for fr, to, pc in k["conv"]:
            if lane in lanes_from({to}) and lane not in lanes_of(s):
                return k["name"]
    return None

def uniq(xs):
    return list(dict.fromkeys(xs))

# ---------------------------------------------------------------- one dossier as data
# The same dict feeds the markdown (docs/dossiers/*.md) and the app (dossiers.js), so the two never drift.
def build(a, b):
    M = {a: mastery_skills(a), b: mastery_skills(b)}
    A, B = mname(a), mname(b)
    deal = {c: defaultdict(list) for c in M}
    amp = {c: defaultdict(list) for c in M}
    rrs = {c: defaultdict(list) for c in M}
    for c, ms in M.items():
        for s in ms.values():
            for l in amps_of(s):
                amp[c][l].append(s["name"])
            for t, k, v, _ in s["rr"]:
                for l in rr_lanes(t):
                    rrs[c][l].append(s["name"])
            if s["parent"] in ms:
                continue                                  # counted with its base below
            kids, lanes = family(ms, s)
            for l in lanes:
                if l in lanes_of(s):
                    deal[c][l].append({"n": s["name"]})
                else:
                    via = [k["name"] for k in kids if l in lanes_of(k) or any(l in lanes_from({t}) for _, t, _ in k["conv"])]
                    deal[c][l].append({"n": s["name"], "with": via})
    def strength(c, l):
        return len(deal[c][l]) + 0.5 * len(amp[c][l])
    scored = sorted(((strength(a, l) * strength(b, l) + len(set(rrs[a][l] + rrs[b][l])), l)
                     for l in LANES if strength(a, l) and strength(b, l)), reverse=True)
    shared = [l for _, l in scored]
    top = shared[:3]
    strong = [l for l in shared if min(strength(a, l), strength(b, l)) >= 1.5 or strength(a, l) + strength(b, l) >= 6]
    summons = {c: [s for s in M[c].values() if s["role"] == "summon"] for c in M}
    D = {"key": "".join(sorted((a, b))), "name": combo_name(a, b), "a": a, "b": b, "A": A, "B": B,
         "strong": strong, "thin": [l for l in shared if l not in strong],
         "solo": {c: [l for l in LANES if strength(c, l) >= 2 and l not in shared] for c in M},
         "exclusive": [{"n": s["name"], "t": c} for c in M for s in M[c].values() if s["exclusive"]],
         "pets": "both" if summons[a] and summons[b] else (a if summons[a] else b if summons[b] else None)}

    D["lanes"] = [{"lane": l, "w": [strength(a, l), strength(b, l)], "deal": [deal[a][l], deal[b][l]],
                   "boost": sorted(set(amp[a][l] + amp[b][l])), "rr": sorted(set(rrs[a][l] + rrs[b][l]))} for l in shared]

    def fam_entry(c, s, lane=None):
        kids, _ = family(M[c], s)
        e = {"n": s["name"], "t": c, "mods": [k["name"] for k in kids], "cd": s["cd"] or 0}
        ck = conv_kid(M[c], s, lane) if lane else None
        if ck: e["only"] = ck
        return e
    D["hotbar"] = []
    for l in top:
        mains, cds = [], []
        for c in M:
            for s in M[c].values():
                if s["role"] in ("attack", "default attack") and l in family(M[c], s)[1]:
                    (mains if (s["cd"] or 0) <= 2 else cds).append(fam_entry(c, s, l))
        D["hotbar"].append({"lane": l, "main": mains, "cd": cds})

    util = defaultdict(list)
    for c in M:
        for s in M[c].values():
            if s["role"] not in HOTBAR or s["parent"] in M[c]:
                continue                     # children ride on their base skill
            if s["role"] in ("attack", "default attack") and not (s["rr"] or s["deb"]):
                continue
            kids, _ = family(M[c], s)
            what = []
            rrt = sorted({t for t, *_ in s["rr"] + [x for k in kids for x in k["rr"]]})
            if rrt: what.append("RR " + "/".join(rrt))
            dbs = sorted(set(s["deb"]).union(*[set(k["deb"]) for k in kids])) if kids else s["deb"]
            if dbs: what.append(", ".join(dbs))
            kind = {"summon": "Summons", "transform": "Transform", "timed buff": "Timed buffs"}.get(s["role"]) or (
                "Debuff buttons" if what else "Other buttons")
            util[kind].append({"n": s["name"], "t": c, "cd": s["cd"] or 0, "what": "; ".join(what)})
    D["buttons"] = [{"kind": k, "items": util[k]} for k in
                    ("Debuff buttons", "Timed buffs", "Summons", "Transform", "Other buttons") if util[k]]

    D["always"] = []
    for c in M:
        for s in M[c].values():
            if s["role"] not in ("passive", "toggle", "proc", "WPS"):
                continue
            if s["role"] == "proc" and s["parent"] in M[c] and M[c][s["parent"]]["role"] in HOTBAR:
                continue   # rides on a button skill; listed there
            eff = [f"-{v:g}{'%' if k == '%' else ''} {t} resist" for t, k, v, _ in s["rr"]] + s["deb"]
            D["always"].append({"n": s["name"], "t": c, "kind": s["role"], "excl": s["exclusive"],
                                "on": M[c][s["parent"]]["name"] if s["parent"] in M[c] else None,
                                "deals": sorted(lanes_of(s)), "boosts": sorted(amps_of(s)), "eff": "; ".join(eff)})

    rows = []
    for c in M:
        for s in M[c].values():
            owner = M[c].get(s["parent"]) if s["role"] in CHILD_ROLES | {"proc"} and s["parent"] in M[c] else s
            how = "button" if owner["role"] in HOTBAR else "auto"
            via = owner["name"] if owner is not s else None
            for t, k, v, _ in s["rr"]:
                rows.append({"what": f"{t} resistance", "val": f"-{v:g}{'%' if k == '%' else ''}" + ("" if k == "%" else " flat"),
                             "n": s["name"], "via": via, "t": c, "how": how})
            for d in s["deb"]:
                rows.append({"what": d, "val": f"{s['debv'].get(d, 0):g}{DEB_UNIT.get(d, '')}", "n": s["name"],
                             "via": via, "t": c, "how": how})
    rows.sort(key=lambda r: (r["what"], r["n"]))
    D["debuffs"] = rows
    by = defaultdict(set)
    for r in rows:
        if r["what"].endswith("resistance"): by[r["what"]].add(r["t"])
    D["rrBoth"] = [t for t, cs in by.items() if len(cs) == 2]

    D["conv"] = []
    for c in M:
        for s in M[c].values():
            for fr, to, pc in s["conv"]:
                scope = "whole build" if s["role"] in GLOBAL_ROLES else (
                    f"only {M[c][s['parent']]['name']}" if s["parent"] in M[c] else "this skill")
                frl, tol = LANE.get(fr, fr), LANE.get(to, to)
                eff = []
                if tol in shared: eff.append(f"feeds shared {tol}")
                elif tol in LANES: eff.append(f"opens {tol}")
                if frl in shared: eff.append(f"drains shared {frl}")
                D["conv"].append({"n": s["name"], "t": c, "pct": pc, "from": fr, "to": to, "scope": scope,
                                  "eff": "; ".join(eff) or "neutral here"})

    D["petRows"], pet_lanes = [], {c: set() for c in M}
    for c in M:
        for s in summons[c]:
            pr = s["pet"] or dict(lanes=set(), rr=[], deb=[])
            kids = [M[c][k] for k in s["children"]]
            kp = [k["pet"] for k in kids if k.get("pet")]
            lanes = set(pr["lanes"]).union(*[p["lanes"] for p in kp])
            pet_lanes[c] |= lanes
            rr_ = sorted({t for t, *_ in pr["rr"]}.union(*[{t for t, *_ in p["rr"]} for p in kp]))
            deb = sorted(set(pr["deb"]).union(*[set(p["deb"]) for p in kp]))
            D["petRows"].append({"n": s["name"], "t": c, "lanes": sorted(lanes),
                                 "eff": "; ".join(x for x in ("RR " + "/".join(rr_) if rr_ else "", ", ".join(deb)) if x),
                                 "mods": [k["name"] for k in kids]})
    D["petShared"] = sorted(pet_lanes[a] & pet_lanes[b]) if summons[a] and summons[b] else None

    D["weapons"] = []
    for c in M:
        need = defaultdict(list)
        for s in M[c].values():
            if s["weap"] and s["role"] not in CHILD_ROLES:
                fams = sorted({WEAPON_FAMILY[x] for x in s["weap"] if x in WEAPON_FAMILY})
                key = " / ".join(fams) + (" + shield" if "Shield" in s["weap"] else "") if fams else (
                    "shield" if "Shield" in s["weap"] else "off-hand")
                need[key].append(s["name"])
        D["weapons"].append({"t": c, "needs": [{"k": k, "skills": v} for k, v in sorted(need.items())]})

    ge = next((e for e in GE["edges"] if {e["a"], e["b"]} == {A, B}), None)
    G = D["gear"] = {}
    if ge:
        g = ge["gear"]
        G["chase"] = []
        for l in top:
            dot = DOT_OF.get(l)
            dl = sorted({s["name"] for c in M for s in M[c].values() if dot and dot in s["dot"]})
            G["chase"].append({"lane": l, "dot": dot if dl else None, "src": dl[:6]})
        G["dual"] = [{"slot": slot, "items": uniq(v)} for slot, v in g["dual_mastery_items"].items()]
        G["rr"] = []
        for t, items in g.get("rr_items", {}).items():
            gl = {"Elemental (F/C/L)": {"Fire", "Cold", "Lightning"}, "Total": set(LANES)}.get(t, {t})
            if gl & set(top):
                G["rr"].append({"type": "All" if t == "Total" else t, "items": uniq(n for n, _ in items)[:6]})
        feed = g.get("conversion_creates", []) + g.get("conversion_negates", [])
        def conv(pred):
            return uniq(f"{x['src']} ({x['slot']}, {x['conv'].replace('->', ' to ')} {x['pct']}%)" for x in feed
                        if pred(x["conv"].split("->")[0], x["conv"].split("->")[1].replace(" (F/C/L)", "")))[:6]
        G["into"] = conv(lambda f, t: t in top and f not in top)
        G["between"] = conv(lambda f, t: f in top and t in top)
        G["out"] = conv(lambda f, t: f in top and t not in top)

    me = next((e for e in ME["edges"] if {e["a"], e["b"]} == {a, b}), None)
    D["devotions"] = [{"n": d["name"], "needs": d.get("requires") or "", "why": d["why"]}
                      for d in (me or {}).get("devotions", [])[:8]]
    return D

# ---------------------------------------------------------------- markdown view of the same data
def to_md(D):
    T = lambda c: D["A"] if c == D["a"] else D["B"]
    L = []
    w = L.append
    def dl(x):
        return x["n"] + (f" (with {', '.join(x['with'])})" if x.get("with") else "")
    def secs(v):
        return f"{v:g}s" if v else "none"
    w(f"# {D['name']} - {D['A']} + {D['B']}\n")
    w("*Combo dossier (DAT-4), generated by `tools/combo_dossiers.py` from the game records. Values are at the "
      "skill's top manual rank. Each skill's record is in the app's source list (`dossiers.js` records).*\n")
    w("## In short\n")
    if D["strong"]: w(f"- **Shared damage lanes, strongest first:** {', '.join(D['strong'])}.")
    if D["thin"]: w(f"- **Thin overlaps** (one tree barely touches them): {', '.join(D['thin'])}.")
    if not D["strong"] and not D["thin"]:
        w("- **No damage lane is fed by both trees.** The pairing works through debuffs, conversions or pets instead.")
    for c in (D["a"], D["b"]):
        if D["solo"][c]: w(f"- **{T(c)} alone** also brings: {', '.join(D['solo'][c])}.")
    if D["exclusive"]:
        w(f"- **Exclusive skills on offer:** {', '.join(x['n'] + ' (' + T(x['t']) + ')' for x in D['exclusive'])}. "
          "The game allows one: *\"Only one Exclusive Skill can be active at any one time.\"*")
    if D["pets"] == "both": w("- **Both trees summon pets** - a pet build is possible (see Pets).")
    elif D["pets"]: w(f"- **Pets come from {T(D['pets'])} only.**")
    w("\n## 1. Damage lanes both trees feed\n")
    if D["lanes"]:
        w(f"| Lane | Weight {D['A'][:4]}/{D['B'][:4]} | {D['A']} deals | {D['B']} deals | Boosts (both) | RR (both) |")
        w("|---|---|---|---|---|---|")
        for r in D["lanes"]:
            w(f"| **{r['lane']}** | {r['w'][0]:g} / {r['w'][1]:g} | {', '.join(map(dl, r['deal'][0])) or '-'} | "
              f"{', '.join(map(dl, r['deal'][1])) or '-'} | {', '.join(r['boost']) or '-'} | {', '.join(r['rr']) or '-'} |")
    w("\n## 2. The hotbar - the few buttons you press\n")
    def fl(e):
        mods = f" + {', '.join(e['mods'])}" if e["mods"] else ""
        cd = f", cooldown {secs(e['cd'])}" if e["cd"] else ""
        only = f" - {e.get('lane', '')}only with {e['only']}" if e.get("only") else ""
        return f"{e['n']}{mods} *({T(e['t'])}{cd})*{only}"
    for h in D["hotbar"]:
        w(f"**{h['lane']} lane**\n")
        w(f"- Main attack: {'; '.join(map(fl, h['main'])) or 'none in either tree - it comes from a weapon or a WPS'}")
        if h["cd"]: w(f"- Cooldown hitters: {'; '.join(map(fl, h['cd']))}")
        w("")
    for g in D["buttons"]:
        w(f"**{g['kind']}** (fit any lane)\n")
        for x in g["items"]:
            w(f"- {x['n']} *({T(x['t'])}, cooldown {secs(x['cd'])})*" + (f" - {x['what']}" if x["what"] else ""))
        w("")
    w("## 3. Always-on layer - no button needed\n")
    w("| Skill | Tree | Kind | Deals | Boosts | RR / debuffs |")
    w("|---|---|---|---|---|---|")
    for x in D["always"]:
        w(f"| {x['n']}{' (on ' + x['on'] + ')' if x['on'] else ''} | {T(x['t'])} | {x['kind']}"
          f"{' - **exclusive**' if x['excl'] else ''} | {', '.join(x['deals']) or '-'} | {', '.join(x['boosts']) or '-'} | {x['eff'] or '-'} |")
    w("\n## 4. Debuffs on the enemy\n")
    if D["debuffs"]:
        w("| Debuff | Top rank | Source | Tree | How |")
        w("|---|---|---|---|---|")
        for r in D["debuffs"]:
            w(f"| {r['what']} | {r['val']} | {r['n']}{' (via ' + r['via'] + ')' if r['via'] else ''} | {T(r['t'])} | {r['how']} |")
        if D["rrBoth"]:
            w(f"\nBoth trees lower: {', '.join(D['rrBoth'])}. (How same-type reductions stack is not yet traced in the "
              "game code; until it is, treat two sources of one type as possibly overlapping.)")
    w("\n## 5. Conversions - what reshapes the lanes\n")
    for x in D["conv"]:
        w(f"- **{x['n']}** ({T(x['t'])}): {x['pct']:g}% {x['from']} to {x['to']}, {x['scope']} - {x['eff']}")
    if not D["conv"]: w("No conversions in either tree.")
    if D["petRows"]:
        w("\n## 6. Pets\n")
        w("| Summon | Tree | Pet damage | Pet RR / debuffs | Pet modifiers |")
        w("|---|---|---|---|---|")
        for x in D["petRows"]:
            w(f"| {x['n']} | {T(x['t'])} | {', '.join(x['lanes']) or '-'} | {x['eff'] or '-'} | {', '.join(x['mods']) or '-'} |")
        if D["petShared"] is not None:
            w(f"\nShared pet lanes: {', '.join(D['petShared']) or 'none'}.")
    w("\n## 7. Weapons and gear\n")
    w("**Weapon needs** (skills that only work with certain weapons; everything else works with any):\n")
    for x in D["weapons"]:
        for n in x["needs"]: w(f"- {T(x['t'])}: {n['k']} - {', '.join(n['skills'])}")
        if not x["needs"]: w(f"- {T(x['t'])}: no weapon-locked skills")
    G = D["gear"]
    if G:
        w("\n**Stats to chase**\n")
        for x in G["chase"]:
            line = f"- {x['lane']}: +% {x['lane']} damage"
            if x["dot"] == x["lane"]: line += f" and duration ({x['dot']} sources: {', '.join(x['src'])})"
            elif x["dot"]: line += f", +% {x['dot']} damage and duration ({x['dot']} sources: {', '.join(x['src'])})"
            w(line)
        w(f"\n**Signature gear** (+skills to both {D['A']} and {D['B']}): "
          f"{'; '.join(d['slot'] + ': ' + ', '.join(d['items']) for d in G['dual']) or 'none'}\n")
        if G["rr"]:
            w("**Resistance reduction on gear for these lanes:**\n")
            for x in G["rr"]: w(f"- {x['type']}: {', '.join(x['items'])}")
            w("")
        for k, lbl in (("into", "Gear conversions into a shared lane"),
                       ("between", "Gear conversions between two shared lanes (concentrate damage in one)"),
                       ("out", "Gear conversions that pull damage out of a shared lane (avoid, or build around)")):
            if G[k]: w(f"**{lbl}:** {'; '.join(G[k])}\n")
    if D["devotions"]:
        w("## 8. Devotions that back the lanes\n")
        for d in D["devotions"]:
            w(f"- **{d['n']}** (needs {d['needs'] or 'nothing'}): {', '.join(d['why'])}")
        w("")
    return "\n".join(L)

def records():
    """Per mastery: every tree skill's role and record (the dossiers' source list)."""
    return {c: [[s["name"], s["role"], s["path"]] for s in mastery_skills(c).values()] for c in MASTERY_IDS}

def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")

def short(p):
    return p.replace("records/skills/", "")

def dump(cid):
    ms = mastery_skills(cid)
    for s in ms.values():
        print(f'{s["name"]:28} {s["role"]:14} {str(s["cls"]):38} T{s["tier"]} cd={s["cd"]} lanes={sorted(lanes_of(s))} '
              f'amp={sorted(amps_of(s))} rr={[(t,k,v) for t,k,v,_ in s["rr"]]} deb={s["deb"]} conv={s["conv"]} '
              f'weap={sorted(s["weap"])} excl={s["exclusive"]} parent={(rec(s["parent"]).get("name") if s["parent"] else "")}')

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump")
    ap.add_argument("--only")
    a = ap.parse_args()
    if a.dump:
        dump(a.dump); sys.exit()
    os.makedirs(OUT, exist_ok=True)
    allD = {}
    for x, y in itertools.combinations(MASTERY_IDS, 2):
        if a.only and combo_name(x, y).lower() != a.only.lower():
            continue
        D = build(x, y)
        allD[D["key"]] = D
        with open(os.path.join(OUT, slug(D["name"]) + ".md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(to_md(D))
    if not a.only:   # the app's copy: every combo plus the per-mastery source list
        js = json.dumps({"combos": allD, "records": records()}, separators=(",", ":"), ensure_ascii=False)
        with open(os.path.join(APP, "dossiers.js"), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"window.GD_DOSSIERS = {js};\n")
    print(f"wrote {len(allD)} dossier(s) to {OUT}" + ("" if a.only else " and dossiers.js"))
