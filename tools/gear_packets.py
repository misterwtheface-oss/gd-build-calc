#!/usr/bin/env python
"""gear_packets.py - facts packet per non-random gear unit (DAT-53, D-048, PLAN C7g).

A gear unit is an item family (every level band, base + Empowered / Mythical + Awakened tiers) of an Epic, Legendary
or monster infrequent, a medal, relic, component or augment; a set is its own unit. The packet is the deterministic
table a later prose brief sits on: the patterns D-048 tracks (+ to whole masteries, + to skills, skill modifiers,
granted skills, conversion, pet bonus, retaliation, racial bonus, set, slot / weapon gate, stat profile), each citing
record:field, and a link per touched skill to its mastery unit (unit_packets.unit_index). Links point at the unit's
file whether it is written yet or not, so `pull` brings in whatever unit objects exist at that moment: units written
later connect with no rebuild. Packets are internal (docs/gear, git-ignored, D-027 (5)).

  python tools/gear_packets.py                       # every unit -> docs/gear/<group>/<slug>.json + index files
  python tools/gear_packets.py --item "Riftwarped Grasp"
  python tools/gear_packets.py pull "Riftwarped Grasp"   # packet + its set + the linked mastery unit objects
"""
import argparse, hashlib, json, os, re, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import combo_dossiers as cd   # one skill / damage vocabulary, shared with the dossiers (G-consolidate)
import unit_packets as up     # one copy of the mastery unit boundaries

OUT = os.path.join(cd.APP, "docs", "gear")
UNITS = os.path.join(cd.APP, "docs", "units")
TABLE = lambda t: cd.jload(os.path.join(cd.EXT, "data", "tables", t + ".json"))
ITEMS = TABLE("items")
SETS = TABLE("sets")
PETB = TABLE("petbonus")
EXTRA = [("relic", TABLE("relics")), ("component", TABLE("components")), ("augment", TABLE("augments"))]

SLOT = {"ArmorProtective_Head": "head", "ArmorProtective_Chest": "chest", "ArmorProtective_Shoulders": "shoulders",
        "ArmorProtective_Hands": "hands", "ArmorProtective_Legs": "legs", "ArmorProtective_Feet": "feet",
        "ArmorProtective_Waist": "waist", "ArmorJewelry_Amulet": "amulet", "ArmorJewelry_Ring": "ring",
        "ArmorJewelry_Medal": "medal", "WeaponArmor_Shield": "shield", "WeaponArmor_Offhand": "caster off-hand"}
WEAPON = dict(cd.WEAPONS)
RARITY = {"Epic": "epic", "Legendary": "legendary", "Rare": "monster infrequent"}
TIER_STYLE = {"tagStyleUniqueTier2": "Empowered", "tagStyleUniqueTier3": "Mythical"}

def short(p):
    return re.sub(r"^records/|\.dbr$", "", p or "")

def cite(p, f):
    return f"{short(p)}:{f}"

def num(v, n=1):
    """Value at index n-1 (set bonuses are per piece count); scalars as they are."""
    if isinstance(v, list):
        return v[n - 1] if len(v) >= n and isinstance(v[n - 1], (int, float)) else 0
    return v if isinstance(v, (int, float)) else 0

def text(tag, default=None):
    return cd.TEXT.get(tag, default) if tag else default

def mastery_of(path):
    m = re.search(r"playerclass(\d\d)", path or "")
    return cd.mname(m.group(1)) if m and m.group(1) in cd.TREE else None

# ---------------------------------------------------------------- stat profile (lane reading of fixed stats)
RE_FLAT = re.compile(r"^offensive(Slow)?(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)Min$")
RE_PCT = re.compile(r"^offensive(Slow)?(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)Modifier$")
RE_BASE = re.compile(r"^offensiveBase(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)Min$")
RE_RES = re.compile(r"^defensive(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)(Resistance)?$")
PLAIN = [("characterAttackSpeedModifier", "attack speed %"), ("characterSpellCastSpeedModifier", "cast speed %"),
         ("characterTotalSpeedModifier", "total speed %"), ("characterRunSpeedModifier", "move speed %"),
         ("characterOffensiveAbility", "offensive ability"), ("characterOffensiveAbilityModifier", "offensive ability %"),
         ("characterDefensiveAbility", "defensive ability"), ("characterDefensiveAbilityModifier", "defensive ability %"),
         ("skillCooldownReduction", "cooldown reduction %"), ("offensiveCritDamageModifier", "crit damage %"),
         ("offensiveTotalDamageModifier", "all damage %"), ("characterLife", "health"),
         ("characterLifeModifier", "health %"), ("defensiveProtection", "armor"),
         ("characterStrength", "physique"), ("characterDexterity", "cunning"), ("characterIntelligence", "spirit"),
         ("characterManaRegenModifier", "energy regeneration %"), ("offensiveLifeLeechMin", "attack damage converted to health %")]

def dname(tok, slow):
    hit, dot = cd.DT[tok]
    return dot if slow else hit

def profile(r, src, n=1):
    """Damage types (hit and over-time sides apart), flat damage, speed, abilities, resists: what the fixed stats lean on."""
    pct, flat, res, plain, rr, deb = {}, {}, {}, {}, [], []
    sides = defaultdict(set)
    for f, v in r.items():
        x = num(v, n)
        if not x: continue
        if (m := RE_PCT.match(f)) or (m := RE_FLAT.match(f)):
            for l in cd.lanes_from({dname(m.group(2), m.group(1))}): sides[l].add("over time" if m.group(1) else "hit")
        if m := RE_PCT.match(f):
            pct[dname(m.group(2), m.group(1))] = dict(value=x, cite=cite(src, f))
        elif m := RE_FLAT.match(f):
            mx = num(r.get(f.replace("Min", "Max")), n)
            dur = num(r.get(f.replace("Min", "DurationMin")), n) if m.group(1) else 0
            flat[dname(m.group(2), m.group(1))] = dict(value=[x, mx] if mx else x, **({"seconds": dur} if dur else {}),
                                                     cite=cite(src, f))
        elif m := RE_RES.match(f):
            res[dname(m.group(1), False)] = x
        elif m := cd.RE_RR.match(f):
            rr.append(dict(type=m.group(1), kind=m.group(2).lower(), value=x, cite=cite(src, f)))
    for f, label in PLAIN:
        x = num(r.get(f), n)
        if x: plain[label] = x
    for f, label in cd.DEBUFFS:
        x = num(r.get(f), n)
        if x: deb.append(dict(debuff=label, value=x, cite=cite(src, f)))
    lanes = {l: sorted(s) for l, s in sorted(sides.items())}
    out = dict(lanes=lanes, pct=pct, flat=flat, stats=plain, resist=res, rr=rr, debuffs=deb)
    return {k: v for k, v in out.items() if v}

def conversions(r, src, n=1):
    out = []
    for sfx in ("", "2"):
        a, b = r.get("conversionInType" + sfx), r.get("conversionOutType" + sfx)
        if isinstance(a, str) and isinstance(b, str) and num(r.get("conversionPercentage" + sfx), n):
            out.append({"from": cd.CONV_NAME.get(a, a), "to": cd.CONV_NAME.get(b, b),
                        "pct": num(r.get("conversionPercentage" + sfx), n), "cite": cite(src, "conversionInType" + sfx)})
    return out

def retaliation(r, src, n=1):
    out = {}
    for f, v in r.items():
        if f.startswith("retaliation") and num(v, n) and not re.search(r"(Max|Chance|DurationMin)$", f):
            out[re.sub(r"^retaliation", "", f)] = dict(value=num(v, n), cite=cite(src, f))
    return out

def racial(r, src, n=1):
    races = r.get("racialBonusRace")
    if not races: return None
    races = races if isinstance(races, list) else [races]
    out = dict(races=[text("tag" + x, x) for x in races], cite=cite(src, "racialBonusRace"))
    for f, k in (("racialBonusPercentDamage", "damage %"), ("racialBonusPercentDefense", "damage taken reduced %"),
                 ("racialBonusAbsoluteDamage", "flat damage")):
        if num(r.get(f), n): out[k] = num(r.get(f), n)
    return out

# ---------------------------------------------------------------- skill links
_IDX = None
def links(path):
    """The mastery units holding a skill record (a shared modifier: several), each with its file state now."""
    global _IDX
    if _IDX is None: _IDX = up.unit_index()
    return _IDX.get(path) or []

MOD_KINDS = [  # (kind, field test) on an item-granted skill modifier record
    ("conversion", lambda f: f.startswith("conversionInType")),
    ("health leech", lambda f: f.startswith("offensiveLifeLeech") or f.startswith("offensiveSlowLifeLeach")),
    ("weapon damage", lambda f: f == "weaponDamagePct"),
    ("added damage", lambda f: bool(RE_FLAT.match(f)) and not f.startswith("offensiveSlow")),
    ("added damage over time", lambda f: bool(RE_FLAT.match(f)) and f.startswith("offensiveSlow")),
    ("damage %", lambda f: bool(RE_PCT.match(f)) or f in ("offensiveDamageMultModifier", "offensiveCritDamageModifier",
                                                          "offensiveTotalDamageModifier") or f.endswith("DurationModifier")),
    ("cooldown", lambda f: f in ("skillCooldownTime", "skillCooldownReduction", "skillCooldownReductionChance", "cooldownTime")),
    ("combo charge", lambda f: f.startswith("skillComboCharge")),
    ("healing", lambda f: f.startswith(("skillLifePercent", "skillLifeBonus"))),
    ("behaviour change", lambda f: f in ("overwriteBaseSkill", "lightningOverride", "lineEffectOverride", "modSpawnObjects")
                                   or f.startswith("spawnObjects")),
    ("weapon requirement", lambda f: f in {w for w, _ in cd.WEAPONS}),
    ("charges", lambda f: f == "cooldownCharges"),
    ("cooldown reset", lambda f: f.startswith("refreshCooldown")),
    ("duration reset", lambda f: f.startswith("refreshDuration")),
    ("projectile", lambda f: f.startswith("projectile")),
    ("area / targets", lambda f: f in ("skillTargetRadius", "skillTargetAngle", "skillTargetNumber", "explosionRadius")
                                 or f.startswith(("wave", "beam", "spark"))),
    ("summon limit", lambda f: f in ("petLimit", "petBurstSpawn")),
    ("pet skill", lambda f: f in ("petSkillName", "petChanges")),
    ("duration", lambda f: f == "skillActiveDuration"),
    ("energy cost", lambda f: f in ("skillManaCostReduction", "skillManaCost")),
    ("retaliation", lambda f: f.startswith("retaliation")),
    ("resistance reduction", lambda f: bool(cd.RE_RR.match(f)) or "ResistanceReduction" in f),
    ("debuff", lambda f: f in dict(cd.DEBUFFS)),
    ("speed", lambda f: f.startswith(("characterAttackSpeed", "characterSpellCastSpeed", "characterTotalSpeed", "characterRunSpeed"))),
    ("offensive ability", lambda f: f.startswith("characterOffensiveAbility")),
    ("defence", lambda f: f.startswith(("defensive", "damageAbsorption")) or f.startswith("characterLife") or f.startswith("characterDefensive")),
]
SKIP_MOD = {"templateName", "Class", "_group", "characterBaseAttackSpeedTag", "skillMaxLevel", "fxChanges",
            "skillChanceWeight", "projectileFXOverride", "warmUpEffectName", "conversionOutType", "conversionPercentage",
            "conversionOutType2", "conversionPercentage2"}

def mod_facts(mrec_path):
    r = cd.rec(mrec_path)
    kinds, fields = [], {}
    for f, v in r.items():
        if f in SKIP_MOD or v in (None, "", 0, [], "0"): continue
        base = re.sub(r"(Max|DurationMin|DurationMax)$", "Min", f) if not f.startswith("refresh") else f    # a range end or duration goes with its damage
        k = next((k for k, t in MOD_KINDS if t(base)), "other")
        if k not in kinds: kinds.append(k)
        fields[f] = num(v) if isinstance(v, list) else v
    out = dict(kinds=kinds, fields=fields)
    if c := conversions(r, mrec_path): out["conversion"] = c
    return out

TRIGGER = {"attack": "on attack", "anyhit": "when hit", "attackcrit": "on crit", "block": "on block",
           "kill": "on kill", "meleehit": "when hit by melee"}

def trigger(ctrl):
    c = short(ctrl).split("/")[-1]
    if not c: return dict(use="hotbar")
    if m := re.match(r"cast_@(self|enemy)on(\w+?)_(\d+)%", c):
        return dict(use="proc", trigger=TRIGGER.get(m.group(2), m.group(2)), chance=int(m.group(3)),
                    target="you" if m.group(1) == "self" else "enemy", cite=short(ctrl))
    if m := re.match(r"cast_@selfat(\d+)%health", c):
        return dict(use="proc", trigger=f"at {m.group(1)}% health", target="you", cite=short(ctrl))
    return dict(use="proc", trigger=c, cite=short(ctrl))

def granted(g, r, n=1):
    s = cd.analyse(g["path"])
    lanes = sorted(cd.lanes_from(s["hit"] | s["dot"]))
    out = dict(skill=g["name"], record=short(g["path"]), level=num(g.get("level"), n),
               **trigger(r.get("itemSkillAutoController")), lanes=lanes,
               sides=dict(hit=sorted(s["hit"]), overTime=sorted(s["dot"])))
    if s["rr"]: out["rr"] = s["rr"]
    if s["deb"]: out["debuffs"] = s["deb"]
    if s.get("cd"): out["cooldown"] = s["cd"]
    if s.get("petb"): out["pet"] = True
    return {k: v for k, v in out.items() if v not in ([], {}, None)}

def grants(r, src, n=1):
    """+ masteries, + skills, skill modifiers, granted skills, pet bonus, from the parsed skillGrants list."""
    G = dict(masteries=[], skills=[], modifiers=[], granted=[], petBonus=[])
    for g in r.get("skillGrants") or []:
        t, lvl = g["type"], num(g.get("level"), n)
        if t == "augmentMastery" and lvl:
            G["masteries"].append(dict(mastery=mastery_of(g["path"]) or g["name"], level=lvl,
                                       cite=cite(src, "augmentMasteryName*")))
        elif t == "augmentSkill" and lvl:
            G["skills"].append(dict(skill=g["name"], level=lvl, mastery=mastery_of(g["path"]),
                                    record=short(g["path"]), units=links(g["path"])))
        elif t == "modifiesSkill" and (num(r["itemSkillModifierControl"], n) if "itemSkillModifierControl" in r else True):
            G["modifiers"].append(dict(skill=g["name"], mastery=mastery_of(g["path"]), record=short(g["path"]),
                                       modifier=short(g["modifier"]), units=links(g["path"]), **mod_facts(g["modifier"])))
        elif t == "grantedSkill":
            if "itemSkillLevel" in r: lvl = num(r["itemSkillLevel"], n)   # a set grants it from a piece count on
            if lvl: G["granted"].append(dict(granted(g, r, n), level=lvl))
        elif t == "petBonus":
            pb = PETB.get(g["path"]) or {}
            G["petBonus"].append(dict(record=short(g["path"]), **profile(pb, g["path"]),
                                      **({"conversion": conversions(pb, g["path"])} if conversions(pb, g["path"]) else {})))
    return {k: v for k, v in G.items() if v}

_INVEST = None
def mastery_invest(m):
    """How many of a mastery's nodes a + to the whole mastery raises: it adds ranks only to nodes with points, so the
    real value follows the build's investment (user 2026-12-24). typical = median nodes the combo plans invest in that
    mastery (dossiers.js combos[].plans[].skills, the route planner's core + suggested fill); ceiling = every node."""
    global _INVEST
    if _INVEST is None:
        import statistics
        links("")
        node_m, nodes = defaultdict(set), defaultdict(set)
        for p, us in _IDX.items():
            for u in us:
                if "via" not in u: node_m[u["node"]].add(u["mastery"]); nodes[u["mastery"]].add(p)
        D = cd.load_js("dossiers.js")
        per = defaultdict(list)
        for c in D["combos"].values():
            for plan in c.get("plans") or []:
                cnt = defaultdict(int)
                for nm in plan.get("skills") or []:
                    for x in node_m.get(nm, ()): cnt[x] += 1
                for x, v in cnt.items(): per[x].append(v)
        _INVEST = {x: dict(typical=statistics.median(per[x]) if per[x] else None, ceiling=len(nodes[x]),
                           plans=len(per[x])) for x in nodes}
    return _INVEST.get(m) or dict(typical=None, ceiling=None, plans=0)

MOD_WEIGHT = 2   # a skill modifier changes one skill: more than a rank, far less than a whole mastery

def combos(G):
    """Which masteries and mastery pairs the item points at. A + to a whole mastery names the main mastery (D-049):
    it adds its level to every node with points, so it weighs level x the typical nodes a build invests there
    (mastery_invest; the ceiling, every node, is shown beside it but never reached);
    a + to one skill weighs its level, a modifier MOD_WEIGHT. Pairs rank by signal (both masteries boosted, then
    main mastery + skills from the other, then skills from both), then weight."""
    by = defaultdict(lambda: defaultdict(int))
    wt = defaultdict(int)
    ranks = {}
    for m in G.get("masteries", []):
        inv = mastery_invest(m["mastery"])
        by[m["mastery"]]["mastery bonus"] += m["level"]
        wt[m["mastery"]] += m["level"] * (inv["typical"] or 1)
        ranks[m["mastery"]] = dict(typical=m["level"] * (inv["typical"] or 1), ceiling=m["level"] * (inv["ceiling"] or 1),
                                   basis=f"median {inv['typical']} of {inv['ceiling']} nodes invested over {inv['plans']} combo plans")
    for s in G.get("skills", []):
        if s["mastery"]: by[s["mastery"]]["+ skills"] += 1; wt[s["mastery"]] += s["level"]
    for s in G.get("modifiers", []):
        if s["mastery"]: by[s["mastery"]]["modifiers"] += 1; wt[s["mastery"]] += MOD_WEIGHT
    touched = {m: dict(v, weight=wt[m], **({"masteryRanks": ranks[m]} if m in ranks else {})) for m, v in sorted(by.items(), key=lambda kv: (-wt[kv[0]], kv[0]))}
    main = [m for m in touched if "mastery bonus" in touched[m]]
    ids = {cd.mname(c): c for c in cd.MASTERY_IDS}
    SIG = ["both masteries boosted", "main mastery + skills from the other", "skills from both"]
    pairs = []
    ms = sorted(touched)
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            if a in ids and b in ids:
                bars = sum(x in main for x in (a, b))
                pairs.append(dict(combo=cd.combo_name(ids[a], ids[b]), masteries=[a, b], signal=SIG[2 - bars],
                                  weight=wt[a] + wt[b]))
    pairs.sort(key=lambda p: (SIG.index(p["signal"]), -p["weight"], p["combo"]))
    return touched, pairs, main

# ---------------------------------------------------------------- one record -> facts
def facts(r, src, n=1):
    G = grants(r, src, n)
    F = dict(G)
    if c := conversions(r, src, n): F["conversion"] = c
    if x := retaliation(r, src, n): F["retaliation"] = x
    if x := racial(r, src, n): F["racial"] = x
    if x := profile(r, src, n): F["profile"] = x
    touched, pairs, main = combos(G)
    if main: F["mainMastery"] = main
    if touched: F["masteriesTouched"] = touched
    if pairs: F["combos"] = pairs
    return F

def grant_keys(F):
    keys = set()
    for k in ("masteries", "skills", "modifiers", "granted", "petBonus"):
        for g in F.get(k, []):
            keys.add((k, g.get("mastery") if k == "masteries" else g.get("skill") or g.get("record"),
                      g.get("modifier") or ""))
    for c in F.get("conversion", []): keys.add(("conversion", c["from"], c["to"]))
    return keys

def delta(base, other):
    """What a tier adds or drops against the representative: grants and conversions by identity, not by numbers."""
    a, b = grant_keys(base), grant_keys(other)
    out = {}
    if b - a: out["adds"] = sorted(" / ".join(x for x in k if x) for k in b - a)
    if a - b: out["drops"] = sorted(" / ".join(x for x in k if x) for k in a - b)
    return out

# ---------------------------------------------------------------- families
def tier_of(p, r):
    if "/upgraded/" in p: return TIER_STYLE.get(r.get("itemStyleTag"), "upgraded")
    if "/awakened/" in p: return "Awakened"
    return "base"

def gear_kind(r):
    c = r.get("Class", "")
    if c in SLOT: return SLOT[c]
    w = c.split("_")[-1]
    return WEAPON.get(w, c)

def families():
    fam = defaultdict(list)
    for p, r in ITEMS.items():
        if r.get("name") and r.get("rarity") in RARITY and r.get("Class", "").startswith(("Armor", "Weapon")):
            grp = "medal" if r["Class"] == "ArmorJewelry_Medal" else ("weapon" if r["Class"].startswith("Weapon")
                                                                       else "armor")
            fam[(grp, RARITY[r["rarity"]], r["name"], r["Class"])].append((p, r))
    for grp, tab in EXTRA:
        for p, r in tab.items():
            if r.get("Class") in ("ItemArtifact", "ItemRelic", "ItemEnchantment"):
                fam[(grp, grp, r["name"])].append((p, r))
    return fam

def item_unit(key, recs):
    grp, rarity, name = key[:3]
    recs = sorted(recs, key=lambda pr: (tier_of(*pr) != "base", -(pr[1].get("levelRequirement") or 0), pr[0]))
    rp, r = recs[0]
    F = facts(r, rp)
    P = dict(unit=name, kind="gear", group=grp, rarity=rarity, slot=gear_kind(r) if grp in ("armor", "weapon", "medal") else grp,
             record=short(rp), levelRequirement=r.get("levelRequirement"))
    w = r.get("Class", "").split("_")[-1]
    if grp == "weapon":
        P["weapon"] = dict(type=WEAPON.get(w), family=cd.WEAPON_FAMILY.get(w, "off-hand"),
                           attackSpeed=r.get("characterBaseAttackSpeedTag"),
                           base={dname(m.group(1), False): [num(r[f]), num(r.get(f.replace("Min", "Max")))]
                                 for f in r if (m := RE_BASE.match(f)) and num(r[f])}
                           | ({"Physical": [num(r.get("offensivePhysicalMin")), num(r.get("offensivePhysicalMax"))]}
                              if num(r.get("offensivePhysicalMin")) else {}))
    if grp in ("component", "augment"):
        P["fitsSlots"] = sorted(k for k in ("head", "chest", "shoulders", "hands", "legs", "feet", "waist", "amulet",
                                            "ring", "medal", "shield", "offhand", "sword", "axe", "mace", "dagger",
                                            "scepter", "ranged1h", "ranged2h", "sword2h", "axe2h", "mace2h", "spear2h")
                                if r.get(k))
    if r.get("itemSetName"):
        sr = SETS.get(r["itemSetName"]) or {}
        P["set"] = dict(name=sr.get("name") or short(r["itemSetName"]), slug=cd.slug(sr.get("name") or short(r["itemSetName"])))
    for f, k in (("factionSource", "faction"), ("soulbound", "soulbound")):
        if r.get(f): P[k] = r[f]
    if "/faction/" in rp: P["source"] = "faction vendor"
    P["facts"] = F
    tiers = []
    for p, x in recs:
        t = dict(record=short(p), tier=tier_of(p, x), levelRequirement=x.get("levelRequirement"))
        d = delta(F, facts(x, p)) if p != rp else {}
        if d: t["delta"] = d
        tiers.append(t)
    P["tiers"] = tiers
    return P

def set_unit(sp, sr):
    name = sr.get("name") or short(sp)
    members = []
    for mp in sr.get("setMembers") or []:
        m = ITEMS.get(mp) or {}
        members.append(dict(item=m.get("name"), slot=gear_kind(m), record=short(mp), slug=cd.slug(m.get("name") or short(mp))))
    lens = [len(v) for v in sr.values() if isinstance(v, list) and v and isinstance(v[0], (int, float))]
    lens += [len(g["level"]) for g in sr.get("skillGrants") or [] if isinstance(g.get("level"), list)]
    bonuses, prev = [], None
    for n in range(1, (max(lens) if lens else len(members)) + 1):
        F = facts(sr, sp, n)
        for k in ("combos", "masteriesTouched", "mainMastery"): F.pop(k, None)
        key = json.dumps(F, sort_keys=True)
        if F and key != prev: bonuses.append(dict(pieces=n, **F))
        prev = key
    allG = {k: [g for b in bonuses for g in b.get(k, [])] for k in ("masteries", "skills", "modifiers")}
    touched, pairs, main = combos(allG)
    P = dict(unit=name, kind="set", group="set", record=short(sp), members=members, bonuses=bonuses)
    if main: P["mainMastery"] = main
    if touched: P["masteriesTouched"] = touched
    if pairs: P["combos"] = pairs
    return P

def finish(P):
    P["hash"] = hashlib.sha1(json.dumps(P, sort_keys=True).encode()).hexdigest()[:12]
    return P

def unit_files(P):
    """Every mastery unit file a gear packet links to (from + skills and modifiers, set bonuses included)."""
    out = set()
    def walk(o):
        if isinstance(o, dict):
            for u in o.get("units") or []: out.add(u["file"])
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(P)
    return sorted(out)

# ---------------------------------------------------------------- gear brief (D-052, user 2026-12-26)
# Same shape as the mastery unit brief (unit_packets.BRIEF): JSON served to the writing agent as is, the packet is its
# table. A skill modifier is written in that skill's own terms, so the brief carries each linked unit's signed-off
# primary text (skillTerms); combos stay in the table, never in prose.
GEAR_COMMON = dict(
    stance=["Whole mastery first (D-049): a + to a whole mastery names the item's main mastery; + to single skills or "
            "a modifier from another mastery is a real, viable support but secondary.",
            "Defence: resistances only, one plain line ('Defence: ...'); do not weigh Defensive Ability or health.",
            "Name exactly the lanes a +% raises (profile.pct); write Elemental as Elemental where the record says so.",
            "A granted proc deals its own damage with the wearer's stats; say its trigger and chance (granted.trigger, "
            "chance), never how often it fires in practice."],
    style=["write resistance reduction as 'RR' (e.g. 'Pierce RR'), never 'cut' or 'lowers'"],
    mustNot=["judge worth or rank the item against other items ('worth it', 'best', 'weak', 'BiS')",
             "state a number or mechanic not in the table",
             "name other items, devotions or class combos (combos live in the table)",
             "mention random affixes (only the item's fixed part is in scope, D-048)"],
)
GEAR_BRIEF = dict(
    intent="Say what this item does for a build: the mastery it mainly serves, the skills it raises or changes, the "
           "damage it leans to (lanes, hit vs over time, attack vs cast), then what each higher tier adds or drops. "
           "Role, never worth.",
    limits=dict(mainChars=300, tierChars=150),
    mustCover=dict(
        main=["+ to a whole mastery first: that is its main mastery (facts.mainMastery, facts.masteries)",
              "+ skills grouped by mastery, as secondary support (facts.skills)",
              "each skill modifier in that skill's own terms, from its unit write-up (skillTerms), e.g. 'turns Bloody "
              "Pox to Vitality'",
              "a granted skill: hotbar or proc, trigger and chance, the damage it deals (facts.granted)",
              "stats as one set of lanes, hit vs over time (facts.profile); an item-wide conversion (facts.conversion); "
              "pet bonus, retaliation and racial bonus when present",
              "set membership by name only (set.name): the set's own brief carries its bonuses"],
        tier=["what the tier adds or drops (tiers[i].delta) and whether that moves its main mastery or its lanes"]),
    output=dict(main=dict(text="<=300 chars", evidence=["table key or cite"]),
                tiers=[dict(tier="Mythical / Empowered / Awakened (only tiers with a delta)", text="<=150 chars",
                            evidence=["table key or cite"])]),
    **GEAR_COMMON,
)
SET_BRIEF = dict(
    intent="Say what the full set builds toward: the mastery it mainly serves, the skills it raises or changes and the "
           "damage it leans to, then per bonus step what that step adds. Role, never worth.",
    limits=dict(mainChars=300, stepChars=150),
    mustCover=dict(
        main=["the main mastery (mainMastery) and the skills it raises, grouped by mastery, across all steps",
              "the damage lanes and kind the full set leans to"],
        step=["what that bonus step adds (stepAdds[i]; bonuses[i] is the running total): + masteries / skills, modifiers in the skill's own terms "
              "(skillTerms), granted skills with trigger and chance, conversion, +% lanes, retaliation"]),
    output=dict(main=dict(text="<=300 chars", evidence=["table key or cite"]),
                steps=[dict(pieces="n (every bonuses[i].pieces)", text="<=150 chars", evidence=["table key or cite"])]),
    **GEAR_COMMON,
)

def skill_terms(P):
    """Each linked mastery unit's signed-off primary text: the words a modifier on it is written in."""
    out = {}
    for f in unit_files(P):
        w = load_unit(f) or {}
        wu = w.get("writeup")
        out[f] = wu["primary"]["text"] if wu else "not written yet"
    return out

def added(prev, cur):
    """What cur holds that prev does not (a changed value counts whole): a set step's own bonus, not its running total."""
    if isinstance(cur, dict) and isinstance(prev, dict):
        out = {k: (added(prev[k], v) if k in prev else v) for k, v in cur.items() if prev.get(k) != v}
        return {k: v for k, v in out.items() if v not in ({}, [], None)}
    if isinstance(cur, list) and isinstance(prev, list):
        return [x for x in cur if x not in prev]
    return cur

def brief(P):
    B = dict(brief=P["kind"], unit=P["unit"], group=P["group"], packet=P["hash"],
             **(SET_BRIEF if P["kind"] == "set" else GEAR_BRIEF))
    B["table"] = {k: v for k, v in P.items() if k not in ("hash", "file", "unit", "kind", "group")}
    if P["kind"] == "set":
        # bonuses[] are running totals (the game's own tooltip); each step line writes only what its step adds
        B["table"]["stepAdds"] = [dict(added(a, b), pieces=b["pieces"]) for a, b in zip([{}] + P["bonuses"], P["bonuses"])]
    B["skillTerms"] = skill_terms(P)
    return B

def build(only=None):
    os.makedirs(OUT, exist_ok=True)
    index, by_unit, n = {}, defaultdict(list), 0
    todo = [("item", k, v) for k, v in families().items()] + [("set", sp, sr) for sp, sr in SETS.items()]
    for kind, k, v in todo:
        name = (k[2] if kind == "item" else v.get("name")) or ""
        if only and name.lower() != only.lower(): continue
        P = finish(item_unit(k, v) if kind == "item" else set_unit(k, v))
        slug = cd.slug(P["unit"])
        rel = f"{P['group']}/{slug}"
        if rel in index:                                  # same name in two slots (a ring and an amulet): keep both
            rel = f"{P['group']}/{slug}_{cd.slug(P.get('slot') or P['record'].split('/')[-1])}"
        P["file"] = rel
        os.makedirs(os.path.join(OUT, P["group"]), exist_ok=True)
        with open(os.path.join(OUT, rel + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(P, f, indent=1, ensure_ascii=False)
        with open(os.path.join(OUT, rel + ".brief.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(brief(P), f, indent=1, ensure_ascii=False)
        index[rel] = dict(unit=P["unit"], group=P["group"], rarity=P.get("rarity"), slot=P.get("slot"),
                          hash=P["hash"], combos=[c["combo"] for c in (P.get("facts") or P).get("combos", [])][:5])
        for u in unit_files(P): by_unit[u].append(rel)
        n += 1
    if not only:
        with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(index, f, indent=1, ensure_ascii=False, sort_keys=True)
        with open(os.path.join(OUT, "by_unit.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(dict(note="mastery unit file -> gear units touching it (+ skills / modifiers)",
                           units={k: sorted(v) for k, v in sorted(by_unit.items())}), f, indent=1, ensure_ascii=False)
    return n, index

def load_unit(file):
    """The mastery unit's objects present now: write-up, brief, facts packet (each only if written)."""
    out = {}
    for k, sfx in (("writeup", ".writeup.json"), ("brief", ".brief.json"), ("packet", ".json")):
        p = os.path.join(UNITS, file + sfx)
        if os.path.exists(p): out[k] = cd.jload(p)
    return out or None

def pull(name):
    hits = [rel for rel, e in cd.jload(os.path.join(OUT, "index.json")).items() if e["unit"].lower() == name.lower()]
    if not hits: sys.exit(f"no gear unit {name!r} (build first: python tools/gear_packets.py)")
    out = []
    for rel in hits:
        P = cd.jload(os.path.join(OUT, rel + ".json"))
        res = dict(gear=P)
        if P.get("set"):
            sp = os.path.join(OUT, "set", P["set"]["slug"] + ".json")
            if os.path.exists(sp): res["set"] = cd.jload(sp)
        files = sorted(set(unit_files(P)) | set(unit_files(res.get("set") or {})))
        res["units"] = {f: (load_unit(f) or "not written yet") for f in files}
        out.append(res)
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", choices=["build", "pull"], default="build")
    ap.add_argument("name", nargs="?")
    ap.add_argument("--item")
    a = ap.parse_args()
    if a.cmd == "pull":
        sys.stdout.reconfigure(encoding="utf-8")
        json.dump(pull(a.name), sys.stdout, indent=1, ensure_ascii=False)
    else:
        n, _ = build(a.item)
        print(f"wrote {n} gear packet(s) to {OUT}")
