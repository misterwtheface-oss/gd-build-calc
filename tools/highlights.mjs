// highlights.mjs - stat highlighting data (HL-1..HL-5, D-019) -> highlights.js (window.GD_HL).
//
// stats:  every tooltip stat the player can highlight, from _gd_extract/data/model/highlight_stats.json (the game's
//         attribute classes, Game.dll-cited, with their current English text); one pick covers every line of a stat.
// codes:  the game's text colour codes from _gd_extract/data/model/text_colors.json (Engine.dll-cited, HL-5) and the
//         light / dark pairs a highlight uses (number in the light shade, name in the dark one, D-019).
// routes: one list per guide route, from what the route generator scored (dossiers.js plans): its damage types (% and
//         flat, and the damage over time each type carries), resistance reduction for them, its main attribute and
//         attack or casting speed. Each entry carries the reason it is on the list.
//
//   node tools/highlights.mjs [--strict]   (build-data.mjs runs it after combo_dossiers.py)
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const STRICT = process.argv.includes("--strict");
const MODEL = path.resolve("..", "_gd_extract", "data", "model");
const HS = JSON.parse(fs.readFileSync(path.join(MODEL, "highlight_stats.json"), "utf8")).stats;
const COLORS_FILE = path.join(MODEL, "text_colors.json");
const COLORS = fs.existsSync(COLORS_FILE) ? JSON.parse(fs.readFileSync(COLORS_FILE, "utf8")) : null;
const ctx = { window: {} };
vm.runInNewContext(fs.readFileSync("dossiers.js", "utf8"), ctx);
const DOS = ctx.window.GD_DOSSIERS;

const fail = (msg) => { if (STRICT) { console.error(`highlights: ${msg}`); process.exit(1); } console.warn(`  highlights: ${msg}`); };

// a stat pick by the attribute class it covers (provenance: highlight_stats.json ids)
const byClass = new Map();
HS.forEach((s, i) => s.ids.forEach((id) => byClass.set(id, i)));
const pick = (cls) => { const i = byClass.get(cls); if (i == null) fail(`no stat for ${cls}`); return i; };

// route damage type -> the classes that print it: [hit % and flat] or [damage over time % and flat]
const HIT = { Physical: "Physical", Pierce: "Pierce", Fire: "Fire", Cold: "Cold", Lightning: "Lightning", Acid: "Poison",
  Vitality: "Life", Aether: "Aether", Chaos: "Chaos" };
const DOT = { "Internal Trauma": "Physical", Bleeding: "Bleeding", Burn: "Fire", Frostburn: "Cold", Electrocute: "Lightning",
  Poison: "Poison", "Vitality Decay": "Life" };
const HIT_CLS = (x) => [`DamageAttributeAbsMod_${x}`, x === "Physical" ? "DamageAttributeAbs_BonusPhysical" : `DamageAttributeAbs_${x}`];
const DOT_CLS = (x) => [`DamageAttributeDurMod_${x}`, `DamageAttributeDur_${x}`];
// each type's hue (the palette names in text_colors.json); a DoT shares its hit type's hue
const HUE = { Physical: "physical", Pierce: "pierce", Fire: "fire", Cold: "cold", Lightning: "lightning", Poison: "acid",
  Life: "vitality", Aether: "aether", Chaos: "chaos", Bleeding: "bleeding" };
const ELEMENTAL = new Set(["Fire", "Cold", "Lightning"]);
const ATTR = { Physique: "Strength", Cunning: "Dexterity", Spirit: "Intelligence" };

function routeList(plan) {
  const out = new Map();   // pick -> [hue, why]
  const add = (cls, hue, why) => { const i = pick(cls); if (i != null && !out.has(i)) out.set(i, [hue, why]); };
  // only the route's main lanes (its guide's "This build stacks ..."), each with its damage over time: a list of every
  // type the skills touch colours most of a tooltip and stops standing out
  const LANE = { "Acid/Poison": "Poison", Vitality: "Life", Bleeding: "Bleeding" };
  const lanes = new Set(((plan.guide && plan.guide.glance && plan.guide.glance.lanes) || []).map((l) => LANE[l] || HIT[l] || l));
  if (!lanes.size) fail("route without main lanes (guide.glance.lanes)");
  const hueOf = (t) => HIT[t] || DOT[t];
  let elem = false, phys = false;
  for (const t of (plan.types || []).filter((t) => lanes.has(hueOf(t)))) {
    if (HIT[t]) { HIT_CLS(HIT[t]).forEach((c) => add(c, HUE[HIT[t]], `deals ${t}`)); elem ||= ELEMENTAL.has(HIT[t]); phys ||= t === "Physical" || t === "Pierce"; }
    else if (DOT[t]) { DOT_CLS(DOT[t]).forEach((c) => add(c, HUE[DOT[t]], `deals ${t}`)); phys ||= t === "Internal Trauma" || t === "Bleeding"; }
    else fail(`route damage type "${t}" has no stat mapping`);
  }
  if (elem) ["DamageAttributeAbsMod_Elemental", "DamageAttributeAbs_ElementalDamage"].forEach((c) => add(c, "elemental", "deals Elemental damage"));
  const rr = ["DamageAttributeDur_TotalResistanceReductionPercent", "DamageAttributeDur_TotalResistanceReductionAbsolute"];
  if (elem) rr.push("DamageAttributeDur_ElementalResistanceReductionPercent", "DamageAttributeDur_ElementalResistanceReductionAbsolute");
  if (phys) rr.push("DamageAttributeDur_PhysicalResistanceReductionPercent", "DamageAttributeDur_PhysicalResistanceReductionAbsolute");
  rr.forEach((c) => add(c, "rr", "lowers enemy resistance to its damage"));
  const a = ATTR[plan.attr];
  if (a) [`CharAttributeVal_${a}`, `CharAttributeMod_${a}`].forEach((c) => add(c, "attribute", `scales with ${plan.attr}`));
  add(plan.weapon && plan.weapon.length ? "CharAttributeMod_AttackSpeed" : "CharAttributeMod_SpellCastSpeed", "speed",
      plan.weapon && plan.weapon.length ? "weapon attacks" : "casts its skills");
  // a role (fire, rr, attribute ...) -> its colour pair name (text_colors.json hues)
  return [...out].map(([i, [hue, why]]) => [i, (COLORS && COLORS.hues[hue]) || hue, why]);
}

const routes = {};
let nRoutes = 0;
for (const [grp, all] of Object.entries({ combos: DOS.combos, single: DOS.single })) {
  routes[grp] = {};
  for (const [key, d] of Object.entries(all)) { routes[grp][key] = (d.plans || []).map(routeList); nRoutes += (d.plans || []).length; }
}

let codes = null;
if (!COLORS) fail("text_colors.json missing (HL-5: the colour-code table from Engine.dll); swatches will be empty");
else {
  codes = COLORS;
  const used = new Set(Object.values(routes).flatMap((g) => Object.values(g).flat(2)).filter((x) => typeof x === "string" && !x.includes(" ")));
  for (const h of used) if (!(codes.pairs || {})[h]) fail(`route hue "${h}" has no colour pair in text_colors.json`);
}

// the Windows script that puts the list into the game's newest Text_EN.arc (loose text files are ignored since 1.3),
// served with a content-hash ?v= (A-cache-bust)
const SCRIPT = "apply_highlights.cmd";
const scriptV = (await import("node:crypto")).createHash("md5").update(fs.readFileSync(SCRIPT)).digest("hex").slice(0, 8);
const out = {
  script: `${SCRIPT}?v=${scriptV}`,
  stats: HS.map((s) => ({ l: s.label, k: s.keys, t: s.tags, ...(s.nameOnly ? { n: 1 } : {}) })),
  codes, routes,
};
fs.writeFileSync("highlights.js", `window.GD_HL = ${JSON.stringify(out)};\n`);
console.log(`Wrote highlights.js — ${out.stats.length} stats, ${nRoutes} route lists${codes ? "" : " (no colour table yet)"}.`);
