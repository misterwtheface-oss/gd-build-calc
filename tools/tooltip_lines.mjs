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
  s = s.replace(/([+-]?)%([+-]?)(?:\.(\d))?([tfds])(\d)(%?)/g, (m, a, b, p, ty, ix, pc) => {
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
const ELSEWHERE = { skillManaCost: ["SkillCostFormat", "ManaCost"], weaponDamagePct: ["SkillWeaponDamageFormat"], petLimit: ["SkillPetLimit"],
  spawnObjectsTimeToLive: ["tagSkillPetTimeToLive"], skillLifePercent: ["SkillLifePercent"], skillLifeBonus: ["SkillLifeBonus"],
  damageAbsorption: ["SkillDamageAbsorption"], damageAbsorptionPercent: ["SkillDamageAbsorptionPercent"],
  // armor: GAME::DefenseAttribute_BaseProtectionAbsorption reads it (funcs_0006.c:5274); the tag name is assembled at run
  // time, so the item / bonus form is chosen here: "X Armor" on an item, "+X Armor" on a skill or devotion
  defensiveProtection: ["DefenseAbsorptionProtectionPlus"] };
const SKILL_ATTR = [["skillCooldownReduction", "SkillCooldownReduction"], ["skillCooldownReductionModifier", "SkillCooldownReductionModifier"],
  ["skillManaCostReduction", "SkillManaCostReduction"], ["skillManaCostReductionModifier", "SkillManaCostReductionModifier"],
  ["skillComboChargeSpendReduction", "SkillComboChargeSpendReduction"]];
const CONV = { Poison: "Acid", Life: "Vitality" };

const N = (v) => { const n = Number(v); return Number.isFinite(n) ? n : 0; };
const unprinted = new Map();   // field -> count: fields with a value that no game tooltip code reads (for review)

export function tooltipLines(rec, { ranks = 0, skillClass = null, item = false } = {}) {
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
  // skill basics, in the game's order
  const basic = (f, tags, cat = "skill") => { const v = arr(f); used.add(f); if (!v) return;
    line(f, cat, [f], (ph) => { const i = ph(v); return tags.length > 1 ? gd(tags[0], [i, word(tags[1])]) : gd(tags[0], [i]); }); };
  basic("skillManaCost", ELSEWHERE.skillManaCost);
  for (const b of TA.skillBasics) basic(b.field, b.tags);
  // radius: the skill class names its tag (GetTargetRadiusTag / GetExplosionRadiusTag)
  const rt = (TA.radiusTags[skillClass] || {}), base = TA.radiusTags.Skill || {};
  basic("skillTargetRadius", ["SkillDistanceFormat", rt.GetTargetRadiusTag || base.GetTargetRadiusTag || "TargetRadius"]);
  for (const f of ["explosionRadius", "projectileExplosionRadius"])
    basic(f, ["SkillDistanceFormat", rt.GetExplosionRadiusTag || base.GetExplosionRadiusTag || "ExplosionRadius"]);
  for (const [f, tags] of Object.entries(ELSEWHERE)) if (f !== "skillManaCost")
    basic(f, f === "defensiveProtection" && item ? ["DefenseAbsorptionProtection"] : tags,
      f === "weaponDamagePct" ? "offense" : f === "defensiveProtection" ? "defense" : "skill");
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
        t = num + gd(c.display) + (dur ? gd(dot ? "DamageSingleFormatTime" : "DamageFixedSingleFormatTime", [ph(dur)]) : "");
      } else if (/Reflex$/.test(fam) && mn) {                        // crowd control: "Stun target for N Seconds"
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
      if (ch && t) t = gd("tagChanceOf", [ph(ch)]) + t;
      return t;
    });
  }
  // anything left with a value is a field the game's tooltip code never reads
  for (const f of Object.keys(rec)) if (!used.has(f) && arr(f) && !TA.byField[f]) unprinted.set(f, (unprinted.get(f) || 0) + 1);
  if (item) out.sort((a, b) => a.ord - b.ord);       // stable: the game's order within a place
  for (const l of out) delete l.ord;
  return out;
}
export const unprintedFields = () => [...unprinted.entries()].sort((a, b) => b[1] - a[1]);
