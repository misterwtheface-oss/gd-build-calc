// skill_lines.mjs - a skill record's stats as the game's tooltip lines (DAT-9).
//
// The game words every tooltip line from a format string in text_en (DamageFireR "{%t0}-{%t1} Fire Damage",
// DamageDurationFire " Burn Damage" + DamageSingleFormatTime " over {%.1f0} Seconds", DamageStun "Stun target",
// tagChanceOf "{%.1f0}% Chance of ", tagDamageModifierDamageMult "Total Damage Modified by {%.0f0}%" ...); which
// record fields feed which string lives in the game's program, so this table is that link, in the game's words.
// A line is { field, cat, tpl, args, scalar?, nx }: tpl holds {i} (integer) / {i:1} (one decimal) placeholders for
// args[i] (per-rank arrays); nx = how many leading args the next-rank preview shows. Values are the record's own;
// the one derived number is a damage-over-time total = per-second value x duration (the game prints the total).
// Fields the game never prints (projectile speeds, beam widths, tints) are dropped; anything not covered here falls
// back to the labels.json name (`fallback` lists them for review).

const DMG = { Physical: "Physical", Pierce: "Piercing", Fire: "Fire", Cold: "Cold", Lightning: "Lightning", Poison: "Acid",
  Life: "Vitality", Aether: "Aether", Chaos: "Chaos", Elemental: "Elemental", Bleeding: "Bleeding" };
const DOT = { Physical: "Internal Trauma", Fire: "Burn Damage", Cold: "Frostburn Damage", Lightning: "Electrocute Damage",
  Poison: "Poison Damage", Life: "Vitality Decay Damage", Bleeding: "Bleeding Damage" };
const DOT_NAME = { Physical: "Internal Trauma", Fire: "Burn", Cold: "Frostburn", Lightning: "Electrocute", Poison: "Poison",
  Life: "Vitality Decay", Bleeding: "Bleeding" };
// timed debuffs (offensiveSlow<X>Min + DurationMin): DamageDuration<X>
const SLOW = { AttackSpeed: "{0}% Slower Enemy Attack", RunSpeed: "{0}% Slower target Movement", TotalSpeed: "{0}% Slow target",
  SpellCastSpeed: "{0}% Slower target Casting", OffensiveAbility: "{0} Reduced target's Offensive Ability",
  DefensiveAbility: "{0} Reduced target's Defensive Ability", OffensiveReduction: "{0} Reduced target's Physical Damage",
  DefensiveReduction: "{0} Reduced target's Armor", ManaLeach: "{0} Energy Leech", LifeLeach: "{0} Life Leech" };
// crowd control: Damage<X> "Stun target" + " for N Seconds"
const CC = { Stun: "Stun target", Knockdown: "Knockdown target", Freeze: "Freeze target", Petrify: "Petrify target",
  Trap: "Immobilize target", Fear: "Terrify target", Confusion: "Confuse target", Disruption: "Disrupt target's skills",
  Sleep: "Sleep target", Convert: "Control target's mind" };
const RES = { Total: "Resistances", Physical: "Physical Resistance", Elemental: "Elemental Resistances", Fire: "Fire Resistance",
  Cold: "Cold Resistance", Lightning: "Lightning Resistance", Poison: "Acid Resistance", Life: "Vitality Resistance",
  Pierce: "Pierce Resistance", Aether: "Aether Resistance", Chaos: "Chaos Resistance", Bleeding: "Bleeding Resistance" };
const RETAL = { Physical: "Physical Damage Retaliation", Pierce: "Piercing Retaliation", Fire: "Fire Retaliation",
  Cold: "Cold Retaliation", Lightning: "Lightning Retaliation", Poison: "Acid Retaliation", Life: "Vitality Retaliation",
  Aether: "Aether Retaliation", Chaos: "Chaos Retaliation", Elemental: "Elemental Retaliation" };
// one-field lines: field -> [template, cat]
const ONE = {
  skillCooldownTime: ["{0:1} Second Skill Recharge", "skill"], skillManaCost: ["{0} Energy Cost", "skill"],
  characterManaLimitReserve: ["{0} Energy Reserved", "skill"], skillActiveDuration: ["{0:1} Second Duration", "skill"],
  skillTargetRadius: ["{0:1} Meter Radius", "skill"], explosionRadius: ["{0:1} Meter Radius", "skill"],
  projectileExplosionRadius: ["{0:1} Meter Radius", "skill"], skillTargetNumber: ["{0} Target Maximum", "skill"],
  skillProjectileNumber: ["{0} Projectile(s)", "skill"], numProjectiles: ["{0} Projectile(s)", "skill"],
  projectilePiercingChance: ["{0}% Chance to pass through Enemies", "skill"], weaponDamagePct: ["{0}% Weapon Damage", "offense"],
  petLimit: ["{0} Summon Limit", "skill"], spawnObjectsTimeToLive: ["Lives for {0:1} Seconds", "skill"],
  lifeMonitorPercent: ["Activates when Health drops below {0}%", "skill"], cooldownCharges: ["{0} Charges", "skill"],
  damageAbsorption: ["{0} Damage Absorption", "defense"], damageAbsorptionPercent: ["{0}% Damage Absorption", "defense"],
  skillLifePercent: ["{0:1}% Health Restored", "defense"], skillLifeBonus: ["{0} Health Restored", "defense"],
  defensiveAllMaxResist: ["+{0}% Max All Resistances", "defense"], defensiveBlockModifier: ["+{0}% Shield Block Chance", "defense"],
  defensiveBlockAmountModifier: ["+{0}% Shield Damage Blocked", "defense"],
  characterDefensiveBlockRecoveryReduction: ["-{0}% Shield Recovery Time", "defense"],
  characterEnergyAbsorptionPercent: ["+{0}% Energy Absorbed from Enemy Spells", "defense"],
  offensiveCritDamageModifier: ["+{0}% Crit Damage", "offense"], offensiveDamageMultModifier: ["Total Damage Modified by {0}%", "offense"],
  offensiveTotalDamageModifier: ["+{0}% to All Damage", "offense"], offensiveLifeLeechMin: ["{0}% of Attack Damage converted to Health", "offense"],
  offensiveTauntMin: ["Taunt target", "cc"], retaliationTotalDamageModifier: ["+{0}% to All Retaliation Damage", "defense"],
  retaliationDamageMultModifier: ["Total Retaliation Damage Modified by {0}%", "defense"],
  retaliationDamagePct: ["{0}% of Retaliation Damage added to Attack", "offense"],
  onHitActivationChance: ["{0}% Chance to activate", "skill"],
  projectileFragmentsLaunchNumberMin: null,      // handled as a pair below
};
// never printed by the game: motion, geometry, visuals and engine timing
const HIDDEN = new Set(["beamNumber", "beamThickness", "dropHeight", "dropRadius", "dropVariation", "endRadiusMultiplier", "endWidth",
  "startWidth", "expansionTime", "headVelocity", "tailVelocity", "tailTravelSpeed", "travelSpeed", "linkDelay", "maxMoveRatio",
  "maxRange", "newBeamDelay", "petBurstSpawn", "petPadding", "rotationSpeedMultiplier", "skillChanceWeight", "skillWeaponTintRed",
  "skillWeaponTintGreen", "skillWeaponTintBlue", "spawnObjectWeights", "spawnObjectWeights2", "spawnObjectWeights3",
  "spawnObjectWeights4", "sparkGap", "timeBetweenAttacks", "timeBetweenGrow", "waveDepth", "waveEndWidth", "waveStartWidth",
  "waveTime", "waveDistance", "tetherDelay", "tetherThickness", "radiusIncrement", "radiusEffectSize", "projectileLaunchRotation",
  "projectilePeriod", "skillProjectileHitTimeToLive", "skillProjectileMissTimeToLive", "secondarySkillDistance", "activeSkillSet",
  "duration", "skillTargetInterval", "skillChargeMultipliers", "modSpawnObjectsTimeToLive", "skillTargetAngle",
  "projectileDamageRange1Max", "projectileDamageRange1Scale", "projectileDamageRange2Min", "projectileDamageRange2Max",
  "projectileDamageRange2Scale", "projectileDamageRange3Min", "projectileDamageRange3Max", "projectileDamageRange3Scale"]);

const CONV = { Poison: "Acid", Life: "Vitality" };
const N = (v) => { const n = Number(v); return Number.isFinite(n) ? n : 0; };
const fallback = new Map();   // field -> count, for review

export function skillLines(rec, ranks, labelOf) {
  const arr = (f) => { const v = rec[f]; if (v == null) return null; const a = Array.isArray(v) ? v.slice(0, ranks || v.length).map(N) : [N(v)];
    return a.every((x) => x === 0) ? null : a; };
  const scalarOf = (...fs) => fs.every((f) => rec[f] == null || !Array.isArray(rec[f]));
  const used = new Set(), out = [];
  const take = (...fs) => fs.forEach((f) => used.add(f));
  const len = (...as) => Math.max(...as.filter(Boolean).map((a) => a.length));
  const at = (a, i) => (a ? a[Math.min(i, a.length - 1)] : 0);
  const zip = (n, fn) => Array.from({ length: n }, (_, i) => fn(i));
  // chance prefix: "25% Chance of " (tagChanceOf)
  const chanced = (cf, line) => { const c = arr(cf); take(cf); if (!c) return line;
    return { ...line, tpl: `{${line.args.length}}% Chance of ${line.tpl}`, args: [...line.args, c] }; };
  const push = (line, ...fs) => { take(...fs); out.push({ nx: 1, ...line, scalar: scalarOf(...fs) }); };

  // conversions: "100% Fire Damage converted to Chaos Damage" (In/Out types are text, Percentage per rank)
  for (const sfx of ["", "2", "3"]) {
    const from = rec["conversionInType" + sfx], to = rec["conversionOutType" + sfx], pc = arr("conversionPercentage" + sfx);
    take("conversionInType" + sfx, "conversionOutType" + sfx, "conversionPercentage" + sfx);
    if (from && to && pc) push({ field: "conversion" + sfx, cat: "conversion",
      tpl: `{0}% ${CONV[from] || from} Damage converted to ${CONV[to] || to} Damage`, args: [pc] }, "conversionPercentage" + sfx);
  }
  for (const t of Object.keys(DMG)) {
    // direct damage: "a-b Fire Damage"
    const mn = arr(`offensive${t}Min`), mx = arr(`offensive${t}Max`);
    if (mn) {
      const line = mx && mx.some((v, i) => v > at(mn, i))
        ? { field: `offensive${t}Min`, cat: "offense", tpl: `{0}-{1} ${DMG[t]} Damage`, args: [mn, zip(len(mn, mx), (i) => Math.max(at(mn, i), at(mx, i)))], nx: 2 }
        : { field: `offensive${t}Min`, cat: "offense", tpl: `{0} ${DMG[t]} Damage`, args: [mn] };
      push(chanced(`offensive${t}Chance`, line), `offensive${t}Min`, `offensive${t}Max`);
    } else take(`offensive${t}Max`);
    const mod = arr(`offensive${t}Modifier`);
    if (mod) push(chanced(`offensive${t}ModifierChance`, { field: `offensive${t}Modifier`, cat: "offense", tpl: `+{0}% ${DMG[t]} Damage`, args: [mod] }), `offensive${t}Modifier`);
    // damage over time: "633 Burn Damage over 3 Seconds" (record = per second; the game prints the total)
    if (DOT[t]) {
      const s = `offensiveSlow${t}`, dmn = arr(`${s}Min`), dmx = arr(`${s}Max`), dur = arr(`${s}DurationMin`);
      if (dmn) {
        const n = len(dmn, dur), tot = (a) => zip(n, (i) => at(a, i) * (dur ? at(dur, i) : 1));
        const ranged = dmx && dmx.some((v, i) => v > at(dmn, i));
        const line = dur
          ? { field: `${s}Min`, cat: "dot", tpl: ranged ? `{0}-{1} ${DOT[t]} over {2:1} Seconds` : `{0} ${DOT[t]} over {1:1} Seconds`,
              args: ranged ? [tot(dmn), tot(zip(n, (i) => Math.max(at(dmn, i), at(dmx, i)))), dur] : [tot(dmn), dur], nx: ranged ? 2 : 1 }
          : { field: `${s}Min`, cat: "dot", tpl: `{0} ${DOT[t]} per Second`, args: [dmn] };
        push(chanced(`${s}Chance`, line), `${s}Min`, `${s}Max`, `${s}DurationMin`, `${s}DurationMax`, `${s}XOR`);
      } else take(`${s}Max`, `${s}DurationMin`, `${s}DurationMax`, `${s}XOR`, `${s}Chance`);
      const dm = arr(`${s}Modifier`), dd = arr(`${s}DurationModifier`);
      if (dm) push({ field: `${s}Modifier`, cat: "dot", tpl: `+{0}% ${DOT_NAME[t]} Damage`, args: [dm] }, `${s}Modifier`);
      if (dd) push({ field: `${s}DurationModifier`, cat: "dot", tpl: `+{0}% ${DOT_NAME[t]} Duration`, args: [dd] }, `${s}DurationModifier`);
    }
    // retaliation
    if (RETAL[t]) {
      const r = arr(`retaliation${t}Min`);
      if (r) push({ field: `retaliation${t}Min`, cat: "defense", tpl: `{0} ${RETAL[t]}`, args: [r] }, `retaliation${t}Min`, `retaliation${t}Max`);
      const rm = arr(`retaliation${t}Modifier`);
      if (rm) push({ field: `retaliation${t}Modifier`, cat: "defense", tpl: `+{0}% ${RETAL[t]}`, args: [rm] }, `retaliation${t}Modifier`);
    }
  }
  // timed debuffs
  for (const [k, tpl] of Object.entries(SLOW)) {
    const s = `offensiveSlow${k}`, v = arr(`${s}Min`), d = arr(`${s}DurationMin`);
    if (!v) { take(`${s}DurationMin`, `${s}Chance`); continue; }
    push(chanced(`${s}Chance`, { field: `${s}Min`, cat: "cc", tpl: tpl + (d ? " for {1:1} Seconds" : ""), args: d ? [v, d] : [v] }),
      `${s}Min`, `${s}Max`, `${s}DurationMin`, `${s}DurationMax`);
  }
  // fumble / impaired aim / damage and resistance reductions (value + duration)
  const timed = (f, tpl, cat = "cc") => { const v = arr(`${f}Min`), d = arr(`${f}DurationMin`);
    if (v) push(chanced(`${f}Chance`, { field: `${f}Min`, cat, tpl: tpl + (d ? " for {1:1} Seconds" : ""), args: d ? [v, d] : [v] }),
      `${f}Min`, `${f}Max`, `${f}DurationMin`, `${f}DurationMax`);
    else take(`${f}DurationMin`, `${f}Chance`); };
  timed("offensiveFumble", "{0}% Chance for target to Fumble attacks");
  timed("offensiveProjectileFumble", "{0}% Chance of Impaired Aim to target");
  timed("offensiveTotalDamageReductionPercent", "{0}% Reduced target's Damage");
  timed("offensiveTotalDamageReductionAbsolute", "{0} Reduced target's Damage");
  timed("offensivePhysicalReductionPercent", "{0}% Reduced target's Physical Damage");
  timed("offensiveElementalReductionPercent", "{0}% Reduced target's Elemental Damage");
  for (const [t, nm] of Object.entries(RES)) {
    timed(`offensive${t}ResistanceReductionAbsolute`, `{0} Reduced target's ${nm}`, "resist");
    timed(`offensive${t}ResistanceReductionPercent`, `{0}% Reduced target's ${nm}`, "resist");
  }
  // crowd control: "25% Chance to Stun target for 1.5 Seconds"
  for (const [k, verb] of Object.entries(CC)) {
    const mn = arr(`offensive${k}Min`), mx = arr(`offensive${k}Max`);
    if (!mn) { take(`offensive${k}Max`, `offensive${k}Chance`); continue; }
    const ranged = mx && mx.some((v, i) => v > at(mn, i));
    push(chanced(`offensive${k}Chance`, { field: `offensive${k}Min`, cat: "cc",
      tpl: ranged ? `${verb} for {0:1}-{1:1} Seconds` : `${verb} for {0:1} Seconds`, args: ranged ? [mn, mx] : [mn], nx: ranged ? 2 : 1 }),
      `offensive${k}Min`, `offensive${k}Max`);
    const m = arr(`offensive${k}Modifier`);
    if (m) push({ field: `offensive${k}Modifier`, cat: "cc", tpl: `+{0}% ${k} Duration`, args: [m] }, `offensive${k}Modifier`);
  }
  // percent of current health, fragments
  const pl = arr("offensivePercentCurrentLifeMin"), plx = arr("offensivePercentCurrentLifeMax");
  const plr = plx && plx.some((v, i) => v > at(pl || [], i));
  if (pl) push(chanced("offensivePercentCurrentLifeChance", { field: "offensivePercentCurrentLifeMin", cat: "offense",
    tpl: plr ? "{0}-{1}% Reduction to Enemy's Health" : "{0}% Reduction to Enemy's Health",
    args: plr ? [pl, zip(len(pl, plx), (i) => Math.max(at(pl, i), at(plx, i)))] : [pl], nx: plr ? 2 : 1 }),
    "offensivePercentCurrentLifeMin", "offensivePercentCurrentLifeMax");
  const fr = arr("projectileFragmentsLaunchNumberMin"), frx = arr("projectileFragmentsLaunchNumberMax");
  if (fr) push({ field: "projectileFragmentsLaunchNumberMin", cat: "skill", tpl: frx && frx.some((v, i) => v > at(fr, i)) ? "{0}-{1} Fragments" : "{0} Fragments",
    args: frx ? [fr, frx] : [fr], nx: frx ? 2 : 1 }, "projectileFragmentsLaunchNumberMin", "projectileFragmentsLaunchNumberMax");
  // one-field lines, hidden internals, then the labels.json fallback
  for (const f of Object.keys(rec)) {
    if (used.has(f) || /^conversion(In|Out)?(Type|Percentage)\d*$/.test(f)) continue;
    if (HIDDEN.has(f)) { used.add(f); continue; }
    if (ONE[f]) { const a = arr(f); if (a) push({ field: f, cat: ONE[f][1], tpl: ONE[f][0], args: [a] }, f); else used.add(f); continue; }
    const lbl = labelOf(f);
    if (!lbl) continue;                              // labels.json = curated whitelist
    const a = arr(f);
    if (!a) continue;
    used.add(f);
    if (lbl.valueConvention !== "flag" && (lbl.cat || "misc") !== "skill" && !/^(skill(MaxLevel|Tier|UltimateLevel))$/.test(f))
      fallback.set(f, (fallback.get(f) || 0) + 1);
    // character and resistance bonuses read "+15 Offensive Ability", "+20% Health Regen", "+20% Fire Resistance"
    const bonus = /^(character|defensive)/.test(f) && lbl.valueConvention !== "flag";
    if (bonus) {
      const pct = /\(%\)$/.test(lbl.name) || / Resist$/.test(lbl.name) || lbl.valueConvention === "percent";
      const nm = lbl.name.replace(/\s*\(%\)$/, "").replace(/ Resist$/, " Resistance");
      out.push({ field: f, cat: lbl.cat || "misc", tpl: `+{0}${pct ? "%" : ""} ${nm}`, args: [a], nx: 1, scalar: scalarOf(f) });
      continue;
    }
    out.push({ field: f, name: lbl.name, conv: lbl.valueConvention || "flat", cat: lbl.cat || "misc", values: a, scalar: scalarOf(f) });
  }
  return out;
}
export const fallbackFields = () => [...fallback.entries()].sort((a, b) => b[1] - a[1]);
