// tooltip_lines.mjs - a record's tooltip lines the way the game builds them (DAT-9). One builder for skill cards,
// item cards and devotion stars (G-consolidate).
//
// Source of truth: _gd_extract/data/model/tooltip_attributes.json (tools/tooltip_attrs.py, read from the Game.dll
// decompile). The game prints a record through attribute classes: each class reads a fixed set of record fields
// (min, max, chance, duration, modifier...) and prints ONE line with its display tag from text_en, in the range form
// (tag + "R") when min and max differ; skill basics come from one fixed list in a fixed order. A field no class or
// basic reads is never printed (tints, widths, speeds). The text below is the game's own format strings.
//
// A line is { field, cat, tpl, args, nx, scalar }: tpl holds {i|spec} placeholders over per-rank arrays args[i]
// (spec: d = integer, t = number with no trailing .0, 0/1 = decimals, leading + = signed); nx = leading args the
// next-rank preview shows.
import fs from "node:fs";
import path from "node:path";

const EXT = path.resolve("..", "_gd_extract", "data");
const TXT = JSON.parse(fs.readFileSync(path.join(EXT, "text_en.json"), "utf8"));
const TA = JSON.parse(fs.readFileSync(path.join(EXT, "model", "tooltip_attributes.json"), "utf8"));
// attack animation rates per weapon type (_gd_extract tools/attack_anims.py) for the weapon's Attacks per Second
const AA = JSON.parse(fs.readFileSync(path.join(EXT, "model", "attack_anims.json"), "utf8"));
const ANIM_SET = { WeaponMelee_Sword: "sHanded", WeaponMelee_Axe: "sHanded", WeaponMelee_Mace: "sHanded",
  WeaponMelee_Dagger: "sHanded", WeaponMelee_Scepter: "sHanded", WeaponHunting_Ranged1h: "ranged1h",
  WeaponHunting_Ranged2h: "ranged2h", WeaponMelee_Sword2h: "sword2h", WeaponMelee_Axe2h: "axe2h",
  WeaponMelee_Mace2h: "mace2h", WeaponHunting_Spear: "spear2h", WeaponMelee_Spear2h: "spear2h" };

// a game format string -> our template; args[i] is an arg index (number) or text (string, inserted as is)
const OPEN = "\u0001", CLOSE = "\u0002";
function gd(tag, args = []) {
  let s = TXT[tag];
  if (s == null) return null;
  s = String(s).replace(/\{\^[A-Za-z]\}/g, "");                           // colour codes
  s = s.replace(/([+-]?)%([+-]?)(?:\.(\d))?([tfdsz])(\d)(%?)/g, (m, a, b, p, ty, ix, pc) => {
    const x = args[+ix];
    if (x == null) return "";
    if (typeof x === "string") return x + pc;
    const sign = (a || b) === "+" ? "+" : "";
    return `${OPEN}${x}|${sign}${ty === "d" ? "d" : ty === "t" ? "t" : p ?? "0"}${CLOSE}${pc}`;
  });
  return s.replace(/[{}]/g, "");
}
const done = (s) => s.replace(/\s+/g, " ").trim().replace(new RegExp(OPEN, "g"), "{").replace(new RegExp(CLOSE, "g"), "}");
const hasArg = (s) => s.includes(OPEN);
const word = (tag) => (TXT[tag] != null ? String(TXT[tag]).replace(/\{\^[A-Za-z]\}/g, "").replace(/[{}]/g, "").trim() : null);

// damage over time prints value x duration "over N Seconds" (DamageAttributeDur::GetText, cited in the table); the
// timed debuffs print the plain value "for N Seconds" (DamageAttributeDurFixed::GetText, inferred: the game's
// "for" strings pair with them, the class split is inlined in the constructors)
const DOT_DAMAGE = new Set(["Physical", "Bleeding", "Cold", "Fire", "Lightning", "Poison", "Life", "Chaos", "Aether", "LifeLeach", "ManaLeach"]);
// tooltip order: the game prints skill basics, weapon damage, then attributes family by family
const FAMILY = ["DamageAttributeAbsBase", "DamageAttribute", "DamageAttributeAbs", "DamageAttributeDur", "DamageAttributeAbsMod", "DamageAttributeDurMod",
  "DamageAttributeReflex", "RetaliationAttributeAbs", "RetaliationAttributeDur", "RetaliationAttributeAbsMod",
  "RetaliationAttributeDurMod", "RetaliationAttributeReflex", "CharAttributeVal", "CharAttributeMod", "CharAttribute",
  "DefenseAttributeAbs", "DefenseAttributeMod", "DefenseAttributeMisc", "DefenseAttribute"];
const famOf = (cls) => { const f = cls.split("_")[0]; const i = FAMILY.indexOf(f); return i < 0 ? FAMILY.length : i; };
const CLASSES = Object.entries(TA.classes).filter(([, c]) => c.display && TXT[c.display] != null)
  .sort((a, b) => famOf(a[0]) - famOf(b[0]));
// printed by skill-specific code we have not traced; their game tags are known (text_en)
const ELSEWHERE = { skillManaCost: ["SkillCostFormat", "ManaCost"], weaponDamagePct: ["SkillWeaponDamageFormat"],
  // "15% of Retaliation Damage added to Attack" (SkillRetaliationDamageFormat; in game on Shattering Blast, Counter Strike)
  retaliationDamagePct: ["SkillRetaliationDamageFormat"], petLimit: ["SkillPetLimit"],
  spawnObjectsTimeToLive: ["tagSkillPetTimeToLive"],
  damageAbsorption: ["SkillDamageAbsorption"], damageAbsorptionPercent: ["SkillDamageAbsorptionPercent"],
  // armor: GAME::DefenseAttribute_BaseProtectionAbsorption reads it (funcs_0006.c:5274); the tag name is assembled at run
  // time, so the item / bonus form is chosen here: "X Armor" on an item, "+X Armor" on a skill or devotion
  defensiveProtection: ["DefenseAbsorptionProtectionPlus"] };
const SKILL_ATTR = [["skillCooldownReduction", "SkillCooldownReduction"], ["skillCooldownReductionModifier", "SkillCooldownReductionModifier"],
  ["skillManaCostReduction", "SkillManaCostReduction"], ["skillManaCostReductionModifier", "SkillManaCostReductionModifier"],
  ["skillComboChargeSpendReduction", "SkillComboChargeSpendReduction"]];
const CONV = { Poison: "Acid", Life: "Vitality", Pierce: "Piercing" };   // in game: "100% Piercing Damage converted to Chaos Damage"
// refresh triggers -> tagRefreshSkillCondition<NN> (the autocast trigger numbering, as build-data TRIGGER_TAG)
const TRIGGER = { LowHealth: "01", LowMana: "02", HitByEnemy: "03", HitByMelee: "04", HitByProjectile: "05", CastBuff: "06",
  AttackEnemy: "07", OnEquip: "08", HitByCrit: "09", AttackEnemyCrit: "10", Block: "11", OnKill: "12" };
// a record path -> its skill name, for lines that name another skill (set by the caller: build-data has the skill table)
let skillNamer = () => null;
export const setSkillNamer = (fn) => { skillNamer = fn; };

const N = (v) => { const n = Number(v); return Number.isFinite(n) ? n : 0; };
const unprinted = new Map();   // field -> count: fields with a value that no game tooltip code reads (for review)

// A skill tooltip's print order (Skill::CreateUIParameterText; _gd_extract tools/skill_tooltip_order.py, code-cited):
// sections in a fixed order, and inside a store the order its Load creates the attributes. SEC maps a field to
// [section, place]; the basics follow FUN_10452b40 (funcs_0013.c:34582), the "specialized" lines CreateUISpecializedText2.
const SEC = new Map(), SECTION = Object.fromEntries(TA.skillSections.map((s, i) => [s, i]));
const BASIC_ORDER = ["skillChanceWeight", "lifeMonitorPercent", "skillManaCost", "skillActiveManaCost", "cooldownCharges",
  "skillCooldownTime", "skillActiveDuration", "projectileDuration", "skillTargetAngle", "skillTargetNumber", "projectileLaunchNumber",
  "projectilePiercing", "projectilePiercingChance", "beamNumber", "beamAngle", "skillTargetRadius", "explosionRadius", "projectileExplosionRadius", "waveDistance",
  "sparkMaxNumber", "projectileFragmentsLaunchNumberMin"];
BASIC_ORDER.forEach((f, i) => SEC.set(f, [SECTION.basics, i]));
["weaponDamagePct", "retaliationDamagePct", "petBurstSpawn", "skillLifePercent", "damageAbsorption", "damageAbsorptionPercent", "petLimit", "spawnObjectsTimeToLive"]
  .forEach((f, i) => SEC.set(f, [SECTION.specialized, i]));
SEC.set("onHitActivationChance", [SECTION.activation, 0]);
SEC.set("refreshDurationChance", [SECTION.refresh, 0]); SEC.set("refreshCooldownChance", [SECTION.refresh, 1]);
for (const [store, o] of Object.entries(TA.skillStoreOrder)) {
  const s = SECTION[store];
  (o.fields || []).forEach((f, i) => SEC.set(f, [s, i]));
  (o.classes || []).forEach((c, i) => Object.values((TA.classes[c] || {}).fields || {}).forEach((f) => SEC.has(f) || SEC.set(f, [s, i])));
}
SEC.set("defensiveProtection", [SECTION.defense, 0]);        // armor: DefenseAttribute_SkillProtectionAbsorption, first
// channelled skills cost energy per tick; the game prints it per second: cost / tick, tick = timeBetweenAttacks (ms,
// default 100) x 0.001 / the character's speed (Skill_AttackSpellBeam / Cone / RadiusSpin / RadiusGrow
// ::GetSkillModifierData, funcs_0012.c:51343 / 48664 / 45839 / 43452), at the player's base speed 1.25 (Flames of
// Ignaffar: 7 / (0.3 / 1.25) = 29.2 Energy Cost per Second, as in game); a modifier uses its base skill's tick
const TICK_CLASSES = new Set(["Skill_AttackSpellBeam", "Skill_AttackSpellCone", "Skill_AttackRadiusSpin", "Skill_AttackRadiusGrow"]);
const PLAYER_SPEED = AA.playerBase.malepc01.characterSpellCastSpeed;

// self: record paths of the skill and its base, which refresh lines do not name; modifier: the skill is a Skill_Modifier / SkillSecondary_PetModifier, whose basics print signed when above zero
// ("+5 Energy Cost": the FormatMod tags, funcs_0012.c:13535 / 13463); tickRec: the record whose class and
// timeBetweenAttacks set the energy tick (the skill itself, or a modifier's base)
export function tooltipLines(rec, { ranks = 0, skillClass = null, item = false, modifier = false, tickRec = null, self = [],
  pet = false } = {}) {
  const arr = (f) => { const v = rec[f]; if (v == null || typeof v === "string") return null;
    const a = Array.isArray(v) ? v.slice(0, ranks || v.length).map(N) : [N(v)];
    return a.every((x) => x === 0) ? null : a; };
  const scalar = (...fs) => fs.every((f) => rec[f] == null || !Array.isArray(rec[f]));
  const at = (a, i) => a[Math.min(i, a.length - 1)];
  const len = (...as) => Math.max(...as.filter(Boolean).map((a) => a.length));
  const used = new Set(), out = [];
  // ord: the item tooltip's place (weapon header: base damage 1, Armor Piercing 2, Attacks per Second 3; then the
  // attribute families; conversions after the damage families, before the character attributes, as the game lists them)
  let ord = 0;
  const line = (field, cat, fs, build) => {
    const args = [], ph = (a) => (args.push(a), args.length - 1);
    const t = build(ph);
    fs.forEach((f) => used.add(f));
    if (t) out.push({ field, cat, tpl: done(t), args, nx: 1, scalar: scalar(...fs), ord });
  };
  const ranged = (mn, mx) => mx && mx.some((v, i) => v > at(mn, i));
  const maxOf = (mn, mx) => Array.from({ length: len(mn, mx) }, (_, i) => Math.max(at(mn, i), at(mx, i)));

  // conversions (In/Out types are text; the game's line, its tag not traced)
  for (const sfx of ["", "2", "3"]) {
    const from = rec["conversionInType" + sfx], to = rec["conversionOutType" + sfx], pc = arr("conversionPercentage" + sfx);
    ["conversionInType", "conversionOutType", "conversionPercentage"].forEach((f) => used.add(f + sfx));
    ord = 10 + FAMILY.indexOf("CharAttributeVal") - 0.5;
    if (from && to && pc) line("conversion" + sfx, "conversion", [], (ph) =>
      `${OPEN}${ph(pc)}|0${CLOSE}% ${CONV[from] || from} Damage converted to ${CONV[to] || to} Damage`);
  }
  ord = 0;
  // skill basics, in the game's order. A modifier or transmuter prints every basic signed, and its Energy Reserved
  // (in-game screenshots 2026-12-23: Brimstone "+3 Energy Cost", Focused Gaze "+4 Second Skill Recharge" / "+5 Meter
  // Radius", Temper "+22 Energy Reserved", Undead Legion "+1 Summon Limit")
  const signed = modifier && !item;
  const plus = (t) => t.replace(new RegExp(`(?<!\\+)${OPEN}(\\d+)\\|(?!\\+)`, "g"), `${OPEN}$1|+`);   // a "+" tag keeps its own
  const basic = (f, tags, cat = "skill", scale = null) => { let v = arr(f); used.add(f); if (!v) return;
    if (scale) v = v.map((x) => x * scale);
    line(f, cat, [f], (ph) => { const i = ph(v); const t = tags.length > 1 ? gd(tags[0], [i, word(tags[1])]) : gd(tags[0], [i]);
      return signed && cat === "skill" ? plus(t) : t; }); };
  const tr = tickRec || rec, tick = TICK_CLASSES.has(tr.Class) ? (N(tr.timeBetweenAttacks) || 100) * 0.001 / PLAYER_SPEED : 0;
  basic("skillManaCost", tick ? ["SkillCostFormat", "ManaCostPerSecond"] : ELSEWHERE.skillManaCost, "skill", tick ? 1 / tick : null);
  for (const b of TA.skillBasics) basic(b.field, b.tags);
  // pass-through: the projectile loaders read "projectilePiercingChance" (funcs_0013.c:36739) besides the basics
  // "projectilePiercing" (34437); same line (Chilling Rounds: "100% Chance to pass through Enemies")
  basic("projectilePiercingChance", ["ProjectilePiercingChance"]);
  // fragments: FUN_10456690 (funcs_0013.c:36767) after the basics, "2 - 3 Fragments" (ProjectileFragmentsLaunchNumberMinMax)
  { const mn = arr("projectileFragmentsLaunchNumberMin"), mx = arr("projectileFragmentsLaunchNumberMax");
    ["projectileFragmentsLaunchNumberMin", "projectileFragmentsLaunchNumberMax"].forEach((f) => used.add(f));
    if (mn || mx) line("projectileFragmentsLaunchNumberMin", "skill", ["projectileFragmentsLaunchNumberMin", "projectileFragmentsLaunchNumberMax"],
      (ph) => (mx && ranged(mn || [0], mx) ? gd("ProjectileFragmentsLaunchNumberMinMax", [ph(mn || [0]), ph(maxOf(mn || [0], mx))])
        : gd("ProjectileFragmentsLaunchNumber", [ph(mn || mx)]))); }
  // Chance of Activating (CreateUISpecializedText1: SkillActivationChance through SkillPercentFormat, funcs_0011.c:76661)
  { const v = arr("onHitActivationChance"); used.add("onHitActivationChance");
    if (v) line("onHitActivationChance", "skill", ["onHitActivationChance"], (ph) => gd("SkillPercentFormat", [ph(v), word("SkillActivationChance")])); }
  // healing: CreateUISpecializedText2 picks tagBonusLifePercentAbs "Restores 6% + 250 Health" when both are set, else
  // tagBonusLifePercent / tagBonusLifeAbs (string pushes 0x103b8fba-0x103b9494; fields at funcs_0013.c:34460-34470)
  { const pc = arr("skillLifePercent"), ab = arr("skillLifeBonus"); used.add("skillLifePercent"); used.add("skillLifeBonus");
    if (pc || ab) line("skillLifePercent", "skill", ["skillLifePercent", "skillLifeBonus"], (ph) =>
      pc && ab ? gd("tagBonusLifePercentAbs", [ph(pc), ph(ab)]) : pc ? gd("tagBonusLifePercent", [ph(pc)]) : gd("tagBonusLifeAbs", [ph(ab)])); }
  // radius: the skill class names its tag (GetTargetRadiusTag / GetExplosionRadiusTag)
  // skillClass may list classes, outermost first: the tree's wrapper record (a toggled aura, a pet modifier) is the Skill
  // object that prints the tooltip, so its radius tag wins (Aura of Censure: Skill_BuffRadiusToggled -> Meter Radius)
  const rt = [].concat(skillClass || []).map((c) => TA.radiusTags[c]).find(Boolean) || {}, base = TA.radiusTags.Skill || {};
  basic("skillTargetRadius", ["SkillDistanceFormat", rt.GetTargetRadiusTag || base.GetTargetRadiusTag || "TargetRadius"]);
  for (const f of ["explosionRadius", "projectileExplosionRadius"])
    basic(f, ["SkillDistanceFormat", rt.GetExplosionRadiusTag || base.GetExplosionRadiusTag || "ExplosionRadius"]);
  // weapon damage: a pet's attack prints "% Pet Basic Attack Damage" (SkillWeaponDamagePetFormat); the player's prints
  // "% Main Hand Damage (min - max)" with the equipped weapon's range (SkillWeaponDamageMainhandFormat, in game
  // 2026-12-23); the card fills WMIN / WMAX, or falls back to the plain "% Weapon Damage" form with no weapon
  const wtag = pet ? ["SkillWeaponDamagePetFormat"] : ["SkillWeaponDamageFormat"];
  // "Summons 3" per cast (SkillPetBurstSpawn; a modifier "+1 Summons", SkillPetBurstSpawnsMod; in game: Thermite Mine,
  // Raise Skeletons, Wind Devil, 2026-12-23)
  if (signed || (arr("petBurstSpawn") || []).some((x) => x > 1)) basic("petBurstSpawn", [signed ? "SkillPetBurstSpawnsMod" : "SkillPetBurstSpawn"]);
  used.add("petBurstSpawn");
  // a plain summon with a limit of 1 prints no limit; a modifier's "+1 Summon Limit" does (in game 2026-12-23: Summon
  // Hellhound has none, Undead Legion "+1 Summon Limit")
  if (!signed && (arr("petLimit") || []).every((x) => x === 1)) used.add("petLimit");
  for (const [f, tags] of Object.entries(ELSEWHERE)) if (f !== "skillManaCost" && !(f === "petLimit" && used.has(f)))
    basic(f, f === "defensiveProtection" && item ? ["DefenseAbsorptionProtection"] : f === "weaponDamagePct" ? wtag : tags,
      /^(weapon|retaliation)DamagePct$/.test(f) ? "offense" : f === "defensiveProtection" ? "defense" : "skill");
  // skill cost / cooldown cuts (DAT-30): GAME::SkillAttributeVal_* / SkillAttributeMod_* read a value and a chance field
  // and print the display tag the ctor names (SkillAttributeVal_CooldownReduction @ 0x10430050, funcs_0013.c:2858;
  // _ManaCostReduction @ 0x10430080; _ComboChargeSpendReduction @ 0x104300e0; anchors.txt:427-525). With a chance the
  // line reads "N% Chance of" first (Reprisal: a reset chance; Tremor has none: Forcewave loses its cooldown).
  for (const [f, tag] of SKILL_ATTR) {
    const v = arr(f), ch = arr(f + "Chance");
    used.add(f); used.add(f + "Chance");
    if (v) line(f, "skill", [f, f + "Chance"], (ph) => {
      const t = gd(tag, [ph(v)]);
      return ch ? gd("tagChanceOf", [ph(ch)]) + t : t;
    });
  }

  // a weapon's Armor Piercing: DamageAttribute_BasePhysical reads offensivePierceRatioMin with the base Physical
  // (LoadFromTable @ 0x10152eb0) and prints DamageBasePierceRatio (CreateText @ 0x10152f50)
  ord = 2; basic("offensivePierceRatioMin", ["DamageBasePierceRatio"], "offense");
  // attack speed: the game prints (1 + characterBaseAttackSpeed) x the player's base attack speed x the weapon type's
  // attack animation rate, fps / frames (CharAttributeVal_BaseAttackSpeed::CreateText @ 0x10096090; Tarnished Howdah
  // 0.95 x 1.25 x 30/21 = 1.70 as in game); the raw record value is not attacks per second
  used.add("characterBaseAttackSpeed");
  const aset = item && ANIM_SET[rec.Class] && AA.sets.anm_malepc[ANIM_SET[rec.Class]];
  if (aset) {
    ord = 3;
    const aps = Math.round((1 + N(rec.characterBaseAttackSpeed)) * AA.playerBase.malepc01.characterAttackSpeed * aset.meanRate * 100) / 100;
    line("attacksPerSecond", "offense", [], (ph) => gd("tagAttackSpeed", [ph([aps])]));
  }

  // attribute classes
  for (const [cls, c] of CLASSES) {
    if (cls === "CharAttributeVal_BaseAttackSpeed") continue;
    ord = /^DamageAttribute(AbsBase)?$/.test(cls.split("_")[0]) ? 1 : 10 + famOf(cls);
    const F = c.fields, fam = cls.split("_")[0], kind = cls.split("_").slice(1).join("_");
    const own = Object.values(F).filter((f) => !/XOR$|Global$/.test(f));
    const mn = arr(F.min || F.value || F.modifier), mx = F.max ? arr(F.max) : null;
    const dm = F.durModifier ? arr(F.durModifier) : null;
    if (!mn && !dm) continue;
    const ch = F.chance ? arr(F.chance) : null;
    const cat = /^Char/.test(fam) ? "support" : /^Defense/.test(fam) ? "defense" : /Reflex/.test(fam) ? "cc"
      : /Dur/.test(fam) ? "dot" : /^Retaliation/.test(fam) ? "defense" : "offense";
    line(F.min || F.value || F.modifier || F.durModifier, cat, own, (ph) => {
      let t = "";
      const rng = mn && ranged(mn, mx);
      if (/Dur$/.test(fam) && mn) {                                  // timed: damage over time or a timed debuff
        const dur = F.durMin ? arr(F.durMin) : null;
        const dot = DOT_DAMAGE.has(kind);
        const tot = (a) => (dot && dur ? Array.from({ length: len(a, dur) }, (_, i) => at(a, i) * at(dur, i)) : a);
        const num = rng ? gd("DamageRangeFormat", [ph(tot(mn)), ph(tot(maxOf(mn, mx)))]) : gd("DamageSingleFormat", [ph(tot(mn))]);
        // a 1-second damage over time reads "per Second" (tagPerSecond; in game: Bloody Pox "6 Bleeding Damage per
        // Second", Iskandra's "6 Energy Leech per Second", 2026-12-23)
        const perSec = dot && dur && dur.every((x) => x === 1);
        t = num + gd(c.display) + (perSec ? gd("tagPerSecond") : dur ? gd(dot ? "DamageSingleFormatTime" : "DamageFixedSingleFormatTime", [ph(dur)]) : "");
      } else if ((/Reflex$/.test(fam) || /\w[^{]*\{%t0\}$/.test(String(TXT[c.display]).replace(/\{\^[A-Za-z]\}/g, ""))) && mn) {
        // crowd control: "Stun target for N Seconds"; a tag ending in its time slot after the text (Disrupt, Confuse,
        // Terrify, Control: DamageAttributeAbs_*) is the same timed form; "{%t0} Fire Damage" leads with its number
        const secs = rng ? gd("DamageFixedRangeFormatTime", [ph(mn), ph(maxOf(mn, mx))]) : gd("DamageFixedSingleFormatTime", [ph(mn)]);
        t = gd(c.display, [secs]);
      } else if (mn) {
        // a text slot ({%t0}, base weapon damage: DamageAttributeAbsBase_*) takes the range as text, "268-426"
        const textSlot = /%t0/.test(String(TXT[c.display]));
        t = rng && TXT[c.display + "R"] != null ? gd(c.display + "R", [ph(mn), ph(maxOf(mn, mx))])
          : rng && textSlot ? gd(c.display, [gd("DamageRangeFormat", [ph(mn), ph(maxOf(mn, mx))])]) : gd(c.display, [ph(mn)]);
        if (!hasArg(t) && /^[%\s]/.test(String(TXT[c.display]).replace(/\{\^[A-Za-z]\}/g, "")))   // "% Reduced ...": number first
          t = (rng ? gd("DamageRangeFormat", [ph(mn), ph(maxOf(mn, mx))]) : gd("DamageSingleFormat", [ph(mn)])) + t;
      }
      if (dm) t += t ? gd("ImprovedTimeFormat", [ph(dm)]) : gd("IncreasedDuration", [ph(dm), ""]);
      // the chance prefix is the class's GetChanceTag: tagChanceOf, Freeze tagChanceTo (funcs_0005.c:1499)
      // a taunt prints "Generate Additional Threat" in a skill tooltip (DamageThreat; in game on Ember Claw, 2026-12-23)
      if (F.min === "offensiveTauntMin" && pet) t = gd("DamageThreat");   // the player's own skills keep "Taunt target" (War Cry)
      if (ch && t) t = gd(c.chanceTag || "tagChanceOf", [ph(ch)]) + t;
      if (signed && own.includes("characterManaLimitReserve")) t = plus(t);
      return t;
    });
  }
  // refresh lines (Skill::CreateUIParameterText section 12, funcs_0011.c:75286 / 75351; fields funcs_0013.c:34494-34502,
  // trigger / skill funcs_0012.c:1104-1144): "3% Chance on Attack to extend duration by 0.8 Seconds". The chance part is
  // SkillAutoCastController::GetRefreshTag, tagRefreshSkillCondition<trigger>; a Max adds "(Max N)", a named skill "of X"
  for (const [kind, f] of [["Duration", "refreshDuration"], ["Cooldown", "refreshCooldown"]]) {
    const ch = arr(f + "Chance"), amt = arr(f + "Amount"), mx = kind === "Duration" ? arr(f + "Max") : null;
    [f + "Chance", f + "Amount", f + "Max"].forEach((x) => used.add(x));
    const cond = TRIGGER[rec[f + "Trigger"]] || "07", ref = String(rec[f + "Skill"] || "").toLowerCase();
    // the skill itself or a modifier's base is not named (Steel Resolve names Word of Renewal; the game prints "extend duration by")
    const other = ref && !self.some((p) => p && p.toLowerCase() === ref) && skillNamer(rec[f + "Skill"]);
    if (ch && amt) line(f + "Chance", "skill", [f + "Chance", f + "Amount", f + "Max"], (ph) => {
      const t0 = gd(`tagRefreshSkillCondition${cond}`, [ph(ch)]).trim(), sec = word("tagSeconds");
      const tag = `tagSkill${kind}Refresh${other ? "Name" : ""}${mx ? "Max" : ""}`;
      const a = other ? [t0, other, ph(amt), sec] : [t0, ph(amt), sec];
      return gd(tag, mx ? [...a, ph(mx), sec] : a);
    });
  }
  // racial bonuses: FUN_10362850 (funcs_0011.c:5018, fields loaded at funcs_0011.c:4708) prints each kind once per race
  // in racialBonusRace, the race named by its plural tag (GameEngine::GetMonsterRaceTagPlural; InitializeMonsterRaceMap
  // keys "Race%03u" to "tag" + it + "P", funcs_0007.c:61871): "+3% Damage to Chthonics", "2% Less Damage from Eldritch"
  const races = [].concat(rec.racialBonusRace || []).filter((r) => typeof r === "string" && r);
  ord = 10 + FAMILY.length;
  for (const [f, tag] of [["racialBonusPercentDamage", "RacialBonusPercentDamage"], ["racialBonusAbsoluteDamage", "RacialBonusAbsoluteDamage"],
    ["racialBonusPercentDefense", "RacialBonusPercentDefense"], ["racialBonusAbsoluteDefense", "RacialBonusAbsoluteDefense"]]) {
    const v = arr(f); used.add(f);
    if (v) for (const r of races) line(f, /Defense$/.test(f) ? "defense" : "offense", [f], (ph) => gd(tag, [ph(v), word(`tag${r}P`) || r]));
  }
  used.add("racialBonusRace");
  // anything left with a value is a field the game's tooltip code never reads
  for (const f of Object.keys(rec)) if (!used.has(f) && arr(f) && !TA.byField[f]) unprinted.set(f, (unprinted.get(f) || 0) + 1);
  if (item) out.sort((a, b) => a.ord - b.ord);       // stable: the game's order within a place
  else {                                               // a skill: the game's section and store order (SEC)
    const key = (l) => /^conversion/.test(l.field) ? [SECTION.conversion, +l.field.slice(10) || 0]
      : /^racialBonus/.test(l.field) ? [SECTION.racial, 0] : SEC.get(l.field) || (unordered.add(l.field), [SECTION.refresh, 0]);
    out.sort((a, b) => { const x = key(a), y = key(b); return x[0] - y[0] || x[1] - y[1]; });
  }
  for (const l of out) delete l.ord;
  return out;
}
const unordered = new Set();   // printed skill fields with no place in the game's order (for review)
export const unorderedFields = () => [...unordered].sort();
export const unprintedFields = () => [...unprinted.entries()].sort((a, b) => b[1] - a[1]);
