#!/usr/bin/env python
"""unit_packets.py - facts packet per mastery unit (DAT-51, DAT-52, PLAN C7b).

A unit is a chain (a base skill with its modifiers / transmuters) or a standalone node. Its packet is what a unit
write-up may use: per node its optionality (core / optional / either-or), point and mastery-level cost, the game's
own tooltip lines at rank 1, soft cap and hard cap, and its lane delta against the base (adds a lane, converts one,
crosses the main / cooldown line, boosts only, resistance reduction, debuffs). Every value cites record:field.
Packets are internal (D-027 (5)) and land in docs/units/<mastery>/ (private, git-ignored) as JSON plus a markdown
view for review; the JSON carries a hash so stale write-ups can be listed (DAT-47).

  python tools/unit_packets.py Inquisitor                     # every unit of a mastery
  python tools/unit_packets.py Inquisitor --unit "Word of Pain"
"""
import argparse, hashlib, itertools, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import combo_dossiers as cd   # one skill model, shared with the dossiers (G-consolidate)

OUT = os.path.join(cd.APP, "docs", "units")
NODES = {n["skill"]: n for c in cd.TREE.values() for n in c["nodes"] if n.get("skill")}
GRAPH = cd.jload(os.path.join(cd.EXT, "data", "graph_input.json"))

# How a base's delivery works, decoded in Game.dll (PROCEDURAL_MAP §12): keyed by (base Class, its buff record Class).
# status: closed = read in code, open = not settled. The brief serves every open item (context for the agent) and a
# closed one only when serve=True (needed to write the unit); the rest stay in the packet .md (user 2026-12-21).
MECHANICS = {
    ("Skill_AttackBuffRadius", "SkillBuff_Debuf"): [
        dict(fact="Cast at a point: every enemy in a circle centred on the target point gets the debuff",
             cite="Skill_AttackBuffRadius::ActivateNow @0x103da1e0", status="closed", serve=True),
        dict(fact="While the debuff lasts it deals its damage as a full hit once per second, the first at once: each "
                  "hit can crit and takes the caster's +% and conversions; it is not a Burn / Frostburn-type damage over time",
             cite="SkillBuff_Debuf::Update @0x10436ca0; Skill::CollectCombatParameters @0x103c6e10",
             status="closed", serve=True, dealsOnly=True),
        dict(fact="skillActiveDuration is the debuff's lifetime", cite="Skill_AttackBuff::TargetResult field +0x20; "
             "SkillBuff::Update funcs_0013.c:7538", status="closed", serve=False),
        dict(fact="A modifier's skill values add to the base's: its duration lengthens the debuff, its radius widens "
                  "the circle", cite="Skill::GetSkillModifierData @0x103c7b60 + FUN_104527c0 (field add); PROCEDURAL_MAP §12",
             status="closed", serve=False),
        dict(fact="No cooldown; a recast refreshes the debuff, never stacks it",
             cite="CreateUpdateSkillBuff @0x1045d250", status="closed", serve=True),
        dict(fact="Modifiers are copied into the debuff: their resistance and character fields land on the enemy and "
                  "lower its own resistance", cite="SkillBuff_Debuf::CollectPassiveCharAttributes; "
             "SkillBuff::CollectPassiveDefenseAttributes", status="closed", serve=False),
    ],
    # Bloody Pox (PROCEDURAL_MAP §22): a SkillBuff_Debuf with a spread step on top
    ("Skill_AttackBuff", "SkillBuff_Contageous"): [
        dict(fact="Cast on one enemy: the debuff deals its damage as a full hit once per second, the first at once "
                  "(crits, the caster's +% and conversions), not a Burn / Frostburn-type damage over time",
             cite="SkillBuff_Contageous::Update @0x10436320 calls SkillBuff_Debuf::Update @0x10436ca0",
             status="closed", serve=True),
        dict(fact="Contagious: every 0.7 s, and when its host dies, the debuff spreads to up to 3 more enemies within "
                  "4 m",
             cite="SkillBuff_Contageous::Update @0x10436320 (GetContagionInterval / Radius / Limit; host-death "
                  "check); pox1_buff.dbr contagionInterval 0.7, contagionLimit 3, contagionRadius 4",
             status="closed", serve=True),
        dict(fact="Spreading stops after contagionMaxSpread (30) passes", cite="SkillBuff_Contageous +0x444 counter "
             "decremented per spread, read by GetContagionMaxSpread @0x10451210", status="open", serve=False),
        dict(fact="No cooldown; a recast refreshes the debuff, never stacks it",
             cite="CreateUpdateSkillBuff @0x1045d250", status="closed", serve=True),
    ],
}

_GEAR_CONV = None
def gear_conversions():
    """(from, to) -> number of gear records (items, relics, sets, affixes, components, augments) carrying that
    conversion; gear conversions apply to every skill (DAT-29). Item-granted skill modifiers are left out (one skill)."""
    global _GEAR_CONV
    if _GEAR_CONV is None:
        _GEAR_CONV = {}
        def walk(o, seen):
            if isinstance(o, dict):
                for sfx in ("", "2"):
                    a, b = o.get("conversionInType" + sfx), o.get("conversionOutType" + sfx)
                    if isinstance(a, str) and isinstance(b, str):
                        seen.add((cd.CONV_NAME.get(a, a), cd.CONV_NAME.get(b, b)))
                for v in o.values(): walk(v, seen)
            elif isinstance(o, list):
                for v in o: walk(v, seen)
        for f in ("items", "relics", "sets", "affixes", "components", "augments"):
            for r in cd.jload(os.path.join(cd.EXT, "data", "tables", f + ".json")).values():
                seen = set(); walk(r, seen)
                for k in seen: _GEAR_CONV[k] = _GEAR_CONV.get(k, 0) + 1
    return _GEAR_CONV

# Per-node delivery facts (PROCEDURAL_MAP §13), keyed by record path (several share a Class but act differently).
_M = lambda fact, cite, status="closed", serve=True: dict(fact=fact, cite=cite, status=status, serve=serve)
MECH_BY_PATH = {
    "records/skills/playerclass07/lightningnet1.dbr": [
        _M("Placed on the clicked enemy: every foe within the radius around it (it included) takes a full hit at once "
           "and each second for 8 s; the -Defensive Ability lands on that enemy only",
           "SkillBuff_DebufRadius::Update @0x103cdbb0"),
        _M("A recast on the same enemy refreshes it; each enemy can carry its own box, so several run at once",
           "CreateUpdateSkillBuff @0x1045d250", "open")],
    "records/skills/playerclass07/lightningnet2.dbr": [
        _M("A 1 m beam from you to the boxed enemy hits every enemy on it every 0.26 s at base cast speed (faster with "
           "more) for 8 s; "
           "breaks past 18 m; at most 5 at once", "SkillSecondary_Tether funcs_0012.c:25307-26309")],
    "records/skills/playerclass07/purifyingflame1.dbr": [
        _M("Channelled cone in front of you, 2.2 m wide at the hand to 4.5 m at 9.1 m; hits everything in it every "
           "0.24 s at base cast speed (faster with more), draining energy per hit",
           "Skill_AttackSpellCone funcs_0012.c:47271-48283; timeBetweenAttacks 300 / cast speed 1.25")],
    "records/skills/playerclass07/voiceofcommand1.dbr": [
        _M("One hit to every enemy in a circle centred on you (the clicked point is not used)",
           "Skill_AttackRadius::ActivateNow @0x103e8ab0")],
    "records/skills/playerclass07/icerune.dbr": [
        _M("Placed rune, armed after 1 s, explodes once when a foe comes within 2 m, at its 30 s expiry, or when a 6th "
           "is placed (max 5); hits with your own stats", "DieIfEnemyInRange funcs_0003.c:53219; PROCEDURAL_MAP §7"),
        _M("Explosion: a ring of piercing ice spikes, 75% damage within 2 m, 95% at 2-3 m, full beyond",
           "petskill_icerune_icering.dbr projectileDamageRange*"),
        _M("A live rune never bursts on its own; it only explodes", "ChooseBestSkill @0x100f83d0", serve=False)],
    "records/skills/playerclass07/concussiverune1.dbr": [
        _M("Placed rune, armed after 1 s, explodes once when a foe comes within 2 m, at its 30 s expiry, or when a 6th "
           "is placed (max 5); hits with your own stats", "DieIfEnemyInRange funcs_0003.c:53219; PROCEDURAL_MAP §7"),
        _M("Explosion: 4 projectiles in a circle plus fragments, each bursting over 2.5 m",
           "petskill_concussiverune_nova_01.dbr"),
        _M("With Ignition taken, the rune blasts as soon as it is placed, before it arms",
           "UseInitialSkillIfSet @0x100feb90; PROCEDURAL_MAP §13"),
        _M("A live rune never bursts on its own; it only explodes", "ChooseBestSkill @0x100f83d0", serve=False)],
    "records/skills/playerclass07/arcaneseal1.dbr": [
        _M("Placed seal (max 3, 24 s), two auras over a 3.8 m circle: Barrier gives allies inside damage absorption, "
           "maximum Fire / Cold / Lightning resistance and life regeneration; Rebuke debuffs enemies inside, a full hit "
           "of its Fire damage each second (crits, your +%); hits with your own stats",
           "Skill_BuffRadiusToggled::AutoActivateNow funcs_0012.c:68590; SkillBuff_Debuf::Update @0x10436ca0; "
           "PROCEDURAL_MAP §7, §12"),
        _M("Rebuke deals +30% damage to Aetherials, Chthonics, Aether Corruption and Eldritch foes",
           "petskill_arcaneseal_offenseaura_buff.dbr:racialBonusPercentDamage / racialBonusRace"),
        _M("Rebuke hits once per second whether or not the aura's reapplication restarts its timer", "user "
           "2026-12-22; SkillBuff_Debuf::Update @0x10436ca0")],
    "records/skills/playerclass07/arcaneseal2_petmodifier.dbr": [
        _M("Modifies Barrier, the buff on you and allies standing in the seal; that buff counts like gear: its +% all "
           "and crit damage reach all your damage, Rebuke included (seal hits use your stats), its flat Pierce / "
           "Elemental reach your weapon-damage attacks, plus Fire retaliation", "SkillManager::CreateAndLoadSkill "
           "@0x1043c0a0 (a pet modifier attaches to the nearest plain skill before it: Barrier); "
           "SkillManager::GetOffensiveModifierAttributes @0x1043c810 adds every active received buff (map +0x8c, "
           "IsSkillBuffActive @0x10445440); Skill::CollectCombatParameters owner swap (PROCEDURAL_MAP §7)")],
    "records/skills/playerclass07/passive02.dbr": [
        _M("Fires on your critical hits (100%): a buff on yourself for 5 s; a crit while it runs does nothing (no "
           "refresh); the next crit after it ends fires it again, so steady crits keep it up (the 5 s cooldown matches "
           "the duration to stop mid-buff refresh, not to force a gap)", "Skill_PassiveOnHitBuffSelf::OnHitActivation "
           "@0x104183d0 (buff timer +0x404 < 1, never reads the cooldown); ReceiveActiveUpdate @0x10418590; user "
           "2026-12-22 (PROCEDURAL_MAP §15)")],
    "records/skills/playerclass07/wpattack01.dbr": [
        _M("With two pistols both guns fire on a proc as one fireball carrying both guns' damage",
           "user in-game 2026-12-21; PROCEDURAL_MAP §10.6 (1)")],
    "records/skills/playerclass07/wpattack02.dbr": [
        _M("With two pistols both guns fire on a proc: two independent projectiles",
           "user in-game 2026-12-21; PROCEDURAL_MAP §10.6 (1); combo_dossiers.DUAL_WPS_PROJ")],
    "records/skills/playerclass07/wpattack03.dbr": [
        _M("A fan of 3 projectiles (4 from rank 7) over 24-30 degrees", "wpattack03.dbr projectileLaunchNumber / "
           "projectileLaunchRotation"),
        _M("Projectile count with two pistols (both guns fire on a proc)", "not yet seen in game; counted as one "
           "volley (PROCEDURAL_MAP §10.6 (1))", "open")],
    "records/skills/playerclass07/arcaneseal1b.dbr": [
        _M("An unused seal-side record (25% projectile deflect, -5% total damage) is never levelled: the player-side "
           "transmuter carries no petSkillName, and the in-game tooltip shows neither", "petskill_arcaneseal_transmuter.dbr; "
           "PROCEDURAL_MAP §13")],
    "records/skills/playerclass01/cadence1.dbr": [
        _M("Replaces the default attack: every 3rd single weapon strike is the Cadence strike, carrying its weapon "
           "damage % and its damage; the strikes between are plain default attacks",
           "cadence1.dbr Class Skill_WeaponPool_ChargedFinale, skillChargeLevel 2; tagClass01SkillDescription01A"),
        _M("Used as the default weapon attack, so its strikes roll for weapon pool skills (Markovian's Advantage, "
           "Zolhan's Technique)", "tagClass01SkillDescription01A 'When used as your default weapon attack'; "
           "shieldhammer1b tag description (Tremor is not a default attack enhancer, so it cannot); user 2026-12-22")],
    "records/skills/playerclass01/weaponpool2.dbr": [
        _M("Melee: hits foes in its arc (angle and target count). Ranged: the shot passes through enemies instead",
           "weaponpool2.dbr skillTargetAngle / skillTargetNumber / projectilePiercingChance; same rule as Fighting Form "
           "(cadence2 tag description); user 2026-12-22")],
    "records/skills/playerclass01/cadence2.dbr": [
        _M("Melee: the Cadence strike also hits nearby foes in its arc (angle and target count). Ranged: no arc or "
           "cone; the shot passes through enemies instead, its area alternative",
           "tag description (cadence2.dbr) 'striking additional nearby targets ... With ranged weapons, Cadence has a "
           "chance to pierce through enemies'; skillTargetAngle / skillTargetNumber / projectilePiercing")],
    "records/skills/playerclass01/cadence3.dbr": [
        _M("A buff on yourself for 5 s, set off only by the Cadence strike (every 3rd); while it runs it applies to all "
           "your attacks", "cadence3.dbr Class SkillSecondary_BuffSelfDuration, buffSkillName cadence3_buff.dbr; user "
           "2026-12-22")],
    "records/skills/playerclass01/fightingspirit1.dbr": [
        _M("Fires when you take damage (chance per hit taken): a buff on yourself; counts like gear, so its +% reaches "
           "all your damage", "fightingspirit1.dbr Class Skill_PassiveOnHitBuffSelf; tag description 'Activates when "
           "taking damage'; PROCEDURAL_MAP §15")],
    "records/skills/playerclass01/counterstrike1.dbr": [
        _M("Held while energy is reserved: adds its retaliation; when you are hit it may fire a strike at every foe "
           "within 5 m around you, with its weapon damage %", "counterstrike1.dbr Class Skill_OnHitAttackRadius, "
           "characterManaLimitReserve, skillTargetRadius")],
    "records/skills/playerclass02/blackwater1.dbr": [
        _M("Burning ground: the impact is one full hit, then the ground hits every foe in it once per second until its "
           "duration (whole seconds) ends, each hit re-applying the Burn and the 3 s debuffs; overlapping grounds each "
           "hit, so direct hits add up while Burn and debuffs merge",
           "molotovN_aoe_projectile01 ProjectileAreaEffect targetInterval 1000; ProjectileAreaEffect::UpdateSelf "
           "@0x10345840 (PROCEDURAL_MAP §20)")],
    "records/skills/playerclass03/sigilofdestruction1.dbr": [
        _M("Sigil on the ground: every foe in it takes a full hit once per second while it lasts, each hit re-applying "
           "the Vitality Decay; part of the damage returns to you as health (offensiveLifeLeechMin, 30% at rank 12)",
           "fx/skillclass03/sigilofdestruction_projectilefx01 ProjectileAreaEffect targetInterval 1000; "
           "ProjectileAreaEffect::UpdateSelf @0x10345840 (PROCEDURAL_MAP §20)")],
    "records/skills/playerclass02/thermitemines1.dbr": [
        _M("Each mine's flame jet is a debuff aura: a full Fire hit once per second on every foe within its radius, plus "
           "Burn and the RR; no explosion. Mines covering the same foe give it one debuff (one hit per second, the RR "
           "once): more mines widen the area, not the damage on one foe",
           "thermitemine_skill_flare1.dbr Skill_BuffRadiusToggled + SkillBuff_Debuf (PROCEDURAL_MAP §12); "
           "CreateUpdateSkillBuff @0x1045d250 matches by buff record (§19)")],
    "records/skills/playerclass02/mortartrap1.dbr": [
        _M("A cast never fails: over the limit the oldest mortar is removed, so with a 2.5 s cooldown and 24 s life the "
           "limit is the steady count: 1 mortar at ranks 1-16, 2 at 17-23, 3 at 24-26",
           "Skill_TargetedSpawnPet::SpawnPet @0x1041f0a0; mortartrap1.dbr petLimit (PROCEDURAL_MAP §18)"),
        _M("\"The Big One\" is each mortar's timed special attack: first about 3 s after it finds an enemy, then every "
           "7 s, about 3 per 24 s life; recasting early restarts it",
           "mortartrap01..26.dbr specialAttackTimeout 3 / specialAttackDelay 7; ChooseBestSkill @0x100f83d0 "
           "(PROCEDURAL_MAP §18)"),
        _M("About 1 shell per second per mortar: a 2-frame (0.067 s) attack animation plus a fixed 0.94 s pause that "
           "attack speed does not scale; a Big One takes a shell's place",
           "controller_trapmortar.dbr min/maxSwingPause 0.94, ResetSwingTimer @0x100fce20; mortartrap01a_attack_a01.anm "
           "2 frames @ 30 fps (PROCEDURAL_MAP §18)")],
    "records/skills/playerclass02/vindictiveflame1.dbr": [
        _M("Held while energy is reserved: adds its health regeneration, total speed and Fire retaliation; when you are "
           "hit it fires a burst at every foe within its radius around you, at most once per cooldown",
           "vindictiveflame1.dbr Class Skill_OnHitAttackRadius (as Counter Strike), characterManaLimitReserve, "
           "onHitActivationChance, skillCooldownTime, skillTargetRadius")],
    "records/skills/playerclass01/willtolive1.dbr": [
        _M("How the heal splits between instant and over time (skillLifePercent with skillLifePercentBuffDuration, "
           "skillActiveDuration 10 s)", "only the generic loader FUN_10452240 reads the fields; Ghidra round needed", "open")],
    "records/skills/playerclass01/warcry1.dbr": [
        _M("One hit to every enemy in a circle centred on you", "Skill_AttackRadius::ActivateNow @0x103e8ab0"),
        _M("Takes a share of the enemy's current health (lowered by its life reduction resistance); no damage type, "
           "so +% damage and resistance reduction do not raise it", "warcry1.dbr offensivePercentCurrentLifeMin")],
    "records/skills/playerclass01/shieldhammer1b.dbr": [
        _M("Not a default attack replacer: cannot set off weapon pool skills such as Markovian's Advantage",
           "tag description (shieldhammer1b.dbr)")],
    "records/skills/playerclass01/fieldcommand1.dbr": [
        _M("Aura on you, your pets and allies within 12 m; counts like gear on whoever stands in it",
           "Skill_BuffRadiusToggled::AutoActivateNow @0x10406060 (friends in radius); Monster::JoinMe @0x102d6b90 (pet "
           "takes the owner's faction); PROCEDURAL_MAP §16, §13 (received buffs)")],
}
WEAPON_NAME = dict(cd.WEAPONS)

# Who a buff reaches (user 2026-12-22): 'party' = you, your pets and allies in its radius (Skill_BuffRadius /
# Skill_BuffRadiusToggled gather friends unless the buff record sets debufSkill; pets take the owner's faction:
# PROCEDURAL_MAP §16), 'enemies' = the same classes with debufSkill, 'self' = self buffs and passives. Pets are reached
# only by 'party'; self-only is the default and goes unsaid in prose.
RADIUS_BUFF = {"Skill_BuffRadius", "Skill_BuffRadiusToggled"}
SELF_BUFF = {"Skill_BuffSelfToggled", "Skill_BuffSelfDuration", "SkillSecondary_BuffSelfDuration", "Skill_Passive",
             "Skill_PassiveOnHitBuffSelf", "Skill_PassiveOnCritBuffSelf", "Skill_PassiveOnLifeBuffSelf",
             "Skill_BuffSelfImmobilize"}

def reach_of(path):
    for _, r in dmg_chain(path):
        if r.get("Class") in RADIUS_BUFF:
            b = r.get("buffSkillName")
            deb = cd.rec("records/skills/" + b.split("records/skills/")[-1]).get("debufSkill") if b else None
            return "enemies" if deb else "party"
    if cd.rec(path).get("Class") in SELF_BUFF: return "self"
    return None

def weapon_mech(s):
    """The node's own weapon need, from its record flags (Forcewave: shield or two-hander)."""
    w = [k for k, _ in cd.WEAPONS if k in (s.get("weap") or ())]
    if not w: return []
    fams = sorted({cd.WEAPON_FAMILY[k] for k in w if k in cd.WEAPON_FAMILY})
    txt = " or ".join(fams + (["shield"] if "Shield" in w else []) + (["caster off-hand"] if "Offhand" in w else []))
    return [_M("Needs a " + txt, s["path"].replace("records/skills/", "") + " " + " / ".join(w))]
# hits per second of a node's own delivery at the player's base cast speed (1.25, no bonus; PROCEDURAL_MAP §13): a
# debuff ticks on a fixed 1 s timer; the tether and the cone divide their timer by cast speed. A modifier without one
# rides its base's rate.
BASE_CAST = 1.25
RATE = {"records/skills/playerclass07/wordofpain1.dbr": 1.0, "records/skills/playerclass07/lightningnet1.dbr": 1.0,
        "records/skills/playerclass07/lightningnet2.dbr": round(BASE_CAST / 0.33, 2),
        "records/skills/playerclass07/purifyingflame1.dbr": round(BASE_CAST / 0.3, 2)}
# damage over time, all units (PROCEDURAL_MAP §14)
DOT_FACTS = [
    _M("A skill's damage over time never stacks with itself: a new application keeps the stronger per-tick value and "
       "refreshes the duration, so under constant reapplication it is worth its per-second value and +% duration adds "
       "nothing; damage over time from different skills stacks in full",
       "DurationDamageManager::AddDamage @0x10209c60; funcs_0006.c ~74385, 74490"),
    _M("Each source of damage over time stacks with the others: the skill, each modifier, each attached skill, each "
       "gear piece, component, devotion or buff; only the same source reapplied merges", "PROCEDURAL_MAP §14",
       serve=False)]

def cite(path, field):
    return f"{path.replace('records/skills/', '')}:{field}"

def field_rec(path, field):
    """The record of the node's chain that carries a field (Word of Pain's damage sits on its _buff record)."""
    for p, r in cd.chain(path):
        if field in r: return p
    return path

def at(v, n):
    if isinstance(v, list): return v[min(n, len(v)) - 1] if v else 0
    return v

def fmt(v, spec):
    if isinstance(v, float) and v.is_integer(): v = int(v)
    if spec.startswith("+") and isinstance(v, (int, float)) and v > 0: return f"+{v}"
    return str(v)

def line_at(ln, n):
    """A data.js tooltip line (the game's template) filled at rank n."""
    return re.sub(r"\{(\d+)\|([^}]*)\}", lambda m: fmt(at(ln["args"][int(m.group(1))], n), m.group(2)), ln["tpl"])

def tooltip(path):
    node = NODES[path]
    mx, ult = node.get("maxLevel") or 1, node.get("ultimateLevel") or node.get("maxLevel") or 1
    out = []
    for ln in node.get("lines") or []:
        f = ln["field"]
        row = dict(field=f, cite=cite(field_rec(path, f), f), max=line_at(ln, mx))
        if not ln.get("scalar"):
            row["r1"], row["ult"] = line_at(ln, 1), line_at(ln, ult)
        out.append(row)
    for ab in (node.get("pet") or {}).get("abilities") or []:     # a summon's creature skills (Barrier, Rebuke)
        src = pet_ability_path(path, ab["name"])
        for ln in ab.get("lines") or []:
            row = dict(field=ln["field"], ability=ab["name"], cite=cite(src, ln["field"]) if src else ab["name"],
                       max=line_at(ln, mx))
            if not ln.get("scalar"):
                row["r1"], row["ult"] = line_at(ln, 1), line_at(ln, ult)
            out.append(row)
    # "Bonus to All Pets" (petBonusName): what the node gives every pet you own, transmuters too (Consecrated Blade);
    # the app card's own block (build-data.mjs petBonusLines), served beside the node's lines (user 2026-12-23)
    for ln in node.get("petBonus") or []:
        row = dict(field=ln["field"], ability="Bonus to All Pets", cite=cite(cd.rec(path).get("petBonusName") or path,
                   ln["field"]), max=line_at(ln, mx))
        if not ln.get("scalar"):
            row["r1"], row["ult"] = line_at(ln, 1), line_at(ln, ult)
        out.append(row)
    return out

def pet_ability_path(path, name):
    """The record behind a summon's named creature skill (its buff record when the name sits there)."""
    for p in sorted(cd.PET_ABILITIES.get(path, [])):
        for q, r in cd.chain(p):
            if cd.TEXT.get(r.get("skillDisplayName")) == name:
                return q
    return None

def graph_effects(path):
    """The synergy graph's reading of the node (graph_input.json), for cross-checking the packet."""
    k = "skill:" + path.replace("records/skills/", "").replace(".dbr", "")
    return [f'{e["dir"]} {e["kind"]} {e["leaf"]} ({e.get("lands") or e.get("reads")})' for e in GRAPH["effects"].get(k, [])]

ELEMENTAL = {"Fire", "Cold", "Lightning"}

def identity(lanes):
    """A node's damage identity is the set it deals together, never its lanes one by one (user 2026-12-21): Fire +
    Cold is one identity; Fire + Cold + Lightning is Elemental."""
    ls = set(lanes)
    names = (["Elemental"] if ELEMENTAL <= ls else []) + sorted(ls - ELEMENTAL if ELEMENTAL <= ls else ls)
    return " + ".join(names) or None

def retal_of(path):
    """Retaliation as a lane (user 2026-12-22): ('deals', 'boosts') from the node's chain records: retaliation damage of
    its own, +% to retaliation."""
    deals = boosts = False
    for _, r in dmg_chain(path):
        for f, v in r.items():
            if not f.startswith("retaliation") or not (at(v, 1) or 0): continue
            if re.match(r"retaliation\w*Min$", f) and "Stun" not in f: deals = True
            if re.search(r"Modifier$", f) and "Mult" not in f: boosts = True
    return deals, boosts

def sided(hits, dots, weapon=False, retal=False):
    """Identity with its two sides named (user 2026-12-21): what the hits are and what the damage over time is, and what
    each side wants. +% to a hit type raises hits only, +% to a DoT the DoT only (D-014); resistance is shared per lane,
    so a DoT that stayed behind a conversion (Electrocute under Allagast's Arcane Net) still wants its lane's cut."""
    hits, dots = set(hits) - {"Elemental"} | (ELEMENTAL if "Elemental" in hits else set()), set(dots)
    # a converted Internal Trauma (Discord) is Elemental damage over time: named apart from the Elemental hits
    dn = sorted(d + " DoT" if d == "Elemental" else d for d in dots)
    # Weapon is a lane of its own (user 2026-12-22): a node with weapon damage % takes on whatever lanes the equipment
    # and other skills carry, so it is named beside the node's own types
    hn = " + ".join(x for x in (["Weapon"] if weapon else []) + [identity(hits)] + (["Retaliation"] if retal else [])
                    if x) or None
    return dict(name=" + ".join(x for x in [hn, " + ".join(dn)] if x) or None,
                hits=hn, dots=sorted(dots) or None,
                wantsBoost=sorted(hits | dots), wantsRR=sorted(cd.lanes_from(hits | dots)))

MOD_PET_SKILLS = {cd.rec(p).get("petSkillName") for p in NODES} - {None}

def dmg_chain(path):
    """Records that carry a node's damage: its own chain, plus for a summon its creatures' class skills
    (pets.json abilities; a player-scaled summon's hits are the player's own, PROCEDURAL_MAP §7) and for a pet modifier
    its petSkillName. A pet skill's level is the node's rank (Rune of Hagarrad rank 16 -> icering level 16)."""
    out = list(cd.chain(path))
    r = cd.rec(path)
    own = [ps for ps in sorted(cd.PET_ABILITIES.get(path, []))      # a modifier's pet skill counts under its own node
           if ps not in MOD_PET_SKILLS and cd.rec(ps).get("Class") != "Skill_Modifier"]
    mod = r.get("petSkillName")
    for ps in own + ([mod] if mod and not cd.pet_mod_ally_buff(mod) else []):
        out += [x for x in cd.chain(ps) if x[0] not in dict(out)]
    return out

def hit_damage(path, n):
    """Flat damage per hit by type at rank n (average of Min and Max; Elemental = a third each to F/C/L, D-014)."""
    out = {}
    for p, r in dmg_chain(path):
        for f, v in r.items():
            m = cd.RE_DMG.match(f)
            if not m or m.group(1) or m.group(3) != "Min" or not at(v, n): continue
            tok = m.group(2)
            hi = at(r.get(f"offensive{tok}Max"), n) or at(v, n)
            avg = (at(v, n) + hi) / 2
            for t in (["Fire", "Cold", "Lightning"] if tok == "Elemental" else [cd.DT[tok][0]]):
                out[t] = round(out.get(t, 0) + (avg / 3 if tok == "Elemental" else avg), 1)
    return out

def dot_damage(path, n):
    """Damage over time per application by hit type at rank n: per-second Min x its duration (the tooltip's total,
    e.g. Storm Box 122/s x 2 s = 244 Electrocute). Keyed by the hit type it belongs to (Lightning -> Electrocute)."""
    out = {}
    for p, r in dmg_chain(path):
        for f, v in r.items():
            m = cd.RE_DMG.match(f)
            if not m or not m.group(1) or m.group(3) != "Min" or not at(v, n): continue
            tok = m.group(2)
            d = at(r.get(f"offensiveSlow{tok}DurationMin"), n) or 1
            for t in (["Fire", "Cold", "Lightning"] if tok == "Elemental" else [cd.DT[tok][0]]):
                out[t] = round(out.get(t, 0) + at(v, n) * d / (3 if tok == "Elemental" else 1), 1)
    return out

def dot_per_second(path, n):
    """Damage over time per second by hit type at rank n (the record's per-second Min)."""
    out = {}
    for p, r in dmg_chain(path):
        for f, v in r.items():
            m = cd.RE_DMG.match(f)
            if not m or not m.group(1) or m.group(3) != "Min" or not at(v, n): continue
            tok = m.group(2)
            for t in (["Fire", "Cold", "Lightning"] if tok == "Elemental" else [cd.DT[tok][0]]):
                out[t] = round(out.get(t, 0) + at(v, n) / (3 if tok == "Elemental" else 1), 1)
    return out

def dot_pct(path, n, field="Modifier"):
    """+% to a DoT by hit type at rank n; field="DurationModifier" gives its +% duration instead."""
    out = {}
    for p, r in dmg_chain(path):
        for f, v in r.items():
            m = re.match(r"^offensiveSlow(\w+?)" + field + "$", f)
            if m and m.group(1) in cd.DT and at(v, n):
                for t in (ELEMENTAL if m.group(1) == "Elemental" else [cd.DT[m.group(1)][0]]):
                    out[t] = out.get(t, 0) + at(v, n)
    return out

DOT_NO_CONVERT = {"Chaos", "Aether", "Pierce"}   # a DoT converts with its hit except toward these; Bleeding never (D-024)

def dot_name(t):
    return dict(cd.DT.values()).get(t) or t

def scale(path, mx, ult):
    out = {}
    for k, n in (("r1", 1), ("soft", mx), ("hard", ult)):
        h, d = hit_damage(path, n), dot_damage(path, n)
        if h or d:
            out[k] = dict(byType=h, total=round(sum(h.values()), 1))
            if d: out[k]["dot"] = {dot_name(t): v for t, v in d.items()}
    return out

def node_facts(ms, s, base):
    node = NODES[s["path"]]
    mx, ult = node.get("maxLevel") or 1, node.get("ultimateLevel") or 1
    f = dict(name=s["name"], record=s["path"].replace("records/skills/", ""), role=s["role"], tier=s["tier"],
             masteryLevel=cd.TIER_LEVELS[s["tier"] - 1], maxRank=mx, ultimateRank=ult, points=mx,
             tooltip=tooltip(s["path"]), graph=graph_effects(s["path"]))
    dmg = scale(s["path"], mx, ult)
    if dmg: f["hitDamage"] = dmg
    # cost counts the mastery bar (user 2026-12-21: Word of Pain alone = 1 bar + 16 ranks = 17); the bar's points also
    # give attributes and health, so they are not spent on this node alone
    bl = cd.TIER_LEVELS[base["tier"] - 1]
    f["costAlone" if s is base else "costWithBase"] = (max(bl, f["masteryLevel"]) +
                                                         (NODES[base["path"]].get("maxLevel") or 1 if s is not base else 0) + mx)
    if s is base:
        f["optionality"] = "core"
    elif s["exclusive"] or s["role"] == "transmuter":
        rivals = [ms[c]["name"] for c in base["children"] if c != s["path"] and ms[c]["role"] == "transmuter"]
        f["optionality"] = "either-or" if rivals else "optional"
        if rivals: f["rivals"] = rivals
    else:
        f["optionality"] = "optional"
    if s["needs"]: f["needs"] = [ms[p]["name"] if p in ms else p for p in s["needs"]]
    rr = [dict(type=t, kind=k, value=v, cite=cite(p, rr_field(p, t))) for t, k, v, p in s["rr"]]
    deb = [dict(effect=d, value=s["debv"].get(d)) for d in s["deb"]]
    if s is base:
        f["lanes"] = sorted(cd.lanes_of(s))
        f["cooldown"] = s["cd"]; f["lasts"] = s["dur"] or 0
        f["main"] = cd.is_main(s["cd"] or 0, s["dur"] or 0) if s["role"] in ("attack", "debuff") else None
        f["rr"], f["debuffs"] = rr, deb
        f["mechanics"] = [{k: v for k, v in m.items() if k != "dealsOnly"}
                      for _, r in cd.chain(s["path"])[1:] for m in MECHANICS.get((s["cls"], r.get("Class")), [])
                      if not m.get("dealsOnly") or s["hit"] or s["dot"]]   # a damage-free curse never hits (Curse of Frailty)
        f["mechanics"] += MECH_BY_PATH.get(s["path"], [])
        f["mechanics"] += weapon_mech(s)
        f["reach"] = reach_of(s["path"])
        r0 = cd.rec(s["path"])
        if s["role"] == "WPS":
            f["mechanics"] += [_M("Weapon pool skill: each default attack rolls once; its chance fires it instead of the "
                                  "default attack (all pool chances share that roll, capped at 100%), at default attack "
                                  "speed, from your weapon", "SkillManager::SelectWeaponPoolSkill @0x10442120 "
                                  "(PROCEDURAL_MAP §10.5, §10.6 (3))")]
        if r0.get("dualRangedOrAllRangedOnly") == 1:
            f["mechanics"] += [_M("An on/off switch: with a ranged weapon (one or two) all its bonuses join the "
                                  "character-wide pool like gear (+% for every skill, spells too; flat damage by weapon "
                                  "damage %), without one it gives nothing; it also lets you dual-wield ranged weapons",
                                  s["path"].split("skills/")[-1] + ":dualRangedOrAllRangedOnly; Skill::SetAvailability "
                                  "@0x103c12e0, QualifyingHandState @0x103c06d0, Skill_Passive collectors gate on "
                                  "IsSkillEnabled (PROCEDURAL_MAP §15)")]
        if any(r.get("projectileFragmentsName") for _, r in cd.chain(s["path"])):
            f["mechanics"] += [_M("Fragments: after the main blast, each fragment explodes in the same radius for the "
                                  "full skill hit (all types, no cut); one foe can take the blast and several fragments",
                                  "ProjectileBase::ProcessFragmentation @0x10349330, ProcessExplosion @0x10349080 "
                                  "(PROCEDURAL_MAP §17)")]
        if s.get("exclusive"):
            f["mechanics"] += [_M("Exclusive: a character runs one Exclusive skill across both masteries",
                                  "skill tree exclusive flag (data.js); DAT-15")]
        if s["dot"] or any(ms[c]["dot"] for c in s["children"]): f["mechanics"] += DOT_FACTS
        # global flat damage (gear, devotions, buffs) reaches a skill only through its weapon damage % (§14)
        if s["role"] in ("attack", "debuff", "WPS", "summon"):
            f["mechanics"] += [_M("Takes flat damage from gear, devotions and buffs, scaled by its weapon damage %"
                                  if s["weapon_pct"] else
                                  "Takes no flat damage from gear, devotions or buffs (no weapon damage %): only its "
                                  "own damage, raised by +% bonuses", "CollectAvailableOffensiveDamageAttributes "
                                  "@0x104416e0; PROCEDURAL_MAP §14")]
        if s["path"] in RATE: f["hitsPerSecond"] = RATE[s["path"]]
        return f
    base_l = cd.lanes_of(base)
    own = cd.lanes_from(s["hit"] | s["dot"])
    d = dict(adds=sorted(own - base_l), alsoDeals=sorted(own & base_l),
             boosts=sorted(t for t in s["pct"] | s["dpct"] if cd.LANE.get(t) in base_l | own),
             converts=[dict(fr=a, to=b, pct=p) for a, b, p in s["conv"]], rr=rr, debuffs=deb)
    if "Elemental" in s["hit"]:
        d["elementalSplit"] = "Elemental flat damage = one third each Fire / Cold / Lightning (D-014)"
    kr = cd.rec(s["path"])
    if cd.top(kr.get("cooldownTime")):        # a pet modifier's cut to its summon's cooldown (PROCEDURAL_MAP §13)
        d["cooldown"] = {k: dict(before=base["cd"], after=round(base["cd"] + at(kr["cooldownTime"], rank(NODES[s["path"]])), 2))
                         for k, rank in LEVELS}
    elif cd.top(kr.get("skillCooldownTime")) or cd.top(kr.get("skillCooldownReduction")):
        c2 = cd.fam_cooldown(base["cd"], [kr])
        if c2 != base["cd"]: d["cooldown"] = dict(before=base["cd"], after=c2, crosses=cd.is_main(c2, base["dur"] or 0) !=
                             cd.is_main(base["cd"] or 0, base["dur"] or 0))
    ally = cd.pet_mod_ally_buff(kr.get("petSkillName"))
    if ally:                                  # strengthens the summon's ally buff, not its hits (PROCEDURAL_MAP §13)
        d["allyBuff"] = ally
    if kr.get("conversionInType") and not kr.get("conversionOutType"):   # converted into nothing: Quick Jacks drops the stun
        d["removes"] = dict(effect=kr["conversionInType"], pct=cd.top(kr.get("conversionPercentage")),
                            cite=cite(s["path"], "conversionInType"))
    if cd.top(kr.get("skillCooldownReductionChance")):   # a chance on use to cut the cooldown (Ulzuin's Chosen: 100%)
        d["cooldownResetChance"] = dict(chance=cd.top(kr["skillCooldownReductionChance"]),
                                        cutPct=cd.top(kr.get("skillCooldownReduction")),
                                        cite=cite(s["path"], "skillCooldownReductionChance"))
    if cd.top(kr.get("cooldownCharges")):     # extra charges on the base's cooldown (Artifact Handling, 2026-12-15 patch)
        d["charges"] = {k: at(kr["cooldownCharges"], rank(NODES[s["path"]])) for k, rank in LEVELS}
    # a modifier's skill values add to the base's (GetSkillModifierData + FUN_104527c0, PROCEDURAL_MAP §12)
    dur = cd.top(kr.get("skillActiveDuration"))
    if dur and base["dur"]:
        d["duration"] = dict(before=base["dur"], after=base["dur"] + dur)
    rad, brad = kr.get("skillTargetRadius"), next((r.get("skillTargetRadius") for _, r in cd.chain(base["path"])
                                                  if r.get("skillTargetRadius")), None)
    if rad and brad:
        d["area"] = {k: dict(before=at(brad, rank(NODES[base["path"]])), after=round(at(brad, rank(NODES[base["path"]])) +
                     at(rad, rank(NODES[s["path"]])), 1)) for k, rank in LEVELS}
    f["laneDelta"] = {k: v for k, v in d.items() if v}
    f["mechanics"] = MECH_BY_PATH.get(s["path"], []) + weapon_mech(s)
    f["reach"] = reach_of(s["path"]) or reach_of(base["path"])
    if s["path"] in RATE: f["hitsPerSecond"] = RATE[s["path"]]
    return f

LEVELS = (("r1", lambda n: 1), ("soft", lambda n: n["maxLevel"] or 1), ("hard", lambda n: n["ultimateLevel"] or 1))

def local_pct(path, n):
    """+% by type a node gives at rank n (hits only; Elemental = F/C/L)."""
    out = {}
    for p, r in dmg_chain(path):
        for f, v in r.items():
            m = cd.RE_DMG.match(f)
            if m and not m.group(1) and m.group(3) == "Modifier" and at(v, n):
                for t in (ELEMENTAL if m.group(2) == "Elemental" else [cd.DT[m.group(2)][0]]):
                    out[t] = out.get(t, 0) + at(v, n)
            # % Total Damage (and 'Total Damage Modified by', the same bucket: combo_dossiers fx_of) raises hits and DoTs
            if f in ("offensiveTotalDamageModifier", "offensiveDamageMultModifier") and at(v, n) and                     not r.get(f + "Chance"):
                out["All"] = out.get("All", 0) + at(v, n)
    return out

def node_convs(path, n):
    r = cd.rec(path)
    for sfx in ("", "2", "3"):
        a, b, pc = r.get("conversionInType" + sfx), r.get("conversionOutType" + sfx), at(r.get("conversionPercentage" + sfx), n)
        if a and b and pc: yield cd.CONV_NAME.get(a, a), cd.CONV_NAME.get(b, b), pc

def spread(ms, base, combo):
    """Per-hit damage of the base with a set of its supports, at r1 / soft / hard: flat damage summed, conversions
    applied, then the skill's own +% (a modifier's +% is its base's scope: local under an attack or debuff,
    CONTEXT_MAP 'Damage bonus scope'). The build's other +% joins the same additive pool (OFFENSIVE_DAMAGE_ASSEMBLY
    one bucket per type), so the +% shown is the gain on a build with no other bonus to these types."""
    local = not base.get("global")
    out = {}
    for k, rank in LEVELS:
        flat, pct, dflat, dpct, ddur = {}, {}, {}, {}, {}
        for s in [base] + combo:
            nd = NODES[s["path"]]
            for t, v in hit_damage(s["path"], rank(nd)).items(): flat[t] = flat.get(t, 0) + v
            for t, v in dot_damage(s["path"], rank(nd)).items(): dflat[t] = dflat.get(t, 0) + v
            if local:
                for t, v in local_pct(s["path"], rank(nd)).items(): pct[t] = pct.get(t, 0) + v
                for t, v in dot_pct(s["path"], rank(nd)).items(): dpct[t] = dpct.get(t, 0) + v
                for t, v in dot_pct(s["path"], rank(nd), "DurationModifier").items(): ddur[t] = ddur.get(t, 0) + v
        for s in combo:
            for fr, to, pc in node_convs(s["path"], rank(NODES[s["path"]])):
                for t in (ELEMENTAL if fr == "Elemental" else [fr]):
                    mv = flat.get(t, 0) * pc / 100
                    if mv: flat[t] -= mv; flat[to] = flat.get(to, 0) + mv
                    dv = dflat.get(t, 0) * pc / 100
                    if dv and to not in DOT_NO_CONVERT and t != "Bleeding":
                        dflat[t] -= dv; dflat[to] = dflat.get(to, 0) + dv
        allp = pct.pop("All", 0)
        pct = {t: pct.get(t, 0) + allp for t in set(pct) | set(flat)} if allp else pct
        dpct = {t: dpct.get(t, 0) + allp for t in set(dpct) | set(dflat)} if allp else dpct
        dmg = {t: round(v * (1 + pct.get(t, 0) / 100), 1) for t, v in flat.items() if v}
        # a +% duration stretches the DoT at the same rate per second, so its total per application grows with it [I]
        dot = {dot_name(t): round(v * (1 + dpct.get(t, 0) / 100) * (1 + ddur.get(t, 0) / 100), 1)
               for t, v in dflat.items() if v}
        rates = [RATE.get(x["path"], RATE.get(base["path"])) for x in [base] + combo]
        if all(rates):
            # each node's damage at its own rate: its share of the flat (after conversion) times the shared +%
            ps = {}
            for x, rt in zip([base] + combo, rates):
                own = hit_damage(x["path"], rank(NODES[x["path"]]))
                for t, v in own.items():
                    for cx in combo:
                        for fr, to, pc in node_convs(cx["path"], rank(NODES[cx["path"]])):
                            if t in (ELEMENTAL if fr == "Elemental" else {fr}):
                                own_to = v * pc / 100; v -= own_to
                                ps[to] = ps.get(to, 0) + own_to * rt * (1 + pct.get(to, 0) / 100)
                    ps[t] = ps.get(t, 0) + v * rt * (1 + pct.get(t, 0) / 100)
            ps = {t: round(v, 1) for t, v in ps.items() if v > 0.05}
        tot = round(sum(dmg.values()), 1)
        if tot or dot:
            out[k] = dict(total=tot, byType=dmg, ratio={t: round(100 * v / tot) for t, v in dmg.items()} if tot else {},
                          skillPct={t: v for t, v in pct.items() if t in dmg})
            if dot: out[k]["dotPerApplication"] = dot
            if all(rates):
                # sustained: hits at each node's rate; each DoT source at its per-second value (never stacks with
                # itself, PROCEDURAL_MAP §14), +% duration ignored; separate nodes' DoTs summed [I: §14 open]
                dps = {}
                for x in [base] + combo:
                    for t, v in dot_per_second(x["path"], rank(NODES[x["path"]])).items():
                        for cx in combo:
                            for fr, to, pc in node_convs(cx["path"], rank(NODES[cx["path"]])):
                                if t in (ELEMENTAL if fr == "Elemental" else {fr}) and to not in DOT_NO_CONVERT:
                                    mv = v * pc / 100; v -= mv; dps[to] = dps.get(to, 0) + mv
                        dps[t] = dps.get(t, 0) + v
                dps = {dot_name(t): round(v * (1 + dpct.get(t, 0) / 100), 1) for t, v in dps.items() if v > 0.05}
                pt, dt = round(sum(ps.values()), 1), round(sum(dps.values()), 1)
                allt = pt + dt
                out[k]["perSecond"] = dict(total=round(allt, 1), hits=ps, dots=dps or None,
                                           ratio={t: round(100 * v / allt) for t, v in {**ps, **dps}.items()} if allt else {},
                                           rates={x["name"]: rt for x, rt in zip([base] + combo, rates)},
                                           note="sustained, base cast speed, skill's own bonuses only")
    return out

def all_pct(path):
    """'+% to All Damage' a node grants at its top rank (offensiveTotalDamageModifier; one bucket with 'Total Damage
    Modified by', DAT-39), chance-gated ones left out. The shared lane model reads typed +% only (RE_DMG), so the boost
    side of +% all is counted here (user 2026-12-22: all damage counts)."""
    pet = pet_node(path)
    recs = [r for _, r in (cd.chain(path) if pet else dmg_chain(path))]
    ps = cd.rec(path).get("petSkillName")       # a pet modifier's buff sits on its pet skill (Arcane Empowerment)
    if ps and not (pet and not cd.pet_mod_ally_buff(ps)):
        recs.append(cd.rec("records/skills/" + ps.split("records/skills/")[-1]))
    return max((cd.top(r.get("offensiveTotalDamageModifier")) for r in recs
                if not r.get("offensiveTotalDamageModifierChance")), default=0)

def lane_sources(ms, s):
    """lane -> [(node name, how)] for one unit: what its base deals, what each support adds or converts into."""
    src = {}
    for l in cd.lanes_of(s): src.setdefault(l, []).append((s["name"], "base"))
    for l in cd.lanes_from(set().union(*pet_types(s))): src.setdefault(l, []).append((s["name"], "pet"))
    for k in (ms[c] for c in s["children"]):
        for l in cd.lanes_from(k["hit"] | k["dot"]): src.setdefault(l, []).append((k["name"], "adds"))
        for l in cd.lanes_from(set().union(*pet_types(k))): src.setdefault(l, []).append((k["name"], "pet"))
        for fr, to, pc in k["conv"]:
            for l in cd.lanes_from({to}): src.setdefault(l, []).append((k["name"], "conversion"))
    return {l: list(dict.fromkeys(v)) for l, v in src.items()}

def top_neg(v):
    return cd.top(v) < 0

def is_tm(k):
    return k["role"] == "transmuter" or k["exclusive"]

# A real pet (Hellhound, Familiar; not PetPlayerScaling) deals its own damage, scaled by pet bonuses, not the
# owner's +% (user 2026-12-23, Occultist pass): its creatures' skills are its lanes, and their innate passives
# (petskill_raven_innate1 +% total damage) are the pet's own stats, never a boost to the owner's skills.
PET_OWN_SKILLS = {ps for p, pss in cd.PET_ABILITIES.items() if p not in cd.PLAYER_SCALED for ps in pss}

def pet_node(path):
    r = cd.rec(path)
    if path in cd.PET_ABILITIES: return path not in cd.PLAYER_SCALED
    ps = r.get("petSkillName")
    return bool(ps) and "records/skills/" + ps.split("records/skills/")[-1] in PET_OWN_SKILLS

def raw_rec(path):
    """A record skills.json leaves out (petbonus records), read from the raw .dbr; the last expansion wins."""
    out = cd.rec(path)
    if out: return out
    for layer in ("base", "gdx1", "gdx2", "gdx3"):
        p = os.path.join(cd.EXT, "data", "raw", layer, *path.split("/"))
        if not os.path.exists(p): continue
        for line in open(p, encoding="utf-8", errors="ignore"):
            k, _, v = line.rstrip("\n").partition(",")
            v = v.rstrip(",")
            try: out[k] = [float(x) for x in v.split(";")] if ";" in v else float(v)
            except ValueError: out[k] = v
    return out

def reached(src, reach):
    """A buff's view of a unit's lanes: a pet-only lane counts only when the buff reaches pets (party; D-039 (5))."""
    return src if reach == "party" else {l: v for l, v in src.items() if any(h != "pet" for _, h in v)}

def pet_types(k):
    """(hit, dot) types a real pet deals through this node; empty for player-scaled summons and ally buffs."""
    p = k.get("pet") if not k.get("scaled") else None
    return (set(p["hit"]), set(p["dot"])) if p else (set(), set())

def transmuted(s, kids, t):
    """Lanes the base family deals with transmuter t taken: its full conversions applied (a DoT stays put toward Chaos,
    Aether or Pierce, D-024), the other transmuters left out."""
    keep = [k for k in kids if k is t or not is_tm(k)]
    hits = set(s["hit"]).union(*[k["hit"] for k in keep])
    dots = set(s["dot"]).union(*[k["dot"] for k in keep])
    for fr, to, pc in t["conv"]:
        if pc >= 100:
            src = ELEMENTAL if fr == "Elemental" else {fr}
            if hits & src: hits = (hits - src) | {to}
            if to not in DOT_NO_CONVERT:
                dots = {dot_name(to) if cd.LANE.get(d) in cd.lanes_from(src) else d for d in dots}
    return hits, dots

def rr_sources(ms, s, nodes):
    out = {}
    for n in nodes:
        for r in n.get("rr") or (n.get("laneDelta") or {}).get("rr") or []:
            for l in cd.rr_lanes(r["type"]): out.setdefault(l, []).append(n["name"])
    return out

def rr_field(p, t):
    """The record field a resistance reduction of type t was read from (cd.analyse keeps only the record)."""
    for f, v in cd.rec(p).items():
        m = cd.DEF_RES.match(f) or cd.RE_RR.match(f)
        if m and cd.top(v) and t in (cd.CONV_NAME.get(m.group(1), m.group(1)), m.group(1).replace("Total", "All")):
            return f
    return ""

def members(cid):
    """A mastery's units without their facts: (skill model, base skills, shared modifier -> its bases). One copy of
    the unit boundaries, read by units() and by gear_packets.py to link gear to units (G-consolidate)."""
    ms = cd.mastery_skills(cid)
    # a node another skill lists as its child belongs to that chain whatever its role (Deadly Momentum: a timed buff
    # under Cadence), so it is never a unit of its own
    kids = {c for s in ms.values() for c in s["children"]}
    bases = [s for p, s in ms.items() if p not in kids and not (s["role"] in cd.CHILD_ROLES and s["parent"] in ms)]
    # a pet modifier whose pet skill sits on several summons' creatures belongs to each of those units (Artifact
    # Handling: both runes; SkillSecondary_PetModifier reaches every pet that lists the skill, PROCEDURAL_MAP §13)
    owners = {}
    for pp, pr in cd.PETS.items():
        for sb in pr.get("summonedBy") or []:
            for ab in pr.get("abilities") or []:
                owners.setdefault(ab.get("path"), set()).add(sb["path"])
    shared = {}
    for k in ms.values():
        ps = cd.rec(k["path"]).get("petSkillName")
        homes = sorted(o for o in owners.get(ps, ()) if o in ms)
        # a modifier any one of several skills unlocks modifies each of them (Ulzuin's Chosen: skillDependancy lists
        # Stun Jacks, Grenado and Canister Bomb; record text "Affects ... and requires one to unlock")
        if k["role"] in cd.CHILD_ROLES and len(homes) < 2 and not k["needsAll"]:
            homes = sorted(n for n in k["needs"] if n in ms and ms[n]["role"] not in cd.CHILD_ROLES)
        if k["role"] in cd.CHILD_ROLES and len(homes) > 1:
            shared[k["path"]] = homes
            for h in homes:
                if k["path"] not in ms[h]["children"]: ms[h]["children"].append(k["path"])
    return ms, bases, shared

def unit_index():
    """Skill record path -> every unit holding it: dict(mastery, unit, node, slug, file). A shared modifier sits in
    several units. `file` is the unit's path under docs/units without extension, whether or not it is written yet."""
    idx = {}
    for cid in cd.MASTERY_IDS:
        ms, bases, _ = members(cid)
        m = cd.mname(cid)
        for s in bases:
            u = dict(mastery=m, unit=s["name"], slug=cd.slug(s["name"]), file=f"{cd.slug(m)}/{cd.slug(s['name'])}")
            for p in [s["path"]] + list(s["children"]):
                idx.setdefault(p, []).append(dict(u, node=ms[p]["name"]))
                # a form's own abilities (Berserker Werewolf: grantedSkills) belong to the form's unit
                ab = cd.rec(p).get("grantedSkills") or []
                for a in ab if isinstance(ab, list) else [ab]:
                    nm = cd.TEXT.get(cd.rec(a).get("skillDisplayName") or "", a)
                    idx.setdefault(a, []).append(dict(u, node=nm, via=ms[p]["name"]))
    return idx

def units(cid):
    ms, bases, shared = members(cid)
    facts ={s["path"]: [node_facts(ms, s, s)] + [node_facts(ms, ms[c], s) for c in s["children"]] for s in bases}
    for s_ in bases:
        for n_ in facts[s_["path"]][1:]:
            h = shared.get("records/skills/" + n_["record"])
            if h: n_["sharedWith"] = [ms[x]["name"] for x in h if x != s_["path"]]
    for s in bases:
        kids = [ms[c] for c in s["children"]]
        nodes = sorted(facts[s["path"]], key=lambda n: (n["optionality"] != "core", n["tier"]))
        _, fam_l = cd.family(ms, s)
        rr_t = sorted({r["type"] for n in nodes for r in (n.get("rr") or (n.get("laneDelta") or {}).get("rr") or [])})
        # a real pet's weapon damage % is its own claws, not your gear: no Weapon lane (user 2026-12-23)
        wpn = not pet_node(s["path"]) and any((at(r.get("weaponDamagePct"), 1) or 0) > 0 for _, r in dmg_chain(s["path"]))
        ret = retal_of(s["path"])[0]
        P = dict(unit=s["name"], mastery=cd.mname(cid), kind="chain" if kids else "standalone", nodes=nodes,
                 identity=dict(primary=" + ".join(x for x in (["Weapon"] if wpn else []) + [identity(cd.lanes_of(s))] if x) or None,
                               withSupports=identity(set(cd.lanes_of(s)).union(*[cd.lanes_from(k["hit"] | k["dot"])
                                                     for k in kids if not is_tm(k)])),
                               sides=dict(base=sided(s["hit"], s["dot"], wpn, ret),
                                          withSupports=sided(set(s["hit"]).union(*[k["hit"] for k in kids if not is_tm(k)]),
                                                             set(s["dot"]).union(*[k["dot"] for k in kids if not is_tm(k)]), wpn, ret)),
                               withTransmuter={k["name"]: sided(*transmuted(s, kids, k), wpn, ret) for k in kids if is_tm(k)} or None,
                               supports=rr_t, note="supports = lanes it lowers resistance for; not a defining "
                               "identity unless the unit also deals them"),
                 lanesBase=sorted(cd.lanes_of(s)), lanesAll=sorted(fam_l),
                 pointsAll=max(n["masteryLevel"] for n in nodes) + sum(n["points"] for n in nodes),
                 masteryLevelAll=max(n["masteryLevel"] for n in nodes))
        # relative scale (A-magnitude-bars): each node's per-hit damage as a share of the unit's largest, rank for rank
        for k in ("r1", "soft", "hard"):
            big = max((n["hitDamage"][k]["total"] for n in nodes if k in n.get("hitDamage", {})), default=0)
            for n in nodes:
                if big and k in n.get("hitDamage", {}):
                    n["hitDamage"][k]["shareOfUnitMax"] = round(n["hitDamage"][k]["total"] / big, 2)
        # damage split of the base with each combination of its supports (exclusive transmuters never together)
        opt = sorted(kids, key=lambda k: k["tier"])
        combos = [[]] + [[k] for k in opt]
        if 1 < len(opt) <= 4:
            combos += [list(c) for r_ in range(2, len(opt) + 1) for c in itertools.combinations(opt, r_)
                       if sum(1 for k in c if k["role"] == "transmuter" or k["exclusive"]) <= 1]
        sp = [dict(nodes=[k["name"] for k in c], **spread(ms, s, c)) for c in combos]
        if any(len(x) > 1 for x in sp): P["spreads"] = sp
        # identity from the computed damage (soft cap), so a summon names what its own creatures deal, not what its
        # modifiers' pet skills add (user 2026-12-21: identity = the set dealt together)
        def from_spread(names):
            x = next((y for y in sp if sorted(y["nodes"]) == sorted(names)), None)
            if not x or "soft" not in x: return None
            dn = {v: k for k, v in cd.DT.values() if v}
            return sided(set(x["soft"]["byType"]), {d for d in (x["soft"].get("dotPerApplication") or {})}, wpn, ret)
        tm_free = [k["name"] for k in kids if not is_tm(k)]
        b_, w_ = from_spread([]), from_spread(tm_free)
        if b_:
            P["identity"]["sides"]["base"] = b_; P["identity"]["primary"] = b_["hits"]
        if w_:
            P["identity"]["sides"]["withSupports"] = w_; P["identity"]["withSupports"] = w_["hits"]
        for k in kids:
            if is_tm(k):
                t_ = from_spread(tm_free + [k["name"]])
                if t_: P["identity"]["withTransmuter"][k["name"]] = t_
        # relationships with the mastery's other units (user 2026-12-21). producer/producer: both deal a lane (they
        # share downstream bonuses). consumer/producer: one lowers the resistance of a lane the other deals, so it
        # raises that unit's damage directly - the stronger tie. A lane the other reaches only by conversion holds
        # only with that conversion node taken.
        mine, my_rr = lane_sources(ms, s), rr_sources(ms, s, nodes)
        rel = []
        for o in bases:
            if o is s: continue
            theirs, their_rr = lane_sources(ms, o), rr_sources(ms, o, facts[o["path"]])
            for l in sorted(set(mine) & set(theirs)):
                # a pet's lane shares no +% with the owner's skills (pet bonuses apart); RR still serves both
                if all(h == "pet" for _, h in mine[l]) or all(h == "pet" for _, h in theirs[l]): continue
                rel.append(dict(unit=o["name"], kind="producer/producer", lane=l,
                                ours=[f"{a} ({h})" for a, h in mine[l]], theirs=[f"{a} ({h})" for a, h in theirs[l]],
                                notWith=sorted(set(cd.drains(ms, s).get(l, []) + cd.drains(ms, o).get(l, []))) or None))
            for l in sorted(set(my_rr) & set(theirs)):
                rel.append(dict(unit=o["name"], kind="consumer/producer", lane=l, ours=my_rr[l],
                                theirs=[f"{a} ({h})" for a, h in theirs[l]],
                                needs=sorted({a for a, h in theirs[l] if h == "conversion"}) or None))
            for l in sorted(set(their_rr) & set(mine)):
                rel.append(dict(unit=o["name"], kind="producer/consumer", lane=l, ours=[f"{a} ({h})" for a, h in mine[l]],
                                theirs=their_rr[l], needs=sorted({a for a, h in mine[l] if h == "conversion"}) or None))
        P["relations"] = [{k: v for k, v in r.items() if v} for r in rel]
        # a boost (buff / aura / passive, user 2026-12-22): deals nothing itself; its flat damage reaches only the units
        # with weapon damage % (scaled by it), its +% every unit dealing that lane (PROCEDURAL_MAP §14)
        # a proc or passive that deals nothing but grants +% (Fighting Spirit) is a boost too (user 2026-12-22)
        own_dmg = s["hit"] or s["dot"] or s["weapon_pct"] or any(pet_types(s))
        if any(pet_types(s)):
            P["identity"]["dealtBy"] = ("pet: its damage scales with pet bonuses (gear, devotions, auras that reach "
                                        "pets), not your own +%; enemy RR serves it like any of your skills")
        if s.get("buff") or (not own_dmg and (s["pct"] or s["dpct"] or all_pct(s["path"]))):
            fam = [s] + [k for k in kids if not is_tm(k)]   # what its modifiers add rides the same buff (Steel Resolve)
            flat = cd.lanes_from(set().union(*[k["hit"] | k["dot"] for k in fam]))
            pct = cd.lanes_from(set().union(*[k["pct"] | k["dpct"] for k in fam]))
            if any(all_pct(k["path"]) for k in fam): pct = pct | {"All"}
            # petBonusName (Bonds of Bysmiel / Manipulation): a bonus on every pet you own, +% all damage reaching only
            # the real pets' lanes (user 2026-12-23)
            pb = [raw_rec(b) for k in fam for b in [cd.rec(k["path"]).get("petBonusName")] if b]
            pet_all = any(cd.top(r.get("offensiveTotalDamageModifier")) for r in pb)
            if pet_all: pct = pct | {"All (pets)"}
            rd = [retal_of(k["path"]) for k in fam]
            if any(d for d, _ in rd): flat = flat | {"Retaliation"}
            if any(b for _, b in rd): pct = pct | {"Retaliation"}
            P["identity"] = dict(boost=dict(flat=sorted(flat), pct=sorted(pct)), note="a boost: it deals no damage "
                                 "itself; flat damage reaches weapon-damage attacks only, +% every skill of that lane; 'All' = +% to all "
                                 "damage, every lane")
            rel = []
            for o in bases:
                if o is s or o.get("buff"): continue
                theirs = reached(lane_sources(ms, o), reach_of(s["path"]))
                if retal_of(o["path"])[0]: theirs = {**theirs, "Retaliation": [(o["name"], "base")]}
                for l in sorted((flat | pct) & set(theirs)):
                    rel.append(dict(unit=o["name"], kind="booster/producer", lane=l,
                                    ours=[x for x, on in (("flat", l in flat and bool(o["weapon_pct"])), ("+%", l in pct)) if on],
                                    theirs=[f"{a} ({h})" for a, h in theirs[l]]))
                if "All" in pct and theirs:   # +% to all damage reaches every lane the unit deals
                    rel.append(dict(unit=o["name"], kind="booster/producer", lane="All", ours=["+%"],
                                    theirs=sorted(theirs)))
                pet_l = sorted(l for l, v in lane_sources(ms, o).items() if any(h == "pet" for _, h in v))
                if pet_all and pet_l:
                    rel.append(dict(unit=o["name"], kind="booster/producer", lane="All (pets)", ours=["+%"],
                                    theirs=pet_l))
            # a node's pet bonus that adds or converts into a lane (Consecrated Blade: Physical -> Chaos plus flat Chaos
            # on every pet) ties the base to each real pet unit through that node (user 2026-12-23)
            for k in kids:
                r = raw_rec(cd.rec(k["path"]).get("petBonusName") or "") if cd.rec(k["path"]).get("petBonusName") else {}
                # the raw .dbr lists every field, most at zero: only the non-zero ones count
                add = cd.lanes_from({t for f in r for m in [re.match(r"offensive(?!Slow)(\w+)Min$", f)]
                                     if m and isinstance(r[f], (int, float, list)) and cd.top(r[f]) > 0
                                     for t in [{"Life": "Vitality"}.get(m.group(1), m.group(1))] if t in cd.LANE})
                conv = (cd.lanes_from({r["conversionOutType"]}) if r.get("conversionOutType") in cd.LANE
                        and cd.top(r.get("conversionPercentage") or 0) > 0 else set())
                for o in bases:
                    if o is s: continue
                    pet_l = sorted(l for l, v in lane_sources(ms, o).items() if any(h == "pet" for _, h in v))
                    if not pet_l: continue
                    for l in sorted(add | conv):
                        ours = (["pet flat"] if l in add else []) + (
                            [f'pet conversion {r["conversionInType"]} -> {l} {cd.top(r["conversionPercentage"]):g}%']
                            if l in conv and r["conversionInType"] in pet_l else [])
                        if ours: rel.append(dict(unit=o["name"], kind="booster/producer", lane=l, ours=ours,
                                                 theirs=pet_l, needs=[k["name"]]))
            P["relations"] = [r for r in rel if r["ours"]]
        else:
            # a buff inside a damage chain (Deadly Momentum under Cadence) counts like gear: its +% reaches the
            # mastery's other units too, its flat their weapon-damage attacks
            for k in kids:
                party_mod = k["role"] == "pet modifier" and (reach_of(k["path"]) or reach_of(s["path"])) == "party"
                if is_tm(k) or not (k.get("buff") or party_mod): continue
                kflat, kpct = cd.lanes_from(k["hit"] | k["dot"]), cd.lanes_from(k["pct"] | k["dpct"])
                ps = cd.rec(k["path"]).get("petSkillName")
                if party_mod and ps and not k.get("scaled"):   # a real pet's aura (Hellfire): its +% sits on the pet skill
                    pp = cd.pet_profile(["records/skills/" + ps.split("records/skills/")[-1]])
                    kpct = kpct | cd.lanes_from(pp["pct"] | pp["dpct"])
                if all_pct(k["path"]): kpct = kpct | {"All"}
                if not (kflat or kpct): continue
                P.setdefault("selfBoosts", []).append(dict(node=k["name"], flat=sorted(kflat), pct=sorted(kpct)))
                for o in bases:
                    if o is s or o.get("buff"): continue
                    theirs = reached(lane_sources(ms, o), "party" if party_mod else reach_of(k["path"]))
                    if not theirs: continue
                    ls = sorted(set(theirs)) if "All" in kpct else sorted((kflat | kpct) & set(theirs))
                    for l in ls:
                        ours = [x for x, on in (("flat", l in kflat and bool(o["weapon_pct"])),
                                                ("+%", "All" in kpct or l in kpct)) if on]
                        if ours:
                            P["relations"].append(dict(unit=o["name"], kind="booster/producer", lane=l, ours=ours,
                                                       via=k["name"], theirs=[f"{a} ({h})" for a, h in theirs[l]]))
        # outside conversion (user 2026-12-21): gear that converts all of this unit's damage into a lane it lowers
        # resistance for (e.g. two items at 50% Elemental -> Aether / Chaos) makes its own cut raise its own damage, and
        # makes it a producer of that lane beside the units that reach it through a transmuter: then the cut benefits
        # both sides, as with the transmuted skill.
        mine_dealt = set(mine) - set(my_rr)
        ext = {}
        for l in sorted(set(my_rr) - set(mine)):
            frm = "Elemental (Fire + Cold + Lightning)" if mine_dealt and mine_dealt <= ELEMENTAL else " + ".join(sorted(mine_dealt))
            ext[l] = dict(convertAllOf=frm, to=l, cut=my_rr[l],
                          joins=[dict(unit=r["unit"], via=r.get("needs") or "deals it") for r in rel
                                 if r["kind"] == "consumer/producer" and r["lane"] == l],
                          gearSources={fr: n for (fr, to), n in sorted(gear_conversions().items())
                                       if to == l and (fr in mine_dealt or fr == "Elemental" and mine_dealt <= ELEMENTAL)},
                          condition="outside sources must convert 100% of this unit's damage into the lane; "
                                    "the split may go to one or several such lanes")
        if ext: P["ifConverted"] = ext
        # investment stance (user 2026-12-21, D-032): a chain is taken whole when every link supports the build;
        # dropping a link must be justified. A support that strengthens what the base already does (its lanes, +% on
        # them, its area or duration) is chain-default; one whose only effects sit outside the base's lanes is fully
        # optional; a transmuter is taken only when its change is wanted.
        base_l = set(cd.lanes_of(s)) | cd.lanes_from(set().union(*pet_types(s)))
        for n in nodes[1:]:
            ld = n.get("laneDelta") or {}
            k = ms[next(c for c in s["children"] if ms[c]["name"] == n["name"])]
            k_l = cd.lanes_from(k["hit"] | k["dot"] | set().union(*pet_types(k)))
            strengthens = [x for x, ok in (
                ("deals damage in the base's lanes", bool(k_l & base_l)),
                ("+% to the base's damage", bool(cd.lanes_from(set(ld.get("boosts") or [])) & base_l)),
                ("longer duration", "duration" in ld), ("wider area", "area" in ld),
                ("lowers enemy Defensive Ability (more hits and crits for the base)",
                 any("Defensive Ability" in x["effect"] for x in ld.get("debuffs") or [])),
                ("+% to the base's damage over time", bool(cd.lanes_from({t for t in k["dpct"]}) & base_l)),
                ("+% total damage", "All" in local_pct(k["path"], NODES[k["path"]].get("maxLevel") or 1)),
                ("shorter cooldown", top_neg(cd.rec(k["path"]).get("cooldownTime"))),
                ("lower cooldown", bool(ld.get("cooldown"))), ("more charges", "charges" in ld),
                ("chance to reset the cooldown", "cooldownResetChance" in ld),
                ("strengthens the ally buff " + str(ld.get("allyBuff")), bool(ld.get("allyBuff")))) if ok]
            if n["optionality"] == "either-or" or k["role"] == "transmuter":
                n["stance"] = dict(kind="transmuter", why="changes the skill; take it only when that change is wanted")
            elif strengthens:
                n["stance"] = dict(kind="chain-default", why=strengthens,
                                   offLane=[f"-{r['value']}% {r['type']} resistance" for r in ld.get("rr") or []]
                                           + [x["effect"] for x in ld.get("debuffs") or []] or None)
            else:
                n["stance"] = dict(kind="fully optional", why="its effects sit outside the base's lanes: " +
                                   ", ".join(ld.get("adds") or [x["effect"] for x in ld.get("debuffs") or []] or ["utility"]))
        # what the base alone gives up against the whole chain (soft cap): the case for not stopping at the base
        chain_names = sorted(k["name"] for k in kids if not is_tm(k))
        full = next((x for x in P.get("spreads") or [] if chain_names and sorted(x["nodes"]) == chain_names), None)
        alone = next((x for x in P.get("spreads") or [] if not x["nodes"]), None)
        if full and alone and "soft" in full and "soft" in alone:
            P["baseAlone"] = dict(perHit=[alone["soft"]["total"], full["soft"]["total"]],
                                  dotPerApplication=[alone["soft"].get("dotPerApplication"), full["soft"].get("dotPerApplication")],
                                  area=[ld_["area"]["soft"] for ld_ in (n.get("laneDelta") or {} for n in nodes[1:]) if "area" in ld_],
                                  duration=[ld_["duration"] for ld_ in (n.get("laneDelta") or {} for n in nodes[1:]) if "duration" in ld_])
        P["buildFor"] = dict(boosts=sorted(set(P["identity"]["boost"]["flat"]) | set(P["identity"]["boost"]["pct"])),
                             orConvertsTo=None) if "boost" in P["identity"] else dict(deals=P["identity"]["withSupports"],
                             orConvertsTo=sorted(P.get("ifConverted") or []) or None)
        P["hash"] = hashlib.sha1(json.dumps(P, sort_keys=True).encode()).hexdigest()[:12]
        yield P

# ---------------------------------------------------------------- unit brief (DQ-10, user 2026-12-21)
# The brief is JSON, served to the writing agent as is; the packet .md is the backup that explains why the brief holds
# what it holds. The table is curated: only what the reader needs to understand each node and its effect.
BRIEF = dict(
    intent="Say what this unit is and does in a build: its role, its damage identity and its ties to the mastery's "
           "other units, then per supporting node what it changes and under which build conditions that matters. "
           "Role, never worth.",
    limits=dict(primaryChars=300, supportChars=150),
    mustCover=dict(
        primary=["role and how it is used, e.g. 'cast-and-leave' for a debuff that hits each second; never 'Damage "
                 "over Time', which names the Burn / Frostburn-type damage (D-031)",
                 "area kind and size (e.g. 3 m circle centred on the target)",
                 "damage identity as one set (e.g. Cold + Fire), never lane by lane",
                 "the damage split as a ratio (spreads, base alone)",
                 "a boost (identity.boost) deals nothing itself: say what it raises and which units it reaches "
                 "(relations booster/producer: its flat damage only units with weapon damage %, its +% all of the lane)",
                 "that gear flat damage reaches it, only when it has weapon damage %, above all when that cuts against "
                 "its kind (a spell that still wants gear damage: Flames of Ignaffar); never write that a skill without "
                 "weapon damage % takes no flat damage, the glossary's 'Flat damage' says so (D-043)",
                 "a pet unit (identity.dealtBy): the pet deals its damage, raised by pet bonuses and by auras that "
                 "reach pets, not by your own +%; enemy RR serves it like your own skills (user 2026-12-23)"],
        support=["what it changes on the base (damage added, +%, area, duration, debuffs, resistance reduction)",
                 "the new damage split with it (spreads: its +% applied, its added damage averaged)",
                 "how it shifts the unit's identity (e.g. Cold + Fire -> Elemental)",
                 "a transmuter: its new hit and damage-over-time sides and what the build then wants or stops wanting "
                 "(identity.withTransmuter: wantsBoost, wantsRR); a DoT left behind by a conversion keeps its lane's "
                 "RR but not the hit type's +%",
                 "a buff it grants (ally buff, aura) counts like gear on whoever stands in it: its +% reaches all their "
                 "damage, their PetPlayerScaling summons too (seals, runes, totems hit with the owner's stats)",
                 "the build condition under which that matters, including its relations: consumer/producer ties "
                 "(it lowers a resistance another unit deals) are stronger than producer/producer (both deal a lane); "
                 "a tie through a conversion holds only with that conversion node (relations.needs)"]),
    stance=["The chain is assumed taken whole: every link should support the build, with only a little of what a "
            "link carries going unused (e.g. RR for lanes the build lacks).",
            "Say which build the chain is for (buildFor: the damage it deals with its supports, or a conversion of it "
            "into a lane its RR serves).",
            "chain-default node: dropping it must be justified; say what is lost (baseAlone, its area / duration / "
            "spread). fully optional node: say the condition to take it. transmuter: only when its change is wanted.",
            "A base can be a one-point carrier (D-036): when its duration / reach does not grow with rank and a support "
            "carries damage, name it as one viable path beside full ranks (points better spent elsewhere), never as "
            "the main reason to take the chain (Word of Renewal + Steel Resolve).",
            "Defence: capped resistances are the main defensive focus; do not weigh Defensive Ability or health against "
            "them in prose (D-036).",
            "Damage first (D-036): a node with no damage component is optional unless the build needs what it gives; "
            "a refresh-on-attack chance (refreshDurationChance) is upkeep by attacking: fewer recasts.",
            "Support packages, not build advice (D-037): say what a node supports and which package it belongs to (e.g. "
            "the mastery's Physical package: skills and boosts that already work together in that lane), never how to "
            "build a single-mastery character. RR for one lane is optional and tied to the lanes it serves; RR to all "
            "resistances serves every build. A transmuter that only adds (Terrify) reads as close to required.",
            "One-point carrier (D-037): when the base's key effect is flat across ranks (War Cry's share of current "
            "health) and its supports carry the payload, one point plus full supports is a path when points are tight; "
            "say what the low rank costs (War Cry: a 5 m circle, not 16 m).",
            "Defence (D-039): resistances or defensive stats get one plain line ('Defence: ...'); tank builds expect "
            "damage, so a defensive node's condition may name them. Name exactly the lanes a boost raises, never "
            "'every skill' when a lane is missed; never list the lanes it misses. Write an Exclusive as 'Exclusive' only "
            "(its meaning is in the glossary served with the set), never its rival in the same mastery. Buffs are "
            "self-only by default: write pet reach only where it applies (auras), never that a self buff misses pets."],
    style=["write resistance reduction as 'RR' (e.g. 'Pierce RR'), never 'cut' or 'lowers'"],
    mustNot=["judge worth or rank the unit against other units ('worth it', 'best', 'weak')",
             "put point costs or coefficients in prose: they live in the paired table",
             "split Elemental into Fire / Cold / Lightning where the record says Elemental (the reader knows)",
             "state a number or mechanic not in the table", "name gear, devotions or other masteries",
             "present an open item as certain (open lists them)"],
    output=dict(primary=dict(text="<=300 chars", evidence=["table key or cite"]),
                supports=[dict(node="name", text="<=150 chars", evidence=["table key or cite"])],
                note="each text is served with its node's paired table (table.nodes[i].paired), copied as is"),
)

def paired(P, n):
    """The data table served beside a node's prose: costs, coefficients and parameters (user 2026-12-21)."""
    t = dict(points=n.get("costAlone") or n.get("costWithBase"), ranks=f'{n["maxRank"]} / {n["ultimateRank"]}',
             tier=n["tier"], masteryLevel=n["masteryLevel"])
    wp = next((r["weaponDamagePct"] for _, r in dmg_chain("records/skills/" + n["record"]) if r.get("weaponDamagePct")), None)
    if wp: t["weaponDamagePct"] = " / ".join(f"{at(wp, k)}%" for k in (1, n["maxRank"], n["ultimateRank"]))
    ally = (n.get("laneDelta") or {}).get("allyBuff")
    for x in n["tooltip"]:
        if x.get("ability") or x["field"] in ("skillTargetRadius", "skillActiveDuration", "cooldownCharges",
                "skillManaCostReduction", "petLimit", "spawnObjectsTimeToLive") or re.match(
                r"offensive(Slow|Proj).*Min$|character|defensive|offensive.*Modifier$|projectileLaunchNumber|offensive(Freeze|Stun|Knockdown|Confusion|Fear)|offensive\w*ReductionPercent"
                # what a Soldier write-up needs beside the damage (user 2026-12-22): RR, conversion, reach, triggers,
                # retaliation, absorption, heals, a share of current health, energy cost
                r"|offensive\w*ResistanceReduction\w*Min$|conversion|skillTargetAngle|skillTargetNumber|projectilePiercing"
                r"|waveDistance|offensivePercentCurrentLife|damageAbsorption|retaliation|refreshDuration|skillLifePercent"
                r"|(projectile)?[eE]xplosionRadius|projectileFragmentsLaunchNumberMin"   # thrown skills' blast and fragments (Demolitionist)
                r"|onHitActivationChance|lifeMonitorPercent|skillChanceWeight|offensive(Disruption|Taunt)|skillManaCost$", x["field"]) or (
                ally and re.match(r"offensive\w+Min$|retaliation", x["field"])):
            v = " / ".join([x["r1"], x["max"], x["ult"]]) if "r1" in x else x["max"]
            k = f'{x["ability"]}: {x["field"]}' if x.get("ability") else x["field"]   # Barrier and Rebuke share fields
            t[k] = t[k] + "; " + v if k in t else v
    if n.get("hitDamage"):
        t["perHitOwn"] = {k: v["byType"] for k, v in n["hitDamage"].items() if v["byType"]} or None
        dots = {k: v["dot"] for k, v in n["hitDamage"].items() if v.get("dot")}
        if dots: t["dotOwn"] = dots
        if not t["perHitOwn"]: del t["perHitOwn"]
    names = [n["name"]] if n["optionality"] != "core" else []
    sp = next((x for x in P.get("spreads") or [] if x["nodes"] == names), None)
    if sp:
        t["spread"] = {k: dict(total=sp[k]["total"], ratio=sp[k]["ratio"]) for k in ("r1", "soft", "hard") if k in sp}
    if n.get("sharedWith"): t["sharedWith"] = n["sharedWith"]
    if n.get("reach"): t["reach"] = n["reach"]
    for k in ("duration", "area", "cooldown"):
        if n.get("laneDelta", {}).get(k): t[k] = n["laneDelta"][k]
    rm = n.get("laneDelta", {}).get("removes")
    if rm: t["removes"] = f'{rm["pct"]}% of the base\'s {rm["effect"]} removed'
    rc = n.get("laneDelta", {}).get("cooldownResetChance")
    if rc: t["cooldownResetChance"] = f'{rc["chance"]}% chance on use to cut the cooldown by {rc["cutPct"]}%'
    if n.get("cooldown"): t["cooldown"] = f'{n["cooldown"]} s' 
    return t

# One glossary served once with the whole set of briefs (user 2026-12-22; docs/units/GLOSSARY.json): the prose names
# the term, the glossary carries its function, so texts stay short and read the same across two masteries. The terms
# live in the game's glossary, the extract lexicon _gd_extract/LEXICON.json, tagged "units" (user 2026-12-23: the prompt
# hook surfaces them in any session, and other brief packages wire them from there).
CTX_GLOSSARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_gd_extract", "LEXICON.json")


def unit_glossary():
    with open(CTX_GLOSSARY, encoding="utf-8") as f:
        return {k: t["def"] for k, t in json.load(f)["terms"].items() if "units" in t.get("tags", [])}

def brief(P):
    def row(n):
        r = dict(node=n["name"], optionality=n["optionality"], tier=n["tier"], masteryLevel=n["masteryLevel"],
                 ranks=[n["maxRank"], n["ultimateRank"]])
        for k in ("costAlone", "costWithBase", "rivals", "cooldown", "lasts", "main", "hitDamage", "laneDelta",
                  "hitsPerSecond"):
            if n.get(k) not in (None, [], {}): r[k] = n[k]
        served = [m["fact"] for m in n.get("mechanics") or [] if m["status"] == "closed" and m["serve"]]
        if served: r["mechanics"] = served
        if n.get("rr"): r["rr"] = n["rr"]
        if n.get("debuffs"): r["debuffs"] = n["debuffs"]
        keep = {"skillTargetRadius", "skillActiveDuration", "skillCooldownTime", "cooldownCharges"} | {
            t["field"] for t in n["tooltip"] if re.match(r"offensive.*Modifier$|character|offensiveSlow|offensiveProj", t["field"])}
        if (n.get("laneDelta") or {}).get("allyBuff"):          # what allies get is the node's whole content
            keep |= {t["field"] for t in n["tooltip"] if re.match(r"offensive\w+Min$|retaliation", t["field"])}
        r["tooltip"] = [t for t in n["tooltip"] if t["field"] in keep or t.get("ability")]
        if n.get("stance"): r["stance"] = n["stance"]
        r["paired"] = paired(P, n)
        return r
    open_ = [dict(node=n["name"], fact=m["fact"]) for n in P["nodes"] for m in n.get("mechanics") or []
             if m["status"] == "open"]
    return dict(brief="unit", unit=P["unit"], mastery=P["mastery"], packet=P["hash"], **BRIEF, open=open_,
                table=dict(identity=P["identity"], pointsAll=P["pointsAll"], masteryLevelAll=P["masteryLevelAll"],
                           spreads=P.get("spreads"), ifConverted=P.get("ifConverted"),
                           buildFor=P.get("buildFor"), baseAlone=P.get("baseAlone"),
                           relations=P.get("relations"), nodes=[row(n) for n in P["nodes"]]))

def to_md(P):
    L = [f"# {P['unit']} ({P['mastery']}) - facts packet", "",
         f"*{P['kind']}; packet {P['hash']}; generated by tools/unit_packets.py, internal (D-027 (5))*", "",
         f"- Lanes, base only: {', '.join(P['lanesBase']) or 'none'}",
         f"- Lanes, all nodes: {', '.join(P['lanesAll']) or 'none'}",
         f"- All nodes at soft cap: {P['pointsAll']} points, mastery level {P['masteryLevelAll']}", ""]
    for n in P["nodes"]:
        L += [f"## {n['name']} - {n['optionality']}" + (f" (or {', '.join(n['rivals'])})" if n.get("rivals") else ""), "",
              f"- `{n['record']}` · {n['role']} · tier {n['tier']} (mastery level {n['masteryLevel']}) · "
              f"ranks {n['maxRank']} / {n['ultimateRank']} · {n['points']} points" +
              (f" · needs {', '.join(n['needs'])}" if n.get("needs") else "")]
        if "lanes" in n:
            L.append(f"- Lanes {', '.join(n['lanes']) or 'none'}; cooldown {n['cooldown'] or 'none'}; lasts "
                     f"{n['lasts'] or 0}s; main attack by is_main: {n['main']}")
        for k, v in (n.get("laneDelta") or {}).items():
            L.append(f"- {k}: {json.dumps(v, ensure_ascii=False)}")
        if "lanes" in n:
            for k in ("rr", "debuffs"):
                if n[k]: L.append(f"- {k}: {json.dumps(n[k], ensure_ascii=False)}")
        L += [f"- mechanics ({m['status']}): {m['fact']} ({m['cite']})" for m in n.get("mechanics") or []]
        L += ["", "| Tooltip line (rank 1 / soft cap / hard cap) | Cites |", "|---|---|"]
        for t in n["tooltip"]:
            vals = " / ".join([t["r1"], t["max"], t["ult"]]) if "r1" in t else t["max"]
            L.append(f"| {vals} | `{t['cite']}` |")
        L += ["", "Synergy graph reads: " + "; ".join(n["graph"]), ""]
    return "\n".join(L) + "\n"

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mastery")
    ap.add_argument("--unit")
    a = ap.parse_args()
    cid = next((c for c in cd.MASTERY_IDS if cd.mname(c).lower() == a.mastery.lower()), None)
    if not cid: sys.exit(f"no mastery {a.mastery!r}")
    d = os.path.join(OUT, cd.slug(cd.mname(cid)))
    os.makedirs(d, exist_ok=True)
    n = 0
    for P in units(cid):
        if a.unit and P["unit"].lower() != a.unit.lower(): continue
        fn = os.path.join(d, cd.slug(P["unit"]))
        with open(fn + ".json", "w", encoding="utf-8", newline="\n") as f: json.dump(P, f, indent=1, ensure_ascii=False)
        with open(fn + ".md", "w", encoding="utf-8", newline="\n") as f: f.write(to_md(P))
        with open(fn + ".brief.json", "w", encoding="utf-8", newline="\n") as f:
            json.dump(brief(P), f, indent=1, ensure_ascii=False)
        n += 1
    with open(os.path.join(OUT, "GLOSSARY.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(dict(brief="glossary", note="served once with the set of unit briefs", terms=unit_glossary()), f, indent=1, ensure_ascii=False)
    print(f"wrote {n} unit packet(s) to {d}")
