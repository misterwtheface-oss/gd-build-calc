#!/usr/bin/env python
"""combo_dossiers.py - one dossier per Grim Dawn combination class (DAT-4, PLAN C4b).

Reads the shipped skill trees (data.js: tree membership, modifier -> base links, exclusive flags) and the
game records (../_gd_extract/data/tables/skills.json), plus the extract's gear and devotion models
(data/model/gear_edges.json, mastery_edges.json). For each of the 45 mastery pairs it writes
docs/dossiers/<slug>.md: where the two trees overlap as a build - damage lanes, the few hotbar skills
versus the always-on ones, debuffs, conversions, weapons, gear, devotions. Every skill line cites its record.

  python tools/combo_dossiers.py                 # all 45 combos + 9 single masteries (DAT-6)
  python tools/combo_dossiers.py --only Ritualist # one (sample); --only Soldier = a single mastery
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
IR = jload(os.path.join(EXT, "data", "model", "item_requirements.json"))   # Physique/Cunning/Spirit per item, from code
ITEMS = jload(os.path.join(EXT, "data", "tables", "items.json"))
ITEMS.update(jload(os.path.join(EXT, "data", "tables", "relics.json")))   # relics (the 14th slot) have their own table
def load_js(name):
    """The JSON object inside one of the app's generated .js files (data.js, dossiers.js)."""
    js = open(os.path.join(APP, name), encoding="utf-8").read()
    return json.loads(js[js.index("{"):js.rstrip().rstrip(";").rindex("}") + 1])

DATA = load_js("data.js")
TREE = DATA["skilltree"]["classes"]

def full_skill(p):
    """data.js ships skill paths without "records/skills/" and ".dbr" (UX-24); the record path back."""
    return f"records/skills/{p}.dbr" if p else None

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
                   r"ResistanceReduction(Absolute|Percent)Min$")
# offensive<Type>ReductionPercentMin without 'Resistance' lowers the enemy's damage of that type, not its resistance
# (Game.dll tooltip order: Dur_PhysicalReductionPercent sits with Dur_TotalDamageReductionPercent, apart from
# Dur_PhysicalResistanceReductionPercent; SKILL_TOOLTIP_ORDER.md #84-#90): Focused Gaze, Nullification
RE_CONV = re.compile(r"^conversionInType(\d*)$")
CONV_NAME = {"Physical": "Physical", "Pierce": "Pierce", "Fire": "Fire", "Cold": "Cold", "Lightning": "Lightning",
             "Poison": "Acid", "Life": "Vitality", "Aether": "Aether", "Chaos": "Chaos", "Bleeding": "Bleeding",
             "Elemental": "Elemental"}
# defensiveElementalResistance is its own field (Aura of Censure's debuff: -30% Elemental at soft cap)
DEF_RES = re.compile(r"^defensive(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)(?:Resistance)?$")
DEBUFFS = [  # field -> plain label (enemy debuffs other than resist reduction)
    ("offensiveTotalDamageReductionPercentMin", "-% enemy damage"),
    ("offensivePhysicalReductionPercentMin", "-% enemy Physical damage"),
    ("offensiveElementalReductionPercentMin", "-% enemy Elemental damage"),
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

# dual-wield / hand-state flags -> mask, as SkillProfile loads them: 1 dual melee, 0x40 dual ranged (bits that also
# enable dual wielding when the skill is allocated)
HAND_FLAGS = {"dualWieldOnly": 0x1, "dualRangedOnly": 0x40, "dualRangedOrRanged2hOnly": 0x44,
              "dualRangedOrAllRangedOnly": 0xc4, "shieldNoRanged": 0x22}

# ---------------------------------------------------------------- role of a tree node (record Class)
sys.path.insert(0, os.path.join(EXT, "tools"))
from gd_roles import role_of, HOTBAR, GLOBAL_ROLES, BUFF_ROLES   # one copy, shared with the synergy graph

def at_rank(v, n):
    """Value at rank n (arrays are per rank; 0 below rank 1)."""
    if n < 1: return 0
    if isinstance(v, list):
        nums = [x for x in v[:n] if isinstance(x, (int, float))]
        return nums[-1] if nums else 0
    return v if isinstance(v, (int, float)) else 0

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
    hit, dot, pct, dpct, rr, deb, conv, weap = set(), set(), set(), set(), [], [], [], set()
    debv = {}
    rrdur, pctv = {}, {}                               # seconds each resistance reduction lasts; +% per damage type
    weapon_pct = 0
    cd = mana = dur = 0
    petb = False                                       # a petBonusName: the skill also buffs every pet
    hands = 0
    pctall = 0                                         # '+% to All Damage' (user 2026-12-22: all damage counts)
    for p, r in recs:
        if not r.get("offensiveTotalDamageModifierChance"):
            pctall = max(pctall, top(r.get("offensiveTotalDamageModifier")))
        is_debuf = "Debuf" in str(r.get("Class", "")) or "debuf" in p.lower()
        for f, v in r.items():
            m = RE_DMG.match(f)
            if m and top(v):
                slow, tok, kind = m.groups()
                h, d = DT[tok]
                if kind == "Modifier":                # +% Fire raises Fire hits only, +% Burn the Burn only (see AMP_SIDES)
                    (dpct if slow and d and d != h else pct).add(d if slow and d else h)
                    k_ = d if slow and d else h
                    pctv[k_] = max(pctv.get(k_, 0), top(v))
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
                rrdur[t] = max(rrdur.get(t, 0), top(r.get(f.replace("Min", "DurationMin"))))
                continue
            m = DEF_RES.match(f)
            if m and is_debuf and top(v) < 0:          # a debuff that lowers the enemy's resistance
                rr.append((CONV_NAME[m.group(1)].replace("Acid", "Acid"), "flat (debuff)", -top(v), p))
                t_ = CONV_NAME[m.group(1)]
                rrdur[t_] = max(rrdur.get(t_, 0), top(r.get("skillActiveDuration")))
        for f, lbl in DEBUFFS:
            if top(r.get(f)):
                deb.append(lbl)
                debv[lbl] = max(debv.get(lbl, 0), top(r.get(f)))
        if top(r.get("weaponDamagePct")): weapon_pct = max(weapon_pct, top(r.get("weaponDamagePct")))
        if r.get("petBonusName"): petb = True
        for k in range(0, 3):
            sfx = "" if k == 0 else str(k + 1)
            a, b, pc = r.get("conversionInType" + sfx), r.get("conversionOutType" + sfx), top(r.get("conversionPercentage" + sfx))
            if a and b and pc:
                conv.append((CONV_NAME.get(a, a), CONV_NAME.get(b, b), pc))
        for f, lbl in WEAPONS:
            if r.get(f) == 1: weap.add(f)
        for f, m in HAND_FLAGS.items():                # dual / hand-state mask (UX-11; SkillProfile loader)
            if r.get(f) == 1: hands |= m
        cd = cd or top(r.get("skillCooldownTime"))
        mana = mana or top(r.get("skillManaCost"))
        dur = dur or top(r.get("skillActiveDuration"))
    rr = sorted({(t, k, v, p) for t, k, v, p in rr}, key=lambda x: (x[0], x[1]))
    return dict(hit=hit, dot=dot, pct=pct, dpct=dpct, rr=rr, deb=sorted(set(deb)), debv=debv, conv=conv, weap=weap,
                rrdur=rrdur, pctv=pctv, weapon_pct=weapon_pct, cd=cd, mana=mana, dur=dur, petb=petb, hands=hands,
                pctall=pctall)

# ---------------------------------------------------------------- pets (pets.json: abilities + summonedBy)
PETS = jload(os.path.join(EXT, "data", "tables", "pets.json"))
PET_MOD_CLASSES = ("Skill_Modifier", "Skill_Transmuter")
PET_ABILITIES = defaultdict(set)   # summon skill path -> the pets' own class skill records
PET_SKILL_OWNER = {}               # pet skill record -> summon skill path
for _pp, _pr in PETS.items():
    for _sb in _pr.get("summonedBy") or []:
        for _ab in _pr.get("abilities") or []:
            ap_ = _ab.get("path") or ""
            if re.search(r"/playerclass\d+/pets/", ap_) and "/modifier_" not in ap_:
                if rec(ap_).get("Class") not in PET_MOD_CLASSES:   # a pet-side modifier is not the pet's own skill
                    PET_ABILITIES[_sb["path"]].add(ap_)
                PET_SKILL_OWNER.setdefault(ap_, _sb["path"])
# A pet-side modifier modifies the nearest plain skill listed before it on the pet (SkillManager::LoadSkills walks
# skillName1..N; CreateAndLoadSkill @0x1043c0a0 keeps the last non-modifier skill and attaches each Skill_Modifier to
# it; PROCEDURAL_MAP §13). pets.json abilities keep that slot order. Arcane Empowerment -> Barrier (the seal's ally
# buff), Artifact Handling -> each rune's burst.
PET_MOD_PARENT = {}
for _pr in PETS.values():
    _last = None
    for _ab in _pr.get("abilities") or []:
        ap_ = _ab.get("path") or ""
        if rec(ap_).get("Class") in PET_MOD_CLASSES:
            if _last: PET_MOD_PARENT.setdefault(ap_, _last)
        else:
            _last = ap_

def pet_mod_ally_buff(ps):
    """The pet skill name a pet-side modifier strengthens when that skill is a buff on allies (a toggled radius aura
    whose buff is SkillBuff_Passive, e.g. Barrier), else None: its fields then go to allies inside the aura as a
    buff that counts like gear; for the player that +% also reaches the summon's own hits, which use the owner's
    stats (PROCEDURAL_MAP §7, §13), so it is never the summon's own added damage."""
    par = PET_MOD_PARENT.get(ps)
    pr = rec(par) if par else {}
    if pr.get("Class") == "Skill_BuffRadiusToggled" and rec(pr.get("buffSkillName")).get("Class") == "SkillBuff_Passive":
        b = rec(pr["buffSkillName"])
        return TEXT.get(b.get("skillDisplayName"), b.get("skillDisplayName"))
    return None
# A summon whose creatures are all PetPlayerScaling is not a pet build: Game.dll's PetPlayerScaling overrides every
# Pet::ContributeMisc* with the plain Character one, so the owner's "to all pets" pool never reaches it, and
# CreateUISummaryText @ 102dc480 drops the pet-bonus lines for it (runes, mines, totems, Wind Devil, Blade Spirit,
# Guardian of Empyrion). Skill::CollectCombatParameters @ 0x103c6e10 swaps such a caster for its owner, so its hits
# take the player's own bonuses (PROCEDURAL_MAP.md section 7): its creatures' damage is counted as the skill's own.
_spawn_cls = defaultdict(set)
for _pp, _pr in PETS.items():
    for _sb in _pr.get("summonedBy") or []:
        _spawn_cls[_sb["path"]].add(_pr.get("class"))
PLAYER_SCALED = {p for p, cs in _spawn_cls.items() if cs == {"PetPlayerScaling"}}

def pet_profile(paths):
    hit, dot, pct, dpct, rr, deb, debv = set(), set(), set(), set(), [], set(), {}
    for p in paths:
        a = analyse(p)
        hit |= a["hit"]; dot |= a["dot"]; pct |= a["pct"]; dpct |= a["dpct"]; rr += a["rr"]; deb |= set(a["deb"])
        for k, v in a["debv"].items(): debv[k] = max(debv.get(k, 0), v)
    return dict(lanes=lanes_from(hit | dot), rr=rr, deb=sorted(deb), debv=debv, hit=hit, dot=dot, pct=pct, dpct=dpct)

def lanes_from(types):
    out = set()
    for t in types:
        l = LANE[t]
        out |= {"Fire", "Cold", "Lightning"} if l == "Elemental" else {l}
    return out

# AMP_SIDES: a lane is a hit type and its damage over time, sharing one resistance (the hit and DoT leaves run the same
# ReduceDamage @ 0x100d79d0, matched on the type). A +% bonus is one side only: +% Fire makes CombatAttributeAbsDamageMod,
# whose Execute calls ModifyAbsoluteDamage, a no-op on CombatAttributeDurDamage (Burn); +% Burn makes DurDamageMod,
# which only DoTs take. +% Elemental makes three hit mods (F/C/L), no DoT ones; only +% All Damage
# (DamageAttributeAbsMod_TotalDamageModifier) makes both. Flat Elemental is one third each to F/C/L hits
# (DamageAttributeAbs_ElementalDamage, x0.3333). The records agree: 1243 give +% Fire and +% Burn at equal values.
LANE_TYPES = defaultdict(set)
for _t, _l in LANE.items():
    if _t != "Elemental": LANE_TYPES[_l].add(_t)

def amp_types(s):
    """Damage types (game names) a global skill raises: its +% types, and for a buff the flat damage it adds."""
    if not s.get("global", s["role"] in GLOBAL_ROLES):
        return set()
    ts = set(s["pct"]) | set(s["dpct"]) | ((s["hit"] | s["dot"]) if s.get("buff") else set())
    if s.get("pctall"): ts |= {t for t in LANE if t != "Elemental"}   # +% to all damage raises every type
    return {y for t in ts for y in ({"Fire", "Cold", "Lightning"} if t == "Elemental" else {t})}

def partial_amps(s):
    """Lane -> the types of it this skill raises, for lanes it raises only in part (+% Fire: Fire hits, not Burn)."""
    out = defaultdict(set)
    for t in amp_types(s): out[LANE[t]].add(t)
    return {l: ts for l, ts in out.items() if ts != LANE_TYPES[l]}

def part_words(ts):
    """"Burn only" / "hits only" for a partial boost."""
    dots = [t for t in ts if t in DOT_HIT or t == "Bleeding"]
    return f"{_and(sorted(dots))} only" if dots else "hits only"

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
        dmg = a["hit"] or a["dot"] or a["pct"] or a["dpct"] or a["weapon_pct"]
        if re.match(r"Skill_Attack(Buff|ProjectileDebuf)", r.get("Class") or ""):
            role = "debuff" if (a["rr"] or a["deb"]) else "attack"   # curses vs drain-style attacks
        if role == "attack" and not dmg and not a["rr"] and not a["deb"]:
            role = "timed buff"                                      # e.g. a link/shield with no damage
        out[n["skill"]] = dict(name=n["name"], path=n["skill"], role=role, cls=r.get("Class"), tier=n.get("tier", 1),
                               # the base it rides on; a game prerequisite on a skill of its own (Feral Hunger -> Brute
                               # Force) is a need, not a base
                               parent=None if n.get("requiresGame") and role not in CHILD_ROLES else n.get("requires"),
                               # what the game makes it need first (skillDependancy: Feral Hunger -> Brute Force); any = one of
                               needs=n.get("requiresAll") or n.get("requiresAny") or ([n["requires"]] if n.get("requires") else []),
                               needsAll=bool(n.get("requiresAll")) or not n.get("requiresAny"),
                               exclusive=bool(n.get("exclusive")), x=n["x"], y=n["y"],
                               # DAT-19: a form with its own hotbar set (activeSkillSet: Wereraven, Werewolf) "cannot use
                               # default weapon attacks or weapon pool skills" (record text; PlayerHotSlotCtrl::SetActiveSkillSet)
                               formLock=role == "transform" and bool(r.get("activeSkillSet")),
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
            s["allyBuff"] = pet_mod_ally_buff(ps) if ps else None
            s["pet"] = None if s["allyBuff"] else pet_profile([ps] if ps else [])
    # a player-scaled summon (PLAYER_SCALED) and its modifiers: the creatures' damage, RR and debuffs are the skill's own
    for s in out.values():
        par = out.get(s["parent"])
        if s["role"] == "summon" and s["path"] in PLAYER_SCALED:
            s["scaled"] = True
        elif s["role"] == "pet modifier" and par and par["path"] in PLAYER_SCALED:
            s["scaled"] = True
        if s.get("scaled") and s["pet"]:
            pp = s["pet"]
            s["hit"] |= pp["hit"]; s["dot"] |= pp["dot"]; s["rr"] = list(s["rr"]) + pp["rr"]
            # a pet-side modifier's +% is local to the creature skill it attaches to (Heavy Ordnance, Hellfire Mine)
            s["pct"] = set(s["pct"]) | pp["pct"]; s["dpct"] = set(s["dpct"]) | pp["dpct"]
            # its negative defensive* merge into that skill's debuff like a modifier of a debuff skill (MergeDefense
            # @0x100d96f0): Hellfire Mine's Chaos / Aether RR rides the Thermite Mine flare's SkillBuff_Debuf
            ps = rec(s["path"]).get("petSkillName") if s["role"] == "pet modifier" else None
            if ps and par and any("Debuf" in str(r.get("Class")) for a_ in PET_ABILITIES.get(par["path"], [])
                                  for _, r in chain(a_)):
                have = {(t, k) for t, k, _, _ in s["rr"]}
                for p_, r in chain(ps):
                    for f, v in r.items():
                        m = DEF_RES.match(f)
                        if m and top(v) < 0 and (CONV_NAME[m.group(1)], "flat (debuff)") not in have:
                            s["rr"] = list(s["rr"]) + [(CONV_NAME[m.group(1)], "flat (debuff)", -top(v), p_)]
            s["deb"] = list(dict.fromkeys(list(s["deb"]) + pp["deb"]))
            for k, v in pp["debv"].items(): s["debv"][k] = max(s["debv"].get(k, 0), v)   # values with the debuffs
            s["pet"] = None
    for s in out.values():
        par = out.get(s["parent"])
        s["global"] = s["role"] in GLOBAL_ROLES or bool(par and s["role"] in CHILD_ROLES and par["role"] in GLOBAL_ROLES)
        # a buff/aura/passive (or a modifier on one) adds its flat damage to every attack: a boost, not a hit
        s["buff"] = s["role"] in BUFF_ROLES or bool(par and s["role"] in CHILD_ROLES and par["role"] in BUFF_ROLES)
        # an aura whose buff is a debuff on enemies (Aura of Censure: SkillBuff_Debuf, a hit each second, PROCEDURAL_MAP
        # §12) deals its damage; it is not a boost
        if s["buff"] and is_debuff_aura(s["path"]): s["buff"] = False
        # negative defensive* on a modifier of a debuff skill lowers the enemy's resistance: the modifier merges into
        # the base's SkillBuff_Debuf (MergeDefense @0x100d96f0); analyse() reads them only where the Class says Debuf
        # (Death Sentence, Vulnerability, Night's Chill, Absolute Zero; gap 419427e3)
        if par and s["role"] in CHILD_ROLES and any("Debuf" in str(r.get("Class")) for _, r in chain(par["path"])):
            have = {(t, k) for t, k, _, _ in s["rr"]}
            for p_, r in chain(s["path"]):
                for f, v in r.items():
                    m = DEF_RES.match(f)
                    if m and top(v) < 0 and (CONV_NAME[m.group(1)], "flat (debuff)") not in have:
                        s["rr"] = list(s["rr"]) + [(CONV_NAME[m.group(1)], "flat (debuff)", -top(v), p_)]
    for s in out.values():
        s["children"] = []
    for s in out.values():
        if s["parent"] and s["parent"] in out:
            out[s["parent"]]["children"].append(s["path"])
    return out

def is_debuff_aura(path):
    r = rec(path)
    return r.get("Class") == "Skill_BuffRadiusToggled" and "Debuf" in str(rec(r.get("buffSkillName")).get("Class", ""))

def lanes_of(s):
    """Lanes a skill puts damage into (hit, DoT, or a local % bonus on an attack)."""
    ls = set() if s.get("buff") else lanes_from(s["hit"] | s["dot"])
    if not s.get("global", s["role"] in GLOBAL_ROLES):
        ls |= lanes_from(s["pct"] | s["dpct"])
    return ls

def amps_of(s):
    glob = s.get("global", s["role"] in GLOBAL_ROLES)
    out = lanes_from(s["pct"] | s["dpct"]) if glob else set()
    if glob and s.get("pctall"): out |= set(LANES)               # +% to all damage boosts every lane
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

def drains(ms, s):
    """Lane -> the children that convert all (100% at top rank) of this family's damage of that lane away. With one
    of them taken the skill no longer deals that lane (Tainted Flame: Flames of Ignaffar stops dealing Fire and
    Lightning, its modifiers' Lightning included, and deals Chaos instead)."""
    out = defaultdict(list)
    for k in (ms[c] for c in s["children"]):
        for fr, to, pc in k["conv"]:
            if pc >= 100:
                for l in lanes_from({fr}) - lanes_from({to}):
                    if k["name"] not in out[l]: out[l].append(k["name"])
    return out

def fam_cooldown(base, kid_recs):
    """DAT-30: a skill's cooldown with its modifiers: base + their skillCooldownTime (Frenetic Throw -3), then less their
    unconditional skillCooldownReduction (Tremor 100% removes Forcewave's cooldown). A reduction with
    skillCooldownReductionChance (Reprisal, Ulzuin's Chosen) is a chance to reset, not counted."""
    t = max(0, (base or 0) + sum(top(r.get("skillCooldownTime")) for r in kid_recs))
    red = sum(top(r.get("skillCooldownReduction")) for r in kid_recs if not r.get("skillCooldownReductionChance"))
    return round(t * max(0, 1 - red / 100), 2)

MAIN_CD = 2   # seconds: an attack at or under this can be pressed constantly
def is_main(cd, lasts):
    """Main attack = pressed constantly: a cooldown of MAIN_CD or less and nothing left behind. An attack with an active
    duration (a trap, a pool, a field: skillActiveDuration) is cast and left to work, so it is a cooldown skill
    whatever its cooldown (user 2026-12-16). Channel ticks (duration 0.25) and charge timers are not durations."""
    return cd <= MAIN_CD and not lasts

def hotbar_forms(ms, s, e):
    """The hotbar listing(s) of one attack. A child's skillCooldownTime is added to the base's (Frenetic Throw -3 puts
    Phantasmal Blades at 0s; Clean Sweep +3.8 gives Blade Arc a cooldown). A child that moves the skill across the
    main / cooldown line yields a second listing "only with" it, and the base listing says "not with" it.
    An unconditional skillCooldownReduction counts too (fam_cooldown: Tremor makes Forcewave a main attack)."""
    base, lasts = e["cd"], s["dur"] or 0
    if lasts: e["lasts"] = lasts
    e["main"] = is_main(base, lasts)
    out = [e]
    for k in (ms[c] for c in s["children"]):
        if k["name"] not in e["mods"]:
            continue                                  # drained this lane (conversion): not part of this listing
        kr = rec(k["path"])
        if not top(kr.get("skillCooldownTime")) and not top(kr.get("skillCooldownReduction")):
            continue
        kcd = fam_cooldown(base, [kr])
        if is_main(kcd, lasts) == e["main"]:
            continue
        f = dict(e, cd=kcd, mods=[m for m in e["mods"] if m != k["name"]] + [k["name"]], main=not e["main"])
        f["cdOnly"] = k["name"]                       # cooldown notes stay apart from conversion ones (only/without)
        wk = loadouts(k["weap"])                      # the modifier's own weapon need (Tremor: two-handers only)
        if wk: f["cdOnly"] += f" ({wtext_keys(wk)})"
        out.append(f)
        e["mods"] = [m for m in e["mods"] if m != k["name"]]
        e["cdWithout"] = e.get("cdWithout", []) + [k["name"]]
    return out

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
# build(a, b) is a combination class; build(a) a mastery reference (DAT-6, DAT-22): same sections over one tree, b/B
# None, no routes; main() adds D["ref"] (mastery_reference) once its nine pairings are built.
def build(*ids):
    a, b = ids[0], (ids[1] if len(ids) > 1 else None)
    single = b is None
    M = {c: mastery_skills(c) for c in ids}
    A, B = mname(a), (mname(b) if b else None)
    deal = {c: defaultdict(list) for c in M}
    amp = {c: defaultdict(list) for c in M}
    amppart = defaultdict(dict)                       # booster name -> {lane: types raised}, for part-lane boosts
    ampall = defaultdict(set)                         # booster name -> lanes it reaches only through +% to all damage
    rrs = {c: defaultdict(list) for c in M}
    for c, ms in M.items():
        for s in ms.values():
            part = partial_amps(s)
            typed = amps_of({**s, "pctall": 0}) if s.get("pctall") else None
            for l in amps_of(s):
                amp[c][l].append(s["name"])
                if l in part: amppart[s["name"]][l] = part[l]
                if typed is not None and l not in typed: ampall[s["name"]].add(l)
            for t, k, v, _ in s["rr"]:
                for l in rr_lanes(t):
                    rrs[c][l].append(s["name"])
            if s["parent"] in ms:
                continue                                  # counted with its base below
            kids, lanes = family(ms, s)
            dr = drains(ms, s)
            for l in lanes:
                if l in lanes_of(s):
                    e = {"n": s["name"]}
                else:
                    via = [k["name"] for k in kids if (l in lanes_of(k) or any(l in lanes_from({t}) for _, t, _ in k["conv"]))
                           and k["name"] not in dr.get(l, [])]
                    e = {"n": s["name"], "with": via}
                if dr.get(l): e["without"] = dr[l]
                deal[c][l].append(e)
    # damage types the masteries deal (any non-buff skill; a local +% on an attack means it deals that type)
    dealt = expand({t for c in M for s in M[c].values() if not s.get("buff") for t in s["hit"] | s["dot"]}
                   | {t for c in M for s in M[c].values() if not s.get("global") for t in s["pct"] | s["dpct"]})
    def strength(c, l):   # a part-lane boost (+% Fire, +% Burn) counts only where the build deals that side
        # a +% to all damage boost supports every lane but gives a tree no stake in one it does not deal (D-041)
        return len(deal[c][l]) + 0.5 * sum(1 for n in amp[c][l] if l not in ampall.get(n, ())
                                           and (l not in amppart.get(n, {}) or amppart[n][l] & dealt))
    if single:   # the tree's own lanes, ranked by its stake (RR breaks ties)
        scored = sorted(((strength(a, l) + 0.5 * len(set(rrs[a][l])), l) for l in LANES if strength(a, l)), reverse=True)
    else:
        scored = sorted(((strength(a, l) * strength(b, l) + len(set(rrs[a][l] + rrs[b][l])), l)
                         for l in LANES if strength(a, l) and strength(b, l)), reverse=True)
    shared = [l for _, l in scored]
    top = shared[:3]
    strong = ([l for l in shared if strength(a, l) >= 2] if single else
              [l for l in shared if min(strength(a, l), strength(b, l)) >= 1.5 or strength(a, l) + strength(b, l) >= 6])
    summons = {c: [s for s in M[c].values() if s["role"] == "summon" and not s.get("scaled")] for c in M}
    D = {"key": a if single else "".join(sorted((a, b))), "name": A if single else combo_name(a, b),
         "ids": list(ids), "a": a, "b": b, "A": A, "B": B,
         "strong": strong, "thin": [l for l in shared if l not in strong],
         "solo": {c: [] if single else [l for l in LANES if strength(c, l) >= 2 and l not in shared] for c in M},
         "exclusive": [{"n": s["name"], "t": c} for c in M for s in M[c].values() if s["exclusive"]],
         "pets": (a if summons[a] else None) if single else
                 "both" if summons[a] and summons[b] else (a if summons[a] else b if summons[b] else None)}

    D["lanes"] = [{"lane": l, "w": [strength(c, l) for c in ids], "deal": [deal[c][l] for c in ids],
                   "boost": sorted({n for c in ids for n in amp[c][l]}),
                   "boostOnly": {n: part_words(amppart[n][l]) for c in ids for n in amp[c][l] if l in amppart.get(n, {})},
                   "rr": sorted({n for c in ids for n in rrs[c][l]})}
                  for l in shared]

    def fam_entry(c, s, lane=None):
        kids, _ = family(M[c], s)
        dr = drains(M[c], s).get(lane, []) if lane else []
        e = {"n": s["name"], "t": c, "mods": [k["name"] for k in kids if k["name"] not in dr], "cd": s["cd"] or 0}
        ck = conv_kid(M[c], s, lane) if lane else None
        if ck: e["only"] = ck
        if dr: e["without"] = dr
        return e
    D["hotbar"] = []
    for l in top:
        mains, cds = [], []
        for c in M:
            for s in M[c].values():
                if s["role"] in ("attack", "default attack") and l in family(M[c], s)[1]:
                    for e in hotbar_forms(M[c], s, fam_entry(c, s, l)):
                        (mains if e.pop("main") else cds).append(e)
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

    D["always"], D["weapon"] = [], []   # weapon pool skills get their own section (user 2026-12-21, after UX-27)
    for c in M:
        for s in M[c].values():
            if s["role"] not in ("passive", "toggle", "proc", "WPS"):
                continue
            if s["role"] == "proc" and s["parent"] in M[c] and M[c][s["parent"]]["role"] in HOTBAR:
                continue   # rides on a button skill; listed there
            eff = [f"-{v:g}{'%' if k == '%' else ''} {t} resist" for t, k, v, _ in s["rr"]] + s["deb"]
            D["weapon" if s["role"] == "WPS" else "always"].append({"n": s["name"], "t": c, "kind": s["role"], "excl": s["exclusive"],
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
                eff, sh = [], "" if single else "shared "
                if tol in shared: eff.append(f"feeds {sh}{tol}")
                elif tol in LANES: eff.append(f"opens {tol}")
                if frl in shared: eff.append(f"drains {sh}{frl}")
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
    D["petShared"] = sorted(pet_lanes[a] & pet_lanes[b]) if not single and summons[a] and summons[b] else None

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

    g = gear_single(A) if single else next((e["gear"] for e in GE["edges"] if {e["a"], e["b"]} == {A, B}), None)
    G = D["gear"] = {}
    if g:
        G["chase"] = []
        for l in top:
            dot = DOT_OF.get(l)
            dl = sorted({s["name"] for c in M for s in M[c].values() if dot and dot in s["dot"]})
            hn = next((t for t in LANE_TYPES[l] if t != dot), None)     # the lane's hit type (Acid for Acid/Poison)
            hit = hn if hn and (hn in dealt or not dl) else None       # +% to it only pays if the build hits with it
            G["chase"].append({"lane": l, "hit": hit, "dot": dot if dl else None, "src": dl[:6],
                               "elem": bool(hit) and l in ("Fire", "Cold", "Lightning")})   # +% Elemental: hits only
        if single:
            G["plus"] = g["plus"]
        else:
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
        G["components"] = craft_for(COMPONENTS, "ItemRelic", set(top))
        G["augments"] = craft_for(AUGMENTS, "ItemEnchantment", set(top))
        G["into"] = conv(lambda f, t: t in top and f not in top)
        G["between"] = conv(lambda f, t: f in top and t in top)
        G["out"] = conv(lambda f, t: f in top and t not in top)

    if single:
        devs = devotions_single(a, top, bool(summons[a]))
    else:
        devs = next((e for e in ME["edges"] if {e["a"], e["b"]} == {a, b}), {}).get("devotions", [])
    D["devotions"] = [{"n": d["name"], "needs": d.get("requires") or "", "why": d["why"]} for d in devs[:8]]
    D["attrs"] = attributes(D, single)
    D["lead"] = leads(D)
    D["tc"] = NOTES.get(D["key"])
    if single and D["tc"]:                  # DAT-22: a single mastery is a reference, its routes and loadouts retired
        D["tc"] = {k: v for k, v in D["tc"].items() if k != "routes"}
    D["plans"] = [route_plan(M, ids, r) for r in (D["tc"] or {}).get("routes", [])]
    gm = dict(g or {}, plus_names=[(n, f"+skills to {A}") for n in G.get("plus", [])] if single else
              [(n, f"{d['slot']}: +skills to both masteries") for d in G.get("dual", []) for n in d["items"]])
    for i, (r, R) in enumerate(zip((D["tc"] or {}).get("routes", []), D["plans"])):
        R["text"] = route_text(D, R)
        R["guide"] = route_guide(D, M, ids, r, R, gm)       # DAT-13
        D["plans"][i] = R = dual_variant(D, M, ids, r, R, gm)
        for k in ("_picked", "_core", "_alts", "_dmg", "_shieldfree"): R.pop(k, None)
    return D

# DAT-43 (user 2026-12-21): a melee one-hander + shield route whose skills do not need the shield may turn dual-wield
# focused, lanes unchanged: it is planned a second time with its mastery's dual-wield enabler in the core (Dual Blades,
# Implements of War: their records carry dualWieldOnly, so Skill::QualifyingHandState @ 0x103c06d0 leaves them off
# unless two weapons are worn; taken, they bring the two weapons) and the plan dealing more damage is kept.
DUAL_ENABLERS = {"04": "Dual Blades", "10": "Implements of War"}
DUAL_MARGIN = 1.02                                  # the dual plan must win by 2% to replace the route's own

def dual_variant(D, M, ids, r, R, gm):
    load = R.get("load") or {}
    mh, oh = GEAR_IDS.get(load.get("mainhand"), {}), GEAR_IDS.get(load.get("offhand"), {})
    en = [DUAL_ENABLERS[c] for c in ids if c in DUAL_ENABLERS and DUAL_ENABLERS[c] not in r.get("core", [])]
    if (is_pet_route(r) or not en or not R.get("_shieldfree") or not R.get("_dmg") or ITEM_KIND.get(oh.get("cls")) != "Shield"
            or ITEM_KIND.get(mh.get("cls")) not in ONE_KEYS - {"Ranged1h"}):
        return R
    r2 = dict(r, core=list(r.get("core", [])) + en[:1])
    R2 = route_plan(M, ids, r2)
    R2["text"] = route_text(D, R2)
    R2["guide"] = route_guide(D, M, ids, r2, R2, gm)
    oh2 = GEAR_IDS.get((R2.get("load") or {}).get("offhand"), {})
    if ITEM_KIND.get(oh2.get("cls")) not in ONE_KEYS - {"Ranged1h"} or R2["_dmg"] < R["_dmg"] * DUAL_MARGIN:
        return R
    gain = 100 * (R2["_dmg"] - R["_dmg"]) / R["_dmg"]
    for s in R2["guide"]["secs"] if isinstance(R2["guide"], dict) and "secs" in R2["guide"] else ():
        if s["k"] == "gear":
            s["say"] = (f"Dual wield beats the shield here: with **{en[0]}** and two weapons the build deals {gain:.0f}% "
                        f"more damage than with {oh.get('name', 'a shield')}, the same core skills and lanes. ") + s["say"]
    R2["_dual"] = en[0]
    return R2

# ---------------------------------------------------------------- mastery reference (DAT-22)
# One mastery alone is a weak build (one bar's attributes, half the skills a pair reaches), so its guide is a
# reference for the tree, not a route list: lanes and what deals them (D["lanes"]), each ability's role, the
# abilities that serve several lanes, the bar's shape (tier levels and what each gives, from the bar record's own
# per-level arrays), and every pairing: where the two trees' lanes meet and how the partner's bar attributes help or
# hurt the pair's max-level gear (measured on the pair's own route loadouts).
BAR_FIELDS = (("phy", "characterStrength"), ("cun", "characterDexterity"), ("spi", "characterIntelligence"),
              ("life", "characterLife"), ("energy", "characterMana"))
ATTR_KEY = {"str": "phy", "dex": "cun", "int": "spi"}          # attrPts / bar_attrs keys -> reference keys
ATTR_WORD = {"phy": "Physique", "cun": "Cunning", "spi": "Spirit"}

def ability_role(s):
    r = s["role"]
    if r in ("default attack", "WPS"): return "weapon"     # rides the weapon attack: replaces it or fires from it
    if r == "attack":
        return "main" if is_main(s["cd"] or 0, s["dur"] or 0) else "cooldown"
    if r in ("summon",): return "summon"
    if r in ("timed buff", "transform", "debuff"): return "cooldown"
    return "always"

def bar_at(c, lvl):
    arrs = (TREE.get(c, {}).get("bar") or {}).get("attr", {})
    return {k: (arrs.get(f) or [0])[min(lvl, len(arrs.get(f) or [0])) - 1] if lvl else 0 for k, f in BAR_FIELDS}

def floor_items(D, R):
    """[(slot id, item, "ok" | "kept" | "fallback")] of one route loadout: an item under its slot's floor is kept on
    purpose when no copy of it reaches the floor and it modifies one of the route's skills or extras (DAT-18), else it
    is a fallback (DAT-23). Shared by mastery_reference and tools/check_gear_floor.py."""
    by = {s["name"]: s for c in D["ids"] for s in mastery_skills(c).values()}
    recs = {q for n in R["skills"] + (R.get("extra") or []) if n in by for q, _ in chain(by[n]["path"])}
    out = []
    for sid, iid in (R.get("load") or {}).items():
        it = GEAR_IDS.get(iid)
        if not it: continue
        f = LEVEL_FLOOR.get(it["slot"], 94)
        st = ("ok" if (it["levelReq"] or 0) >= f else
              "kept" if NAME_TOP.get(it["name"], 0) < f and modifies_skill(GEAR_RAW.get(iid), recs) else "fallback")
        out.append((sid, it, st))
    return out

def loadout_floor(D, R):
    """(items, fallbacks) of one route loadout."""
    xs = floor_items(D, R)
    return len(xs), sum(1 for *_, st in xs if st == "fallback")

def mastery_reference(D, combos):
    """D["ref"] for a single-mastery dossier; combos = {combo key: combo dossier} holding its nine pairings."""
    a, ms = D["a"], mastery_skills(D["a"])
    tree_lanes = [r["lane"] for r in D["lanes"]]
    rows = []
    for s in ms.values():
        if s["parent"] in ms: continue                 # modifiers ride on their base
        kids, deals = family(ms, s)
        boosts = set(amps_of(s)).union(*[amps_of(k) for k in kids]) if kids else set(amps_of(s))
        rr = sorted({t for t, *_ in s["rr"] + [x for k in kids for x in k["rr"]]})
        rows.append({"n": s["name"], "role": ability_role(s), "kind": s["role"], "tier": s["tier"],
                     "cd": s["cd"] or 0, "lasts": s["dur"] or 0, "mods": [k["name"] for k in kids],
                     "deals": [l for l in LANES if l in deals], "boosts": [l for l in LANES if l in boosts], "rr": rr,
                     "via": {l: k for l in LANES if l in deals and (k := conv_kid(ms, s, l))}})   # lane reached only by a conversion
    order = {"main": 0, "weapon": 1, "cooldown": 2, "summon": 3, "always": 4}
    rows.sort(key=lambda x: (order[x["role"]], x["tier"], x["n"]))
    straddle = [{"n": x["n"], "deals": [l for l in x["deals"] if l in tree_lanes], "via": x["via"],
                 "boosts": [l for l in x["boosts"] if l in tree_lanes]} for x in rows
                if len([l for l in x["deals"] if l in tree_lanes]) >= 2 or len([l for l in x["boosts"] if l in tree_lanes]) >= 2]
    path, prev = [], 0
    for t, lvl in enumerate(TIER_LEVELS, 1):
        sk = [s for s in ms.values() if s["tier"] == t]
        path.append({"tier": t, "lvl": lvl, "steps": lvl - prev, "bar": bar_at(a, lvl),
                     "skills": [s["name"] for s in sk], "pts": sum(NODE.get(s["path"], {}).get("maxLevel") or 0 for s in sk)})
        prev = lvl
    supply = {c: {ATTR_KEY[k]: v for k, v in bar_attrs({c: TIER_LEVELS[-1]}).items()} for c in MASTERY_IDS}
    pairs = []
    for b in [c for c in MASTERY_IDS if c != a]:
        C = combos["".join(sorted((a, b)))]
        i = C["ids"].index(a)
        lanes = [{"lane": r["lane"], "mine": uniq(x["n"] for x in r["deal"][i])[:3],
                  "theirs": uniq(x["n"] for x in r["deal"][1 - i])[:3], "strong": r["lane"] in C["strong"]}
                 for r in C["lanes"]]
        paid, left, fb, n = defaultdict(int), [], 0, 0
        for R in C["plans"]:
            ap = {ATTR_KEY[k]: v for k, v in (R.get("attrPts") or {}).items()}
            for k, v in ap.items(): paid[k] += v
            left.append(ATTR_POINTS - sum(ap.values()))
            ni, nf = loadout_floor(C, R); n += ni; fb += nf
        k = max(paid, key=paid.get) if paid else None
        gives = supply[b][k] if k else 0
        theirs = {x["name"] for x in mastery_skills(b).values()}
        by_lane = {r["lane"]: r for r in C["lanes"]}
        support = [{"lane": l, "deal": uniq(x["n"] for x in by_lane[l]["deal"][1 - i]) if l in by_lane else [],
                    "boost": [n for n in by_lane[l]["boost"] if n in theirs] if l in by_lane else [],
                    "rr": [n for n in by_lane[l]["rr"] if n in theirs] if l in by_lane else []} for l in tree_lanes]
        pairs.append({"b": b, "B": mname(b), "name": C["name"], "key": C["key"], "lanes": lanes, "support": support,
                      "solo": C["solo"][b], "bar": supply[b], "need": k, "gives": gives, "routes": len(C["plans"]), "left": round(sum(left) / len(left)) if left else None,
                      "paid": {x: round(v / len(C["plans"])) for x, v in paid.items()} if C["plans"] else {},
                      "items": n, "fallbacks": fb})
    pairs.sort(key=lambda p: (-sum(2 if l["strong"] else 1 for l in p["lanes"]), p["B"]))
    X = {"roles": rows, "straddle": straddle, "path": path, "pairs": pairs, "own": supply[a],
         "treePts": sum(NODE.get(s["path"], {}).get("maxLevel") or 0 for s in ms.values())}
    D["ref"] = X
    X["barLead"], X["pairLead"] = bar_lead(D), pair_lead(D)
    for p in pairs: p["text"] = pair_attr_text(D, p)
    return X

REF_ROLES = (("main", "Main attacks"), ("weapon", "Weapon attacks: default-attack replacers and weapon pool skills"),
             ("cooldown", "Cooldowns and lingering skills"), ("summon", "Summons"), ("always", "Always-on: passives, toggles, procs"))

def deals_text(x):
    """'Physical, Pierce, Bleeding; Fire, Cold, Lightning with Discord': lanes a modifier's conversion opens go last."""
    own = [l for l in x["deals"] if l not in x["via"]]
    by = defaultdict(list)
    for l in x["deals"]:
        if l in x["via"]: by[x["via"][l]].append(l)
    return "; ".join([", ".join(own)] * bool(own) + [f"{', '.join(ls)} with {k}" for k, ls in by.items()])

def ref_line(x):
    bits = [f"tier {x['tier']}"]
    if x["role"] not in ("always", "weapon") and x["cd"]: bits.append(f"{x['cd']:g}s cooldown")
    if x["lasts"]: bits.append(f"lasts {x['lasts']:g}s")
    if x["role"] in ("always", "weapon"): bits.append(x["kind"])
    if x["deals"]: bits.append("deals " + deals_text(x))
    if x["boosts"]: bits.append("boosts " + ", ".join(x["boosts"]))
    if x["rr"]: bits.append("lowers " + ", ".join(x["rr"]) + " resistance")
    return f"**{x['n']}**" + (f" + {', '.join(x['mods'])}" if x["mods"] else "") + f" ({'; '.join(bits)})"

def bar_lead(D):
    X, A = D["ref"], D["A"]
    o = X["own"]
    big = max(("phy", "cun", "spi"), key=lambda k: o[k])
    last = X["path"][-1]
    return f"At bar level {last['lvl']} it gives {o['phy']} Physique, {o['cun']} Cunning and {o['spi']} Spirit, most in {ATTR_WORD[big]}."

def pair_lead(D):
    return ""

def pair_attr_text(D, p):
    """What the partner gives the page's mastery for its own lanes (hitters, boosts, resistance reduction per lane),
    the lanes it leaves alone, then what its bar adds toward the pair's gear requirements."""
    A, B, s = D["A"], p["B"], []
    for x in p["support"]:
        bits = ([f"hits it with {_and(x['deal'][:3])}"] * bool(x["deal"]) + [f"boosts it with {_and(x['boost'][:3])}"] * bool(x["boost"])
                + [f"lowers its resistance with {_and(x['rr'][:3])}"] * bool(x["rr"]))
        if bits: s.append(f"{x['lane']}: {B} {_and(bits)}.")
    if not s: s.append(f"{B} adds nothing to {A}'s lanes.")
    else:
        none = [x["lane"] for x in p["support"] if not (x["deal"] or x["boost"] or x["rr"])]
        if none: s.append(f"Nothing for {_and(none)}.")
    if p["need"]:
        s.append(f"{B}'s bar adds {p['gives']} {ATTR_WORD[p['need']]}, the attribute the pair's gear asks most for" + (
            "." if not p["fallbacks"] else f"; {p['fallbacks']} of {p['items']} items still sit below max level."))
    return " ".join(s)

# ---------------------------------------------------------------- attributes (DAT-10)
# Points go first to what the wanted gear requires, the rest to the attribute that boosts the main lane. Which
# attribute boosts which damage is the game's own text: tagCharAttributeDescription01 (Cunning: physical, pierce,
# bleed, internal trauma) and the tagCharStats*PercentDmgInfo lines (every other type: "the bonus from Spirit").
# Requirements: _gd_extract/data/model/item_requirements.json (tools/item_requirements.py, Game.dll's own formulas).
CUNNING_LANES = {"Physical", "Pierce", "Bleeding"}
ATTR_BASE, ATTR_STEP = 50, 8                     # each attribute starts at 50; one point adds 8 (PRD DAT-1)
ATTR_POINTS = DATA["progression"]["maxLevel"] - 1     # one point per level after the first
SLOT_OF = {"ArmorJewelry_Amulet": "Amulet", "ArmorJewelry_Ring": "Ring", "ArmorJewelry_Medal": "Medal",
           "ArmorProtective_Head": "Head", "ArmorProtective_Chest": "Chest", "ArmorProtective_Shoulders": "Shoulders",
           "ArmorProtective_Hands": "Hands", "ArmorProtective_Legs": "Legs", "ArmorProtective_Feet": "Feet",
           "ArmorProtective_Waist": "Belt", "WeaponArmor_Shield": "Shield", "WeaponArmor_Offhand": "Off-hand",
           "WeaponHunting_Ranged1h": "Pistol", "WeaponHunting_Ranged2h": "Rifle", "WeaponMagical_Staff": "Staff",
           "WeaponMelee_Axe": "Axe", "WeaponMelee_Axe2h": "Two-handed axe", "WeaponMelee_Dagger": "Dagger",
           "WeaponMelee_Mace": "Mace", "WeaponMelee_Mace2h": "Two-handed mace", "WeaponMelee_Scepter": "Scepter",
           "WeaponMelee_Sword": "Sword", "WeaponMelee_Sword2h": "Two-handed sword", "WeaponHunting_Spear": "Spear",
           "WeaponMelee_Spear2h": "Two-handed spear"}
ITEM_BY_NAME = {}
for _p, _r in ITEMS.items():                     # a name used at several levels: the highest-level record
    _n = _r.get("name")
    if _n and _p in IR and (_n not in ITEM_BY_NAME or (_r.get("itemLevel") or 0) > (ITEMS[ITEM_BY_NAME[_n]].get("itemLevel") or 0)):
        ITEM_BY_NAME[_n] = _p

def attr_points(v):
    return max(0, -(-(v - ATTR_BASE) // ATTR_STEP))

def attributes(D, single):
    G = D["gear"]
    names = G.get("plus", []) if single else [n for d in G.get("dual", []) for n in d["items"]]
    rows, need = attr_rows(names)
    lanes = D["strong"][:3] or D["thin"][:3]
    main = None if not lanes else ("Cunning" if lanes[0] in CUNNING_LANES else "Spirit")
    return {"main": main, "cun": [l for l in lanes if l in CUNNING_LANES],
            "spi": [l for l in lanes if l not in CUNNING_LANES], "items": rows, "need": need, "points": ATTR_POINTS}

def attr_rows(names):
    """Physique / Cunning / Spirit asked by each named item, heaviest first, and the heaviest ask per attribute."""
    rows = []
    for n in uniq(names):
        p = ITEM_BY_NAME.get(n)
        if not p:
            continue
        r = IR[p]
        rows.append({"n": n, "slot": SLOT_OF.get(ITEMS[p].get("Class"), ""), "phy": r["str"] or 0,
                     "cun": r["dex"] or 0, "spi": r["int"] or 0, "approx": r["approx"]})
    rows.sort(key=lambda x: -max(x["phy"], x["cun"], x["spi"]))
    need = {}
    for k in ("phy", "cun", "spi"):
        t = max(rows, key=lambda x: x[k], default=None)
        if t and t[k]:
            need[k] = {"v": t[k], "n": t["n"], "pts": attr_points(t[k]), "approx": t["approx"]}
    return rows, need

# ---------------------------------------------------------------- route plans (DAT-11)
# Per authored route: the skills it names (core + every **bold** tree skill in its text, plus the base skill a
# named modifier requires), the mastery-bar level that unlocks them (tier -> TIER_LEVELS), the skill points to buy
# them at one rank and at full rank, against the points a level-100 character has; and every damage type the
# route's skills deal, so the boosts cover all of it (a 100% conversion by a named modifier moves its base's type).
TIER_LEVELS = DATA["progression"]["tierLevels"]
MASTERY_MAX = DATA["progression"].get("masteryBarMax") or 50
# reaching level L awards skillPointsPerLevel[L - 2] (Game.dll level-up handler FUN_1021a110 reads newLevel - 2), so a
# level-100 character has 237 from levels; the guides plan a finished character on Ultimate with the 11 quest skill
# points (app.js QUEST_SKILL_POINTS, grimdawn.fandom.com Masteries)
QUEST_SKILL_POINTS = 11
SKILL_POINTS = (DATA["progression"].get("initialSkillPoints") or 0) + QUEST_SKILL_POINTS + sum(
    DATA["progression"]["skillPointsPerLevel"][:DATA["progression"]["maxLevel"] - 1])
NODE = {n["skill"]: n for c in TREE.values() for n in c["nodes"] if n.get("name")}
DOT_HIT = {"Internal Trauma": "Physical", "Burn": "Fire", "Frostburn": "Cold", "Electrocute": "Lightning",
           "Poison": "Acid", "Vitality Decay": "Vitality"}
# Cunning (physical equations) vs Spirit (magical): Game.dll gives Fire/Cold/Lightning/Acid/Vitality/Aether/Chaos and
# their DoTs the *Elemental damage classes (Character+0x54c/0x550 = magicalDamage/DurationEquation); Physical, Pierce,
# Internal Trauma and Bleeding use the physical/pierce ones (+0x544). There is no separate "+% magical damage" stat.
CUNNING_TYPES = {"Physical", "Internal Trauma", "Pierce", "Bleeding"}
TYPE_ORDER = ["Physical", "Internal Trauma", "Pierce", "Bleeding", "Fire", "Burn", "Cold", "Frostburn", "Lightning",
              "Electrocute", "Acid", "Poison", "Vitality", "Vitality Decay", "Aether", "Chaos"]

def expand(types):
    out = set()
    for t in types:
        out |= {"Fire", "Cold", "Lightning"} if t == "Elemental" else {t}
    return out


def fam_types(fam):
    """Damage types a base skill deals with the given modifiers (fam[0] = the base): a named modifier's 100%
    conversion moves its base's type."""
    t = set()
    for x in fam:
        if not x.get("buff"):
            t |= expand(x["hit"] | x["dot"])
    for x in fam[1:]:
        for fr, to, pc in x["conv"]:
            if pc >= 100:
                gone = expand({CONV_NAME.get(fr, fr)})
                t = {y for y in t if y not in gone and DOT_HIT.get(y) not in gone}
                t |= expand({CONV_NAME.get(to, to)})
    return t

def pre_needs(M, picked):
    """Add what picked skills need first (in place, repeated until stable): every listed need, or for an "any one of"
    list (the game's skillDependancy, e.g. Nidalla's Hidden Hand: one of three Nightblade attacks) the first, only
    when none of the list is already picked."""
    grew = True
    while grew:
        grew = False
        for c, s in list(picked.values()):
            needs = [p for p in s["needs"] if p in M[c]]
            if not needs: continue
            add = [p for p in needs if p not in picked] if s["needsAll"] else (
                [] if any(p in picked for p in needs) else needs[:1])
            for p in add:
                picked[p] = (c, M[c][p]); grew = True

def is_pet_route(r):
    """The pets carry the damage: "Vitality (pets)", "Pets: Bleeding", or a route named for pets / summons."""
    return "pets" in (r.get("lane") or "").lower() or bool(re.search(r"\bpets?\b|\bsummon", r.get("name", ""), re.I))

def main_cd(M, c, s, picked):
    """A picked attack's cooldown with its picked modifiers (fam_cooldown, as the hotbar counts it)."""
    return fam_cooldown(s["cd"], [rec(M[c][k]["path"]) for k in s["children"] if k in picked])

def one_each(M, picked, core):
    """A build runs one main attack and one Exclusive (user 2026-12-18): the route text also names alternatives ("Run X,
    or Y if ...") and side mentions, so keep the first of each (core first, then text order) and drop the rest with
    their modifiers, unless a kept skill needs it. In place."""
    order = sorted(picked, key=lambda p: (picked[p][1]["name"] not in core, list(core).index(picked[p][1]["name"])
                                          if picked[p][1]["name"] in core else 0))
    def is_spam(p):
        c, s = picked[p]
        if s["parent"] in picked: return False
        return s["role"] == "default attack" or (s["role"] == "attack" and is_main(main_cd(M, c, s, picked), s["dur"]))
    mains = [p for p in order if is_spam(p)]
    excls = [p for p in order if picked[p][1]["exclusive"]]
    drop = set(mains[1:]) | set(excls[1:])
    # weapon pool skills fire only from the default attack or a skill that replaces it (Cadence, Savagery): beside a
    # main attack of its own they do nothing, so the side the route names first stays (user 2026-12-18)
    wps = [p for p in order if picked[p][1]["role"] == "WPS" and picked[p][1]["parent"] not in picked]
    if mains and wps and picked[mains[0]][1]["role"] == "attack":
        drop |= set(wps) if order.index(mains[0]) < order.index(wps[0]) else {mains[0]}
    drop |= {p for p in picked if picked[p][1]["parent"] in drop}
    needed = {n for p in picked if p not in drop for n in picked[p][1]["needs"]}
    gone = drop - needed
    alts = {"main": [picked[p][1]["name"] for p in mains[1:] if p in gone],
            "excl": [picked[p][1]["name"] for p in excls[1:] if p in gone]}
    for p in gone:
        del picked[p]
    return alts

WEAPON_ATTACK_ROLES = ("default attack", "WPS")   # what a were-form cannot use (DAT-19)

def form_clash(picked, core):
    """DAT-19: a were-form and a default-attack replacer / weapon pool skill cannot work together (the form swaps in its
    own hotbar set and its record says it "cannot use default weapon attacks or weapon pool skills"). Keep the side the
    core names first (the weapon side on a tie), drop the other with its modifiers. In place; returns the dropped names."""
    forms = [p for p in picked if picked[p][1].get("formLock")]
    weap = [p for p in picked if picked[p][1]["role"] in WEAPON_ATTACK_ROLES and picked[p][1]["parent"] not in picked]
    if not forms or not weap: return []
    first = lambda ps: min(list(core).index(picked[p][1]["name"]) if picked[p][1]["name"] in core else 99 for p in ps)
    drop = set(forms if first(weap) <= first(forms) else weap)
    grew = True
    while grew:
        more = {p for p in picked if picked[p][1]["parent"] in drop} - drop
        grew = bool(more); drop |= more
    names = [picked[p][1]["name"] for p in picked if p in drop]
    for p in drop: del picked[p]
    return names

LEAVE_OUT = re.compile(r"^(Leave out|Skip)\b|\bLeave \*\*.+?\*\* off\b|\bskip it\b|\bpoorly\b")

def route_plan(M, ids, r):
    by_name = {s["name"]: (c, s) for c in ids for s in M[c].values()}
    named = []
    for sent in re.split(r"(?<=[.!?])\s+", r.get("text", "")):
        if not LEAVE_OUT.search(sent):                # "Leave out X", "Skip X": named but not taken
            named += re.findall(r"\*\*(.+?)\*\*", sent)
    names = uniq(list(r.get("core", [])) + named)
    picked = {}
    for n in names:                                  # the named skills first, so an "any one of" need can see them
        if n in by_name:                             # (a name not in the trees is a devotion or item)
            c, s = by_name[n]
            picked.setdefault(s["path"], (c, s))
    pre_needs(M, picked)
    form_out = form_clash(picked, r.get("core", []))
    alts = one_each(M, picked, r.get("core", []))
    alts["form"] = form_out
    bars = {c: 1 for c in ids}                       # picking a mastery puts it at level 1
    for c, s in picked.values():
        bars[c] = max(bars[c], TIER_LEVELS[(s["tier"] or 1) - 1])
    ranks = [NODE[p]["maxLevel"] for p in picked if p in NODE]
    types, weapon, pets = set(), [], set()
    for c, s in picked.values():
        if s["parent"] in picked:
            continue                                  # handled with its base
        fam = [s] + [M[c][k] for k in s["children"] if k in picked]
        for x in fam:
            if x["weapon_pct"] and x["name"] not in weapon and x["role"] not in ("passive", "toggle"):
                weapon.append(x["name"])
            if x.get("pet"):
                pets |= set(x["pet"]["lanes"])
        types |= fam_types(fam)
    types = [x for x in TYPE_ORDER if x in types]
    lane = r.get("lane") or ""
    main = lane.split(",")[0].split("/")[0].strip()
    pet_route = is_pet_route(r)
    attr = None if pet_route else "Cunning" if main in CUNNING_TYPES else ("Spirit" if main in TYPE_ORDER else None)
    other = [x for x in types if (x in CUNNING_TYPES) != (attr == "Cunning")] if attr else []
    cp = {p: cs for p, cs in picked.items() if cs[1]["name"] in set(r.get("core", []))}   # the core: core skills
    pre_needs(M, cp)                                 # and what they need (bases, the game's prerequisites)
    cbars = {c: 1 for c in ids}
    for c, s in cp.values():
        cbars[c] = max(cbars[c], TIER_LEVELS[(s["tier"] or 1) - 1])
    return {"_picked": picked, "_core": cp, "_alts": alts, "skills": [s["name"] for _, s in picked.values()],
            "coreSkills": [s["name"] for _, s in cp.values()], "coreBars": [{"t": c, "lvl": cbars[c]} for c in ids],
            "core": sum(cbars.values()) + sum(NODE[p]["maxLevel"] for p in cp if p in NODE),
            "bars": [{"t": c, "lvl": bars[c]} for c in ids], "min": sum(bars.values()) + len(picked),
            "full": sum(bars.values()) + sum(ranks), "budget": SKILL_POINTS, "types": types,
            "weapon": weapon, "pets": sorted(pets), "attr": attr, "attrOther": other,
            "elemental": bool({"Fire", "Cold", "Lightning"} & set(types))}

def route_bits(D, R):
    """The route plan in plain words, one sentence per topic (points, boost, weapon, pets, attr)."""
    T = lambda c: D["A"] if c == D["a"] else D["B"]
    s = {}
    bars = " and ".join(f"{T(b['t'])} to level {b['lvl']}" for b in R["coreBars"])
    nb = sum(b["lvl"] for b in R["coreBars"])
    s["points"] = (f"Points: the core is {bars} ({nb} points) and its skills at full rank ({R['core'] - nb}): "
                   f"{R['core']} of the {R['budget']} a level-100 character has"
                   + (", so even the core stays below full rank." if R["core"] > R["budget"] else
                      f"; the route's other skills at full rank bring it to {R['full']}, which fits." if R["full"] <= R["budget"] else
                      f"; its other skills are optional, since all of them at full rank ({R['full']}) would not fit."))
    if R["types"]:
        s["boost"] = f"Its skills deal {_and(R['types'])}: boost {boost_words(R['types'])}."
    if R["weapon"]:
        s["weapon"] = (f"{_and(R['weapon'][:3])} hit{'s' if len(R['weapon']) == 1 else ''} with a share of your weapon "
                       "damage, so the weapon's own damage type and any flat damage on gear count too.")
    if R["pets"]:
        s["pets"] = f"Its pets deal {_and(R['pets'])}."
    if R["attr"]:
        s["attr"] = (f"Attribute: {R['attr']}" + (f" ({_and(R['attrOther'])} scale{'s' if len(R['attrOther']) == 1 else ''} "
                     f"with {'Spirit' if R['attr'] == 'Cunning' else 'Cunning'})" if R["attrOther"] else "") + ".")
    return s

def boost_words(types):
    """"+% Fire and +% Burn (separate bonuses: ...)"; Elemental noted for F/C/L hits. One bonus per type (AMP_SIDES)."""
    s = _and([f"+% {t}" for t in types])
    if any(DOT_HIT.get(t) in types for t in types):
        s += " (separate bonuses: +% to a hit type does not raise its damage over time, nor the reverse; +% All Damage raises both)"
    return s + ("; +% Elemental counts for Fire, Cold and Lightning hits" if FCL & set(types) else "")

def route_text(D, R):
    """One plain-language paragraph per route: points, then what to boost."""
    return " ".join(route_bits(D, R).values())

# ---------------------------------------------------------------- components and augments (CRAFT-2)
# One component and one augment go on each gear item. For a guide's lanes: the ones that add +% damage (+% Elemental
# counts for Fire / Cold / Lightning; a DoT-only +% is named as such), flat damage, resistance reduction, or a granted
# skill that deals the lane. Which item kinds each fits comes from the record's 0/1 kind flags.
COMPONENTS = jload(os.path.join(EXT, "data", "tables", "components.json"))
AUGMENTS = jload(os.path.join(EXT, "data", "tables", "augments.json"))
FIT_WORD = {"amulet": "Amulet", "medal": "Medal", "ring": "Ring", "head": "Head", "chest": "Chest",
            "shoulders": "Shoulders", "hands": "Hands", "legs": "Legs", "feet": "Feet", "waist": "Belt",
            "shield": "Shield", "offhand": "Off-hand"}
ONE_HAND = ["sword", "axe", "mace", "dagger", "scepter", "ranged1h"]
TWO_HAND = ["ranged2h", "sword2h", "axe2h", "mace2h", "spear2h"]
WEAPON_FITS = ONE_HAND + TWO_HAND
ARMOUR_FITS = ["head", "chest", "shoulders", "hands", "legs", "feet", "waist"]
JEWEL_FITS = ["amulet", "ring", "medal"]
CRAFT_GROUPS = [("weapons", WEAPON_FITS + ["shield", "offhand"]), ("armour", ARMOUR_FITS), ("jewelry", JEWEL_FITS)]

def fits_text(r):
    on = lambda ks: [k for k in ks if top(r.get(k)) == 1]
    w = [FIT_WORD[k] for k in FIT_WORD if top(r.get(k)) == 1]
    one, two = on(ONE_HAND), on(TWO_HAND)
    if len(one) == len(ONE_HAND) and len(two) == len(TWO_HAND): w.append("all weapons")
    else:
        if len(one) == len(ONE_HAND): w.append("one-handed weapons")
        elif one: w.append("some one-handed weapons")
        if len(two) == len(TWO_HAND): w.append("two-handed weapons")
        elif two: w.append("some two-handed weapons")
    return ", ".join(w)

def craft_value(r, lanes, model=False):
    """(score, [why]) of one component / augment record for these lanes. model (DAT-29): the damage lines are scored by the
    build damage model instead, so they give words only here, and a resistance reduction counts its amount (a flat one
    point for point, a % one at 0.3 per point) rather than a fixed 40."""
    why, score = [], 0.0
    for f, v in r.items():
        m = RE_DMG.match(f)
        if m and top(v):
            slow, tok, kind = m.groups()
            h, d = DT[tok]
            hit = lanes_from({d if slow and d else h}) & lanes
            if not hit: continue
            nm = (d if slow and d else h)
            if kind == "Modifier":
                why.append(f"+{top(v):g}% {nm}")
                if not model: score += top(v) * (0.5 if slow and d and d != h else 1)
            elif kind == "Min":
                why.append(f"+{top(v):g} {nm}" + (" per second" if slow else ""))
                if not model: score += top(v) * 0.5
            continue
        m = RE_RR.match(f)
        if m and top(v):
            t = m.group(1).replace("Total", "All").replace("Life", "Vitality").replace("Poison", "Acid")
            if rr_lanes(t) & lanes:
                why.append(f"-{top(v):g}{'%' if m.group(2) == 'Percent' else ''} {t} resistance")
                score += (top(v) * (0.3 if m.group(2) == "Percent" else 1)) if model else 40
    for g in r.get("skillGrants") or []:
        if g.get("type") == "grantedSkill" and g.get("path"):
            a = analyse(g["path"])
            got = lanes_from(a["hit"] | a["dot"]) & lanes
            if got:
                why.append(f"skill {g['name']} ({', '.join(sorted(got))})")
                if not model: score += 25                  # model: scored as a 0.2-weight attack (granted_attacks)
    return score, uniq(why)

def craft_for(table, cls, lanes, n=2, hands=None):
    """The best n per item group (weapons and off-hands, armour, jewelry), so every slot gets a suggestion. hands: the
    weapon / off-hand fit flags a build can use (a route guide); None = any."""
    rows = []
    for p, r in table.items():
        if r.get("Class") != cls or not r.get("name") or r["name"].startswith("tag"):
            continue
        sc, why = craft_value(r, lanes)
        if sc <= 0:                      # CRAFT-3: a defensive craft ranks below every lane pick, by its resistances
            sc = -1 + craft_general(r)
            why = [f"+{v:g}% {RESIST_WORD.get(t, t)} resistance" for t, v in resist_of(r).items()] or ["defensive"]
            if sc <= -1: continue
        g = {g for g, ks in CRAFT_GROUPS if any(top(r.get(k)) == 1 for k in ks)}
        if hands is not None and not any(top(r.get(k)) == 1 for k in hands):
            g.discard("weapons")
        rows.append({"n": re.sub(r"^\^\w", "", r["name"]).strip(), "fits": fits_text(r), "why": why, "s": sc, "g": g})
    rows.sort(key=lambda x: (-x["s"], x["n"]))
    out, seen = [], set()
    for g, _ in CRAFT_GROUPS:            # one line per name (augments repeat across faction ranks)
        k = 0
        for x in rows:
            if g in x["g"] and x["n"] not in seen and k < n:
                seen.add(x["n"]); k += 1
                out.append({"n": x["n"], "fits": x["fits"], "why": x["why"], "group": g})
    return out

def gear_single(A):
    """The pair gear model has no single-mastery edge: merge every edge that holds A (its +A items, and the RR and
    conversion items, which depend on lanes rather than on the pair)."""
    es = [e for e in GE["edges"] if A in (e["a"], e["b"])]
    rr = defaultdict(list)
    for e in es:
        for t, items in e["gear"].get("rr_items", {}).items():
            rr[t] += [x for x in items if x not in rr[t]]
    plus = uniq(x for e in es for x in e["gear"]["plus_A_examples" if e["a"] == A else "plus_B_examples"])
    return {"plus": plus[:8], "rr_items": dict(rr),
            "conversion_creates": [x for e in es for x in e["gear"].get("conversion_creates", [])],
            "conversion_negates": [x for e in es for x in e["gear"].get("conversion_negates", [])]}

FCL = {"Fire", "Cold", "Lightning"}
def devotions_single(c, lanes, pets):
    """Constellations that back one mastery's top lanes: the extract's pair scoring (analyze_mastery_edges.py
    score_devotion) applied to a single tree - RR 6, lane damage 3 (2 if DoT only, +1 proc), pets 4, +1 per support
    axis the tree invests in, conversion into a lane 2; kept at 6 and up."""
    return devotions_for({k for k, v in ME["masteries"][c].get("support", {}).items() if v >= 2}, lanes, pets)

def devotions_for(sup, lanes, pets, keep=6):
    keys = set(lanes)
    out = []
    for d in ME["devotions"].values():
        sc, why = 0, []
        for t in d["resist_reduction"]:
            if t == "Total" or t in keys or (t == "Elemental (F/C/L)" and keys & FCL):
                sc += 6; why.append(f"{t} RR")
        for t in lanes:
            roles = d["damage"].get(t)
            if roles:
                sc += (3 if {"pct", "flat"} & set(roles) else 2) + ("proc" in roles)
                why.append(t + (" DoT" if {"dot", "dot_pct"} & set(roles) else "") + (" proc" if "proc" in roles else ""))
        if pets and d["pet"]:
            sc += 4; why.append("pet bonuses")
        if set(d["support"]) & sup:
            sc += len(set(d["support"]) & sup); why.append("+" + "/".join(sorted(set(d["support"]) & sup))[:40])
        for cv in d["conversions"]:
            if cv.split("->")[1] in keys:
                sc += 2; why.append(f"conv→{cv.split('->')[1]}")
        if sc >= keep:
            out.append({"name": d["name"], "score": sc, "why": uniq(why),
                        "requires": "+".join(f"{x['amount']} {x['name']}" for x in d["affinity_required"])})
    return sorted(out, key=lambda x: -x["score"])

# ---------------------------------------------------------------- route guides (DAT-13)
# Every authored route gets the whole dossier walked for that one build: each section says how the build stands and
# lists what it already takes, what to add and what to avoid. Inputs: route_plan's pick (the route's skills), the
# lanes the route names, and the weapon kinds its skills lock it to (the intersection of their weapon flags).
ITEM_KIND = {"WeaponMelee_Sword": "Sword", "WeaponMelee_Axe": "Axe", "WeaponMelee_Mace": "Mace",
             "WeaponMelee_Dagger": "Dagger", "WeaponMelee_Scepter": "Scepter", "WeaponHunting_Ranged1h": "Ranged1h",
             "WeaponHunting_Ranged2h": "Ranged2h", "WeaponMelee_Sword2h": "Sword2h", "WeaponMelee_Axe2h": "Axe2h",
             "WeaponMelee_Mace2h": "Mace2h", "WeaponMelee_Spear2h": "Spear2h", "WeaponArmor_Shield": "Shield",
             "WeaponArmor_Offhand": "Offhand", "WeaponMagical_Staff": "Staff"}
ITEM_CLASS = {}
for _r in ITEMS.values():
    if _r.get("name"): ITEM_CLASS.setdefault(_r["name"], _r.get("Class"))
WEAPON_KEYS = {k for k, _ in WEAPONS} - {"Shield", "Offhand"}
TWO_KEYS = {"Ranged2h", "Sword2h", "Axe2h", "Mace2h", "Spear2h"}
SOFT = ("-% enemy damage", "-enemy Offensive Ability", "-enemy attack speed", "fumble (miss) chance", "projectile fumble")
FAM_WORD = {"melee 1h": "a one-handed melee weapon", "melee 2h": "a two-handed melee weapon", "ranged 1h": "a pistol",
            "ranged 2h": "a rifle or crossbow"}

def route_lanes(lane):
    """The lanes a route names ("Physical, Internal Trauma" -> Physical; "Pets: Bleeding" -> Bleeding), in order."""
    out = []
    for x in re.sub(r"\(pets\)|^Pets:", "", lane).split(","):
        x = x.strip()
        l = x if x in LANES else LANE.get(x)
        for y in (["Fire", "Cold", "Lightning"] if l == "Elemental" else [l] if l else []):
            if y not in out: out.append(y)
    return out

def gear_lanes(x):
    """Lanes of a gear model type name ("Elemental (F/C/L)", "Acid/Poison", "Vitality")."""
    x = x.replace(" (F/C/L)", "").replace("Acid/Poison", "Acid")
    return lanes_from({x}) if x in LANE else set()

ONE_KEYS = WEAPON_KEYS - TWO_KEYS

def loadouts(weap):
    """A skill's weapon flags as the loadouts it accepts: "Sword" (any off-hand), "Sword+S" (with a shield), "Sword+O"
    (with a caster off-hand). A one-hander flag takes any off-hand; a Shield / Offhand flag takes any one-hander with
    it (Forcewave: a two-hander or a shield). Empty = no lock."""
    out = set()
    for k in weap & WEAPON_KEYS:
        out |= {k, k + "+S", k + "+O"} if k in ONE_KEYS else {k}
    for f, tag in (("Shield", "+S"), ("Offhand", "+O")):
        if f in weap: out |= {k + tag for k in ONE_KEYS}
    return out

ALL_LOADOUTS = None

def hand_loadouts(mask):
    """The loadouts a hand-state mask accepts (Skill::QualifyingHandState; combined masks first, as the game checks)."""
    global ALL_LOADOUTS
    ALL_LOADOUTS = ALL_LOADOUTS or loadouts(WEAPON_KEYS | {"Shield", "Offhand"})
    melee1 = ONE_KEYS - {"Ranged1h"}
    if (mask & 0xc4) == 0xc4: return {t for t in ALL_LOADOUTS if t.split("+")[0] in ("Ranged1h", "Ranged2h")}
    if (mask & 0x44) == 0x44: return {"Ranged2h", "Ranged1h"}
    if (mask & 0x41) == 0x41: return melee1 | {"Ranged1h"}
    if (mask & 0x22) == 0x22: return {k + "+S" for k in melee1}
    if mask & 1: return set(melee1)
    if mask & 0x40: return {"Ranged1h"}
    return None

def wtext_keys(keys):
    mains = {k.split("+")[0] for k in keys}
    words = " or ".join(uniq(FAM_WORD[WEAPON_FAMILY[k]] for k in sorted(mains) if k in WEAPON_FAMILY)) or "a certain weapon"
    two = " or ".join(uniq(FAM_WORD[WEAPON_FAMILY[k]] for k in sorted(mains & TWO_KEYS)))
    one = " or ".join(uniq(FAM_WORD[WEAPON_FAMILY[k]] for k in sorted(mains & ONE_KEYS)))
    for tag, w in (("+S", "a shield"), ("+O", "a caster off-hand")):
        if any(k.endswith(tag) for k in keys) and not any(k in ONE_KEYS or k.endswith("+" + ("O" if tag == "+S" else "S")) for k in keys):
            return (f"{two}, or " if two else "") + (f"{one} with {w}" if mains & ONE_KEYS != ONE_KEYS else f"{w}")
    return words

def item_kind(n):
    return ITEM_KIND.get(ITEM_CLASS.get(n))

def hands_ok(kind, W):
    """Can a build whose weapon skills allow loadouts W (None = any) carry an item of this kind?"""
    if kind is None or W is None: return True
    if kind == "Shield": return any(k.endswith("+S") for k in W)
    if kind == "Offhand": return any(k.endswith("+O") for k in W)
    return kind in {k.split("+")[0] for k in W}

def route_guide(D, M, ids, r, R, gear):
    picked = R["_picked"]
    P = set(picked)
    pet_route = is_pet_route(r)
    goal_l = route_lanes(r["lane"]) or [LANE[t] for t in R["types"]][:1]
    goal, ML = set(goal_l), (goal_l[0] if goal_l else None)
    RL = lanes_from(set(R["types"]))
    allsk = [(c, s) for c in ids for s in M[c].values()]
    par = lambda c, s: M[c].get(s["parent"]) if s["parent"] else None
    child = lambda c, s: par(c, s) is not None          # rides on its base skill (as build() counts it)
    it = lambda n, why, g=None: dict(n=n, why=why, **({"g": g} if g else {}))

    # the weapon: every picked skill's weapon flags must hold at once
    def skill_loadouts(s):                              # weapon types and hand state both apply (UX-11)
        wk, hl = loadouts(s["weap"]), hand_loadouts(s.get("hands") or 0)
        return (wk & hl if wk else hl) if hl is not None else wk

    W, clash = None, []
    for c, s in picked.values():
        wk = skill_loadouts(s)
        if wk:
            if W is not None and not (W & wk): clash.append(s["name"])
            else: W = wk if W is None else W & wk
    weapon_route = bool(R["weapon"]) or any(s["role"] in ("default attack", "WPS") for _, s in picked.values())
    form = next((s["name"] for _, s in picked.values() if s["role"] == "transform"), None)
    caster = W is None and not weapon_route and not pet_route
    GW = loadouts(ONE_KEYS) if caster else W            # gear: a caster wants a one-hander and an off-hand
    hands = None if GW is None else {k.split("+")[0].lower() for k in GW} | (
        {"shield"} if hands_ok("Shield", GW) else set()) | ({"offhand"} if hands_ok("Offhand", GW) else set())
    gear_no = "a two-hander takes the off-hand slot a caster uses" if caster else "this build's weapon rules it out"
    excl = next((s["name"] for _, s in picked.values() if s["exclusive"]), None)

    # DAT-19: a were-form and weapon attacks rule each other out
    form_rec = next((s for _, s in picked.values() if s.get("formLock")), None)
    weap_side = [s["name"] for _, s in picked.values() if s["role"] in WEAPON_ATTACK_ROLES and s["parent"] not in P]

    main_atk = next((s["name"] for c, s in picked.values() if s["role"] == "attack" and s["parent"] not in P
                     and is_main(main_cd(M, c, s, picked), s["dur"])), None)

    def narrows(s):
        """Optional points never change the weapon the build's own skills settle (user 2026-12-18): a skill that needs a
        weapon the build does not already need (Ranged Expertise in a melee or free-weapon build, Shield Training beside
        a two-hander option) stays out of the fill."""
        wk = skill_loadouts(s)
        return bool(wk) and (W is None or not W <= wk)

    def lock(s):
        if main_atk and s["role"] == "WPS":
            return f"fires only on the default weapon attack, and this build presses {main_atk} instead"
        if form_rec and s["role"] in WEAPON_ATTACK_ROLES:
            return f"{form_rec['name']} form cannot use default weapon attacks or weapon pool skills"
        if s.get("formLock") and weap_side:
            return f"its form cannot use default weapon attacks or weapon pool skills, and this build runs {_and(weap_side[:2])}"
        wk = skill_loadouts(s)
        if not wk: return None
        if W is not None and not (wk & W): return f"needs {wtext_keys(wk)}, which this build's weapon rules out"
        if caster: return f"only works with {wtext_keys(wk)}, which a caster does not need"
        return None

    W_L = {l: len(goal_l) - i for i, l in enumerate(goal_l)}   # lane weight: the main lane counts most

    def judge(*fam):
        """(score, words): what skills (a base and its modifiers, or one skill) add to this build's lanes, weighted by
        lane; the words merge the family ("deals Cold, Lightning and Fire"). Empty words = nothing for these lanes."""
        sc, d, b, rrl, rr, cv, pb = 0, set(), set(), set(), set(), [], False
        for s in fam:
            x = judge_one(s)
            sc += x[0]; d |= x[1]; b |= x[2]; rrl |= x[3]; rr |= x[4]; cv += x[5]; pb |= x[6]
        key = lambda ls: sorted(ls, key=goal_l.index)
        out = ([f"deals {_and(key(d))}"] if d else []) + ([f"boosts {_and(key(b))}"] if b else [])               + ([f"lowers {_and(sorted(rr))} resistance"] if rr else [])               + ([_and([f"converts {pc:g}% {fr} to {to}" for fr, to, pc in cv])] if cv else []) + (["buffs every pet"] if pb else [])
        return sc, out

    def judge_one(s):
        part = partial_amps(s)                         # +% Fire only pays a route that hits with Fire (AMP_SIDES)
        b = {l for l in amps_of(s) & goal if l not in part or part[l] & set(R["types"])}
        d = lanes_of(s) & goal
        rrl = {l for t, *_ in s["rr"] for l in rr_lanes(t) & goal}
        rr = sorted({t for t, *_ in s["rr"] if rr_lanes(t) & goal})
        cv = [(fr, to, pc) for fr, to, pc in s["conv"] if s["role"] in GLOBAL_ROLES and LANE.get(to) in goal
              and LANE.get(fr) not in goal and (LANE.get(fr) in RL or (fr == "Physical" and weapon_route))]
        lw = lambda ls: sum(W_L[l] for l in ls)
        b = set() if pet_route else b
        pb = bool(pet_route and s.get("petb"))
        sc = lw(d) + 2 * lw(b) + 3 * lw(rrl) + lw({LANE[t] for _, t, _ in cv}) + (3 * len(goal_l) if pb else 0)
        return sc, d, b, rrl, set(rr), cv, pb

    gains = lambda s: judge(s)[1]

    # UX-19 / DAT-20: a picked base skill and its picked modifiers are one unit; every unit the build takes carries a
    # rationale (role, what it adds with values, what its modifier changes, how it works with the other picks, cast order
    # and uptime, what it was chosen over), all from the records
    kids_of = lambda c, s: [M[c][k] for k in s["children"] if k in P]
    fam_cd = lambda s, kids: fam_cooldown(s["cd"], [rec(k["path"]) for k in kids])
    B = lambda n: f"**{n}**"
    UN = lambda s, kids: B(s["name"]) + (" with " + _and([B(k["name"]) for k in kids]) if kids else "")

    def unit_kind(c, s, kids):
        if s["role"] in ("attack", "default attack"):
            if s["role"] == "default attack" or is_main(fam_cd(s, kids), s["dur"]): return "main attack"
            return "cooldown attack" if lanes_from(fam_types([s] + kids)) else "cooldown active"
        return {"toggle": "aura", "WPS": "weapon pool skill"}.get(s["role"], s["role"])

    def rr_facts(fam):
        """[(type, value, kind, seconds, source)] of the resistance reduction a family applies to this build's lanes."""
        return [(t, v, k, (x.get("rrdur") or {}).get(t) or x["dur"] or 0, x["name"])
                for x in fam for t, k, v, _ in x["rr"] if rr_lanes(t) & goal]

    def effects(fam, with_deal=True):
        """What a family does for this build, with values: deals, +%, resistance reduction, soft debuffs, conversions."""
        out, d = [], set()
        for x in fam:
            if not x.get("buff"): d |= lanes_of(x) & goal
        if with_deal and d: out.append(_and(sorted(d, key=goal_l.index)) + " damage")
        pv = defaultdict(float)
        for x in fam:
            for t, v in (x.get("pctv") or {}).items():
                # one side per bonus (AMP_SIDES): +% Burn counts only if the route deals Burn
                if (t in R["types"] or (t == "Elemental" and FCL & set(R["types"]))) and not pet_route: pv[t] += v
        if pv: out.append(_and([f"+{v:g}% {t}" for t, v in pv.items()]))
        for t, v, k, du, _ in rr_facts(fam):
            out.append(f"-{v:g}{'%' if k == '%' else ''} {t} resistance" + (f" for {du:g}s" if du else ""))
        for x in fam:
            for dname in x["deb"]:
                if dname in SOFT: out.append(f"{dname} {x['debv'].get(dname, 0):g}{DEB_UNIT.get(dname, '')}")
            for fr, to, pc in x["conv"]:
                if LANE.get(to) in goal or LANE.get(fr) in goal: out.append(f"converts {pc:g}% {fr} to {to}")
        return uniq(out)

    RRU = []                                              # units that lower this build's resistance: cast order
    for c, s in picked.values():
        if child(c, s) and par(c, s)["path"] in P: continue
        f_ = rr_facts([s] + kids_of(c, s))
        if f_ and s["role"] in HOTBAR | {"proc"}:
            RRU.append((max(du for *_, du, _ in f_), s["name"], fam_cd(s, kids_of(c, s)), sorted({t for t, *_ in f_}),
                        max(f_, key=lambda x: x[3])[4]))
    RRU.sort(key=lambda x: -x[0])

    SUPPORT = ("cooldown active", "debuff", "timed buff")
    sup_rank = {}
    for c in ids:
        us = [(judge(s, *kids_of(c, s))[0] + general(s, *kids_of(c, s))[0], s["name"]) for cc, s in picked.values()
              if cc == c and not child(cc, s) and unit_kind(c, s, kids_of(c, s)) in SUPPORT]
        for i, (_, n) in enumerate(sorted(us, key=lambda x: -x[0])): sup_rank[n] = i

    def rationale(c, s, alts=()):
        """The blurb for one unit the build takes: sentences, **bold** names."""
        kids = kids_of(c, s); fam = [s] + kids
        kind, cd, Mn = unit_kind(c, s, kids), fam_cd(s, kids), mname(c)
        ef = effects([s])                                  # the base alone; each modifier is told below
        out = []
        if kind == "main attack":
            out.append(f"{UN(s, kids)} is the main attack, pressed constantly"
                       + (" in place of the default weapon attack" if s["role"] == "default attack" else "")
                       + (f"; it hits with {s['weapon_pct']:g}% of weapon damage" if s["weapon_pct"] else "")
                       + (f" and brings {_and(ef)}" if ef else "") + ".")
        elif kind == "cooldown attack":
            out.append(f"{UN(s, kids)} is a {cd:g}s cooldown attack from {Mn} that adds burst between main-attack presses"
                       + (f": {_and(ef)}" if ef else "") + ".")
        elif kind in SUPPORT:
            rk = sup_rank.get(s["name"], 0)
            out.append(f"{UN(s, kids)} is {'the primary' if rk == 0 else 'a second' if rk == 1 else 'a further'} support skill "
                       f"from {Mn}" + (f": {_and(ef)}" if ef else f": {_and(general(s)[1]) or 'utility'}") + ".")
        else:
            word = {"passive": "an always-on passive", "aura": "a toggled aura (on all the time once switched on)",
                    "proc": "a proc that fires on its own", "weapon pool skill": "a weapon pool skill that fires from your "
                    "weapon attacks", "transform": "a transformation", "summon": "a summon"}.get(kind, an(kind) + " " + kind)
            g = general(s)[1] if not ef else []
            word = word.replace(" (", f" from {Mn} (", 1) if " (" in word else f"{word} from {Mn}"
            out.append(f"{UN(s, kids)} is {word}" + (f": {_and(ef)}" if ef else f": {_and(g)}" if g else "")
                       + (". It is the build's Exclusive" if s["exclusive"] else "") + ".")
        for k in kids:                                    # what the modifier changes
            kef = effects([k], with_deal=True) or general(k)[1]
            if judge(s)[0] <= 0 < judge(k)[0] and kef:
                out.append(f"On its own {B(s['name'])} does little for {_and(goal_l)}; {B(k['name'])} is what earns it the "
                           f"slot ({_and(kef)}).")
            elif kef:
                out.append(f"{B(k['name'])} adds {_and(kef)}.")
        out += rr_note(s, kind, cd)
        dr = drains(M[c], s)                               # the modifier it takes instead of one that drains its lane
        for l in goal_l:
            for n in dr.get(l, []):
                if n not in [k["name"] for k in kids]:
                    out.append(f"Leave {B(n)} off: it would convert its {l} away from the lanes this build boosts.")
        out += list(alts)
        return " ".join(out)

    def rr_note(s, kind, cd):
        """Resistance-reduction teamwork for one unit: how it combines with the others, cast order, uptime."""
        out = []
        mine = next((u for u in RRU if u[1] == s["name"]), None)
        if mine and len(RRU) > 1:                          # cast order by duration, with the other reductions
            i = RRU.index(mine)
            L = next((l for l in goal_l if any(l in rr_lanes(t) for t in mine[3])), None)
            mates = [u for u in RRU if u is not mine and L and any(L in rr_lanes(t) for t in u[3])]
            if mates: out.append(rr_stack(L, [mine[1]] + [u[1] for u in mates]))
            if i == 0 and mine[0] > RRU[1][0]:
                out.append(f"Activate it first: its {mine[0]:g}s lasts longer than {B(RRU[1][4])}'s {RRU[1][0]:g}s, so opening "
                           "with it keeps both up through the burst.")
            elif i > 0 and RRU[i - 1][0] > mine[0]:
                out.append(f"Activate it after {B(RRU[i - 1][4])}: its {mine[0]:g}s is shorter than that one's {RRU[i - 1][0]:g}s, "
                           "so it lands inside the longer debuff's window.")
        if mine and mine[0] and cd:
            out.append(f"At {mine[0]:g}s on a {cd:g}s cooldown it stays up all the time." if mine[0] >= cd else
                       f"It lasts {mine[0]:g}s on a {cd:g}s cooldown, up about {round(100 * mine[0] / cd)}% of the time, "
                       "so time it with the burst.")
        elif kind in ("debuff", "timed buff") and s["dur"] and cd and not mine:
            out.append(f"At {s['dur']:g}s on a {cd:g}s cooldown it stays up all the time." if s["dur"] >= cd else
                       f"It lasts {s['dur']:g}s on a {cd:g}s cooldown, up about {round(100 * s['dur'] / cd)}% of the time.")
        return out

    def rr_stack(L, names):
        """How the named units' reductions to lane L combine (Game.dll, traced 2026-12-18): a debuff that lowers the enemy's
        resistance stat sums with the rest (MergeDefense @0x100d96f0); offensive flat and % reductions keep one value per
        kind, the highest (DurationDamageManager::AddFixedDamage @0x10209f50, max per tick), Total merged with Elemental
        (Fire / Cold / Lightning) or Physical by max; the % comes off first (CombatAttributeAbsDefense::Process @0x100d9530)."""
        fs = [(x["name"], k, v) for c, s in picked.values() if s["name"] in names
              for x in [s] + kids_of(c, s) for t, k, v, _ in x["rr"] if L in rr_lanes(t)]
        deb = [(n, v) for n, k, v in fs if k == "flat (debuff)"]
        flat = sorted([(n, v) for n, k, v in fs if k == "flat"], key=lambda x: -x[1])
        pct = sorted([(n, v) for n, k, v in fs if k == "%"], key=lambda x: -x[1])
        tot = sum(v for _, v in deb) + (flat[0][1] if flat else 0)
        adds = [f"-{v:g} from {B(n)} (a debuff on the enemy's resistance)" for n, v in deb] + (
            [f"-{flat[0][1]:g} from {B(flat[0][0])} (a flat reduction)"] if flat else [])
        out = []
        if len(adds) > 1:
            out.append(f"on {L} resistance the reductions are of different kinds, so they add: {_and(adds)} make -{tot:g} "
                       "while both are up")
        if len(flat) > 1:
            out.append(f"{_and([B(n) for n, _ in flat])} are both flat reductions, and the game keeps only the highest of one "
                       f"kind, so {B(flat[1][0])} adds nothing while {B(flat[0][0])} is up")
        if len(pct) > 1:
            out.append(f"{_and([B(n) for n, _ in pct])} are both % reductions; only the highest applies")
        if pct:
            out.append(f"the {pct[0][1]:g}% from {B(pct[0][0])} comes off first, as a share of the enemy's {L} resistance")
        t = "; ".join(out)
        return (t[0].upper() + t[1:] + ".") if t else ""

    def unit_item(c, s, why, alts=(), g=None):
        x = it(s["name"], why, g)
        kids = kids_of(c, s)
        if kids: x["m"] = [k["name"] for k in kids]
        x["r"] = rationale(c, s, alts)
        return x

    SK = {s["name"]: (c, s) for c, s in allsk}

    def fits(n):                                         # an addition keeps the weapon the build's skills settle
        if n not in SK: return True
        c, s = SK[n]
        return not narrows(s) and not (par(c, s) and narrows(par(c, s)))

    def sec(k, t, say, take=(), add=(), skip=(), cap=8):
        add = [x for x in add if k in ("gear", "devotions", "attrs") or fits(x["n"])]
        return {"k": k, "t": t, "say": " ".join(x for x in say if x), "take": list(take), "add": list(add)[:cap],
                "skip": list(skip)[:cap]}

    bits = route_bits(D, R)
    secs = []

    # 1. damage
    take, say = [], []
    for c, s in picked.values():
        if child(c, s) or s["role"] in ("passive", "toggle"):
            continue
        fam = [s] + [M[c][k] for k in s["children"] if k in P]
        ls = lanes_from(fam_types(fam)) | (set((s.get("pet") or {}).get("lanes", [])) if s["role"] == "summon" else set())
        if ls:
            on = sorted(ls & goal)
            x = it(s["name"], ("deals " + _and(on)) if on else "side damage: " + _and(sorted(ls)))
            if fam[1:]: x["m"] = [k["name"] for k in fam[1:]]
            take.append(x)
    off = sorted(RL - goal) if not pet_route else []
    miss = [l for l in goal_l if l not in RL and not pet_route]
    say.append(f"This build stacks **{_and(goal_l)}**" + (f", led by {ML}." if len(goal_l) > 1 else "."))
    gt = [t for t in R["types"] if LANE[t] in goal]
    if gt and not pet_route: say.append(f"Boost {boost_words(gt)}.")
    if off: say.append(f"Some of its skills also deal {_and(off)}; that damage gets no help from those boosts, "
                       "so treat it as a bonus rather than something to build for.")
    if miss: say.append(f"No skill it takes deals {_and(miss)}, so that part of the plan rests on "
                        + ("the weapon's own damage and gear." if weapon_route else "gear or devotions."))
    if len(RL) >= 5 and not pet_route:
        say.append(f"Its damage is spread over {len(RL)} types; a gear conversion (see Conversions) narrows it.")
    secs.append(sec("lanes", "Damage", say, take))

    # 2. hotbar
    take, add, skip, mains, say = [], [], [], [], []
    hb = [(c, s) for c, s in picked.values() if s["role"] in HOTBAR and not child(c, s)]
    alt = R["_alts"]
    for c, s in hb:
        kids = kids_of(c, s)
        cd = fam_cd(s, kids)
        kind = unit_kind(c, s, kids)
        if kind == "main attack": mains.append(s["name"])
        rr = sorted({t for x in [s] + kids for t, *_ in x["rr"] if rr_lanes(t) & goal})
        why = [kind] + ([f"{cd:g}s cooldown"] if cd else []) + ([f"lowers {_and(rr)} resistance"] if rr else [])
        alts = []
        if kind == "main attack" and alt["main"] and len(mains) == 1:
            alts.append(f"It is chosen over {_and([B(n) for n in alt['main']])}, which the route also names: only one main "
                        f"attack runs, and the core lists {B(s['name'])} first.")
        if s["role"] in WEAPON_ATTACK_ROLES and alt.get("form"):
            alts.append(f"{B(alt['form'][0])} is left out: a were-form cannot use default weapon attacks or weapon pool "
                        "skills, and this build is built on them.")
        take.append(unit_item(c, s, ", ".join(why), alts))
        dr = drains(M[c], s)
        for k in (M[c][x] for x in s["children"] if x not in P):
            gone = [l for l in goal if k["name"] in dr.get(l, [])]
            if gone:
                skip.append(it(k["name"], f"on {s['name']}: converts its {_and(sorted(gone))} away"))
            elif s["role"] == "summon":
                continue                                  # pet modifiers: see Pets
            elif lock(k):
                skip.append(it(k["name"], f"on {s['name']}: {lock(k)}"))
            else:
                g = gains(k) + [d for d in k["deb"] if d in SOFT]
                if g: add.append(it(k["name"], f"on {s['name']}: " + ", ".join(g)))
    rr_hb = any("resistance" in x["why"] for x in take)
    for c, s in allsk:
        if s["path"] in P or child(c, s) or s["role"] not in HOTBAR or lock(s) or s["role"] == "summon":
            continue
        fam = [s] + [M[c][k] for k in s["children"]]
        rr = sorted({t for x in fam for t, *_ in x["rr"] if rr_lanes(t) & goal})
        if rr:
            via = [x["name"] for x in fam[1:] if any(rr_lanes(t) & goal for t, *_ in x["rr"])]
            add.insert(0, it(s["name"], f"lowers {_and(rr)} resistance" + (f" (with {_and(via)})" if via else "")))
    for c, s in allsk:                                    # DAT-19: a were-form against weapon attacks, either way round
        if s["path"] in P or child(c, s): continue
        if (s.get("formLock") and weap_side) or (form_rec and s["role"] in WEAPON_ATTACK_ROLES and (judge(s)[0] > 0)):
            skip.insert(0, it(s["name"], lock(s)))
    cand = 0
    if not mains and not weapon_route and not pet_route and not form:
        for c, s in allsk:
            if s["path"] in P or child(c, s) or s["role"] != "attack" or lock(s) or ML not in family(M[c], s)[1]:
                continue
            if is_main(s["cd"] or 0, s["dur"]):
                cand += 1
                add.insert(0, it(s["name"], f"{an(ML)} {ML} attack you can press constantly"))
    if mains: say.append(f"Main attack: {_and(mains)}; the rest of the bar is cast on cooldown.")
    if alt["main"] and mains:
        say.append(f"The route also names {_and(['**' + n + '**' for n in alt['main']])} as a main attack: swap "
                   f"{'it' if len(alt['main']) == 1 else 'one'} in for {mains[0]} rather than running both.")
    elif pet_route: say.append("The pets deal the damage; your buttons summon them, debuff the enemy and buff the pack.")
    elif form: say.append(f"**{form}** carries the attacks while it lasts; the other buttons are cast around it.")
    elif mains: pass                                  # the main attack line above says it all
    elif weapon_route: say.append("No spam skill is picked, so the default weapon attack is the main attack and the "
                                  "weapon pool skills fire from it.")
    elif cand: say.append(f"Nothing here can be pressed constantly: add {an(ML)} {ML} attack from the list below as the main attack.")
    else: say.append(f"Every attack here is on a cooldown and {f'neither tree has {an(ML)}' if len(ids) > 1 else 'the tree has no'} "
                     f"{ML} attack to press constantly, so the default weapon attack fills the gaps.")
    say.append(f"It uses {len(hb)} button{'s' if len(hb) != 1 else ''}" + (
        ", more than one hotbar row; drop the weakest cooldown if the bar feels crowded." if len(hb) > 10 else "."))
    if not rr_hb and not pet_route:
        say.append(f"Nothing on its bar lowers {ML} resistance" + ("; the additions below do." if any(
            "resistance" in x["why"] for x in add) else "; take it from gear and devotions."))
    secs.append(sec("hotbar", "Hotbar", say, take, add, skip))

    # 3. always-on
    take, add, skip, say = [], [], [], []
    for c, s in allsk:
        p = par(c, s)
        on_always = child(c, s) and p["role"] in ("passive", "toggle")
        if not (s["role"] in ("passive", "toggle", "proc", "WPS") or on_always):
            continue
        if s["role"] == "proc" and p and p["role"] in HOTBAR:
            continue                                      # rides on a button skill
        on = f"on {p['name']}: " if p and (on_always or s["role"] == "proc") else ""
        g = gains(s)
        if s["path"] in P:
            if on_always and p["path"] in P: continue    # UX-19: rides in its base skill's entry
            kids = kids_of(c, s)
            g = judge(s, *kids)[1] or general(s, *kids)[1]
            take.append(dict(unit_item(c, s, on + (", ".join(g) or s["role"]) + (" (Exclusive)" if s["exclusive"] else "")),
                             _c=c, _s=s))
            continue
        why = lock(s)
        if not why and s["role"] == "WPS" and not weapon_route:
            why = "fires only on the default weapon attack, which this build does not lean on"
        if not why and s["exclusive"] and excl:
            why = f"only one Exclusive can run; this build runs {excl}"
        if why and (g or s["exclusive"]):
            skip.append(it(s["name"], on + why))
        elif g and not why:
            add.append(dict(it(s["name"], on + ", ".join(g) + (" (Exclusive)" if s["exclusive"] else "")
                               + ("; take " + p["name"] + " too" if on and p["path"] not in P else "")),
                            _s=judge(s)[0], _x=s["exclusive"], _g=_and(g)))
    add.sort(key=lambda x: -x["_s"])                     # weighted by lane: the main lane's boosts and RR first
    ex = [x for x in add if x["_x"]]
    rec_excl = ex[0]["n"] if ex and not excl else None
    for x in ex[1:]:                                     # only one Exclusive: the best-scoring one stays
        add.remove(x); skip.append(it(x["n"], f"only one Exclusive can run; {ex[0]['n']} fits better ({ex[0]['_g']})"))
    add = [{k: v for k, v in x.items() if not k.startswith("_")} for x in add]
    for x in take:                                       # DAT-20: the Exclusive, against the ones it was chosen over
        if x["_s"]["exclusive"]:
            oth = [(judge(o)[0], o["name"], judge(o)[1]) for _, o in allsk if o["exclusive"] and o["path"] not in P and not lock(o)]
            oth.sort(key=lambda o: -o[0])
            if oth:
                x["r"] += (f" It is chosen as the Exclusive over " + _and([f"{B(n)} ({_and(w) if w else 'nothing for ' + _and(goal_l)})"
                                                                     for _, n, w in oth[:3]])
                           + ": only one Exclusive can run, and this one feeds the build's lanes most.")
    take = [{k: v for k, v in x.items() if not k.startswith("_")} for x in take]
    say.append((f"It takes {len(take)} always-on skill{'s' if len(take) != 1 else ''}" if take else "It takes no always-on skill")
               + (f", with **{excl}** as its Exclusive." if excl else "."))
    if not excl:
        say.append(f"It names no Exclusive; **{rec_excl}** suits it best: it {ex[0]['_g']}." if rec_excl
                   else "No Exclusive in these trees helps its lanes.")
    if add: say.append("Spare points go to the additions below, which feed its lanes without a button.")
    if caster and any("WPS" == s["role"] for _, s in allsk):
        say.append("As a caster it gets nothing from weapon pool skills.")
    secs.append(sec("always", "Always-on", say, take, add, skip))

    # 4. debuffs
    take, add, say, seen = [], [], [], set()
    rr_types, pair_rr = defaultdict(list), set()
    for c, s in allsk:
        owner = par(c, s) if s["role"] in CHILD_ROLES | {"proc"} and par(c, s) else s
        via = f" via {owner['name']}" if owner is not s else ""
        for t, k, v, _ in s["rr"]:
            if not rr_lanes(t) & goal: continue
            pair_rr.add(t)
            val = f"-{v:g}{'%' if k == '%' else ''} {t} resistance"
            if s["path"] in P and owner["path"] in P:
                rr_types[t].append(s["name"]); take.append(dict(it(s["name"], val), _o=owner))
            elif (s["name"], t) not in seen and not lock(owner) and not (owner["role"] == "WPS" and not weapon_route):
                add.append(it(s["name"], val + via))
            seen.add((s["name"], t))
        if s["path"] in P and owner["path"] in P:
            for d in s["deb"]:
                if d in SOFT: take.append(dict(it(s["name"], f"{d} {s['debv'].get(d, 0):g}{DEB_UNIT.get(d, '')}"), _o=owner))
        if pet_route and s["path"] in P and s.get("pet"):
            for t, *_ in s["pet"]["rr"]:
                if rr_lanes(t) & goal and t not in rr_types:
                    rr_types[t].append(s["name"]); take.append(it(s["name"], f"its pets lower {t} resistance"))
    units_d = {}                                          # UX-19: one entry per base skill, its modifiers named with it
    for x in take:
        o = x.get("_o")
        if not o: units_d[x["n"] + "|" + x["why"]] = x; continue
        u = units_d.setdefault(o["name"], {"n": o["name"], "why": [], "m": [], "_o": o})
        if x["n"] != o["name"] and x["n"] not in u["m"]: u["m"].append(x["n"])
        u["why"].append(x["why"] + (f" ({x['n']})" if x["n"] != o["name"] else ""))
    take = []
    for u in units_d.values():
        o = u.pop("_o", None)
        if o is not None:
            u["why"] = "; ".join(u["why"])
            if not u["m"]: del u["m"]
            ks = [k for k in (kids_of(cc, o) for cc in ids if o["path"] in M[cc]) for k in k]
            note = rr_note(o, unit_kind(next(cc for cc in ids if o["path"] in M[cc]), o, ks), fam_cd(o, ks))
            if note: u["r"] = " ".join(note)
        take.append(u)
    has = sorted(rr_types)
    covers = lambda l: any(l in rr_lanes(t) for t in rr_types)
    if has: say.append(f"The build lowers {_and(has)} resistance, which raises every hit and tick of that type.")
    bare = [l for l in goal_l if not covers(l)]
    if bare:
        offer = [l for l in bare if any(l in rr_lanes(t) for t in pair_rr)]
        say.append(f"Nothing it takes lowers {_and(bare)} resistance" + (
            "; the additions below do, and they are worth the points." if offer else
            "; neither tree can, so it comes from gear and devotions (below)." if len(ids) > 1 else
            "; the tree cannot, so it comes from gear and devotions (below)."))
    if len(RRU) > 1:
        say.append("In the game a debuff on the enemy's resistance adds to a flat or % reduction, but two reductions of the "
                   "same kind do not add: only the highest counts. Activate the longest-lasting one first.")
    secs.append(sec("debuffs", "Enemy debuffs", say, take, add))

    # 5. conversions
    take, add, skip, say = [], [], [], []
    for c, s in allsk:
        p = par(c, s)
        for fr, to, pc in s["conv"]:
            frl, tol = LANE.get(fr, fr), LANE.get(to, to)
            scope = "whole build" if s["role"] in GLOBAL_ROLES else f"only {p['name']}" if p else "this skill"
            why = f"{pc:g}% {fr} to {to}, {scope}"
            if s["path"] in P:
                take.append(it(s["name"], why)); continue
            if not (s["role"] in GLOBAL_ROLES or (p and p["path"] in P)):
                continue                                  # converts a skill the build does not use
            if s["exclusive"] and s["name"] != rec_excl:
                continue                                  # an Exclusive the build will not run (see Always-on)
            if tol in goal and frl not in goal and (frl in RL or s["role"] in GLOBAL_ROLES):
                add.append(it(s["name"], why + f": moves damage into {tol}"))
            elif frl in goal and tol not in goal:
                skip.append(it(s["name"], why + f": takes damage out of {frl}"))
    feed = uniq(json.dumps(x, sort_keys=True) for x in (gear or {}).get("conversion_creates", []) + (gear or {}).get("conversion_negates", []))
    for x in map(json.loads, feed):
        f, t = x["conv"].split("->")
        fl, tl = gear_lanes(f), gear_lanes(t)
        if not hands_ok(item_kind(x["src"]), GW): continue
        why = f"{x['slot']}, {f} to {t} {x['pct']}%"
        if tl & goal and fl & (RL - goal):
            add.append(it(x["src"], why + ": moves your side damage into the main lanes", "gear"))
        elif fl & goal and not tl & goal:
            skip.append(it(x["src"], why + ": pulls damage out of the main lanes", "gear"))
    add, skip = uniq_items(add), uniq_items(skip)
    whole = [x["n"] for x in take if "whole build" in x["why"]]
    if take: say.append(f"It already converts with {_and([x['n'] for x in take])}" + (" (the whole build)" if whole else "") + ".")
    else: say.append("It takes no conversion skill.")
    if add: say.append("The additions below move damage it already deals into its main lanes, so one set of boosts covers more of it.")
    if skip: say.append("Avoid the ones listed last: they turn this build's main damage into a type it does not boost.")
    secs.append(sec("conv", "Conversions", say, take, add, skip))

    # 6. pets
    take, add, say = [], [], []
    summ = [(c, s) for c, s in allsk if s["role"] == "summon" and not s.get("scaled")]
    for c, s in summ:
        pl = sorted((s.get("pet") or {}).get("lanes", []))
        if s["path"] in P:
            take.append(it(s["name"], "pets deal " + (_and(pl) or "little damage")))
            for k in (M[c][x] for x in s["children"] if x not in P):
                kp = k.get("pet") or {}
                kl = set(kp.get("lanes", [])) & goal
                if pet_route and (kl or kp.get("rr") or kp.get("deb")):
                    add.append(it(k["name"], f"on {s['name']}: " + (f"adds {_and(sorted(kl))}" if kl else "adds debuffs")))
        elif pet_route and set(pl) & goal:
            add.append(it(s["name"], "another summon in " + _and(sorted(set(pl) & goal))))
    if pet_route:
        for c, s in allsk:
            if s["path"] not in P and s.get("petb") and not lock(s) and not (s["exclusive"] and excl):
                add.append(it(s["name"], "buffs every pet"))
        say.append(f"A pet build: {_and([x['n'] for x in take]) or 'its summons'} carry the damage. Points beyond the "
                   "summons go to their modifiers and to skills that buff every pet; your own +% damage does not reach them.")
    elif not summ:
        say.append("Neither tree summons, so there is no pet layer." if len(ids) > 1 else "The tree does not summon.")
    elif take:
        say.append(f"Not a pet build: {_and([x['n'] for x in take])} {'is' if len(take) == 1 else 'are'} here as support "
                   "(a distraction and extra hits), so they need no more than the points the route gives them.")
    else:
        say.append(f"Not a pet build. The trees' summons ({_and([s['name'] for _, s in summ][:4])}) can still serve as a "
                   "distraction for a point each, but they add nothing to this build's own damage.")
    secs.append(sec("pets", "Pets", say, take, add))

    # 7. weapons and gear
    add, skip, say = [], [], []
    if clash:
        say.append(f"Weapon clash: {_and(clash)} need{'s' if len(clash) == 1 else ''} a different weapon from the rest; "
                   "drop one side.")
    if W is not None:
        say.append(f"Its skills need {wtext_keys(W)}" + ("" if hands_ok("Shield", W) or hands_ok("Offhand", W)
                                                         else ", so no shield or off-hand") + ".")
    elif caster:
        say.append("No skill here locks the weapon: a caster takes the weapon and off-hand with the best skill "
                   "bonuses and stats for its lanes.")
    elif pet_route:
        say.append("No skill here locks the weapon: pick gear for its bonuses to pets and to the summon skills.")
    else:
        say.append("No skill here locks the weapon type, but it attacks with its weapon: pick the weapon for "
                   "damage first.")
    if bits.get("weapon"): say.append(bits["weapon"])
    skill_recs = {q for x in P for q, _ in chain(x)}
    for n, lbl in (gear or {}).get("plus_names") or []:
        if not name_ok(n, skill_recs): continue           # DAT-18: max-level gear only
        if hands_ok(item_kind(n), GW):
            if sum(1 for x in add if x.get("g") == "skills") < 5: add.append(it(n, lbl, "skills"))
        else:
            skip.append(it(n, f"{SLOT_OF.get(ITEM_CLASS.get(n), 'weapon')}: {gear_no}", "skills"))
    for t, items in (gear or {}).get("rr_items", {}).items():
        gl = {"Elemental (F/C/L)": FCL, "Total": set(LANES)}.get(t, {t})
        if gl & goal:
            for n in [n for n in uniq(n for n, _ in items) if hands_ok(item_kind(n), GW) and name_ok(n, skill_recs)][:3]:
                add.append(it(n, f"{'All' if t == 'Total' else t} resistance reduction", "RR"))
    if pet_route:                                        # +% damage on a component is the player's, not the pets'
        say.append("Your own +% damage does not reach the pets, so pick components and augments for their bonuses "
                   "to all pets; the resistance reduction below still helps, since it lowers the enemy's resistance.")
    else:
        for x in craft_for(COMPONENTS, "ItemRelic", goal, n=1, hands=hands):
            add.append(it(x["n"], f"{x['fits']}: {', '.join(x['why'])}", "component"))
        for x in craft_for(AUGMENTS, "ItemEnchantment", goal, n=1, hands=hands):
            add.append(it(x["n"], f"{x['fits']}: {', '.join(x['why'])}", "augment"))
    if add: say.append("The list below: items with skill ranks for " + ("the tree" if len(ids) == 1 else "both trees")
                       + ", gear that lowers the lanes' resistance" + ("" if pet_route else ", and the best component "
                       "and augment per item group") + ".")
    secs.append(sec("gear", "Weapons and gear", say, (), uniq_items(add), skip, cap=30))

    # 8. attributes
    rows, need = attr_rows([x["n"] for x in add if x.get("g") == "skills"])
    say, word = [], {"phy": "Physique", "cun": "Cunning", "spi": "Spirit"}
    if R["attr"]:
        say.append(f"Meet the gear's requirements first, then put the rest into **{R['attr']}**, which boosts {ML} damage.")
        if R["attrOther"]: say.append(f"{_and(R['attrOther'])} scale{'s' if len(R['attrOther']) == 1 else ''} with "
                                      f"{'Spirit' if R['attr'] == 'Cunning' else 'Cunning'}, a smaller share of this build.")
    else:
        say.append("Pets do not scale with your attributes: meet the gear's requirements, then put the rest into "
                   "Physique for health and Defensive Ability.")
    if need:
        say.append("Of the gear above, the heaviest ask for " + _and(
            [f"{'about ' if v['approx'] else ''}{v['v']} {word[k]} ({v['n']}, {v['pts']} points)" for k, v in need.items()])
            + f"; a level-100 character has {ATTR_POINTS} points.")
        over = [v["n"] for v in need.values() if v["pts"] > ATTR_POINTS]
        if over: say.append(f"{_and(over)} need{'s' if len(over) == 1 else ''} more than points alone can buy, so "
                            "gear with that attribute has to make up the rest.")
    secs.append(sec("attrs", "Attributes", say, (), [it(x["n"], " · ".join(
        f"{word[k]} {'~' if x['approx'] else ''}{x[k]}" for k in ("phy", "cun", "spi") if x[k])) for x in rows]))

    # 9. devotions
    sup = set().union(*[{k for k, v in ME["masteries"][c].get("support", {}).items() if v >= 2} for c in ids])
    devs = devotions_for(sup, goal_l, pet_route)[:6]
    say = []
    rrd = [d["name"] for d in devs if any(w.endswith(" RR") for w in d["why"])]
    if rrd: say.append(f"**{rrd[0]}** is the first big target: it lowers resistance for this build's lanes.")
    say.append("Check each one's affinity cost against the path you can afford; the cheap ones on the way give the affinity.")
    secs.append(sec("devotions", "Devotions", say, (), [it(d["name"], ", ".join(d["why"]) + (
        f" · needs {d['requires']}" if d["requires"] else "")) for d in devs]))

    # 10. skill points: the core build (the route's core skills at full rank, which must fit), then optional paths for
    # what is left, in order: the recommended Exclusive, the route's other named skills, then skills the route's
    # mastery levels unlock, each a base with its useful modifiers at full rank, scored by judge(). A path's cost
    # includes any mastery levels it needs beyond what is already bought; the fill takes the best that still fit.
    say = [bits["points"]]
    CP = R["_core"]
    lv = lambda s: TIER_LEVELS[(s["tier"] or 1) - 1]
    take = []
    for c, s in CP.values():                             # the reach a core skill alone pays: levels past the rest of the core
        if s["parent"] in CP: continue                    # UX-19: a modifier rides in its base skill's entry
        others = [lv(x) for cc, x in CP.values() if cc == c and x is not s]
        gap = lv(s) - max(others + [1])
        ks = [x for cc, x in CP.values() if x["parent"] == s["path"]]
        fr = sum(NODE[x["path"]]["maxLevel"] for x in [s] + ks if x["path"] in NODE)
        take.append(dict(it(s["name"], f"core: full rank ({fr} points)" + (f"; the only core skill this deep in {mname(c)}, it costs "
                                                      f"{gap} more mastery levels to reach (level {lv(s)})" if gap > 0 and others else
                                                      f"; reaching it takes {mname(c)} to level {lv(s)}" if gap > 0 else "")),
                         **({"m": [x["name"] for x in ks]} if ks else {})))
    bar = {b["t"]: b["lvl"] for b in R["bars"]}
    cur = {b["t"]: b["lvl"] for b in R["coreBars"]}
    open_ = lambda c, s: TIER_LEVELS[(s["tier"] or 1) - 1] <= bar[c]
    ranks = lambda s: NODE[s["path"]]["maxLevel"] if s["path"] in NODE else 1
    need = lambda fam: {c: max(TIER_LEVELS[(x["tier"] or 1) - 1] for cc, x in fam if cc == c) for c in {cc for cc, _ in fam}}
    unit = lambda n, fam, sc, why, k: {"n": n, "names": [x["name"] for _, x in fam], "ranks": sum(ranks(x) for _, x in fam),
                                       "m": [x["name"] for _, x in fam[1:] if x["role"] in CHILD_ROLES],
                                       "need": need(fam), "s": sc, "why": why, "k": k,
                                       "by": {c: max((lv(x), x["name"]) for cc, x in fam if cc == c)[1] for c in {cc for cc, _ in fam}}}

    def usable(c, s):
        if s["path"] in P or lock(s) or narrows(s): return False
        if not open_(c, s) and not (s["exclusive"] and s["name"] == rec_excl): return False   # the Exclusive may raise a bar
        if s["role"] == "WPS" and not weapon_route: return False
        if s["role"] == "summon" and not pet_route: return False
        if s["exclusive"] and (excl or s["name"] != rec_excl): return False
        return True
    units = []
    for c, s in picked.values():                      # the route's own skills outside the core: base + named modifiers
        if s["path"] in CP or (s["parent"] in picked and s["parent"] not in CP):
            continue
        fam = [(c, s)] + [(c, M[c][k]) for k in s["children"] if k in picked and k not in CP]
        sc, w = judge(*[x for _, x in fam])
        if not w: w = general(*[x for _, x in fam])[1]   # a defence or build-wide skill the route names
        on = f"on {par(c, s)['name']}: " if s["parent"] in CP else ""
        units.append(unit(s["name"], fam, sc, "named in the route: " + on + (", ".join(w) or s["role"]), 1))
    for c, s in allsk:
        if not usable(c, s): continue
        spam_u = False
        p = par(c, s)
        if p and p["path"] in P:                         # a modifier on a skill the build already takes
            sc, w = judge(s)
            drain = any(s["name"] in v for l, v in drains(M[c], p).items() if l in goal)
            if sc > 0 and not drain:
                units.append(unit(s["name"], [(c, s)], sc, f"on {p['name']}: " + ", ".join(w), 2))
            continue
        if p: continue                                   # a modifier on a skill outside the build: rides with its base
        dr = drains(M[c], s)
        kids = [M[c][k] for k in s["children"]]
        kids = [k for k in kids if usable(c, k) and judge(k)[0] > 0 and not any(k["name"] in dr.get(l, []) for l in goal)]
        sc, w = judge(s, *kids)
        note = ""
        if sc <= 0 and s["role"] in ("passive", "toggle", "proc"):
            sc, w = general(s)
            note = "; helps any build" if sc else ""
        if sc <= 0: continue
        if s["role"] in ("attack", "default attack"):
            # a second press-constantly attack competes with the main one for time; a cooldown attack less so.
            # Debuffs, buffs and always-on skills cost little or no upkeep, so they keep their full value.
            spam = s["role"] == "default attack" or is_main(fam_cd(s, kids), s["dur"])   # with its modifiers' cooldown
            if spam and (mains or weapon_route or form):
                continue                                 # one main attack per build (user 2026-12-18)
            if not spam:
                sc *= 0.75
            spam_u = spam
        elif s["role"] == "debuff" and s["dur"]:
            note = f"; lasts {s['dur']:g}s, so it costs one cast per {s['dur']:g}s"
        tmp = {x: picked[x] for x in P}; tmp[s["path"]] = (c, s)
        pre_needs(M, tmp)
        pre = [cs[1] for x, cs in tmp.items() if x not in P and x != s["path"]]
        u = unit(s["name"], [(c, s)] + [(c, k) for k in kids] + [(c, x) for x in pre], sc,
                 ", ".join(w) + (f"; with {_and([k['name'] for k in kids])}" if kids else "")
                 + (f"; needs a point in {_and([x['name'] for x in pre])} first" if pre else "") + note, 2)
        u["ranks"] -= sum(ranks(x) - 1 for x in pre)      # the prerequisite needs one point, not full rank
        if s["exclusive"]:
            u["k"], u["why"] = 0, "the Exclusive: " + u["why"]
        u["spam"] = spam_u
        units.append(u)
    # Value per point (user 2026-12-17: "cost to reach"). A path's points are its ranks plus the mastery levels still
    # to buy to reach its tier; that reach is shared among every useful path the same raise unlocks (the more a tier
    # holds that the build wants, the easier the trip), and paths are re-priced after each pick (once a tier is
    # reached, the next path there pays nothing to reach it). Weights: an Exclusive is a capstone whose one record
    # understates it (x3); a skill the route names carries the author's intent (x1.5).
    for u in units:
        u["v"] = u["s"] * (3 if u["k"] == 0 else 1.5 if u["k"] == 1 else 1)
    spare = R["budget"] - R["core"]

    def price(u, pool):
        raise_ = {c: l - cur[c] for c, l in u["need"].items() if l > cur[c]}
        share = sum(v / (1 + sum(1 for o in pool if o is not u and o["need"].get(c, 0) > cur[c])) for c, v in raise_.items())
        u["reach"], u["cost"] = sum(raise_.values()), u["ranks"] + sum(raise_.values())
        u["dens"] = u["v"] / (u["ranks"] + share)
        u["raise"] = "".join(f"; {v} of them to reach {mname(c)} level {u['need'][c]}" for c, v in raise_.items())
        return u["cost"]
    fill, left, part, pool = [], max(0, spare), None, list(units)
    while pool:
        for u in pool: price(u, pool)
        fit = [u for u in pool if u["cost"] <= left]
        if not fit: break
        u = max(fit, key=lambda x: (x["dens"], -x["cost"]))
        fill.append(u); pool.remove(u); left -= u["cost"]
        if u.get("spam"):                                # one main attack per build: the others leave the pool
            pool = [o for o in pool if not o.get("spam")]
        for c, l in u["need"].items(): cur[c] = max(cur[c], l)
    # Shown reach is marginal: measured from the deepest node the rest of the finished build reaches in that mastery
    # (Star Pact pays 25 past Elemental Balance at level 25, not 30 from the core's 20). The fill's total is unchanged.
    deep = {c: max(((lv(s), s["name"]) for cc, s in CP.values() if cc == c), default=(1, None), key=lambda x: x[0]) for c in ids}
    for u in fill:
        for c, l in u["need"].items():
            top_ = max([deep[c]] + [(o["need"][c], o["by"][c]) for o in fill if o is not u and c in o["need"]], key=lambda x: x[0])
            if l <= top_[0] and l > deep[c][0]:          # a deeper path in the fill pays this stretch too
                u["reachText"] = u.get("reachText", "") + (f"; shares {l - deep[c][0]} levels of reach ({mname(c)} "
                                                           f"{deep[c][0]} to {l}) with {top_[1]}")
            elif l > top_[0]:
                u["reachText"] = u.get("reachText", "") + (f"; {l - top_[0]} of them to reach {mname(c)} level {l}"
                                                           + (f" (past {top_[1]}, level {top_[0]})" if top_[1] else ""))
                u["reach_m"] = u.get("reach_m", 0) + l - top_[0]
        u["cost"], u["raise"] = u["ranks"] + u.get("reach_m", 0), u.get("reachText", "")
    for u in pool: price(u, pool)
    pool.sort(key=lambda x: -x["dens"])
    if left and pool:                                    # the rest goes into the best path whose reach still fits
        ok = [u for u in pool if u["reach"] < left]          # prefer one the rest mostly fills (a quarter or more)
        part = next((u for u in ok if left >= u["cost"] / 4), ok[0] if ok else None)
    one = any(u.get("spam") for u in fill + ([part] if part else []))
    for u in list(pool):                                 # the ranked rest keeps at most one main attack too
        if u.get("spam") and u is not part:
            if one: pool.remove(u)
            one = True
    units = fill + ([part] if part else []) + [u for u in pool if u is not part]
    R["extra"] = [n for u in fill + ([part] if part else []) for n in u["names"]]
    # DAT-26: the paths ranked below, which spend whatever full bars and full-rank prerequisites leave
    more = [n for u in units if u not in fill and u is not part for n in u["names"] if n not in R["extra"]]
    # last resort: the masteries' other passives, then their auras, buffs and curses, then those skills' plain modifiers,
    # shallowest first (no attack, summon, Exclusive or transmuter, so no weapon, pet or main-attack clash)
    rest = [s for _, s in allsk if s["path"] not in P and not s["exclusive"] and s["name"] not in R["extra"] + more
            and not lock(s) and not narrows(s)]
    rank = {"passive": 0, "toggle": 1, "timed buff": 1, "proc": 1, "debuff": 2}
    bases = sorted([s for s in rest if not s["parent"] and s["role"] in rank], key=lambda s: (rank[s["role"]], s["tier"] or 1))
    ok = P | {s["path"] for s in bases}
    more += [s["name"] for s in bases] + [s["name"] for s in sorted(rest, key=lambda s: s["tier"] or 1)
                                          if s["role"] == "modifier" and s["parent"] in ok]
    if more: R["more"] = more
    opts = [dict(it(u["n"], f"{u['cost']} points: {re.sub(r'; with [^;]*', '', u['why']) if u['m'] else u['why']}{u['raise']}",
                    "suggested" if u in fill else "partly" if u is part else None), **({"m": u["m"]} if u["m"] else {}))
            for u in units[:12]]
    pts = lambda n: f"{n} point{'s' if n != 1 else ''}"
    used = spare - left                                  # real spend: shared reach is counted once
    if spare < 0:
        say.append("The core alone is over the cap: max the first core skills and leave the last below full rank.")
    elif units:
        say.append(f"The core build leaves {pts(spare)} for the optional paths below, ranked by value per point: a path's "
                   "points include the mastery levels still needed to reach its tier, shared with every other path that "
                   "raise opens (those levels still add the mastery's own health and attributes)"
                   + (f"; the suggested fill ({_and([u['n'] for u in fill])}) uses {used}" if fill else "")
                   + (", shared reach counted once" if fill and used != sum(u["cost"] for u in fill) else "")
                   + (f"; {part['n']} takes the {'rest' if fill else pts(spare)} ({pts(spare - used)} of its {part['cost']})" if part else "")
                   + (f"; {pts(left)} stay free for a deeper skill if you raise a mastery" if left and not part else "")
                   + ". Preview build loads the core and the suggested fill.")
    elif spare > 0:
        say.append(f"The core build leaves {pts(spare)}; nothing else the route's mastery levels unlock helps it, "
                   "so spend them by raising a mastery for a deeper skill.")
    sp = sec("points", "Skill points", say, take, opts, cap=40)
    sp["labels"] = {"take": "Core build", "add": "Optional paths"}
    secs.append(sp)

    # DAT-14: the devotion path and gear loadout Preview build loads with the skills
    sup = set().union(*[{k for k, v in ME["masteries"][c].get("support", {}).items() if v >= 2} for c in ids])
    devo = plan_devotions(goal_l, pet_route, sup)
    R["devo"] = [d["id"] for d in devo]
    # DAT-14: gear after the skills (user 2026-12-18): skills are bought at full rank with points; the loadout is scored for
    # the finished build, ranks to its skills being one factor beside the lanes, resistance reduction and the rest, and the
    # ranks it adds are a bonus past full rank
    by_nm = {s["name"]: s["path"] for _, s in allsk}
    paths = set(CP) | {by_nm[n] for n in R["extra"] if n in by_nm}
    dual = 0
    for x in paths:
        dual |= next((s["hands"] for c in ids for s in M[c].values() if s["path"] == x), 0) if x in NODE else 0
    taken = {}
    split = point_split(R, r, ids, taken)                # DAT-21; its bars give the attributes the requirements count
    # UX-17 / DAT-18: requirements meet the live attribute, so the bars Preview build buys, the devotion path's flat and %
    # attributes and the build's always-on skills' ones (at the rank taken; points in a node give none themselves) count
    # too (the app's character sheet does the same)
    sk_recs = [(r_, taken.get(s_["path"], 0)) for c_ in ids for s_ in M[c_].values()
               if s_["path"] in paths and s_["global"] for _, r_ in chain(s_["path"])]
    def attrs_for(devo):
        """(free attributes, devotion star stats) for a devotion path."""
        free = bar_attrs({x["t"]: x["bar"] for x in split})
        stars = [x for d in devo for c_ in CONS if c_["id"] == d["id"] for st in c_["stars"] for x in st["stats"]]
        for k, f in ATTR_FIELD.items():
            free[k] += sum(x["value"] for x in stars if x["field"] == f) + sum(at_rank(r_.get(f), n) for r_, n in sk_recs)
            pct = (sum(x["value"] for x in stars if x["field"] == f + "Modifier")
                   + sum(at_rank(r_.get(f + "Modifier"), n) for r_, n in sk_recs))
            free[k] += int(pct / 100 * (ATTR_BASE + free[k]))
        return free, stars
    # DAT-29: the main attack the gear is scored for: a default-attack replacer, else the pressed attack
    main_p = next((x for x in sorted(paths) if x in NODE and (skill_of(x) or {}).get("role") == "default attack"
                   and (skill_of(x) or {}).get("parent") not in paths), None) or by_nm.get(main_atk)
    # DAT-24 (D-022): the tag path above is pass 1, so gear can be picked; pass 2 re-chooses the devotions on the damage
    # model against that gear (powers bound to build skills, resistance gaps); the final gear is planned with the pass-2
    # path, and crafts close the resistance it leaves
    free, stars = attrs_for(devo)
    g1, c1, a1, _, _ = PLAN_GEAR_RAW(goal, GW, ids, paths, pet_route, dual, free, stars, main_p, crafts=False)
    devo = plan_devotions_model(devo_ctx(paths, main_p, pet_route, goal_l, sup, g1, c1, a1), devo)
    R["devo"] = [d["id"] for d in devo]
    free, stars = attrs_for(devo)
    gear_pick, comp, aug, apts, runner = plan_gear(goal, GW, ids, paths, pet_route, dual, free, stars, main_p)
    Xf = devo_ctx(paths, main_p, pet_route, goal_l, sup, gear_pick, comp, aug)
    rebind_devotions(devo, Xf)
    # DAT-43: the finished build's damage (gear, crafts, devotions), for the dual-wield comparison in build()
    R["_dmg"] = Xf["D0"] * (1 + devo_value([d["_c"] for d in devo], Xf)[1]["dmg"] / 100) if Xf["D0"] > 0 else 0
    R["_shieldfree"] = not (GW is not None and all(k.endswith("+S") for k in GW))
    GR = gear_ranks([v[0] for v in gear_pick.values()] + [v[0] for v in comp.values()] + [v[0] for v in aug.values()], ids, M)
    cap = lambda x: (NODE[x].get("ultimateLevel") or NODE[x]["maxLevel"]) - NODE[x]["maxLevel"] if x in NODE else 0
    gsk = [(s["name"], min(GR[s["path"]], cap(s["path"])), GR[s["path"]]) for p_, s in allsk
           if s["path"] in paths and GR.get(s["path"]) and cap(s["path"])]
    R["load"] = {k: v[0]["id"] for k, v in gear_pick.items()}
    R["comp"] = {k: v[0]["id"] for k, v in comp.items()}
    R["aug"] = {k: v[0]["id"] for k, v in aug.items()}
    R["attrPts"] = apts
    SLOT_NAME = {s["id"]: s["name"] for s in DATA["slots"]}
    S_ = {x["k"]: x for x in secs}
    used_d = sum(d["stars"] for d in devo)
    S_["devotions"]["take"] = [it(d["n"], f"{pts(d['stars'])}: {d['why']}") for d in devo]
    # DAT-24 (D-022): the lead says what the planned path does, not the tag list's first entry
    big = sorted([d for d in devo if d.get("dmg", 0) >= 1], key=lambda d: -d["dmg"])[:3]
    pw_ = [(DATA["grants"].get(b_["power"], {}).get("name"), bind_target(b_["skill"])[0]) for d in devo for b_ in d.get("binds", ()) if b_["skill"]]
    say = [f"Preview build takes the path under In the build: {pts(used_d)} of {DEVO_MAX}, each constellation opened by "
           "the affinity of the ones before it, chosen by what it adds to this build with its gear."]
    if big: say.append("The biggest gains: " + _and([f"**{d['n']}** (+{d['dmg']:.1f}% damage)" for d in big]) + ".")
    if pw_: say.append("Bind the celestial powers as listed: " + _and([f"**{a_}** to **{b_}**" for a_, b_ in pw_ if a_]) + "; a skill carries one power.")
    S_["devotions"]["say"] = " ".join(say)
    word = {"str": "Physique", "dex": "Cunning", "int": "Spirit"}
    def gear_why(sid, it_, why):
        """DAT-20: why this item in this slot, against the next best one, and what its component and augment add."""
        lanes = _and(goal_l) if not pet_route else "the pets"
        slot = SLOT_NAME[sid].lower()
        lead = [w for w in why if not w.startswith("for ")]
        t = (f"The best level-{it_['levelReq']} {slot} piece for {lanes}: {', '.join(lead)}." if lead else
             f"Nothing for {slot} adds to {lanes}, so it takes the best build-wide stats ({', '.join(why)[4:] or 'its level'}).")
        kept = modifies_skill(GEAR_RAW.get(it_["id"]), {q for x in P for q, _ in chain(x)}) if (it_["levelReq"] or 0) < LEVEL_FLOOR.get(it_["slot"], 94) else []
        if kept:
            t += (f" It is below level {LEVEL_FLOOR.get(it_['slot'], 94)} but no higher copy exists, and it changes how "
                  f"{_and(sorted({NODE[q]['name'] for q in kept if q in NODE}) or ['one of its skills'])} "
                  + ("work." if len({q for q in kept if q in NODE}) > 1 else "works."))
        elif (it_["levelReq"] or 0) < LEVEL_FLOOR.get(it_["slot"], 94):
            fl = LEVEL_FLOOR.get(it_["slot"], 94)
            # DAT-23: name the exception's cost: the cheapest max-level piece for the slot against the points left
            asks = [(sum(max(0, attr_points(v - free[k]) - apts.get(k, 0)) for k, v in rq.items()), rq)
                    for i_ in DATA["items"] if i_["slot"] == it_["slot"] and (i_["levelReq"] or 0) >= fl
                    for rq in [{k: (IR.get(GEAR_RAW.get(i_["id"])) or {}).get(k) or 0 for k in ATTR_FIELD}]]
            more, rq = min(asks, key=lambda a: a[0], default=(0, {}))
            left = ATTR_POINTS - sum(apts.values())
            t += (f" No level-{fl} {slot} piece fits: the cheapest asks "
                  + _and([f"{v} {word[k]}" for k, v in rq.items() if v]) + f": {pts(more)} more, and the rest of the loadout "
                  f"leaves {pts(left)}. It takes the highest-level piece that fits." if more else
                  f" No level-{fl} {slot} piece fits the attribute points the rest of the loadout leaves, so it takes "
                  "the highest-level one that does.")
        if sid in runner:
            r_, rw = runner[sid]
            rl = [w for w in rw if not w.startswith("for ")]
            t += f" Preferred over {B(r_['name'])} ({', '.join(rl) or 'build-wide stats only'}), which scores lower for this build."
        if sid in comp: t += f" {B(comp[sid][0]['name'])} adds {', '.join(comp[sid][1])}."
        if sid in aug: t += f" {B(aug[sid][0]['name'])} adds {', '.join(aug[sid][1])}."
        return t
    S_["gear"]["take"] = [dict(it(it_["name"], f"{SLOT_NAME[sid]}: " + (", ".join(why) or "best fit")
                             + (f"; with {comp[sid][0]['name']}" if sid in comp else "")
                             + (f" and {aug[sid][0]['name']}" if sid in aug else ""), "loadout"), r=gear_why(sid, it_, why))
                          for sid, (it_, why) in sorted(gear_pick.items(), key=lambda kv: [s["id"] for s in DATA["slots"]].index(kv[0]))]
    S_["gear"]["say"] += (" Preview build equips the loadout under In the build: per slot the item scoring best for these "
                          "lanes and skills whose requirements the attribute points can still pay, with the best component "
                          "and augment that fit it.")
    if gsk:
        S_["gear"]["say"] += (" Its skill ranks go on top of full rank: " + _and([f"+{v} to {n}" + (f" (its cap; {t - v} more go unused)" if t > v else "")
                                                                           for n, v, t in gsk]) + ".")
    # UX-24 (D-018): the loadout's granted skills, placed after gear is picked
    g_hb, g_add, g_al = place_grants([v[0] for v in gear_pick.values()] + [v[0] for v in comp.values()] + [v[0] for v in aug.values()],
                                     mains, len(hb), weapon_route or pet_route or bool(form),
                                     not form and (not main_p or (skill_of(main_p) or {}).get("role") == "default attack"))
    if g_hb or g_add:
        S_["hotbar"]["take"] += g_hb
        S_["hotbar"]["add"] += g_add
        if g_hb: S_["hotbar"]["say"] += f" The gear adds {_and([B(x['n']) for x in g_hb])} to the bar."
    if g_al:
        S_["always"]["take"] += g_al
        S_["always"]["say"] += f" The gear adds {_and([B(x['n']) for x in g_al])}, working without a button."
    if apts:
        S_["attrs"]["say"] += (" The loadout's requirements take " + _and([f"{v} points in {word[k]}" for k, v in apts.items()])
                               + f"; Preview build puts the other {ATTR_POINTS - sum(apts.values())} into "
                               + (R["attr"] or "Physique") + ".")

    wt = wtext_keys(W) if W is not None else ("caster: any weapon" if caster else "any weapon")
    opt =min(max(0, spare), used + (part["cost"] if part else 0))
    R["split"] = split                                   # DAT-21: everything each mastery takes, as Preview build spends it
    sp_txt = _and([f"{mname(x['t'])} {x['bar'] + x['skills']} ({x['bar']} on the mastery bar, {x['skills']} in skills)" for x in split])
    S_["points"]["say"] += f" Full split as Preview build spends it: {sp_txt}, {sum(x['bar'] + x['skills'] for x in split)} of {R['budget']}."
    return {"glance": {"lanes": goal_l, "weapon": wt, "excl": excl, "attr": R["attr"],
                       "pts": f"{R['core']} core" + (f" + {opt} optional" if opt else "")
                              + (f" + {rest} to mastery bars and extra skills" if (rest := sum(x['bar'] + x['skills'] for x in split)
                                                                                  - max(0, R['core']) - opt) > 0 else "")
                              + f" of {R['budget']}",
                       "split": " vs ".join(f"{mname(x['t'])} {x['bar'] + x['skills']}" for x in split)}, "secs": secs}

NODE_CLASS = {n["skill"]: c for c, t in TREE.items() for n in t["nodes"] if n.get("name")}

def point_split(R, r, ids, ranks=None):
    """DAT-21: [{t, bar, skills}] per mastery, spending the points exactly as Preview build does (routeBuild in app.js):
    the route's core, its core skills and the suggested fill, each with what it needs at one rank; bars at the core's
    levels raised to every taken skill's tier; then full rank in that order while the budget lasts. `ranks`, if given,
    is filled with {skill path: rank taken}."""
    by = {}
    for c in ids:
        for n in TREE[c]["nodes"]:
            if n.get("name") and not n.get("masteryBar") and n["name"] not in by: by[n["name"]] = n
    keep = set(R["skills"])
    want = [by[n] for n in uniq([n for n in r.get("core", []) if n in keep] + R["coreSkills"] + R.get("extra", [])) if n in by]
    wanted = {w["skill"] for w in want}
    skills, bar = {}, {}
    for n in want:
        x = n
        while x:
            skills[x["skill"]] = 1
            if x.get("requiresAny") and any(skills.get(p) or p in wanted for p in x["requiresAny"]): break
            x = NODE.get(x["requires"]) if x.get("requires") else None
    for b in R["coreBars"]: bar[b["t"]] = max(1, b["lvl"])
    for p in skills:
        c = NODE_CLASS[p]; bar[c] = max(bar.get(c, 1), TIER_LEVELS[(NODE[p].get("tier") or 1) - 1] or 1)
    room = R["budget"] - sum(bar.values()) - len(skills)
    for n in want:
        while room > 0 and skills[n["skill"]] < n["maxLevel"]:
            skills[n["skill"]] += 1; room -= 1
    # DAT-26: every point spent: the rest raises the mastery bars (attributes and health per level) in route order,
    # then the prerequisites taken at one rank, then the ranked paths the fill left out (R["more"]), each with its
    # prerequisites, to full rank while points last (routeBuild in app.js spends the same)
    for c in ids:
        while room > 0 and bar.get(c, 1) < MASTERY_MAX:
            bar[c] = bar.get(c, 1) + 1; room -= 1
    for p in list(skills):
        while room > 0 and skills[p] < NODE[p]["maxLevel"]:
            skills[p] += 1; room -= 1
    for nm in R.get("more", []):
        n = by.get(nm)
        if not n or room <= 0 or n["skill"] in skills: continue
        chain_, x = [], n
        while x and x["skill"] not in skills:
            chain_.append(x)
            if x.get("requiresAny") and any(skills.get(q) for q in x["requiresAny"]): break
            x = NODE.get(x["requires"]) if x.get("requires") else None
        if len(chain_) > room: continue
        for x in chain_: skills[x["skill"]] = 1; room -= 1
        while room > 0 and skills[n["skill"]] < n["maxLevel"]:
            skills[n["skill"]] += 1; room -= 1
    if ranks is not None: ranks.update(skills)
    return [{"t": c, "bar": bar.get(c, 1), "skills": sum(v for p, v in skills.items() if NODE_CLASS[p] == c)} for c in ids]

# ---------------------------------------------------------------- route loadouts (DAT-14): devotions and gear
# Each route guide also carries a devotion path and a gear loadout, which Preview build loads with the skills.
# Devotions: every constellation the scoring values (devotions_for, best first) is tried in turn with the cheapest
#   constellations that supply its affinity; the path is kept only if the app's own unlock rule (a constellation opens
#   once the completed others give its affinity) opens all of it within the devotion points (maxPoints).
# Gear: per slot, the item scoring best for the route (craft_value: +% / flat damage of its lanes, resistance
#   reduction, granted skills; plus ranks to its skills and masteries), its weapon kind allowed by the route, and the
#   attribute requirements of the whole set payable with the attribute points; then the best component and augment
#   that fit each item.
DV = DATA["devotion"]
DEVO_MAX = DV["maxPoints"]
CONS = [c for c in DV["constellations"] if c["starCount"]]   # (one empty Crossroads hub has no stars)
CON_BY_NAME = {c["name"]: c for c in CONS}       # the five one-star Crossroads share a name: supports use CONS

def _data_id(p):
    q = p[len("records/items/"):] if p.startswith("records/items/") else p
    return q.replace(".dbr", "").replace("/", "_")

GEAR_IDS = {i["id"]: i for i in DATA["items"]}
GEAR_RAW = {}                                       # data.js item id -> raw record path
for _p in ITEMS:
    if _data_id(_p) in GEAR_IDS: GEAR_RAW[_data_id(_p)] = _p
CRAFT_RAW = {}
for _t in (COMPONENTS, AUGMENTS):
    for _p in _t: CRAFT_RAW[_data_id(_p)] = _p

def devo_open(cons):
    """The app's unlock rule (devoAffinityState): repeatedly open a constellation whose required affinity the opened,
    completed others give. Returns (opened names in order, affinity)."""
    aff, opened, grow = {}, [], True
    while grow:
        grow = False
        for c in cons:
            if any(o is c for o in opened): continue
            if all(aff.get(r["name"], 0) >= r["amount"] for r in c["affinityRequired"]):
                opened.append(c); grow = True
                for g in c["affinityGiven"]: aff[g["name"]] = aff.get(g["name"], 0) + g["amount"]
    return opened, aff

def devo_support(S, score):
    """S plus the cheapest constellations that let every member open (None if no way within the points)."""
    S = list(S)
    for _ in range(16):
        opened, aff = devo_open(S)
        if len(opened) == len(S): return S
        need = {}
        for c in S:
            if any(o is c for o in opened): continue
            for r in c["affinityRequired"]:
                need[r["name"]] = max(need.get(r["name"], 0), r["amount"] - aff.get(r["name"], 0))
        need = {k: v for k, v in need.items() if v > 0}
        best = None
        for c in CONS:
            if any(x is c for x in S) or not all(aff.get(r["name"], 0) >= r["amount"] for r in c["affinityRequired"]): continue
            gain = sum(min(g["amount"], need.get(g["name"], 0)) for g in c["affinityGiven"])
            if gain <= 0: continue
            key = (gain / c["starCount"], score.get(c["name"], 0), -c["starCount"])
            if not best or key > best[0]: best = (key, c)
        if not best: return None
        S.append(best[1])
    return None

def plan_devotions(goal_l, pets, sup):
    ranked = devotions_for(sup, goal_l, pets, keep=1)
    score = {d["name"]: d["score"] for d in ranked}
    why = {d["name"]: d["why"] for d in ranked}
    S = []
    for d in ranked:
        c = CON_BY_NAME.get(d["name"])
        if not c or any(x is c for x in S): continue
        T = devo_support(S + [c], score)
        if T and sum(x["starCount"] for x in T) <= DEVO_MAX: S = T
    order, _ = devo_open(S)
    out = []
    for c in order:
        n = c["name"]
        gives = _and([f"{g['amount']} {g['name']}" for g in c["affinityGiven"]])
        out.append({"id": c["id"], "n": n, "stars": c["starCount"],
                    "why": (", ".join(why[n]) if score.get(n, 0) >= 6 else "for its affinity") + (f"; gives {gives}" if gives else "")})
    return out

def item_value(r, goal, skill_paths, ids, model=False):
    """(score, words) of an item's lanes, resistance reduction, granted skills, skill ranks and Offensive Ability. model
    (DAT-29): damage comes from the build damage model (plan_gear) in % more build damage, so a skill rank weighs about
    what it adds (1 per rank to one skill, 2 to a mastery's skills, 3 to all) instead of 6 / 8 / 10."""
    sc, why = craft_value(r, goal, model)
    w1, wm, wa = (1, 2, 3) if model else (6, 8, 10)
    for i in range(1, 6):
        p, lv = r.get(f"augmentSkillName{i}"), top(r.get(f"augmentSkillLevel{i}"))
        if p in skill_paths and lv:
            sc += w1 * lv; why.append(f"+{lv:g} {NODE[p]['name'] if p in NODE else 'skill'}")
    for i in range(1, 4):
        p, lv = r.get(f"augmentMasteryName{i}") or "", top(r.get(f"augmentMasteryLevel{i}"))
        for c in ids:
            if f"class{c}" in p and lv:
                sc += wm * lv; why.append(f"+{lv:g} to all {mname(c)} skills")
    if top(r.get("augmentAllLevel")):
        sc += wa * top(r.get("augmentAllLevel")); why.append(f"+{top(r.get('augmentAllLevel')):g} to all skills")
    oa = top(r.get("characterOffensiveAbility"))
    if oa: sc += oa / 25
    return sc, why

SET_BY_ID = {x["id"]: x for x in DATA.get("sets", [])}

def loadout_grants(items):
    """[(skillGrants entry, source name)] of the items and the set tiers they reach (UX-24): +N lines and granted skills."""
    count = defaultdict(int)
    for x in {x["id"]: x for x in items if x.get("set")}.values():
        count[x["set"]] += 1
    out = [(g, x["name"]) for x in items for g in x.get("skills") or []]
    for sid, n in count.items():
        t = ([t for t in SET_BY_ID[sid]["tiers"] if t["n"] <= n] or [None])[-1] if sid in SET_BY_ID else None
        if t: out += [(g, SET_BY_ID[sid]["name"]) for g in t["skills"]]
    return out

GRANT_WORD = {"attack": "attack", "debuff": "debuff", "buff": "buff", "summon": "summon", "movement": "movement skill",
              "default attack": "default attack", "wps": "weapon pool skill", "passive": "passive", "toggle": "toggle"}

def place_grants(items, mains, n_buttons, other_main, wps_on):
    """UX-24 (D-018): where the loadout's granted skills go, after gear is picked; rotation and gear are not re-chosen.
    A controller makes a proc (Always-on, with the game's trigger text); a passive or toggle is always on; a weapon
    pool skill fires on default attacks; a button fills the hotbar, as the main attack only when the route has none,
    else on its cooldown, while the bar has room (10 buttons). other_main: the route's main is the default weapon attack,
    its pets or a form. Returns (hotbar take, hotbar add, always take)."""
    hb, hb_add, al, seen = [], [], [], set()
    for g, src in loadout_grants(items):
        if g["type"] != "grantedSkill" or not g.get("path") or g["path"] in seen: continue
        seen.add(g["path"])
        G = DATA.get("grants", {}).get(g["path"])
        if not G: continue
        lv = int(g.get("level") or 1)
        x = {"n": G["name"], "g": f"from {src}", "p": g["path"], "lv": lv}
        kind = G["kind"]
        recs = [r for _, r in chain(full_skill(g["path"]))]
        cd = max([at_rank(r.get("skillCooldownTime"), lv) for r in recs] + [0])
        lasts = max([at_rank(r.get("skillActiveDuration"), lv) for r in recs] + [0])
        if g.get("trig") and g["trig"] != "OnEquip":
            when = DATA["autoText"][g["trig"]].replace("{%d0}", str(g["chance"])).replace("{%.0f1}", str(g.get("param", 25)))
            word = "buff" if kind in ("passive", "toggle") else GRANT_WORD[kind]   # a passive record cast by a trigger
            al.append(dict(x, why=f"{word}, proc: {when}" + (f", {cd:g}s cooldown" if cd else ""), tt=when))
        elif kind in ("passive", "toggle") or g.get("trig") == "OnEquip":
            al.append(dict(x, why=f"{GRANT_WORD[kind]}, always on"))
        elif kind == "wps":
            (al if wps_on else hb_add).append(dict(x, why="weapon pool skill: fires on default weapon attacks" + (
                "" if wps_on else "; this build's main attack does not use them")))
        elif kind in ("attack", "default attack") and not mains and not other_main and is_main(cd, lasts):
            mains.append(G["name"]); n_buttons += 1
            hb.append(dict(x, why="main attack: the route names none, and this one can be pressed constantly"))
        elif n_buttons >= 10:
            hb_add.append(dict(x, why=f"{GRANT_WORD[kind]}" + (f", {cd:g}s cooldown" if cd else "") + ": the bar already has 10 buttons"))
        elif kind in ("attack", "default attack") and is_main(cd, lasts):
            hb_add.append(dict(x, why=f"an attack with no cooldown; the main attack stays {mains[0] if mains else 'the default weapon attack'}"))
        else:
            n_buttons += 1
            hb.append(dict(x, why=GRANT_WORD[kind] + (f", {cd:g}s cooldown" if cd else "") + (f", lasts {lasts:g}s" if lasts else "")))
    return hb, hb_add, al

def gear_ranks(items, ids, M):
    """{skill path: ranks} the equipped items (and their components / augments) add to the build's skills: +N to a
    skill (augmentSkill, matched by record in the build's masteries) and +N to all of a mastery's skills (augmentMastery).
    The app counts the same (gearRanks in app.js)."""
    out = {}
    for g, _ in loadout_grants(items):
        lv = g.get("level")
        if not isinstance(lv, (int, float)) or lv <= 0: continue
        for c in ids:
            for s in M[c].values():
                if (g["type"] == "augmentSkill" and s["path"] == full_skill(g.get("path"))) or (
                        g["type"] == "augmentMastery" and mname(c) == g["name"]):
                    out[s["path"]] = out.get(s["path"], 0) + int(lv)
    return out

def item_general(r):
    """(score, words) of an item's build-wide stats (GENERAL weights, resistances): the filler for a slot where no item
    adds to the build's lanes or skills."""
    got = {w: v for f, w, v in GENERAL if top(r.get(f)) > 0}
    if any(RE_RESIST.match(f) and top(x) > 0 for f, x in r.items()): got["+resistances"] = .5
    return sum(got.values()), list(got)

ATTR_FIELD = {"str": "characterStrength", "dex": "characterDexterity", "int": "characterIntelligence"}

def bar_attrs(bars):
    """{str/dex/int: flat attribute} the mastery bars give at the given levels ({class id: level})."""
    out = {k: 0 for k in ATTR_FIELD}
    for c, lvl in bars.items():
        for k, f in ATTR_FIELD.items():
            arr = (TREE.get(c, {}).get("bar") or {}).get("attr", {}).get(f) or []
            if lvl and arr: out[k] += arr[min(lvl, len(arr)) - 1]
    return out

# DAT-18: a level-100 build wears max-level gear (user 2026-12-18): the slot's top level is 94, or the slot's highest where
# nothing reaches 94 (relics top at 90); a name goes in at its highest copy. Below that only an item no copy of which reaches
# the floor and which modifies one of the build's own skills (modifiedSkillName: it changes how a skill works).
CHAR_LEVEL = 100                                     # the game's level cap; the guides build for it
SLOT_TOP, NAME_TOP = {}, {}
for _i in DATA["items"]:
    SLOT_TOP[_i["slot"]] = max(SLOT_TOP.get(_i["slot"], 0), _i["levelReq"] or 0)
    NAME_TOP[_i["name"]] = max(NAME_TOP.get(_i["name"], 0), _i["levelReq"] or 0)
LEVEL_FLOOR = {k: min(94, v) for k, v in SLOT_TOP.items()}
# UX-25: Fewmet Grips' characterLevelReqReduction lowers item level requirements by a rounded percent
# (Item::AreRequirementsMet, Game.dll 0x1029ba10), so a level-100 character wears the level-101 Dung Divider and Fewmets of
# the Questing Beast only with the Grips on. Guides try them only as a bundle (Grips + one or both, same rarity: the
# Legendary ones make up Armorum Excrementis), each scored against the best loadout without it (user 2026-12-18).
def _lvl_bundles():
    red = {i["id"]: top((GEAR_RAW.get(i["id"]) and ITEMS.get(GEAR_RAW[i["id"]]) or {}).get("characterLevelReqReduction"))
           for i in DATA["items"]}
    out = []
    for g in [i for i in DATA["items"] if red.get(i["id"])]:
        ok = [i for i in DATA["items"] if i["rarity"] == g["rarity"] and (i["levelReq"] or 0) > CHAR_LEVEL
              and int((i["levelReq"] or 0) * (1 - red[g["id"]] * 0.01) + 0.5) <= CHAR_LEVEL]
        for n in range(1, len(ok) + 1):
            for c in itertools.combinations(ok, n):
                out.append({g["slot"]: g["id"], **{i["slot"]: i["id"] for i in c}})
    return [b for b in out if len(set(b)) == len(b)]
LVL_BUNDLES = _lvl_bundles()
LVL_PINNED = {i for b in LVL_BUNDLES for i in b.values()}

def modifies_skill(p, skill_recs):
    r = ITEMS.get(p) or {}
    return [r.get(f"modifiedSkillName{i}") for i in range(1, 7) if r.get(f"modifiedSkillName{i}") in skill_recs]

def below_floor(it, skill_recs=()):
    f = LEVEL_FLOOR.get(it["slot"], 94)
    if (it["levelReq"] or 0) >= f: return False
    if NAME_TOP.get(it["name"], 0) >= f: return True        # a higher copy of it exists
    return not modifies_skill(GEAR_RAW.get(it["id"]), skill_recs)

def name_ok(n, skill_recs=()):
    """A gear list name (Add lists): some copy of it clears the floor, or it modifies one of the build's skills."""
    xs = [i for i in DATA["items"] if i["name"] == n]
    return not xs or any(not below_floor(i, skill_recs) for i in xs)

# ---------------------------------------------------------------- DAT-29: build damage model for gear scoring
# How the game assembles a skill's damage (Game.dll, ../_gd_extract/code/PROCEDURAL_MAP.md section 2, "Scope of gear
# damage, modifiers and conversions"): flat damage from gear, the weapon(s) and buffs reaches a skill only through its
# % weapon damage (Skill::CollectCombatParameters @ 0x103c6e10); the skill's own conversions apply first, then gear and
# global skill conversions (Character::GetEquipConversionAttributes @ 0x10055b00 walks every equipped item, weapons
# included), each input type's pairs scaled down to 100% (Weigh @ 0x10133cf0); then the type's +% (hits and DoTs apart,
# +% Elemental to Fire / Cold / Lightning hits), and "+% all damage" as a separate multiplier on top (ModifyDamage
# @ 0x100dda00). An item is scored by how much more damage the finished build deals with it: 100 x the gain / the build's
# damage, so +% to a type the build does not deal is worth 0, and a conversion away from the boosted type costs.
RE_FX = re.compile(r"^offensive(Base|Bonus)?(Slow)?(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding"
                   r"|Elemental|Total)(Min|Max|Modifier)$")
ELEM3 = ("Fire", "Cold", "Lightning")

# Attack and cast rates (uses per second). The weapon tooltip's attacks per second, CharAttributeVal_BaseAttackSpeed::
# CreateText @ 0x10096090: (1 + the weapon's characterBaseAttackSpeed) x the player's base attack speed (1.25, player
# record) x the weapon type's attack animation rate (fps / frames, ../_gd_extract/data/model/attack_anims.json, from
# tools/attack_anims.py); Character::GetAttackSpeed @ 0x10054ba0 then applies the +% attack speed. Spell casts use the
# spell animation and +% cast speed (GetSpellCastSpeed @ 0x10054d30). Verified: Tarnished Howdah 0.95 x 1.25 x 30/21 =
# 1.70, as the game shows.
# D-016 (DAT-35 / DAT-36, ../_gd_extract/code/PROCEDURAL_MAP.md section 10): speed S = 1.25 x (1 + %speed) x (1 + B),
# B = the weapons' base speeds summed (x dwWeaponSpeedFactor 0.5 for dual melee), the whole S capped at
# playerAttackSpeedCapMax (Player::CapAttackSpeed @ 0x1032d3b0; cast speed has the twin cap); a dual-wield hand state
# plays its own animation set (dHanded / dualRanged), each RightHandHit / LeftHandHit landing that hand's weapon only.
# DAT-37: a skill plays its own animation (skillSpecialAnimationName -> the set's SpecialAnimRef), so a cooldown skill
# takes that time away from the main attack.
_AA = jload(os.path.join(EXT, "data", "model", "attack_anims.json"))
_AS = _AA["sets"]["anm_malepc"]
PLAYER_ASPD = _AA["playerBase"]["malepc01"]["characterAttackSpeed"]
PLAYER_CSPD = _AA["playerBase"]["malepc01"]["characterSpellCastSpeed"]
UNARMED_RATE = _AS["unarmed"]["meanRate"]
SPELL_RATE = _AS["sHanded"]["spellRate"]
ANIM_SET = {"WeaponMelee_Sword": "sHanded", "WeaponMelee_Axe": "sHanded", "WeaponMelee_Mace": "sHanded",
            "WeaponMelee_Dagger": "sHanded", "WeaponMelee_Scepter": "sHanded", "WeaponHunting_Ranged1h": "ranged1h",
            "WeaponHunting_Ranged2h": "ranged2h", "WeaponMelee_Sword2h": "sword2h", "WeaponMelee_Axe2h": "axe2h",
            "WeaponMelee_Mace2h": "mace2h", "WeaponHunting_Spear": "spear2h", "WeaponMelee_Spear2h": "spear2h"}
DUAL_SET = {"sHanded": "dHanded", "ranged1h": "dualRanged"}
DW_SPEED = 0.5                                     # gameengine.dbr dwWeaponSpeedFactor (GetDualWieldSpeedFactor @ 0x1026b690)

def _engine(f):
    for line in open(os.path.join(EXT, "data", "raw", "base", "records", "game", "gameengine.dbr"), encoding="utf-8"):
        k, _, v = line.partition(",")
        if k == f: return float(v.split(",")[0].split(";")[0])
SPEED_CAP = _engine("playerAttackSpeedCapMax") / 100      # 200% -> S <= 1.25 x 2
CAST_CAP = _engine("playerSpellCastSpeedCapMax") / 100

ANIM_NAME = {}
def anim_name(p):
    """The skill's own animation (skillSpecialAnimationName in its raw record or one it chains to, newest pack
    first), or None."""
    if not p: return None
    if p not in ANIM_NAME:
        ANIM_NAME[p] = None
        for q in [p] + [x for x, _ in chain(p)[1:]]:
            for pack in ("gdx3", "gdx2", "gdx1", "base"):
                f = os.path.join(EXT, "data", "raw", pack, q)
                if not os.path.exists(f): continue
                for line in open(f, encoding="utf-8", errors="replace"):
                    k, _, v = line.partition(",")
                    if k == "skillSpecialAnimationName" and v.strip().rstrip(","):
                        ANIM_NAME[p] = v.strip().rstrip(","); break
                break
            if ANIM_NAME[p]: break
    return ANIM_NAME[p]

def weapon_aps(r):
    """Attacks per second the game shows for a weapon record (no +% attack speed), or None for a non-weapon."""
    st = ANIM_SET.get(r.get("Class"))
    if not st: return None
    return (1 + top(r.get("characterBaseAttackSpeed"))) * PLAYER_ASPD * _AS[st]["meanRate"]

def as_off(fx):
    """fx of an item worn in the off-hand: its weapon (if any) is the left hand's."""
    return {**fx, "wpn": [{**w, "hand": "L"} for w in fx.get("wpn", [])]}

def fx_of(recs, rank=None):
    """Damage effects of records (summed): flat {(type, 'hit'/'dot'): avg}, pct {(type, kind): %}, total %, conversions
    [(in, out, fraction)]. A DoT's flat is per second x its duration; flat Elemental splits a third to each element
    (DamageAttributeAbs_ElementalDamage @ 0x1014e110); a weapon's Pierce Ratio moves that share of its Physical to Pierce."""
    top_ = (lambda v: at_rank(v, rank)) if rank else top        # an item's granted skill: at the level it grants
    flat, pct, conv, tot = defaultdict(float), defaultdict(float), [], 0.0
    aspd = cspd = 0.0; wpn = []
    for r in recs:
        aspd += top_(r.get("characterAttackSpeedModifier")) + top_(r.get("characterTotalSpeedModifier"))
        cspd += top_(r.get("characterSpellCastSpeedModifier")) + top_(r.get("characterTotalSpeedModifier"))
        flat0 = dict(flat)
        # DAT-39: "Total Damage Modified by X%" (DamageAttributeAbsMod_DamageMultiplier::AddModifierToAccumulator
        # @ 0x10150b80) adds a type 0x3d CombatAttribute, the same "% Total Damage" bucket as offensiveTotalDamageModifier
        # (ModifyDamage @ 0x100dda00, PROCEDURAL_MAP); its Chance field gates it, so it counts at its expected share
        dm = top_(r.get("offensiveDamageMultModifier"))
        if dm:
            ch = top_(r.get("offensiveDamageMultModifierChance"))
            tot += dm * (ch / 100 if ch else 1)
        mm = defaultdict(dict)
        for f, v in r.items():
            m = RE_FX.match(f)
            if not m or not top_(v): continue
            pre, slow, t, kind = m.groups()
            if t == "Total":
                if kind == "Modifier" and not slow: tot += top_(v)
                continue
            k = "dot" if slow or t == "Bleeding" else "hit"
            if kind == "Modifier":
                for t_ in (ELEM3 if t == "Elemental" else (t,)):
                    pct[(t_, k)] += top_(v)
            else:
                mm[(pre, t, k, f.replace(kind, "DurationMin") if slow else None)][kind] = top_(v)
        for (pre, t, k, durf), x in mm.items():
            lo = x.get("Min", 0); hi = max(x.get("Max", 0), lo)
            ch = top_(r.get(f"offensive{pre or ''}{'Slow' if durf else ''}{t}Chance"))   # chance-gated: its expected share
            avg = (lo + hi) / 2 * ((top_(r.get(durf)) or 1) if durf else 1) * (ch / 100 if ch else 1)
            for t_ in (ELEM3 if t == "Elemental" else (t,)):
                flat[(t_, k)] += avg / (3 if t == "Elemental" else 1)
        pr = top_(r.get("offensivePierceRatioMin"))
        if pr and flat.get(("Physical", "hit")):
            mv = flat[("Physical", "hit")] * min(pr, 100) / 100
            flat[("Physical", "hit")] -= mv; flat[("Pierce", "hit")] += mv
        if weapon_aps(r):                     # a weapon: its set, base speed and own damage (for per-hand hits)
            wpn.append({"set": ANIM_SET[r.get("Class")], "b": top_(r.get("characterBaseAttackSpeed")), "hand": None,
                        "flat": {k: v - flat0.get(k, 0) for k, v in flat.items() if v - flat0.get(k, 0)}})
        for k in range(3):
            sfx = "" if k == 0 else str(k + 1)
            a, b, pc = r.get("conversionInType" + sfx), r.get("conversionOutType" + sfx), top_(r.get("conversionPercentage" + sfx))
            if a and b and pc: conv.append((a, b, pc / 100))
    return dict(flat=dict(flat), pct=dict(pct), tot=tot, conv=conv, aspd=aspd, cspd=cspd, wpn=wpn)

FX_EMPTY = dict(flat={}, pct={}, tot=0.0, conv=[], aspd=0.0, cspd=0.0, wpn=[])

def fx_add(*xs):
    flat, pct, conv, tot = defaultdict(float), defaultdict(float), [], 0.0
    aspd = cspd = 0.0; wpn = []
    for x in xs:
        for k, v in x["flat"].items(): flat[k] += v
        for k, v in x["pct"].items(): pct[k] += v
        conv += x["conv"]; tot += x["tot"]
        aspd += x.get("aspd", 0); cspd += x.get("cspd", 0); wpn += x.get("wpn", [])
    return dict(flat=flat, pct=pct, tot=tot, conv=conv, aspd=aspd, cspd=cspd, wpn=wpn)

def convert(amt, conv):
    """ConversionAttributeAccumulator::Apply: per input type the pairs sum, scaled down past 100%; each component moves
    its share to the output type (Elemental out = a third to each element), the rest stays; nothing is re-converted."""
    if not conv: return dict(amt)
    pairs = defaultdict(lambda: defaultdict(float))
    for a, b, f in conv: pairs[a][b] += f
    out = defaultdict(float)
    for (t, k), v in amt.items():
        ins = [a for a in pairs if a == t or (a == "Elemental" and t in ELEM3)]
        moves = [(b, f) for a in ins for b, f in pairs[a].items()]
        s = sum(f for _, f in moves)
        sc = 1 / s if s > 1 else 1
        for b, f in moves:
            for b_ in (ELEM3 if b == "Elemental" else (b,)):
                out[(b_, k)] += v * f * sc / (3 if b == "Elemental" else 1)
        out[(t, k)] += v * (1 - s * sc)
    return out

SKILLS = {}
def skill_of(p):
    if not SKILLS:
        for c in MASTERY_IDS: SKILLS.update(mastery_skills(c))
    return SKILLS.get(p)

def build_profile(skill_paths, stars=(), main=None):
    """The build's attacks [(use, wdp fraction, own fx, path)] and its global fx (buffs, passives, toggles, procs and
    their modifiers; devotion star stats). `use` says how often it fires (build_damage turns it into uses per second):
    ("main", spell) for the route's main attack (`main`: a default-attack replacer or its pressed attack; a spell when
    it has no % weapon damage), ("wps", chance) for a weapon pool skill (only beside the default attack or a replacer:
    they fire on it), ("cd", seconds) for a cooldown attack, ("proc", share of the main attack's uses) for any other
    damage. With no main attack the default attack (100% weapon damage) is the main."""
    # DAT-19: a were-form (formLock) cannot use default attacks or weapon pool skills; with no other main attack its
    # own attacks are the main one
    forms = [p for p in skill_paths if (skill_of(p) or {}).get("formLock")]
    if main is None and forms: main = forms[0]
    main_s = skill_of(main) if main else None
    wps_on = not forms and (main_s is None or main_s["role"] == "default attack")
    kids = defaultdict(list)
    for p in skill_paths:
        s = skill_of(p)
        if s and s["parent"] and s["role"] in CHILD_ROLES: kids[s["parent"]].append(p)
    attacks, glob = [], []
    for p in skill_paths:
        s = skill_of(p)
        if not s or s["role"] in CHILD_ROLES or s["role"] in ("summon", "pet modifier"): continue
        if s["role"] == "transform" and p != main: continue
        recs = [r for _, r in chain(p)] + [rec(q) for q in kids[p]]
        f = fx_of(recs)
        if s["role"] in GLOBAL_ROLES:
            glob.append(f); continue
        # DAT-39: a modifier's % weapon damage adds to its base skill's (Tremor -85 on Forcewave 465 = 380)
        wdp = max(0, max([top(r.get("weaponDamagePct")) for _, r in chain(p)] + [0])
                  + sum(top(rec(q).get("weaponDamagePct")) for q in kids[p])) / 100
        if not (f["flat"] or wdp): continue
        cd = fam_cooldown(s["cd"], [rec(q) for q in kids[p]])
        w = (("main", not wdp) if p == main else (("wps", wps_weight(recs)) if wps_on else None) if s["role"] == "WPS"
             else ("cd", cd) if cd > 0 else ("proc", 0.2))
        if w and w[1] is not None: attacks.append((w, wdp, f, p))
    if not any(a[0][0] == "main" for a in attacks) and not forms:
        attacks.append((("main", False), 1.0, FX_EMPTY, None))
    star = fx_of([{x["field"]: x["value"]} for x in stars]) if stars else FX_EMPTY
    return attacks, fx_add(*glob, star), wps_on

def hand_state(g):
    """(animation set, right weapon, left weapon or None, base speed B) of the gear in g (D-016)."""
    ws = g.get("wpn") or []
    if not ws: return "unarmed", None, None, 0.0
    right = next((w for w in ws if w["hand"] != "L"), ws[0])
    left = next((w for w in ws if w is not right), None)
    if left and right["set"] in DUAL_SET and left["set"] == right["set"]:
        b = right["b"] + left["b"]
        return DUAL_SET[right["set"]], right, left, b * DW_SPEED if right["set"] == "sHanded" else b
    return right["set"], right, None, right["b"]

def build_damage(attacks, g):
    """Damage per second of the build's attacks under global fx g (skills + devotions + gear), D-016 / DAT-37.
    Speed S = 1.25 x (1 + %attack speed) x (1 + B), capped (cast speed likewise); each attack lasts its own animation
    (the skill's special animation in the hand state's set, else the set's attack or spell animation) at that speed.
    Cooldown skills fire once per cooldown and take their animation time from the main attack, which fills the rest.
    Weapon pool skills share one roll per default attack, c_i / max(100, sum c); the default attack keeps the remainder.
    Dual wield: each RightHandHit / LeftHandHit carries that hand's weapon only, gear and skill flat damage ride every
    hit (counted per use against the one-weapon animation's hits, so a plain swing is 0.75 + 0.75). A weapon pool
    skill fires from both weapons on every proc (seen with pistols, user 2026-12-21; taken for dual melee too, user):
    each weapon's damage in full, skill and gear flat damage once per projectile or hit (DUAL_WPS_PROJ)."""
    st, right, left, B = hand_state(g)
    A = _AS[st]
    S_atk = PLAYER_ASPD * max(0.2, min(SPEED_CAP, (1 + g.get("aspd", 0) / 100) * (1 + B)))
    S_cast = PLAYER_CSPD * max(0.2, min(CAST_CAP, 1 + g.get("cspd", 0) / 100))
    single = _AS[right["set"]] if right else A

    def anim(p, spell):
        """(seconds per use, hits factor k, right-hand share r, weapon-damage factor kw) of attack p."""
        sp = A["special"].get(anim_name(p) or "")
        rate = sp["rate"] if sp else (A["spellRate"] if spell else A["meanRate"])
        d = 1 / ((S_cast if spell else S_atk) * rate)
        if not left or spell: return d, 1.0, 1.0, 1.0
        h = sp["hits"] if sp else A["hits"]
        n = h["R"] + h["L"] + h["O"]
        if not n: return d, 1.0, 1.0, 1.0
        s1 = single["special"].get(anim_name(p) or "")
        h1 = s1["hits"] if s1 else single["hits"]
        n1 = max(1, h1["R"] + h1["L"] + h1["O"])
        return d, n / n1, (h["R"] + h["O"] / 2) / n, n / n1

    main = next((a for a in attacks if a[0][0] == "main"), None)
    d_main, k_main, r_main, w_main = anim(main[3], main[0][1]) if main else anim(None, False)
    busy, uses = 0.0, {}
    for i, (u, wdp, f, p) in enumerate(attacks):
        if u[0] == "cd":
            d, k, r, kw = anim(p, not wdp)
            uses[i] = (1 / u[1], k, r, kw); busy += d / u[1]
    if busy > 1:                                   # more cooldown time than a second holds: each fires as often as fits
        uses = {i: (n / busy, k, r, kw) for i, (n, k, r, kw) in uses.items()}
    main_uses = max(0.0, 1 - busy) / d_main
    atk_uses = main_uses + sum(x[0] for x in uses.values())   # every attack an on-attack trigger can roll on
    csum = sum(u[1] for u, *_ in attacks if u[0] == "wps")
    wsc = 1 / max(1.0, csum)
    Wflat = defaultdict(float)
    for w in (right, left):
        for k, v in (w or {}).get("flat", {}).items(): Wflat[k] += v
    total = 0.0
    for i, (u, wdp, f, p) in enumerate(attacks):
        if u[0] == "main": n, k, r, kw = main_uses * (1 - min(1.0, csum)), k_main, r_main, w_main
        elif u[0] == "wps" and left:
            n, k, r, kw = main_uses * u[1] * wsc, DUAL_WPS_PROJ.get(p, 1), 0.5, 2.0
        elif u[0] == "wps": n, k, r, kw = main_uses * u[1] * wsc, k_main, r_main, w_main
        elif u[0] == "cd": n, k, r, kw = uses[i]
        elif u[0] == "onatk": n, k, r, kw = min(atk_uses * u[1], 1 / u[2] if u[2] else float("inf")), 1.0, 1.0, 1.0
        elif u[0] == "rate": n, k, r, kw = u[1], 1.0, 1.0, 1.0  # DAT-24: uses per second, fixed (a power on a cooldown skill)
        else: n, k, r, kw = main_uses * u[1], 1.0, 1.0, 1.0
        pre = defaultdict(float)
        for key, v in f["flat"].items(): pre[key] += v * k
        if left and wdp:                           # dual: each hit its own hand's weapon
            for key, v in g["flat"].items(): pre[key] += (v - Wflat.get(key, 0)) * wdp * k
            for key, v in right["flat"].items(): pre[key] += v * wdp * kw * r
            for key, v in left["flat"].items(): pre[key] += v * wdp * kw * (1 - r)
        else:
            for key, v in g["flat"].items(): pre[key] += v * wdp
        post = convert(convert(pre, f["conv"]), g["conv"])
        tot = (1 + (g["tot"] + f["tot"]) / 100)
        total += n * tot * sum(v * (1 + (g["pct"].get(key, 0) + f["pct"].get(key, 0)) / 100) for key, v in post.items())
    return total

# Projectiles / hits a weapon pool skill makes per proc when dual wielding, both weapons together (seen with pistols, user
# 2026-12-21): Bursting Round one fireball carrying both guns, Chilling Rounds two independent projectiles. The .anm
# callbacks do not tell (Bursting Round's dual animation has a right and a left hit yet shows one); unlisted = 1.
DUAL_WPS_PROJ = {"records/skills/playerclass07/wpattack02.dbr": 2}

def wps_weight(recs, rank=None):
    """A weapon pool skill's skillChanceWeight in % (Skill_WPAttack_*); build_damage shares one roll among them all."""
    v = max([(at_rank(x.get("skillChanceWeight"), rank) if rank else top(x.get("skillChanceWeight"))) for x in recs] + [0])
    return min(1.0, v / 100)

A_NOM = 2.0   # attacks per second assumed for an on-attack buff's uptime (fx_item is per item, not per build)
CTL_CACHE = {}

def controller(r):
    """(triggerType, chanceToRun) of an item's itemSkillAutoController from the raw extract, newest pack first, or None.
    SkillAutoCastController::AttackingEnemy @ 0x104329e0 -> AppraiseAndExecute @ 0x104332c0 rolls chanceToRun on each
    attack and honours the skill's cooldown, apart from the weapon pool roll (DAT-38; funcs_0013.c:5314, :5852)."""
    q = r.get("itemSkillAutoController")
    if not isinstance(q, str) or not q: return None
    if q not in CTL_CACHE:
        CTL_CACHE[q] = None
        for pack in ("gdx3", "gdx2", "gdx1", "base"):
            f = os.path.join(EXT, "data", "raw", pack, q)
            if not os.path.exists(f): continue
            d = dict(l.rstrip("\n").split(",")[:2] for l in open(f, encoding="utf-8", errors="replace") if "," in l)
            CTL_CACHE[q] = (d.get("triggerType"), float(d.get("chanceToRun") or 0))
            break
    return CTL_CACHE[q]

def item_grants(r):
    """[(records, level, controller or None)] of the skills an item grants; the controller drives its own skill only."""
    out = []
    for g in r.get("skillGrants") or []:
        if g.get("type") == "grantedSkill" and g.get("path"):
            recs = [x for _, x in chain(g["path"])]
            if not recs: continue
            lv = g.get("level") or 1
            if isinstance(lv, str):                    # itemLevel/4+1 (the only shape in the data, any case)
                m = re.fullmatch(r"itemlevel/(\d+)\+(\d+)", lv.replace(" ", "").lower())
                lv = top(r.get("itemLevel")) / int(m.group(1)) + int(m.group(2)) if m else 1
            own = str(r.get("itemSkillName") or "").lower() == g["path"].lower()
            out.append((recs, max(1, int(lv)), controller(r) if own else None))
    return out

def is_self_buff(recs):
    c = str(recs[0].get("Class", ""))
    return c.startswith("Skill_Buff") and "Attack" not in c

def fx_scale(fx, k):
    return dict(flat={a: v * k for a, v in fx["flat"].items()}, pct={a: v * k for a, v in fx["pct"].items()},
                tot=fx["tot"] * k, conv=[(a, b, f * k) for a, b, f in fx["conv"]], aspd=fx["aspd"] * k,
                cspd=fx["cspd"] * k, wpn=[])

def granted_buffs(r):
    """DAT-38: an item's self buff cast on attack (Mindwarp: 3 s, no cooldown, 100% on attack) is part of the build's
    global fx at its uptime: duration / the longer of its cooldown and the mean wait for a trigger at A_NOM attacks."""
    out = [f for recs, lv, ctl in item_grants(r) for f in [grant_buff(recs, lv, ctl)] if f]
    return fx_add(*out) if out else FX_EMPTY

def grant_buff(recs, lv, ctl):
    """One granted skill (item or celestial power) as global fx when it is a self buff cast on attack, else None."""
    if not ctl or ctl[0] != "AttackEnemy" or not ctl[1] or not is_self_buff(recs): return None
    cd = max([at_rank(x.get("skillCooldownTime"), lv) for x in recs] + [0])
    dur = max([at_rank(x.get("skillActiveDuration"), lv) for x in recs] + [0])
    up = min(1.0, dur / max(cd, 1 / (A_NOM * ctl[1] / 100))) if dur else 0
    return fx_scale(fx_of(recs, lv), up) if up else None

def granted_attacks(r, wps_on=True):
    """DAT-29 / DAT-38: the damaging skills an item grants, as extra build attacks at the level it grants them: on
    default attacks at its chance (a weapon pool skill); on every attack at its controller's chance, capped by its
    cooldown (AttackEnemy: "onatk"); 0.1 of the main attack's uses for another trigger (hit, block, kill, crit); once per
    cooldown (a button) or 0.1 of the main attack's uses with no controller. A trigger never takes main-attack time.
    Self buffs cast on attack are global fx instead (granted_buffs)."""
    return [a for recs, lv, ctl in item_grants(r) for a in [grant_attack(recs, lv, ctl, wps_on)] if a]

def grant_attack(recs, lv, ctl, wps_on=True, on_main=True, host_cd=0):
    """One granted skill (item or celestial power) as a build attack, or None. on_main=False: a celestial power bound to
    a skill other than the main attack rolls only on that skill's uses: once per its cooldown host_cd (capped by the
    power's own), else taken as another trigger's 0.1."""
    if ctl and ctl[0] == "AttackEnemy" and is_self_buff(recs): return None
    f = fx_of(recs, lv)
    wdp = max([at_rank(x.get("weaponDamagePct"), lv) for x in recs] + [0]) / 100
    cd = max([at_rank(x.get("skillCooldownTime"), lv) for x in recs] + [0])
    if str(recs[0].get("Class", "")).startswith("Skill_WPAttack"):   # fires on default attacks only
        w = ("wps", wps_weight(recs, lv)) if wps_on else None
    elif ctl and ctl[0] == "AttackEnemy" and on_main:
        w = ("onatk", ctl[1] / 100, cd)
    elif ctl and ctl[0] == "AttackEnemy" and host_cd > 0:
        w = ("rate", ctl[1] / 100 / max(host_cd, cd))
    elif ctl:
        w = ("proc", 0.1)
    else:
        w = ("cd", cd) if cd else ("proc", 0.1)
    return (w, wdp, f, None) if w and w[1] and (f["flat"] or wdp) else None

def item_attacks(attacks, r, wps_on=True):
    """DAT-29: an item that modifies one of the build's attacks (modifierSkillName / modifiedSkillName) adds its
    modifier record's damage and % weapon damage to that attack alone; the skills it grants join as 0.2 attacks."""
    mods = {}
    for i in range(1, 7):
        a, m = r.get(f"modifiedSkillName{i}"), r.get(f"modifierSkillName{i}")
        if a and m and rec(m): mods.setdefault(a, []).append(rec(m))
    out = []
    for w, wdp, f, p in attacks:
        if p in mods:
            f = fx_add(f, fx_of(mods[p]))
            wdp += sum(top(x.get("weaponDamagePct")) for x in mods[p]) / 100
        out.append((w, wdp, f, p))
    return out + granted_attacks(r, wps_on)

FX_CACHE = {}
def fx_item(p, raw=None):
    if p not in FX_CACHE:
        r = raw if raw is not None else ITEMS.get(p) or {}
        FX_CACHE[p] = fx_add(fx_of([r]), granted_buffs(r))   # DAT-38: with its on-attack self buff
    return FX_CACHE[p]

def fx_hand(p, raw, slot):
    """fx_item for an item in a slot: a weapon in the off-hand is the left hand's (D-016)."""
    fx = fx_item(p, raw)
    return as_off(fx) if slot == "offhand" else fx

def fx_words(p, r):
    """Words for what the damage model sees that craft_value does not name: weapon base damage and conversions."""
    out = []
    for t in CONV_NAME:
        lo, hi = top(r.get(f"offensiveBase{t}Min")), top(r.get(f"offensiveBase{t}Max"))
        if lo: out.append(f"{lo:g}-{max(hi, lo):g} {CONV_NAME[t]} weapon damage")
    for a, b, f in fx_item(p, r)["conv"]:
        out.append(f"{f * 100:g}% {CONV_NAME.get(a, a)} converted to {CONV_NAME.get(b, b)}")
    return out

def plan_gear(goal, GW, ids, skill_paths, pets, dual=0, free=None, stars=(), main=None, crafts=True):
    """{slot: (item, why)}, components / augments per slot, and the attribute points the set's requirements take.
    UX-17: a requirement is checked against the live attribute (EquipmentCtrl::AreRequirementsMet, Game.dll 0x10215c10),
    so the mastery bars (`free`) and the flat attributes of the items picked before it count; an item never pays for
    itself (it attaches only once met). Picking in order gives an equip order the game accepts."""
    free = free or {k: 0 for k in ATTR_FIELD}
    def plan_once(val, bundles=(), force=None):
        """One pass of the planner with item scorer val(path, record, slot type) -> (score, words). `bundles`: UX-25 pins
        ({slot: item id}) tried against the loadout without them; the best key wins. `force`: pins the loadout must take
        (the pistol pair check), or the plain loadout when they do not fit."""
        best = {}
        mains = None if GW is None else {k for k in GW if "+" not in k}   # main hands free to take a second weapon
        want_melee = bool(dual & 1) and (mains is None or bool(mains & (ONE_KEYS - {"Ranged1h"})))
        want_pistols = not want_melee and bool(dual & 0x40) and (dual & 0xc4) not in (0xc4, 0x44) and (mains is None or "Ranged1h" in mains)
        need_shield = GW is not None and all(k.endswith("+S") for k in GW)   # every loadout the skills accept has a shield
        need_off = GW is not None and all(k.endswith("+O") for k in GW)      # ... or a caster off-hand
        if need_shield or need_off: want_melee = want_pistols = False   # an off-hand the skills need outranks dual wielding
        def main_ok(kind):                                 # a main hand that some accepted loadout pairs with what we pick
            if GW is None: return True
            return kind in GW or (need_shield and kind + "+S" in GW) or (need_off and kind + "+O" in GW)
        skill_recs = {q for x in skill_paths for q, _ in chain(x)}
        low = set()
        for it in DATA["items"]:
            p = GEAR_RAW.get(it["id"])
            if not p: continue
            if (it["levelReq"] or 0) > CHAR_LEVEL and it["id"] not in LVL_PINNED: continue   # only through a UX-25 bundle
            if below_floor(it, skill_recs): low.add(it["id"])   # DAT-18: only when nothing at the floor fits (below)
            kind = ITEM_KIND.get(it["cls"])
            if it["slot"] in ("mainhand", "offhand") and not hands_ok(kind, GW): continue
            # the build's dual-wield skills need two weapons of their kind: the main hand must be a one-hander of it
            # (melee first when the route's weapons allow melee: Ranged Expertise's "any ranged" flag is not a need for two pistols)
            if it["slot"] == "mainhand" and want_melee and kind not in ONE_KEYS - {"Ranged1h"}: continue
            if it["slot"] == "mainhand" and want_pistols and kind != "Ranged1h": continue
            if it["slot"] == "offhand" and need_shield and kind != "Shield": continue
            if it["slot"] == "offhand" and need_off and kind != "Offhand": continue
            if it["slot"] == "mainhand" and not main_ok(kind): continue
            def scored(t):
                sc, why = val(p, ITEMS[p], t)
                if sc == 0:                                # every slot gets an item (user 2026-12-18): with nothing for the
                    g, w = item_general(ITEMS[p])          # lanes, the best build-wide stats, then the highest level
                    sc, why = g / 100 + (it["levelReq"] or 0) / 100000, (["for " + _and(w)] if w else [])
                return sc, why
            sc, why = scored(it["slot"])
            best.setdefault(it["slot"], []).append((sc, it, why, p))
            # dual wielding (UX-11): a one-hander of a kind the build's skills enable can also go in the off-hand
            if it["slot"] == "mainhand" and (GW is None or kind in GW) and (
                    (dual & 1 and kind in ONE_KEYS - {"Ranged1h"}) or (dual & 0x40 and kind == "Ranged1h")):
                sc, why = scored("offhand")
                best.setdefault("offhand", []).append((sc, it, why + ["dual wielded"], p))
        for v in best.values(): v.sort(key=lambda x: (-x[0], -(x[1]["levelReq"] or 0)))
        slots = [s for s in DATA["slots"]]
        pts = lambda n: sum(attr_points(v - free[k]) for k, v in n.items() if v)
        order = sorted(slots, key=lambda s: (not ((need_shield or need_off) and s["id"] == "offhand"), s["id"] != "mainhand",
                                             -(best.get(s["type"], [(0,)])[0][0])))   # a needed shield, main hand, then by value
        # every armour / jewelry slot gets an item (user 2026-12-18): a pick must leave each still-empty one an item whose
        # requirements the attribute points can pay
        AK = ("str", "dex", "int")
        reqs = {t: {tuple((IR.get(x[3]) or {}).get(k) or 0 for k in AK) for x in v} for t, v in best.items()}
        # +N to a skill is worth something only up to the skill's gear cap (ultimate level less full rank), counting the
        # ranks the items already picked give it (user 2026-12-18: skill ranks are one factor, not the driver)
        def ranks_of(p):
            r = ITEMS[p]
            return [(r.get(f"augmentSkillName{i}"), top(r.get(f"augmentSkillLevel{i}"))) for i in range(1, 6)
                    if r.get(f"augmentSkillName{i}") in skill_paths and top(r.get(f"augmentSkillLevel{i}"))]
        def run(cap, pin={}):
            """One loadout with every requirement held under `cap` ({attr: value}; None = the whole budget): per slot in
            `order` the best-scoring item that fits, max-level ones first; a slot in `pin` takes only its pinned item, and
            an item above the character's level only goes in through a pin. Returns (pick, need, runner, score)."""
            need, pick, used, runner, total = {k: 0 for k in AK}, {}, set(), {}, 0
            bonus = {k: 0 for k in ATTR_FIELD}           # flat attributes of the items picked so far
            got = defaultdict(int)
            under = lambda r: cap is None or all((r[i] or 0) - bonus[k] <= cap[k] for i, k in enumerate(AK))
            def leaves_room(trial, done):
                for o in slots:
                    if o["id"] in done or o["id"] in ("mainhand", "offhand"): continue
                    if not any(under(r) and pts({k: max(trial[k], r[i] - bonus[k]) for i, k in enumerate(AK)}) <= ATTR_POINTS
                               for r in reqs.get(o["type"], ())):
                        return False
                return True
            def waste(p):
                w = 0
                for x, lv in ranks_of(p):
                    room = max(0, (NODE[x].get("ultimateLevel") or NODE[x]["maxLevel"]) - NODE[x]["maxLevel"] - got[x]) if x in NODE else lv
                    w += max(0, lv - room)
                return (6 if pets else 1) * w
            for s in order:
                cand = cand2 = None
                two_hander = False
                for low_ok in (False, True):                  # DAT-18: max-level items first; a lower one only if none of them fits
                    if cand or two_hander: break
                    pool = best.get(s["type"], [])
                    pool = [x for x in pool if x[1]["id"] in low] if low_ok else [x for x in pool if x[1]["id"] not in low]
                    pool = ([x for x in pool if x[1]["id"] == pin[s["id"]] and (x[1]["slot"] == s["id"] or s["id"] == "offhand")]
                            if s["id"] in pin
                            else [x for x in pool if (x[1]["levelReq"] or 0) <= CHAR_LEVEL])
                    if low_ok: pool.sort(key=lambda x: (-(x[1]["levelReq"] or 0), -x[0]))
                    for sc, it, why, p in pool:
                        if not low_ok and cand2 and sc <= cand2[0]: break         # sorted by score; a later one cannot beat the best two so far
                        if low_ok and cand and (it["levelReq"] or 0) < (cand[1]["levelReq"] or 0): break   # the highest level that fits
                        if it["name"] in used: continue
                        req = IR.get(p) or {}
                        if not under(tuple(req.get(k) or 0 for k in AK)): continue
                        trial = {k: max(need[k], (req.get(k) or 0) - bonus[k]) for k in need}
                        if pts(trial) > ATTR_POINTS: continue
                        if not leaves_room(trial, set(pick) | {s["id"]}): continue
                        if s["id"] == "offhand" and pick.get("mainhand") and ITEM_KIND.get(pick["mainhand"][0]["cls"]) in TWO_KEYS:
                            two_hander = True; break              # a two-hander leaves the off-hand empty
                        if s["id"] == "mainhand" and pick.get("offhand") and ITEM_KIND.get(it["cls"]) in TWO_KEYS:
                            continue
                        mk0 = ITEM_KIND.get(pick["mainhand"][0]["cls"]) if pick.get("mainhand") else None
                        if (s["id"] == "offhand" and it["slot"] != "mainhand" and mk0 and mk0 not in TWO_KEYS
                                and ((want_pistols and mk0 == "Ranged1h") or (want_melee and mk0 != "Ranged1h"))):
                            continue                              # the route's dual-wield skills want a second weapon, not an off-hand
                        if s["id"] == "offhand" and it["slot"] == "mainhand":   # a second weapon: same kind as the main hand's
                            mk = ITEM_KIND.get((pick.get("mainhand") or ({"cls": ""},))[0]["cls"])
                            if not mk or (mk == "Ranged1h") != (ITEM_KIND.get(it["cls"]) == "Ranged1h") or mk in TWO_KEYS: continue
                        eff = sc - waste(p)
                        if not cand or eff > cand[0]: cand, cand2 = (eff, it, why, p, trial), (cand if cand and cand[1]["name"] != it["name"] else cand2)
                        elif it["name"] != cand[1]["name"] and (not cand2 or eff > cand2[0]): cand2 = (eff, it, why, p, trial)
                if cand:
                    _, it, why, p, trial = cand
                    pick[s["id"]] = (it, why); used.add(it["name"]); need = trial; total += cand[0]
                    if cand2: runner[s["id"]] = (cand2[1], cand2[2])
                    for k, f in ATTR_FIELD.items(): bonus[k] += top(ITEMS[p].get(f))
                    for x, lv in ranks_of(p): got[x] += lv
            return pick, need, runner, total
        # DAT-23: Masteries > Gear > attribute dump (user 2026-12-18). Picking by score alone let one strong item spend the
        # points that three armour slots needed for their level-94 pieces. So the planner tries each way of splitting the
        # attribute points (Physique / Cunning / Spirit held at a requirement some candidate asks, Spirit taking the rest; the
        # others are dominated), and keeps the loadout that fills the most slots, then has a max-level main hand (the weapon
        # sets every weapon attack's damage: a level-25 pistol is no trade for four armour pieces at 94), then the most slots
        # at max level, the smallest level shortfall, the best score, and the most points left for the damage attribute.
        lv = {k: sorted({attr_points((r[i] or 0) - free[k]) for t in reqs.values() for r in t} | {0}) for i, k in enumerate(AK)}
        RQ = {x[3]: tuple((IR.get(x[3]) or {}).get(k) or 0 for k in AK) for v in best.values() for x in v}
        BQ = {t: [(x[0], x[1]["name"], RQ[x[3]], x[1]["id"] in low) for x in v] for t, v in best.items()}
        two_ok = any(ITEM_KIND.get(x[1]["cls"]) in TWO_KEYS for x in best.get("mainhand", []))
        def bound(cap):
            """run(cap)'s key estimated without running it: per slot, whether anything / a max-level item fits under the
            cap and the best score that does (same-type slots, the rings, take different names)."""
            f = m = mh = 0; sc = 0.0; taken = defaultdict(set)
            for o in slots:
                first, mx = None, False
                for x in BQ.get(o["type"], ()):
                    if x[1] in taken[o["type"]] or x[2][0] > cap["str"] or x[2][1] > cap["dex"] or x[2][2] > cap["int"]: continue
                    if first is None: first = x
                    if not x[3]: mx = True; break
                if first:
                    f += 1; m += mx; sc += first[0]; taken[o["type"]].add(first[1])
                    if o["id"] == "mainhand": mh = int(mx)
                elif o["id"] == "offhand" and two_ok:
                    f += 1; m += 1
            return (f, mh, m, 0, round(sc, 6), 0)
        caps = []
        for ps in lv["str"]:
            for pd in lv["dex"]:
                if ps + pd > ATTR_POINTS: break
                cap = {k: ATTR_BASE + free[k] + ATTR_STEP * n for k, n in zip(AK, (ps, pd, ATTR_POINTS - ps - pd))}
                caps.append((bound(cap), cap))
        caps.sort(key=lambda c: c[0], reverse=True)
        def solve(pin, floor=None):                      # floor: a key the result must beat (a bundle vs the plain loadout)
            best_run, best_key = None, None
            for b_, cap in caps[:60]:
                if floor is not None and b_ < floor: break                        # the 60 most promising splits (a bound, not exact: items' own
                if best_key is not None and b_ < best_key: break   # attributes and the skill-rank cap shift it a little)
                res = run(cap, pin)
                if any(res[0].get(k, ({"id": None},))[0]["id"] != v for k, v in pin.items()): continue   # the bundle must fit whole
                two = ITEM_KIND.get(res[0]["mainhand"][0]["cls"]) in TWO_KEYS if "mainhand" in res[0] else False
                short = [LEVEL_FLOOR.get(it["slot"], 94) - (it["levelReq"] or 0) for it, _ in res[0].values() if it["id"] in low]
                key = (len(res[0]) + two, int("mainhand" in res[0] and res[0]["mainhand"][0]["id"] not in low),
                       len(res[0]) + two - len(short), -sum(short), round(res[3], 6), -pts(res[1]))
                if best_key is None or key > best_key: best_run, best_key = res, key
            return best_run, best_key
        if force:
            res, _ = solve(force)
            if res: return res, best
        best_run, best_key = solve({})
        for pin in bundles:                              # UX-25: a bundle whose items the route's weapons all admit
            if not all(any(x[1]["id"] == v and x[1]["slot"] == k for x in best.get(k if k in ("mainhand", "offhand") else
                       next(sl["type"] for sl in slots if sl["id"] == k), ())) for k, v in pin.items()): continue
            res, key = solve(pin, best_key)
            if res and key > best_key:
                names = _and([res[0][k][0]["name"] for k in pin if (res[0][k][0]["levelReq"] or 0) > CHAR_LEVEL])
                for k in pin:
                    it, why = res[0][k]
                    w = ("lowers item level requirements, so a level-100 character wears " + names
                         if (it["levelReq"] or 0) <= CHAR_LEVEL else "level 101, worn through Fewmet Grips")
                    res[0][k] = (it, why + [w])
                best_run, best_key = res, key
        return best_run, best
    if pets:                                           # pet routes: ranks and build-wide stats (the pets' damage is theirs)
        (pick, need, runner, _), best = plan_once(lambda p, r, t: item_value(r, set(), skill_paths, ids), LVL_BUNDLES)
        final = None
    else:
        # DAT-29: two passes. Pass 1 scores against the skills and devotions with a reference weapon (the main hand that
        # adds most on its own); pass 2 scores every item against the finished loadout of pass 1 less that slot's piece.
        attacks, glob, wps_on = build_profile(skill_paths, stars, main)
        def scorer(bases, norm):
            Db = {t: build_damage(attacks, b) for t, b in bases.items()}
            def val(p, r, t):
                sc, why = item_value(r, goal, skill_paths, ids, model=True)
                k = t if t in bases else None
                gain = 100 * (build_damage(item_attacks(attacks, r, wps_on), fx_add(bases[k], fx_hand(p, r, t))) - Db[k]) / norm if norm > 0 else 0
                return sc + gain, why + fx_words(p, r)
            return val
        D0 = build_damage(attacks, glob)
        mh = [GEAR_RAW[i["id"]] for i in DATA["items"] if i["slot"] == "mainhand" and GEAR_RAW.get(i["id"])
              and CHAR_LEVEL >= (i["levelReq"] or 0) >= LEVEL_FLOOR.get("mainhand", 94) and hands_ok(ITEM_KIND.get(i["cls"]), GW)]
        ref = max(mh, key=lambda q: build_damage(attacks, fx_add(glob, fx_item(q))), default=None)
        S1 = fx_add(glob, fx_item(ref)) if ref else glob
        (pick, need, runner, _), best = plan_once(scorer({None: S1, "mainhand": glob}, build_damage(attacks, S1) or D0))
        fxs = {sid: fx_hand(GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items()}
        S2 = fx_add(glob, *fxs.values())
        bases = {None: S2}
        for sl in DATA["slots"]:
            if sl["type"] not in bases: bases[sl["type"]] = fx_add(glob, *[v for k, v in fxs.items() if k != sl["id"]])
        (pick, need, runner, _), best = plan_once(scorer(bases, build_damage(attacks, S2)), LVL_BUNDLES)
        # DAT-42: the planner fills the main hand before the off-hand, so a pistol is only ever weighed alone against a
        # two-hander or a shield setup. Where the skills allow two pistols, the best pairs are scored as a pair on the
        # finished loadout; one that beats the picked hands is pinned (if its requirements fit)
        if dual & 0x40 and (GW is None or "Ranged1h" in GW) and not all(
                ITEM_KIND.get(pick.get(s, ({"cls": ""},))[0]["cls"]) == "Ranged1h" for s in ("mainhand", "offhand")):
            hb = fx_add(glob, *[fx_hand(GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items() if sid not in ("mainhand", "offhand")])
            def hands_dmg(*its):
                att, fx = attacks, []
                for it, sid in its:
                    q = GEAR_RAW[it["id"]]; fx.append(fx_hand(q, None, sid)); att = item_attacks(att, ITEMS[q], wps_on)
                return build_damage(att, fx_add(hb, *fx))
            cur = hands_dmg(*[(pick[s][0], s) for s in ("mainhand", "offhand") if s in pick])
            pis = [i for i in DATA["items"] if i["slot"] == "mainhand" and ITEM_KIND.get(i["cls"]) == "Ranged1h" and GEAR_RAW.get(i["id"])
                   and CHAR_LEVEL >= (i["levelReq"] or 0) >= LEVEL_FLOOR.get("mainhand", 94)]
            pis = sorted(pis, key=lambda i: -hands_dmg((i, "mainhand")))[:6]
            pairs = sorted(((hands_dmg((a, "mainhand"), (b, "offhand")), a, b) for a in pis for b in pis if a["name"] != b["name"]),
                           key=lambda t: -t[0])
            for v, a, b in pairs[:3]:
                if v <= cur: break
                (p2, n2, r2, _), b2 = plan_once(scorer(bases, build_damage(attacks, S2)), force={"mainhand": a["id"], "offhand": b["id"]})
                if p2.get("mainhand", ({},))[0].get("id") == a["id"] and p2.get("offhand", ({},))[0].get("id") == b["id"]:
                    was = _and([pick[s][0]["name"] for s in ("mainhand", "offhand") if s in pick]) or "the picked hands"
                    w = f"two pistols beat {was} ({100 * (v - cur) / cur:+.0f}% build damage)" if cur > 0 else "two pistols"
                    p2["offhand"] = (p2["offhand"][0], p2["offhand"][1] + [w])
                    pick, need, runner, best = p2, n2, r2, b2
                    break
        final = fx_add(glob, *[fx_hand(GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items()])
        Df = build_damage(attacks, final)
    comp, aug = {}, {}
    for sid, (it, _) in pick.items():
        for table, out in ((DATA["components"], comp), (DATA["augments"], aug)):
            cands = []
            for x in table:
                if it["cls"] not in (x.get("fits") or []): continue
                raw = (COMPONENTS if table is DATA["components"] else AUGMENTS).get(CRAFT_RAW.get(x["id"]))
                if not raw: continue
                if final is None:
                    sc, why = craft_value(raw, goal)
                else:                                  # DAT-29: its gain to the finished build, as for items
                    sc, why = craft_value(raw, goal, model=True)
                    q = CRAFT_RAW.get(x["id"])
                    sc += 100 * (build_damage(item_attacks(attacks, raw, wps_on), fx_add(final, fx_item(("craft", q), raw))) - Df) / Df if Df > 0 else 0
                if sc > 0: cands.append((sc, x["levelReq"] or 0, x, why))
            if cands:
                sc, _, x, why = max(cands, key=lambda c: (c[0], c[1]))
                out[sid] = (x, why)
    if crafts: fill_crafts(pick, comp, aug, skill_paths, stars)
    return pick, comp, aug, {k: attr_points(v - free[k]) for k, v in need.items() if attr_points(v - free[k])}, runner

PLAN_GEAR_RAW = plan_gear                          # pass-1 gear (DAT-24): spies on cd.plan_gear see the final pick only

# CRAFT-3: a craft slot no damage pick fills closes the build's resistance gaps (user 2026-12-18). Target: the 80% cap
# after the Ultimate penalty (DATA difficulty: -50% Fire / Cold / Lightning / Acid / Pierce, -25% Aether / Chaos /
# Vitality / Bleeding); Physical has no penalty and no 80% target. Sources counted: the gear, the crafts already picked,
# the build's passive / toggle / buff skills at top rank, the devotion stars and set bonuses (DAT-24).
RESIST_CAP = 80
RESIST_PEN = {k[len("defensive"):]: v for k, v in (DATA.get("difficulty") or {}).get("Ultimate", {}).items()}
RESIST_WORD = {"Poison": "Acid", "Life": "Vitality"}

def resist_of(r):
    """{type: % resistance} of a record; Elemental counts to Fire, Cold and Lightning."""
    out = defaultdict(float)
    for f, v in r.items():
        m = RE_RESIST.match(f)
        if m and top(v) and m.group(1) != "Physical":
            for t in (("Fire", "Cold", "Lightning") if m.group(1) == "Elemental" else (m.group(1),)):
                out[t] += top(v)
    return out

def resist_gaps(recs, stars=()):
    have = defaultdict(float)
    for r in recs:
        for t, v in resist_of(r).items(): have[t] += v
    for t, v in resist_of({x["field"]: x["value"] for x in stars if RE_RESIST.match(x["field"])}).items(): have[t] += v
    return {t: max(0.0, RESIST_CAP - pen - have[t]) for t, pen in ((t, -p) for t, p in RESIST_PEN.items()) if t != "Physical"}

def craft_general(r):
    """A craft's defensive worth with no resistance gap left: resistances in total, then health, DA, armour; last, a
    utility skill (a medal emblem's movement rune) so no slot stays empty."""
    v = 0.01 * sum(resist_of(r).values()) + sum(0.001 * top(r.get(f)) for f, _, w in GENERAL if w < 1)
    return v or (1e-6 if r.get("skillGrants") else 0)

def fill_crafts(pick, comp, aug, skill_paths, stars):
    """CRAFT-3: fill every empty component / augment slot, greedily: each step takes the craft (in any empty slot) that
    closes the most open resistance (min(value, gap) summed), then lowers the gaps; once none closes a gap, the best
    craft_general pick. In place; the why names what it closes."""
    recs = [ITEMS.get(GEAR_RAW.get(it["id"])) or {} for it, _ in pick.values()]
    recs += [(COMPONENTS if out is comp else AUGMENTS).get(CRAFT_RAW.get(x["id"])) or {}
             for out in (comp, aug) for x, _ in out.values()]
    recs += set_stats([it for it, _ in pick.values()])     # DAT-24: set-bonus resistances count
    recs += [r for p in skill_paths if (skill_of(p) or {}).get("role") in GLOBAL_ROLES for _, r in chain(p)]
    gaps = resist_gaps(recs, stars)
    open_ = [(sid, it, table, out) for sid, (it, _) in pick.items()
             for table, out in ((DATA["components"], comp), (DATA["augments"], aug)) if sid not in out]
    while open_:
        best = None
        for j, (sid, it, table, out) in enumerate(open_):
            raw_t = COMPONENTS if table is DATA["components"] else AUGMENTS
            for x in table:
                if it["cls"] not in (x.get("fits") or []): continue
                raw = raw_t.get(CRAFT_RAW.get(x["id"]))
                if not raw: continue
                rs = resist_of(raw)
                close = sum(min(v, gaps.get(t, 0)) for t, v in rs.items())
                key = (close, craft_general(raw), x["levelReq"] or 0)
                if key[0] <= 0 and key[1] <= 0: continue
                if best is None or key > best[0]: best = (key, j, x, rs)
        if best is None: break
        (close, gen, _), j, x, rs = best
        sid, it, table, out = open_.pop(j)
        x_raw = (COMPONENTS if out is comp else AUGMENTS).get(CRAFT_RAW.get(x["id"])) or {}
        if close > 0:
            shut = [t for t, v in rs.items() if gaps.get(t, 0) > 0]
            why = [f"+{v:g}% {RESIST_WORD.get(t, t)} resistance" for t, v in rs.items()] + [
                "closes " + _and([RESIST_WORD.get(t, t) for t in shut]) + " resistance toward the cap"]
            for t, v in rs.items(): gaps[t] = max(0.0, gaps.get(t, 0) - v)
        elif gen > 1e-6:
            why = ["defensive: no resistance gap left"]
        else:
            why = ["utility: " + _and([g["name"] for g in x_raw.get("skillGrants") or []])]
        out[sid] = (x, why)

# Always-on stats that help any build whatever its damage type (route guides' optional paths, after the lane ones):
# offence counts 1 per kind, defence 0.5.
GENERAL = [("offensiveTotalDamageModifier", "+% all damage", 1), ("characterOffensiveAbility", "+Offensive Ability", 1),
           ("characterOffensiveAbilityModifier", "+Offensive Ability", 1), ("offensiveCritDamageModifier", "+% crit damage", 1),
           ("characterAttackSpeedModifier", "+attack speed", 1), ("characterSpellCastSpeedModifier", "+cast speed", 1),
           ("characterTotalSpeedModifier", "+speed", 1), ("skillCooldownReduction", "cooldown reduction", 1),
           ("characterDefensiveAbility", "+Defensive Ability", .5), ("characterDefensiveAbilityModifier", "+Defensive Ability", .5),
           ("characterLife", "+health", .5), ("characterLifeModifier", "+health", .5), ("defensiveProtection", "+armour", .5),
           ("defensiveProtectionModifier", "+armour", .5), ("defensiveAllMaxResist", "+max resistances", .5),
           ("defensiveBlockModifier", "+block", .5), ("characterLifeRegen", "+regeneration", .5)]
RE_RESIST = re.compile(r"^defensive(Physical|Pierce|Fire|Cold|Lightning|Poison|Life|Aether|Chaos|Bleeding|Elemental)$")

# ---------------------------------------------------------------- DAT-24 / UX-26: devotions on the damage model (D-022)
# Pass 2 of a route's devotion path, after a first gear pick: each constellation is valued by what it adds to that
# build: % more build damage in the gear planner's model (its stars' stats, and its celestial power bound to a build
# skill the game lets carry it: record class in the power's skill templates, not blacklisted, one power per skill;
# Skill::IsSkillA @ 0x103caef0), resistance reduction for the route's lanes (6 per type, as the gear's craft_value),
# resistance toward the cap that gear and skills leave open (W_RES per %; crafts close the rest afterwards), pet
# bonuses on pet routes (the model has no pets: the tag score's 4), and build-wide stats as a filler. The path grows
# greedily by value per devotion point; each step opens its constellation with the cheapest affinity support.
W_RES = 0.2                       # value of 1% resistance closed toward the cap, against 1% more build damage
POWERS = defaultdict(list)        # constellation id -> its celestial powers (data.js star.power)
for _c in CONS:
    for _st in _c["stars"]:
        if _st.get("power"): POWERS[_c["id"]].append(_st["power"])
CON_STATS = {c["id"]: [x for st in c["stars"] for x in st["stats"]] for c in CONS}
CON_FX = {k: fx_of([{x["field"]: x["value"]} for x in v]) if v else FX_EMPTY for k, v in CON_STATS.items()}
CON_RES, CON_GEN = {}, {}
for _k, _v in CON_STATS.items():
    _r = defaultdict(float)
    for _x in _v:
        for _t, _a in resist_of({_x["field"]: _x["value"]}).items(): _r[_t] += _a
    CON_RES[_k] = dict(_r)
    CON_GEN[_k] = sum(0.001 * w * top(_x["value"]) for _x in _v for f, _, w in GENERAL if f == _x["field"])
ME_DEVO = {}
for _d in ME["devotions"].values(): ME_DEVO.setdefault(_d["name"], _d)

def power_recs(pw):
    return [r for _, r in chain("records/skills/" + pw["path"] + ".dbr")]

# DAT-40: a power also binds to the default weapon attack (its record class Skill_WPAttack_BasicAttack is in 44 of the
# 63 powers' skillTemplates; Skill::IsSkillA @ 0x103caef0 compares the class only) and to a skill the gear grants
# (relic Guile is bound in play); an item proc (a granted skill with a controller) is not on the skill bar
DEFAULT_ATTACK = "records/skills/default/defaultwpbasicattack.dbr"
TGT = {}

def bind_target(p):
    """(name, record class, active, cooldown) of a skill a celestial power can bind to."""
    if p not in TGT:
        if p in NODE:
            n = NODE[p]; TGT[p] = (n["name"], n.get("cls"), n.get("kind") == "Active", (skill_of(p) or {}).get("cd") or 0)
        elif p == DEFAULT_ATTACK:
            TGT[p] = ("the default weapon attack", "Skill_WPAttack_BasicAttack", True, 0)
        else:
            r = (chain(p) or [(None, {})])[0][1]
            g = DATA["grants"].get(p[len("records/skills/"):-len(".dbr")], {})
            TGT[p] = (g.get("name") or r.get("skillDisplayName") or p, r.get("Class"), True, top(r.get("skillCooldownTime")))
    return TGT[p]

def bind_extra(paths, items):
    """Bind targets beyond the build's tree skills: the default weapon attack unless a replacer takes its place, then
    the skills the gear grants (items, crafts and set tiers it reaches), item procs left out."""
    out = [] if any((skill_of(p) or {}).get("role") == "default attack" for p in paths) else [DEFAULT_ATTACK]
    for g, _ in loadout_grants(items):
        if g.get("type") != "grantedSkill" or g.get("trig") or not g.get("path"): continue
        p = "records/skills/" + g["path"] + ".dbr"
        if p not in out: out.append(p)
    return out

def power_targets(pw, paths, main, extra=()):
    """The skills a celestial power can be bound to: for an on-attack power the main attack first (the default weapon
    attack when nothing replaces or out-presses it), then the build's attacks, gear skills last; a power on another
    trigger (hit, crit, low health) leaves the main attack for last."""
    black = {"records/skills/" + b + ".dbr" for b in pw.get("black") or ()}
    main = main or DEFAULT_ATTACK
    ok = [p for p in [p for p in paths if p in NODE] + list(extra) if bind_target(p)[1] in pw["binds"] and p not in black]
    gear = lambda p: p not in NODE and p != DEFAULT_ATTACK
    if pw.get("trig") == "AttackEnemy":
        return sorted(ok, key=lambda p: (p != main, gear(p), not bind_target(p)[2], bind_target(p)[0]))
    return sorted(ok, key=lambda p: (p == main, gear(p), bind_target(p)[0]))

def power_when(pw):
    t = (DATA["autoText"].get(pw.get("trig")) or "").replace("{%d0}", f"{pw.get('chance', 0):g}").replace("{%.0f1}", str(pw.get("param", 25)))
    return t + (f", {pw['cd']:g}s cooldown" if pw.get("cd") else "")

def set_stats(items):
    """[{field: value}] of the set tiers a loadout reaches (set bonuses: resistances and the rest)."""
    count = defaultdict(int)
    for x in {x["id"]: x for x in items if x.get("set")}.values(): count[x["set"]] += 1
    out = []
    for sid, n in count.items():
        t = ([t for t in SET_BY_ID[sid]["tiers"] if t["n"] <= n] or [None])[-1] if sid in SET_BY_ID else None
        if t and t.get("stats"): out.append(dict(t["stats"]))
    return out

def devo_tag(name, lanes, pets):
    """(points, words) of the tag parts the damage model does not see: resistance reduction for the lanes, pet bonuses."""
    d = ME_DEVO.get(name)
    if not d: return 0, []
    keys, sc, why = set(lanes), 0, []
    for t in d["resist_reduction"]:
        if t == "Total" or t in keys or (t == "Elemental (F/C/L)" and keys & FCL):
            sc += 6; why.append(f"lowers enemy {t} resistance")
    if pets and d["pet"]:
        sc += 4; why.append("pet bonuses")
    return sc, why

def devo_ctx(paths, main, pets, lanes, sup, pick, comp, aug):
    """What pass 2 values a devotion path against: the build's attacks and global fx with the pass-1 gear, its damage
    without devotions, and the resistance gaps gear, set bonuses and skills leave."""
    attacks, glob, wps_on = build_profile(paths, (), main)
    crafts = [(CRAFT_RAW.get(x["id"]), (COMPONENTS if out is comp else AUGMENTS).get(CRAFT_RAW.get(x["id"])) or {})
              for out in (comp, aug) for x, _ in out.values()]
    G = fx_add(glob, *[fx_hand(GEAR_RAW[it["id"]], None, sid) for sid, (it, _) in pick.items()],
               *[fx_item(("craft", q), raw) for q, raw in crafts])
    items = [it for it, _ in pick.values()]
    recs = [ITEMS.get(GEAR_RAW.get(it["id"])) or {} for it in items] + set_stats(items) + [raw for _, raw in crafts]
    recs += [r for p in paths if (skill_of(p) or {}).get("role") in GLOBAL_ROLES for _, r in chain(p)]
    extra = bind_extra(paths, items + [x for out in (comp, aug) for x, _ in out.values()])
    return {"paths": sorted(paths), "main": main, "extra": extra, "pets": pets, "lanes": lanes, "attacks": attacks, "wps_on": wps_on,
            "G": G, "D0": 0 if pets else build_damage(attacks, G), "gaps": resist_gaps(recs), "tag": {}}

def devo_value(S, X):
    """(value, parts) of devotion path S for the build in X; parts: dmg (% more build damage), closed ({type: %}),
    bound ({power path: skill path or None})."""
    fx, atk, taken, bound = fx_add(X["G"], *[CON_FX[c["id"]] for c in S]), list(X["attacks"]), set(), {}
    for c in S:
        for pw in POWERS.get(c["id"], ()):
            t = next((p for p in power_targets(pw, X["paths"], X["main"], X["extra"]) if p not in taken), None)
            bound[pw["path"]] = t
            if not t: continue                         # nothing in the build can carry it: worth nothing
            taken.add(t)
            ctl = (pw["trig"], pw.get("chance", 0)) if pw.get("trig") else None
            b = grant_buff(power_recs(pw), pw["lv"], ctl)
            if b: fx = fx_add(fx, b)
            a = grant_attack(power_recs(pw), pw["lv"], ctl, X["wps_on"], on_main=t == (X["main"] or DEFAULT_ATTACK),
                             host_cd=bind_target(t)[3])
            if a: atk.append(a)
    dmg = 100 * (build_damage(atk, fx) - X["D0"]) / X["D0"] if X["D0"] > 0 else 0.0
    res = defaultdict(float)
    for c in S:
        for t, v in CON_RES[c["id"]].items(): res[t] += v
    closed = {t: min(v, X["gaps"].get(t, 0)) for t, v in res.items() if X["gaps"].get(t, 0) > 0}
    tag = 0
    for c in S:
        if c["name"] not in X["tag"]: X["tag"][c["name"]] = devo_tag(c["name"], X["lanes"], X["pets"])
        tag += X["tag"][c["name"]][0]
    v = dmg + tag + W_RES * sum(closed.values()) + sum(CON_GEN[c["id"]] for c in S)
    return v, {"dmg": dmg, "closed": closed, "bound": bound}

def plan_devotions_model(X, first):
    """Pass 2 path (same shape as plan_devotions): greedy by value per point; `first` (pass 1) breaks ties in the
    affinity support. Each entry's why names what it adds at the step it joined."""
    score = {d["n"]: len(first) - i for i, d in enumerate(first)}
    S, V = [], devo_value([], X)[0]
    while True:
        used, best = sum(c["starCount"] for c in S), None
        for c in CONS:
            if any(x is c for x in S): continue
            T = devo_support(S + [c], score)
            if not T: continue
            n = sum(x["starCount"] for x in T)
            if n > DEVO_MAX or n == used: continue
            v = devo_value(T, X)[0]
            g = (v - V) / (n - used)
            if g > 1e-9 and (best is None or g > best[0]): best = (g, T, v)
        if best is None: break
        S, V = best[1], best[2]
    order, _ = devo_open(S)
    _, P = devo_value(order, X)
    out, pre = [], []
    for c in order:
        v0, p0 = devo_value(pre, X)
        v1, p1 = devo_value(pre + [c], X)
        pre.append(c)
        why = []
        d = p1["dmg"] - p0["dmg"]
        if d >= 0.05: why.append(f"+{d:.1f}% build damage")
        why += X["tag"].get(c["name"], (0, []))[1]
        post = []
        cl = {t: p1["closed"].get(t, 0) - p0["closed"].get(t, 0) for t in p1["closed"]}
        cl = {t: v for t, v in cl.items() if v >= 0.5}
        if cl: post.append(_and([f"+{v:g}% {RESIST_WORD.get(t, t)}" for t, v in cl.items()]) + " resistance toward the cap")
        if not (why or post or POWERS.get(c["id"])):
            post.append("for its affinity" if c["affinityGiven"] and v1 - v0 < 0.05 else "build-wide stats")
        gives = _and([f"{g['amount']} {g['name']}" for g in c["affinityGiven"]])
        out.append(devo_why({"id": c["id"], "n": c["name"], "stars": c["starCount"], "dmg": d, "_c": c, "_w": (why, post, gives),
                             "binds": [{"power": pw["path"], "skill": P["bound"].get(pw["path"])} for pw in POWERS.get(c["id"], ())]}))
    return out

def devo_why(x):
    """x["why"] from its parts and its binds (DAT-40: a bind may be rewritten on the final gear)."""
    pre, post, gives = x["_w"]
    pw = {pw["path"]: pw for pw in POWERS.get(x["id"], ())}
    mid = []
    for b in x["binds"]:
        nm = DATA["grants"].get(b["power"], {}).get("name") or "its power"
        mid.append(f"power {nm} bound to {bind_target(b['skill'])[0]} ({power_when(pw[b['power']])})" if b["skill"] else
                   f"power {nm} has no build skill to bind to")
    x["why"] = ", ".join(pre + mid + post) + (f"; gives {gives}" if gives else "")
    return x

def rebind_devotions(devo, X):
    """DAT-40: the powers re-bound against the final gear's granted skills (pass 2 bound them on the pass-1 gear)."""
    bound = devo_value([d["_c"] for d in devo], X)[1]["bound"]
    for d in devo:
        d["binds"] = [{"power": b["power"], "skill": bound.get(b["power"])} for b in d["binds"]]
        devo_why(d)

def general(*fam):
    """(score, words) of the build-wide stats a self buff / passive gives (GENERAL, plus resistances)."""
    got = {}
    for s in fam:
        for _, r in chain(s["path"]):
            for f, w, v in GENERAL:
                if top(r.get(f)) > 0: got[w] = v
            if any(RE_RESIST.match(f) and top(x) > 0 for f, x in r.items()): got["+resistances"] = .5
    return sum(got.values()), list(got)

def an(w):
    return "an" if (w or "x")[0] in "AEIOU" else "a"

def uniq_items(xs):
    seen, out = set(), []
    for x in xs:
        if x["n"] not in seen:
            seen.add(x["n"]); out.append(x)
    return out

# ---------------------------------------------------------------- prose (DAT-5)
# leads(): one plain-language paragraph per section, computed from the same data so it never drifts from the
# tables. **x** marks a bold term (the app and the markdown both render it).
def _and(xs):
    xs = list(xs)
    return "" if not xs else xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]

def dealt_text(x):
    """A skill in a lane: "Flames of Ignaffar (with Intensify; not with Tainted Flame)"."""
    bits = ([f"with {', '.join(x['with'])}"] if x.get("with") else []) + ([f"not with {' or '.join(x['without'])}"] if x.get("without") else [])
    return x["n"] + (f" ({'; '.join(bits)})" if bits else "")

def leads(D):
    T = lambda c: D["A"] if c == D["a"] else D["B"]
    A, B, P = D["A"], D["B"], {}
    single = D["b"] is None
    lanes = {r["lane"]: r for r in D["lanes"]}
    s = []
    if single:
        rest = D["strong"][3:] + D["thin"]
        if D["strong"]:
            s.append(f"{A}'s damage centres on **{_and(D['strong'][:3])}**"
                     + (f", with lighter investment in {_and(rest)}" if rest else "") + ".")
            for l in D["strong"][:3]:
                adds = uniq(dealt_text(dl) for dl in lanes[l]["deal"][0])[:3]
                if adds: s.append(f"{l} comes from {_and(adds)}.")
        else:
            s.append(f"{A} never commits to one damage type: its lanes ({_and(rest)}) are each thin, so whatever "
                     "it pairs with, or gear conversions, gives a build its direction.")
        top3 = D["strong"][:3] or rest[:3]
        rr_all = uniq(n for l in top3 for n in lanes[l]["rr"])
        no_rr = [l for l in top3 if not lanes[l]["rr"]]
        if rr_all: s.append(f"Resistance reduction for them comes from {_and(rr_all[:5])}.")
        if no_rr: s.append(f"Nothing in the tree lowers {_and(no_rr)} resistance, so that has to come from gear or devotions.")
    elif D["strong"]:
        s.append(f"{A} and {B} meet most strongly in **{_and(D['strong'][:3])}**"
                 + (f", with lighter overlap in {_and(D['strong'][3:] + D['thin'])}" if D["strong"][3:] or D["thin"] else "") + ".")
        carry = defaultdict(list)          # who carries each top lane: A, B or both
        for l in D["strong"][:3]:
            wa, wb = lanes[l]["w"]
            carry[A if wa >= 2 * wb else B if wb >= 2 * wa else None].append(l)
        for who, ls in carry.items():
            if who is None:
                s.append(f"{_and(ls)} {'is' if len(ls) == 1 else 'are'} evenly shared: both trees bring real attacks.")
                continue
            si = 1 if who == A else 0
            other = B if who == A else A
            adds = uniq(dealt_text(dl)
                        for l in ls for dl in lanes[l]["deal"][si])[:3]
            s.append(f"{who} carries {_and(ls)}; {other} contributes "
                     + (f"{_and(adds)} there, plus its boosts." if adds else "boosts rather than attacks there."))
        rr_all = uniq(n for l in D["strong"][:3] for n in lanes[l]["rr"])
        no_rr = [l for l in D["strong"][:3] if not lanes[l]["rr"]]
        if rr_all: s.append(f"Resistance reduction for them comes from {_and(rr_all[:5])}.")
        if no_rr: s.append(f"Nothing in either tree lowers {_and(no_rr)} resistance, so that has to come from gear or devotions.")
    elif D["thin"]:
        s.append(f"{A} and {B} barely share a damage type: the overlaps ({_and(D['thin'])}) are thin, with one tree "
                 "only touching each. Builds here usually let one tree deal the damage and take defences, debuffs "
                 "and boosts from the other, or use a conversion to move one tree's damage into the other's type.")
    else:
        s.append(f"{A} and {B} share no damage type at all. One tree deals the damage; the other is there for its "
                 "defences, debuffs, boosts or pets.")
    solo = [f"{T(c)} has {_and(D['solo'][c])}" for c in D["ids"] if D["solo"][c]]
    if solo:
        s.append(f"Outside the overlap, {_and(solo)} to itself; a build there takes only support from the other tree.")
    P["lanes"] = " ".join(s)

    s = [] if single else ["Most builds press one **main attack** (used constantly) plus a handful of **cooldowns**; "
                           "modifiers upgrade a skill without taking a button."]
    for h in D["hotbar"][:1]:
        own = defaultdict(list)
        for e in h["main"]: own[T(e["t"])].append(e["n"] + (f" with {e['cdOnly']}" if e.get("cdOnly") else ""))
        if own:
            s.append(f"For {h['lane']}, the main-attack choices are " + "; ".join(f"{_and(v)} from {k}" for k, v in own.items()) + ".")
        else:
            s.append(f"{'The tree has no' if single else 'Neither tree has a'} {h['lane']} spam attack, so the weapon's own attack or a weapon pool skill carries it.")
    gate = defaultdict(list)                # (skill, modifier) -> lanes it opens
    for h in D["hotbar"]:
        for e in h["main"] + h["cd"]:
            if e.get("only") and h["lane"] not in gate[(e["n"], e["only"])]: gate[(e["n"], e["only"])].append(h["lane"])
    if gate:
        s.append(" ".join(f"{n} only deals {_and(ls)} with its {m} modifier." for (n, m), ls in list(gate.items())[:3]))
    dbs = next((g["items"] for g in D["buttons"] if g["kind"] == "Debuff buttons"), [])
    rr_b = [x["n"] for x in dbs if x["what"].startswith("RR")]
    if rr_b and not single:
        s.append(f"Of the support buttons, the ones that lower resistance ({_and(rr_b[:4])}) are usually worth a slot "
                 "in any build, because every point of resistance removed adds to all of that type's damage.")
    linger = uniq(e["n"] for h in D["hotbar"] for e in h["cd"] if e.get("lasts") and e["cd"] <= MAIN_CD)
    if linger:
        s.append(f"{_and(linger[:3])} {'has' if len(linger) == 1 else 'have'} a short cooldown but {'leaves' if len(linger) == 1 else 'leave'} "
                 f"an effect that keeps working for several seconds, so {'it is' if len(linger) == 1 else 'they are'} cast and left, not pressed constantly.")
    P["hotbar"] = " ".join(s)

    s = []
    tog = [x["n"] for x in D["always"] if x["kind"] == "toggle" and not x["excl"]]
    procs = [x["n"] for x in D["always"] if x["kind"] == "proc"]
    if not single:
        s.append("These skills work without a button, so they are where spare points go once the hotbar is set.")
        if tog: s.append(f"Toggled auras ({_and(tog[:4])}) stay on permanently once switched on.")
        if procs: s.append(f"Procs such as {_and(procs[:3])} fire by themselves on hits, crits or low health.")
    ex = [x for x in D["always"] if x["excl"]]
    if ex:
        fit = [x["n"] for x in ex if set(x["boosts"]) & set(D["strong"])]
        s.append(f"Only one **Exclusive** skill can run: {_and([x['n'] for x in ex])}."
                 + (f" {_and(fit)} boost{'s' if len(fit) == 1 else ''} {'a main' if single else 'a shared'} lane, so {'it is' if len(fit) == 1 else 'they are'} the natural pick{'s' if len(fit) > 1 else ''}{'' if single else ' for a two-tree build'}." if fit else ""))
    P["always"] = " ".join(s)
    if D["weapon"]:
        P["weapon"] = ("These fire by themselves from the default weapon attack and the skills that use it, each by its own "
                       "chance: no button, but they only work while you attack with your weapon, so a caster gets nothing from them.")

    rows = D["debuffs"]
    rr = [r for r in rows if r["what"].endswith("resistance")]
    cc = uniq(r["what"] for r in rows if r["what"] in ("stun", "freeze", "knockdown", "confuse", "fear", "trap", "sleep", "petrify"))
    soft = uniq(r["what"] for r in rows if r["what"].startswith(("-% enemy damage", "-enemy Offensive", "-enemy attack", "fumble", "projectile")))
    s = []
    if rr and single:
        s.append(f"{A} lowers {_and(uniq(r['what'].replace(' resistance', '') for r in rr))} resistance.")
    elif rr:
        types = uniq(r["what"].replace(" resistance", "") for r in rr)
        s.append(f"Resistance reduction (**RR**) raises every hit and tick of its type, which makes it one of the "
                 f"strongest damage tools; {'this mastery' if single else 'this pair'} can lower {_and(types)} resistance.")
    else:
        s.append(f"{'The tree lowers no' if single else 'Neither tree lowers'} enemy resistances; get RR from gear and devotions.")
    if soft and not single: s.append(f"Defensive debuffs ({_and(soft)}) make the enemy hit you less often or for less.")
    if cc: s.append(f"Crowd control: {_and(cc)}." if single else
                    f"Crowd control on offer: {_and(cc)}. Bosses resist most of it, so treat it as a bonus against packs.")
    if D["rrBoth"]: s.append(f"Both trees lower {_and(D['rrBoth'])}; whether two reductions of one kind add up is not yet traced in the game code.")
    P["debuffs"] = " ".join(s)

    if D["conv"]:
        feeds = uniq(x["n"] for x in D["conv"] if "feeds" in x["eff"])
        drains = uniq(x["n"] for x in D["conv"] if "drains" in x["eff"])
        whole = uniq(x["n"] for x in D["conv"] if x["scope"] == "whole build")
        s = [] if single else ["A **conversion** turns one damage type into another, so it decides which type a build stacks."]
        if whole: s.append(f"{_and(whole)} convert{'s' if len(whole) == 1 else ''} the whole build; the rest change only one skill.")
        if feeds: s.append(f"{_and(feeds)} push{'es' if len(feeds) == 1 else ''} damage into {'a main' if single else 'a shared'} lane.")
        if drains: s.append(f"{_and(drains)} pull{'s' if len(drains) == 1 else ''} damage out of {'a main' if single else 'a shared'} lane: take {'it' if len(drains) == 1 else 'them'} only if the build is moving to the new type.")
        P["conv"] = " ".join(s)

    if D["petRows"]:
        pets = [x["n"] for x in D["petRows"]]
        if D["pets"] == "both":
            P["pets"] = (f"Both trees summon ({len(pets)} summons). A pet build puts its points into the summons and "
                         "anything that buffs them, and lets the pets do the damage; "
                         + (f"pets of both trees share {_and(D['petShared'])}." if D["petShared"] else "the two trees' pets deal different types."))
        elif single:
            P["pets"] = f"{A} summons {_and(pets[:4])}."
        else:
            P["pets"] = (f"Only {T(D['pets'])} summons ({_and(pets[:4])}). In a non-pet build these still work as "
                         "distractions and extra debuffs; a full pet build leans on this tree.")

    def wtext(k):                            # "melee 2h + shield" = a two-hander OR a shield
        opts = [o.strip() for o in k.replace("+", "/").split("/")]
        if {"melee 1h", "melee 2h"} <= set(opts):
            opts = ["melee"] + [o for o in opts if not o.startswith("melee")]
        nm = {"melee": "any melee weapon", "melee 1h": "a one-handed melee weapon", "melee 2h": "a two-handed melee weapon",
              "ranged 1h": "a pistol", "ranged 2h": "a rifle or crossbow", "shield": "a shield", "off-hand": "a caster off-hand"}
        return " or ".join(nm.get(o, o) for o in opts)
    s = []
    for x in D["weapons"]:
        if x["needs"]:
            s.append(f"In {T(x['t'])}, " + "; ".join(f"{_and(n['skills'][:3])} need{'s' if len(n['skills']) == 1 else ''} {wtext(n['k'])}" for n in x["needs"]) + ".")
        else:
            s.append(f"{T(x['t'])} works with any weapon.")
    keys = {n["k"] for x in D["weapons"] for n in x["needs"]}
    if any(k in ("off-hand", "shield") for k in keys) and any("2h" in k and "1h" not in k and "shield" not in k for k in keys):
        s.append("A shield or caster off-hand needs a one-handed weapon, so skills locked to two-handers and skills "
                 "locked to an off-hand will not work in the same loadout: decide which side the build stands on.")
    if "shield" in keys and "off-hand" in keys:
        s.append("A shield and a caster off-hand use the same slot, so the shield skills and the off-hand skills "
                 "exclude each other.")
    if (D["gear"].get("components") or D["gear"].get("augments")) and not single:
        s.append("Every item but a relic also takes one component and one augment; the lists below put the ones that "
                 "add to these lanes first, then defensive ones for the armour that has none, with the item kinds each fits.")
    if D["gear"].get("dual"): s.append("Items that add skill ranks to both masteries are the natural centrepieces.")
    if D["gear"].get("plus") and not single: s.append(f"Items that add ranks to {A} skills (such as {_and(D['gear']['plus'][:3])}) let the tree go past its normal caps.")
    P["gear"] = " ".join(s)

    X, s = D["attrs"], []
    if X["main"]:
        mine = X["cun"] if X["main"] == "Cunning" else X["spi"]
        other, rest = ("Spirit", X["spi"]) if X["main"] == "Cunning" else ("Cunning", X["cun"])
        s.append(f"Spend attribute points on what your gear asks for first, then put the rest into {X['main']}, "
                 f"which boosts {_and(mine)} damage.")
        if rest:
            s.append(f"{_and(rest)} scale{'s' if len(rest) == 1 else ''} with {other} instead, so a build that leans on "
                     f"{'it' if len(rest) == 1 else 'them'} puts the rest there.")
    else:
        s.append("Spend attribute points on what your gear asks for first, then the rest into the attribute that "
                 "boosts your main damage type: Cunning for Physical, Pierce and Bleeding, Spirit for every other type.")
    word = {"phy": "Physique", "cun": "Cunning", "spi": "Spirit"}
    if X["need"]:
        s.append(("The heaviest ask for " if single else "The table lists options, not a full set; the heaviest ask for ")
                 + _and([f"{'about ' if v['approx'] else ''}{v['v']} {word[k]} ({v['n']}, {v['pts']} points)"
                         for k, v in X["need"].items()])
                 + (f"; a level-{X['points'] + 1} character has {X['points']} points." if single else
                    f". Each point adds {ATTR_STEP} to one attribute, which starts at {ATTR_BASE}; a level "
                    f"{X['points'] + 1} character has {X['points']} points."))
        over = [v["n"] for v in X["need"].values() if v["pts"] > X["points"]]
        if over:
            s.append(f"{_and(over)} need{'s' if len(over) == 1 else ''} more than points alone can buy.")
    if not single:
        s.append("Physique adds no damage, only health and Defensive Ability, so past requirements it is a defensive choice.")
    P["attrs"] = " ".join(s)

    if D["devotions"]:
        d0 = D["devotions"][0]
        rrd = [d["n"] for d in D["devotions"] if any(w.endswith(" RR") for w in d["why"])]
        P["devotions"] = ((f"{_and(rrd[:3])} add{'s' if len(rrd) == 1 else ''} resistance reduction for these lanes."
                           if rrd else "") if single else
                          f"These constellations back this {'mastery' if single else 'pair'}'s damage types. "
                          + (f"{_and(rrd[:3])} add{'s' if len(rrd) == 1 else ''} resistance reduction, usually worth more than one that only adds damage. " if rrd else "")
                          + f"Check the affinity each needs (the cost to unlock it, e.g. {d0['n']}: {d0['needs'] or 'none'}) against the path you can afford.")
    return P

# ---------------------------------------------------------------- authored theorycraft (DAT-5)
# tools/dossier_notes.json, keyed by combo key ("0105"): {overview: [para], routes: [{name, lane, core, text}],
# watch: [line]}. Every **bold** name and every core skill must be a skill of the pair, a devotion or a gear
# item the dossier names; check_notes() lists anything else (--strict fails on it).
NOTES_PATH = os.path.join(HERE, "dossier_notes.json")
NOTES = jload(NOTES_PATH) if os.path.exists(NOTES_PATH) else {}

def check_notes(D):
    known = {s["name"] for c in D["ids"] for s in mastery_skills(c).values()}
    known |= {d["n"] for d in D["devotions"]} | set(DEVOTION_NAMES) | {x for x in (D["A"], D["B"], D["name"]) if x}
    known |= set(D["gear"].get("plus", []))
    G = D["gear"]
    for k in ("dual", "rr"):
        for x in G.get(k, []): known |= set(x["items"])
    for k in ("into", "between", "out"):
        known |= {re.sub(r" \(.*", "", x) for x in G.get(k, [])}
    tc, bad = D.get("tc") or {}, []
    texts = tc.get("overview", []) + tc.get("watch", []) + [r.get("text", "") for r in tc.get("routes", [])]
    for t in texts:
        bad += [n for n in re.findall(r"\*\*(.+?)\*\*", t) if n not in known]
    for r in tc.get("routes", []):
        bad += [n for n in r.get("core", []) if n not in known]
    return sorted(set(bad))

DEVOTION_NAMES = [d["name"] for e in ME["edges"] for d in e.get("devotions", [])] + [d["name"] for d in ME["devotions"].values()]

def pair_links(a, b):
    """DAT-4 on the DAT-3 links: the cross-mastery links between two trees (data.js skilltree.links, the app's Synergy
    data), as [(channel, [(from name, from class, [to names])])], channels by link count."""
    LK = DATA["skilltree"]["links"]
    cls_of = lambda i: re.search(r"playerclass(\d\d)/", LK["nodes"][i]).group(1)
    name = {n["skill"]: n["name"] for c in TREE.values() for n in c["nodes"]}
    by = defaultdict(lambda: defaultdict(list))
    for f, t, c in LK["links"]:
        if {cls_of(f), cls_of(t)} == {a, b}:
            tn = name[LK["nodes"][t]]
            if tn not in by[c][f]: by[c][f].append(tn)
    order = sorted(by, key=lambda c: (-sum(len(v) for v in by[c].values()), LK["ch"][c]["name"]))
    return [(LK["ch"][c]["name"], [(name[LK["nodes"][f]], cls_of(f), ts) for f, ts in by[c].items()]) for c in order]


# ---------------------------------------------------------------- markdown view of the same data
def to_md(D):
    T = lambda c: D["A"] if c == D["a"] else D["B"]
    L = []
    w = L.append
    dl = dealt_text
    def secs(v):
        return f"{v:g}s" if v else "none"
    single = D["b"] is None
    w(f"# {D['name']} - mastery reference\n" if single else f"# {D['name']} - {D['A']} + {D['B']}\n")
    w(f"*{'Mastery reference (DAT-22)' if single else 'Combo dossier (DAT-4)'}, generated by `tools/combo_dossiers.py` from the game records. Values are at the "
      "skill's top manual rank. Each skill's record is in the app's source list (`dossiers.js` records).*\n")
    w("## In short\n")
    if single:
        if D["strong"]: w(f"- **Main damage lanes, strongest first:** {', '.join(D['strong'])}.")
        if D["thin"]: w(f"- **Minor lanes** (a skill or a boost, not a build): {', '.join(D['thin'])}.")
    else:
        PL = pair_links(D["a"], D["b"])
        w(f"- **Joined by:** {', '.join(ch for ch, _ in PL[:6])}." if PL else
          "- **Not linked:** no skill of one tree feeds a skill of the other.")
    for c in D["ids"]:
        if D["solo"][c]: w(f"- **{T(c)} alone** also brings: {', '.join(D['solo'][c])}.")
    if D["exclusive"]:
        w(f"- **Exclusive skills on offer:** {', '.join(x['n'] + ' (' + T(x['t']) + ')' for x in D['exclusive'])}. "
          "The game allows one: *\"Only one Exclusive Skill can be active at any one time.\"*")
    if D["pets"] == "both": w("- **Both trees summon pets** - a pet build is possible (see Pets).")
    elif D["pets"]: w("- **The tree summons pets** - a pet build is possible (see Pets)." if single else f"- **Pets come from {T(D['pets'])} only.**")
    tc = D.get("tc")
    if tc:
        w("\n## Strategy\n")
        for p in tc.get("overview", []): w(p + "\n")
        for r, R in zip(tc.get("routes", []), D["plans"]):
            w(f"**{r['name']}** ({r['lane']}; core: {', '.join(r['core'])}). {r['text']}\n")
            w(f"> {R['text']}\n")
        if tc.get("watch"):
            w("**Watch out for**\n")
            for x in tc["watch"]: w(f"- {x}")
    P = D["lead"]
    lead = lambda k: w(f"*{P[k]}*\n") if P.get(k) else None
    w("\n## 1. Damage lanes the tree feeds\n" if single else "\n## 1. How the trees connect\n")
    if single: lead("lanes")
    for ch, rows in ([] if single else PL):
        w(f"**{ch}**\n")
        for f, c, ts in rows: w(f"- {f} *({T(c)})* -> {', '.join(ts)}")
        w("")
    if D["lanes"] and single:
        w(f"| Lane | Weight | Deals | Boosts | RR |")
        w("|---|---|---|---|---|")
        for r in D["lanes"]:
            w(f"| **{r['lane']}** | {r['w'][0]:g} | {', '.join(map(dl, r['deal'][0])) or '-'} | "
              f"{', '.join(n + (f' ({r["boostOnly"][n]})' if n in r['boostOnly'] else '') for n in r['boost']) or '-'} | {', '.join(r['rr']) or '-'} |")
    w("\n## 2. The hotbar - the few buttons you press\n")
    lead("hotbar")
    def fl(e):
        mods = f" + {', '.join(e['mods'])}" if e["mods"] else ""
        cd = (f", cooldown {secs(e['cd'])}" if e["cd"] else "") + (f", lasts {e['lasts']:g}s" if e.get("lasts") else "")
        on, off = [x for x in (e.get("only"), e.get("cdOnly")) if x], e.get("without", []) + e.get("cdWithout", [])
        only = (f" - only with {' and '.join(on)}" if on else "") + (f" - not with {' or '.join(off)}" if off else "")
        return f"{e['n']}{mods} *({T(e['t'])}{cd})*{only}"
    for h in D["hotbar"]:
        w(f"**{h['lane']} lane**\n")
        w(f"- Main attack: {'; '.join(map(fl, h['main'])) or ('none in the tree' if single else 'none in either tree') + ' - it comes from a weapon or a WPS'}")
        if h["cd"]: w(f"- Cooldown hitters: {'; '.join(map(fl, h['cd']))}")
        w("")
    for g in D["buttons"]:
        w(f"**{g['kind']}** (fit any lane)\n")
        for x in g["items"]:
            w(f"- {x['n']} *({T(x['t'])}, cooldown {secs(x['cd'])})*" + (f" - {x['what']}" if x["what"] else ""))
        w("")
    if D["weapon"]:
        w("**Weapon pool skills** - fire from the default weapon attack\n")
        lead("weapon")
        for x in D["weapon"]:
            w(f"- {x['n']} *({T(x['t'])})*" + "".join(f" - {k} {', '.join(x[k])}" for k in ("deals", "boosts") if x[k])
              + (f" - {x['eff']}" if x["eff"] else ""))
        w("")
    w("## 3. Always-on layer - no button needed\n")
    lead("always")
    w("| Skill | Tree | Kind | Deals | Boosts | RR / debuffs |")
    w("|---|---|---|---|---|---|")
    for x in D["always"]:
        w(f"| {x['n']}{' (on ' + x['on'] + ')' if x['on'] else ''} | {T(x['t'])} | {x['kind']}"
          f"{' - **exclusive**' if x['excl'] else ''} | {', '.join(x['deals']) or '-'} | {', '.join(x['boosts']) or '-'} | {x['eff'] or '-'} |")
    w("\n## 4. Debuffs on the enemy\n")
    lead("debuffs")
    if D["debuffs"]:
        w("| Debuff | Top rank | Source | Tree | How |")
        w("|---|---|---|---|---|")
        for r in D["debuffs"]:
            w(f"| {r['what']} | {r['val']} | {r['n']}{' (via ' + r['via'] + ')' if r['via'] else ''} | {T(r['t'])} | {r['how']} |")
        if D["rrBoth"]:
            w(f"\nBoth trees lower: {', '.join(D['rrBoth'])}. (How same-type reductions stack is not yet traced in the "
              "game code; until it is, treat two sources of one type as possibly overlapping.)")
    w("\n## 5. Conversions - what reshapes the lanes\n")
    lead("conv")
    for x in D["conv"]:
        w(f"- **{x['n']}** ({T(x['t'])}): {x['pct']:g}% {x['from']} to {x['to']}, {x['scope']} - {x['eff']}")
    if not D["conv"]: w("No conversions in the tree." if single else "No conversions in either tree.")
    if D["petRows"]:
        w("\n## 6. Pets\n")
        lead("pets")
        w("| Summon | Tree | Pet damage | Pet RR / debuffs | Pet modifiers |")
        w("|---|---|---|---|---|")
        for x in D["petRows"]:
            w(f"| {x['n']} | {T(x['t'])} | {', '.join(x['lanes']) or '-'} | {x['eff'] or '-'} | {', '.join(x['mods']) or '-'} |")
        if D["petShared"] is not None:
            w(f"\nShared pet lanes: {', '.join(D['petShared']) or 'none'}.")
    w("\n## 7. Weapons and gear\n")
    lead("gear")
    w("**Weapon needs** (skills that only work with certain weapons; everything else works with any):\n")
    for x in D["weapons"]:
        for n in x["needs"]: w(f"- {T(x['t'])}: {n['k']} - {', '.join(n['skills'])}")
        if not x["needs"]: w(f"- {T(x['t'])}: no weapon-locked skills")
    G = D["gear"]
    if G:
        w("\n**Stats to chase**\n")
        for x in G["chase"]:
            parts = [f"+% {x['hit']} damage" + (" (+% Elemental counts too)" if x.get("elem") else "")] if x.get("hit") else []
            if x["dot"]: parts.append(f"+% {x['dot']} damage and duration ({x['dot']} sources: {', '.join(x['src'])})")
            w(f"- {x['lane']}: " + (", ".join(parts) or f"+% {x['lane']} damage"))
        if single:
            w(f"\n**Signature gear** (+skills to {D['A']}, examples): {', '.join(G['plus']) or 'none'}\n")
        else:
            w(f"\n**Signature gear** (+skills to both {D['A']} and {D['B']}): "
              f"{'; '.join(d['slot'] + ': ' + ', '.join(d['items']) for d in G['dual']) or 'none'}\n")
        if G["rr"]:
            w("**Resistance reduction on gear for these lanes:**\n")
            for x in G["rr"]: w(f"- {x['type']}: {', '.join(x['items'])}")
            w("")
        sh = "main" if single else "shared"
        for k, lbl in (("into", f"Gear conversions into a {sh} lane"),
                       ("between", f"Gear conversions between two {sh} lanes (concentrate damage in one)"),
                       ("out", f"Gear conversions that pull damage out of a {sh} lane (avoid, or build around)")):
            if G[k]: w(f"**{lbl}:** {'; '.join(G[k])}\n")
        for k, lbl in (("components", "Components"), ("augments", "Augments")):
            if G.get(k):
                w(f"**{lbl}** (one of each per item):\n")
                for x in G[k]: w(f"- {x['n']} ({x['fits']}): {', '.join(x['why'])}")
                w("")
    w("## 8. Attributes\n")
    lead("attrs")
    X = D["attrs"]
    if X["items"]:
        w("**What the signature gear asks for** (Game.dll's requirement formulas; jewelry within about 3 points):\n")
        w("| Item | Slot | Physique | Cunning | Spirit |")
        w("|---|---|---|---|---|")
        for x in X["items"]:
            v = lambda k: (("~" if x["approx"] else "") + str(x[k])) if x[k] else "-"
            w(f"| {x['n']} | {x['slot']} | {v('phy')} | {v('cun')} | {v('spi')} |")
        w("")
    if D["devotions"]:
        w("## 9. Devotions that back the lanes\n")
        lead("devotions")
        for d in D["devotions"]:
            w(f"- **{d['n']}** (needs {d['needs'] or 'nothing'}): {', '.join(d['why'])}")
        w("")
    X = D.get("ref")
    if X:   # DAT-22: mastery reference
        w("## Abilities by role\n")
        for role, head in REF_ROLES:
            xs = [x for x in X["roles"] if x["role"] == role]
            if not xs: continue
            w(f"**{head}**\n")
            for x in xs: w(f"- {ref_line(x)}")
            w("")
        if X["straddle"]:
            w("## Abilities across lanes\n")
            for x in X["straddle"]:
                w(f"- **{x['n']}**" + (f": deals {deals_text(x)}" if len(x["deals"]) > 1 else "")
                  + (f"{';' if len(x['deals']) > 1 else ':'} boosts {', '.join(x['boosts'])}" if len(x["boosts"]) > 1 else ""))
            w("")
        w("## Mastery bar\n")
        w(f"*{X['barLead']}*\n")
        w("| Bar level | Points | Physique | Cunning | Spirit | Health | Unlocks (full-rank points) |")
        w("|---|---|---|---|---|---|---|")
        for p in X["path"]:
            b = p["bar"]
            w(f"| {p['lvl']} | +{p['steps']} | {b['phy']} | {b['cun']} | {b['spi']} | {b['life']} | "
              f"{', '.join(p['skills']) or '-'} ({p['pts']}) |")
        w("\n## Pairings\n")
        if X["pairLead"]: w(f"*{X['pairLead']}*\n")
        for p in X["pairs"]:
            w(f"### {p['name']} (with {p['B']})\n")
            w(f"{pair_attr_text(D, p)}\n")
            for l in p["lanes"]:
                w(f"- {'**' + l['lane'] + '**' if l['strong'] else l['lane'] + ' (thin)'}: {D['A']} {', '.join(l['mine']) or '-'}; "
                  f"{p['B']} {', '.join(l['theirs']) or '-'}")
            if not p["lanes"]: w("- No shared lane: the pair works through debuffs, conversions or pets.")
            w("")
    guides = [(r, R["guide"]) for r, R in zip((tc or {}).get("routes", []), D["plans"]) if R.get("guide")]
    if guides:   # DAT-13: each route walked through every section
        w("## Build guides\n")
        for r, G in guides:
            g = G["glance"]
            w(f"### {r['name']}\n")
            w(f"*Lanes {', '.join(g['lanes'])}; weapon: {g['weapon']}; Exclusive: {g['excl'] or 'none'}; "
              f"attribute: {g['attr'] or 'none (pets)'}; skill points {g['pts']}"
              + (f"; split {g['split']}" if g.get("split") else "") + ".*\n")
            nm = lambda x: " · ".join([x["n"]] + x.get("m", []))
            for sc in G["secs"]:
                w(f"**{sc['t']}.** {sc['say']}\n")
                for k, lbl in (("take", "In the build"), ("add", "Add"), ("skip", "Avoid")):
                    lbl = sc.get("labels", {}).get(k, lbl)
                    if not sc[k]: continue
                    if any(x.get("r") for x in sc[k]):         # DAT-20: one line per pick with its rationale
                        w(f"- {lbl}:")
                        for x in sc[k]:
                            w(f"  - {nm(x)} ({x['why']})" + (f": {x['r']}" if x.get("r") else ""))
                    else:
                        w(f"- {lbl}: " + "; ".join(f"{nm(x)} ({x['why']})" for x in sc[k]))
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
    ap.add_argument("--strict", action="store_true", help="fail on a theorycraft name not in the game data")
    a = ap.parse_args()
    if a.dump:
        dump(a.dump); sys.exit()
    os.makedirs(OUT, exist_ok=True)
    allD, unknown = {}, []
    # 45 combination classes, then the 9 single masteries (DAT-6, written as mastery_<name>.md)
    jobs = [(x, y) for x, y in itertools.combinations(MASTERY_IDS, 2)] + [(x,) for x in MASTERY_IDS]
    for ids in jobs:
        nm = combo_name(*ids) if len(ids) == 2 else mname(ids[0])
        if a.only and nm.lower() != a.only.lower():
            continue
        D = build(*ids)
        allD[D["key"]] = D
        bad = check_notes(D)
        if bad:
            unknown.append(f"{D['name']}: {', '.join(bad)}")
    combos = {k: D for k, D in allD.items() if D["b"]}
    for D in [D for D in allD.values() if not D["b"]]:      # DAT-22: the reference reads its nine pairings
        for c in MASTERY_IDS:
            k = "".join(sorted((D["a"], c)))
            if c != D["a"] and k not in combos: combos[k] = build(*sorted((D["a"], c)))
        D["ref"] = mastery_reference(D, combos)
    for D in allD.values():
        fn = slug(D["name"]) if D["b"] else "mastery_" + slug(D["name"])
        with open(os.path.join(OUT, fn + ".md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(to_md(D))
    if not a.only:   # the app's copy: every combo and single mastery plus the per-mastery source list
        js = json.dumps({"combos": {k: D for k, D in allD.items() if D["b"]},
                         "single": {k: D for k, D in allD.items() if not D["b"]}, "records": records()},
                        separators=(",", ":"), ensure_ascii=False)
        with open(os.path.join(APP, "dossiers.js"), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"window.GD_DOSSIERS = {js};\n")
    print(f"wrote {len(allD)} dossier(s) to {OUT}" + ("" if a.only else " and dossiers.js")
          + f"; theorycraft for {sum(1 for D in allD.values() if D['tc'])}")
    for u in unknown:
        print("  theorycraft names not in the game data -", u)
    if unknown and a.strict:
        sys.exit(1)
