/*
  build-data.mjs — compiles the Grim Dawn datamine (../_gd_extract) into data.js
  as `window.GD_DATA = {...}`, running data-hygiene guardrails first.

  Pipeline (datamine-integration "reference by relative path" pattern):
    1. Read the extract's clean tables (items/relics/masteries), asset_manifest,
       labels.json (display-name boundary) and game_formulas (difficulty penalties).
    2. Filter to the shipped subset (Epic + Legendary equippable gear + relics).
    3. Transform each into a lean SPA record; DERIVE damage-type/archetype traits
       from the item's real stat fields (associations = data, never prose).
    4. Copy ONLY the icons actually used (item sprites + paperdoll slot art) into assets/.
    5. Resolve every trait ref + assert every icon exists on disk; refuse to write
       data.js on any error (leave the last good copy intact).

  Usage:  node build-data.mjs            (warnings allowed)
          node build-data.mjs --strict   (warnings -> errors)

  The extract is a SIBLING and is never committed here (see .gitignore / WIKI_CONTEXT.md).
*/
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execFileSync } from "node:child_process";
import { tooltipLines, unprintedFields, unorderedFields, setSkillNamer } from "./tools/tooltip_lines.mjs";

// the game-UI kit first (gd-ui.css, fonts, frames, data/affinities.json); it fails the build on any unresolved piece
execFileSync("python", [path.join("tools", "build_ui.py")], { stdio: "inherit" });

const ACRONYM = "GD";
const EXTRACT = path.resolve("..", "_gd_extract");
const TABLES = path.join(EXTRACT, "data", "tables");
const EXTRACT_ASSETS = path.join(EXTRACT, "assets");
const ASSETS_DIR = "assets";
const OUT = "data.js";
const STRICT = process.argv.includes("--strict");
// --data-only: stop after data.js / itemlinks.js / stamping; the guides + highlights tail takes ~10 min (Task Scheduler job)
const DATA_ONLY = process.argv.includes("--data-only");

const errors = [], warnings = [];
const readJSON = (p) => JSON.parse(fs.readFileSync(p, "utf8"));

// ── load the extract ──────────────────────────────────────────────────────
const itemsRaw   = readJSON(path.join(TABLES, "items.json"));
const relicsRaw  = readJSON(path.join(TABLES, "relics.json"));
const masteryRaw = readJSON(path.join(TABLES, "masteries.json"));
const manifest   = readJSON(path.join(EXTRACT_ASSETS, "asset_manifest.json"));
const labels     = readJSON(path.join(EXTRACT, "labels.json"));
const formulas   = readJSON(path.join(TABLES, "game_formulas.json"));
const uiLayout   = readJSON(path.join(TABLES, "ui_layout.json"));
const skillsRaw  = readJSON(path.join(TABLES, "skills.json"));
// "Bonus to All Pets" (tagPetBonusNameAllPets): the stats a petBonusName record gives every pet the player owns, printed
// as its own block on skill and item cards (in game: Bonds of Bysmiel, Manipulation; _gd_extract tools/build_petbonus.py)
const petBonusRaw = readJSON(path.join(TABLES, "petbonus.json"));
const petBonusLines = (p, ranks = 0) => { const r = p && petBonusRaw[String(p).toLowerCase()];
  const ls = r ? tooltipLines(r, { ranks, item: ranks === 0 }) : []; return ls.length ? ls : undefined; };
// lines that name another skill ("extend duration of Deadly Aim") take its display name
setSkillNamer((p) => skillsRaw[p]?.name || null);
const devoRaw    = readJSON(path.join(TABLES, "devotion.json"));
const progression = readJSON(path.join(TABLES, "progression.json"));
// weapon and off-hand type names, the game's own (text_en: tagOneHandedSword ... tagShield, tagOffHand)
const textEn = readJSON(path.join(EXTRACT, "data", "text_en.json"));
// Physique / Cunning / Spirit each item needs, computed as Game.dll does (extract tools/item_requirements.py)
const itemReqs = readJSON(path.join(EXTRACT, "data", "model", "item_requirements.json"));
// armorClassification -> the game's armour class word (tagArmorClass01 "Caster", 03 "Heavy"; Light prints nothing in game)
const ARMOR_CLASS = { Light: "Light", Heavy: (textEn.tagArmorClass03 || "Heavy").trim(), Caster: (textEn.tagArmorClass01 || "Caster").trim() };
const WEAPON_TYPE = { WeaponMelee_Sword: "tagOneHandedSword", WeaponMelee_Axe: "tagOneHandedAxe", WeaponMelee_Mace: "tagOneHandedMace",
  WeaponMelee_Dagger: "tagOneHandedDagger", WeaponMelee_Scepter: "tagOneHandedScepter", WeaponHunting_Ranged1h: "tagOneHandedPistol",
  WeaponMelee_Sword2h: "tagTwoHandedSword", WeaponMelee_Axe2h: "tagTwoHandedAxe", WeaponMelee_Mace2h: "tagTwoHandedMace",
  WeaponMelee_Spear2h: "tagTwoHandedSpear", WeaponHunting_Ranged2h: "tagTwoHandedRifle", WeaponArmor_Shield: "tagShield",
  WeaponArmor_Offhand: "tagOffHand", WeaponMagical_Staff: "tagStaff" };
// UX-11: a skill's weapon needs, as SkillProfile loads them (@ funcs_0013 ~30100): the weapon flags become the qualifying
// weapon types (Skill::IsQualifyingWeapons: none listed, or either hand holds one), the dual flags a hand-state mask
// (Skill::QualifyingHandState): 1 dual melee, 0x40 dual ranged, 0x44 dual ranged or two-handed ranged, 0xc4 any
// ranged, 0x22 melee with a shield. A non-zero mask on an allocated skill (or an item's granted skill) also enables
// dual wielding (Skill::AllowDualWieldWeapons): melee for bit 1, ranged for bit 0x40.
const WEAPON_FLAGS = ["Sword", "Axe", "Mace", "Dagger", "Scepter", "Ranged1h", "Ranged2h", "Sword2h", "Axe2h", "Mace2h", "Spear2h", "Shield", "Offhand"];
const HAND_FLAGS = { dualWieldOnly: 0x1, dualRangedOnly: 0x40, dualRangedOrRanged2hOnly: 0x44, dualRangedOrAllRangedOnly: 0xc4, shieldNoRanged: 0x22 };
function weaponNeeds(...recs) {
  const weap = new Set(); let hands = 0;
  for (const r of recs) {
    if (!r) continue;
    for (const f of WEAPON_FLAGS) if (Number(r[f]) === 1) weap.add(f);
    for (const [f, m] of Object.entries(HAND_FLAGS)) if (Number(r[f]) === 1) hands |= m;
  }
  return { weap: weap.size ? [...weap] : undefined, hands: hands || undefined };
}
const TWO_HANDED = new Set(["WeaponMelee_Sword2h", "WeaponMelee_Axe2h", "WeaponMelee_Mace2h", "WeaponMelee_Spear2h", "WeaponHunting_Ranged2h", "WeaponMagical_Staff"]);

const labelName = (field) => {
  const l = labels[field];
  return (l && typeof l === "object" && l.name) ? l.name : field;
};
const labelOf = (field) => {
  const l = labels[field];
  return (l && typeof l === "object") ? l : null;
};

// ── slots: the GD paperdoll. Each physical slot has a `type`; items carry that
// type as their `slot`, so ring1 and ring2 (both type "ring") share the ring pool. ──
const SLOT_CLASSES = {
  head: ["ArmorProtective_Head"], neck: ["ArmorJewelry_Amulet"], chest: ["ArmorProtective_Chest"],
  shoulders: ["ArmorProtective_Shoulders"], medal: ["ArmorJewelry_Medal"], hands: ["ArmorProtective_Hands"],
  ring: ["ArmorJewelry_Ring"], waist: ["ArmorProtective_Waist"], legs: ["ArmorProtective_Legs"],
  feet: ["ArmorProtective_Feet"],
  mainhand: ["WeaponMelee_Sword","WeaponMelee_Mace","WeaponMelee_Axe","WeaponMelee_Dagger","WeaponMelee_Scepter","WeaponMelee_Sword2h","WeaponMelee_Mace2h","WeaponMelee_Axe2h","WeaponMelee_Spear2h","WeaponHunting_Ranged1h","WeaponHunting_Ranged2h"],
  offhand: ["WeaponArmor_Offhand","WeaponArmor_Shield"], relic: ["__RELIC__"],
};
const SLOTS = [
  { id: "head",      type: "head",      name: "Head",       art: "ui/character/character_equipslothead.png" },
  { id: "neck",      type: "neck",      name: "Amulet",     art: "ui/character/character_equipslotneck.png" },
  { id: "chest",     type: "chest",     name: "Chest",      art: "ui/character/character_equipslotchest.png" },
  { id: "shoulders", type: "shoulders", name: "Shoulders",  art: "ui/character/character_equipslotshoulders.png" },
  { id: "medal",     type: "medal",     name: "Medal",      art: "ui/character/character_equipslotmedal.png" },
  { id: "hands",     type: "hands",     name: "Hands",      art: "ui/character/character_equipslothands.png" },
  { id: "ring1",     type: "ring",      name: "Ring",       art: "ui/character/character_equipslotfingers.png" },
  { id: "ring2",     type: "ring",      name: "Ring",       art: "ui/character/character_equipslotfingers.png" },
  { id: "waist",     type: "waist",     name: "Belt",       art: "ui/character/character_equipslotwaist.png" },
  { id: "legs",      type: "legs",      name: "Legs",       art: "ui/character/character_equipslotlegs.png" },
  { id: "feet",      type: "feet",      name: "Feet",       art: "ui/character/character_equipslotfeet.png" },
  { id: "mainhand",  type: "mainhand",  name: "Main Hand",  art: "ui/character/character_equipslothandright.png" },
  { id: "offhand",   type: "offhand",   name: "Off Hand",   art: "ui/character/character_equipslothandleft.png" },
  { id: "relic",     type: "relic",     name: "Relic",      art: "ui/character/character_equipslotrelic.png" },
];
const classToType = new Map();
for (const [type, classes] of Object.entries(SLOT_CLASSES)) for (const c of classes) classToType.set(c, type);

// ── traits: GD damage types (+ archetype tags), coloured by damage-type identity ──
// An item is associated with a damage type if it carries flat/%/DoT for it. The regex
// /^offensive(Slow)?<Tok>(Min|Max|Modifier)$/ captures damage + DoT modifiers and
// EXCLUDES traps (offensiveLifeLeech, offensivePierceRatio, *Global, *Duration).
const DAMAGE_TRAITS = [
  { id: "physical",  name: "Physical",   color: "#d8d2c0", tok: "Physical" },
  { id: "pierce",    name: "Pierce",     color: "#cfa96b", tok: "Pierce" },
  { id: "fire",      name: "Fire",       color: "#ec5a23", tok: "Fire" },
  { id: "cold",      name: "Cold",       color: "#58b0e6", tok: "Cold" },
  { id: "lightning", name: "Lightning",  color: "#efd23e", tok: "Lightning" },
  { id: "acid",      name: "Acid/Poison",color: "#86c53a", tok: "Poison" },
  { id: "vitality",  name: "Vitality",   color: "#b348c8", tok: "Life" },
  { id: "aether",    name: "Aether",     color: "#b9a6e0", tok: "Aether" },
  { id: "chaos",     name: "Chaos",      color: "#9b1f22", tok: "Chaos" },
  { id: "bleeding",  name: "Bleeding",   color: "#c0241f", tok: "Bleeding" },
  { id: "elemental", name: "Elemental",  color: "#e08a30", tok: "Elemental" },
];
const TAG_TRAITS = [
  { id: "retaliation", name: "Retaliation", color: "#c07a2c", test: (rec) => Object.keys(rec).some((k) => /^retaliation/.test(k)) },
  { id: "pet",         name: "Pet Bonus",   color: "#5f9e4a", test: (rec) => "petBonusName" in rec || Object.keys(rec).some((k) => /Pet/.test(k)) },
];
const traits = [...DAMAGE_TRAITS.map(({ id, name, color }) => ({ id, name, color, icon: null,
                   blurb: `Items and skills that deal or boost ${name} damage.` })),
                ...TAG_TRAITS.map(({ id, name, color }) => ({ id, name, color, icon: null,
                   blurb: id === "pet" ? "Bonuses that apply to your pets." : "Retaliation damage." }))];

function deriveTraits(rec) {
  const out = [];
  for (const dt of DAMAGE_TRAITS) {
    const re = new RegExp(`^offensive(Slow)?${dt.tok}(Min|Max|Modifier)$`);
    if (Object.keys(rec).some((k) => re.test(k) && Number(rec[k]) !== 0)) out.push(dt.id);
  }
  for (const tg of TAG_TRAITS) if (tg.test(rec)) out.push(tg.id);
  return out;
}

// ── stat whitelist for the character sheet (display name via labels). Groups: attr = the three attributes,
// pct = % bonuses (apply to the matching total), sheet = health/energy/OA/DA/armour, resist (cap 80 + max-resist),
// maxres = raises a resist cap, elemental = adds to fire, cold and lightning resist.
const RESIST_CAP = 80;
const RESISTS = ["Fire", "Cold", "Lightning", "Poison", "Pierce", "Aether", "Chaos", "Life", "Bleeding", "Physical"];
const STAT_META = [
  ["characterStrength", "attr", null], ["characterDexterity", "attr", null], ["characterIntelligence", "attr", null],
  ["characterLife", "sheet", null], ["characterMana", "sheet", null],
  ["characterOffensiveAbility", "sheet", null], ["characterDefensiveAbility", "sheet", null],
  ["defensiveProtection", "sheet", null],
  ["characterStrengthModifier", "pct", null], ["characterDexterityModifier", "pct", null],
  ["characterIntelligenceModifier", "pct", null], ["characterLifeModifier", "pct", null],
  ["characterManaModifier", "pct", null], ["characterOffensiveAbilityModifier", "pct", null],
  ["characterDefensiveAbilityModifier", "pct", null], ["defensiveProtectionModifier", "pct", null],
  ...RESISTS.map((r) => [`defensive${r}`, "resist", RESIST_CAP]),
  ["defensiveElementalResistance", "elemental", null],
  ...RESISTS.map((r) => [`defensive${r}MaxResist`, "maxres", null]),
  ["defensiveAllMaxResist", "maxres", null],
  ["characterLevelReqReduction", "misc", null],   // UX-25: Fewmet Grips, a % off item level requirements
];
const STAT_FIELDS = STAT_META.map(([f]) => f);
const statMeta = STAT_META.map(([field, group, cap]) => ({ field, name: labelName(field), group, cap }));

// difficulty resist penalties (Elite = band idx 4, Ultimate = idx 8) from game_formulas
const dsAdj = formulas.difficultyScaling.players.adjustments;
const difficulty = { Normal: {}, Elite: {}, Ultimate: {} };
for (const [field, group] of STAT_META) {
  if (group !== "resist") continue;
  const arr = dsAdj[field];
  difficulty.Elite[field] = Array.isArray(arr) ? (arr[4] || 0) : 0;
  difficulty.Ultimate[field] = Array.isArray(arr) ? (arr[8] || 0) : 0;
}

// ── icon copy (only what ships) ────────────────────────────────────────────
const copied = new Set();
// painted art (illustrations, backdrops) is shipped as lossy WebP by tools/build_ui.py; use that file instead
const painted = readJSON(path.join("data", "painted.json"));
function copyIcon(srcRel) {
  // srcRel is relative to the extract's assets/ (e.g. "items/c003_omen01.png")
  if (painted[srcRel]) { copied.add(painted[srcRel]); return painted[srcRel]; }
  const dst = path.join(ASSETS_DIR, srcRel);
  if (copied.has(srcRel)) return srcRel;
  const src = path.join(EXTRACT_ASSETS, srcRel);
  if (!fs.existsSync(src)) return null;
  fs.mkdirSync(path.dirname(dst), { recursive: true });
  fs.copyFileSync(src, dst);
  copied.add(srcRel);
  return srcRel;
}

// ── transform gear + relics into lean SPA items ────────────────────────────
// ── item-granted skills (UX-24) ──────────────────────────────────────────────
// An item grants a skill (grantedSkill), raises a tree skill (augmentSkill) or a whole mastery (augmentMastery). Each line
// keeps its record path, so cards link by record and never by name (19 granted names are also tree nodes). A granted
// skill fires from an autocast controller when the item names one (itemSkillAutoController); its trigger reads as the
// game's own text: SkillAutoCastController picks tagAutoSkillCondition01..12 by triggerType (decomp funcs_0013.c
// :5946-6037: chanceToRun, triggerParam (25 when 0, health / energy only), triggerType; OnEquip = 08 "Active while
// Equipped"). The map below pairs each triggerType the item controllers use with its tag in the order that function tests.
const RAW_DIRS = ["gdx3", "gdx2", "gdx1", "base"].map((d) => path.join(EXTRACT, "data", "raw", d));
const rawCache = new Map();
function rawRecord(recPath) {                          // a .dbr from the raw extract, latest expansion first
  if (rawCache.has(recPath)) return rawCache.get(recPath);
  let rec = null;
  for (const d of RAW_DIRS) {
    const f = path.join(d, recPath);
    if (!fs.existsSync(f)) continue;
    rec = {};
    for (const ln of fs.readFileSync(f, "utf8").split(/\r?\n/)) { const [k, v] = ln.split(","); if (k) rec[k] = v; }
    break;
  }
  rawCache.set(recPath, rec);
  return rec;
}
const TRIGGER_TAG = { LowHealth: "01", LowMana: "02", HitByEnemy: "03", HitByMelee: "04", HitByProjectile: "05", CastBuff: "06",
  AttackEnemy: "07", OnEquip: "08", HitByCrit: "09", AttackEnemyCrit: "10", Block: "11", OnKill: "12" };
function controllerOf(ctlPath) {
  if (!ctlPath) return null;
  const c = rawRecord(ctlPath);
  if (!c) { errors.push(`item skill controller missing from the raw extract: ${ctlPath}`); return null; }
  const tag = TRIGGER_TAG[c.triggerType], chance = Number(c.chanceToRun) || 0, param = Number(c.triggerParam) || 25;
  const tpl = tag && textEn[`tagAutoSkillCondition${tag}`];
  if (!tpl) { errors.push(`item skill controller ${ctlPath}: triggerType "${c.triggerType}" has no game text`); return null; }
  autoText[c.triggerType] = tpl.trim().replace(/^\((.*)\)$/, "$1");
  return { trig: c.triggerType, chance, ...(param !== 25 ? { param } : {}) };
}
const autoText = {};                                   // triggerType -> the game's condition text ({%d0} chance, {%.0f1} param)
// shipped skill paths drop "records/skills/" and ".dbr" (a +N line on ~10,000 items); the app and the guides add them back
const shortSkill = (p) => p && p.replace(/^records\/skills\//i, "").replace(/\.dbr$/i, "");
const grantLevels = new Map();                         // granted skill record -> highest level any item grants
// a skillGrants entry as the app ships it; level "itemLevel/4+1" (the only formula in the data) resolves on the item
function grantEntry(g, level, rec, ctl) {
  let lv = level ?? null;
  if (typeof lv === "string") {
    const m = lv.replace(/\s/g, "").match(/^itemlevel\/(\d+)\+(\d+)$/i);
    if (!m) errors.push(`granted skill level "${lv}" on ${rec.name || "an item"} is not itemLevel/a+b`);
    lv = m ? Math.floor((Number(rec.itemLevel) || 0) / Number(m[1]) + Number(m[2])) : null;
  }
  const e = { name: g.name, level: lv, type: g.type, ...(g.type !== "augmentMastery" && g.path ? { path: shortSkill(g.path) } : {}) };
  if (g.type === "grantedSkill") {
    if (ctl) Object.assign(e, ctl);
    if (g.path) grantLevels.set(g.path, Math.max(grantLevels.get(g.path) || 1, lv || 1));
  }
  return e;
}
const GRANT_TYPES = new Set(["grantedSkill", "augmentSkill", "augmentMastery"]);

const slug = (recPath) => recPath.replace(/^records\/items\//, "").replace(/\.dbr$/, "").replace(/[\/\\]/g, "_");
const SHIP_RARITY = new Set(["Epic", "Legendary"]);

function buildItem(recPath, rec, slotId) {
  const stats = {};
  for (const f of STAT_FIELDS) if (rec[f] != null && Number(rec[f]) !== 0) stats[f] = Number(rec[f]);
  const iconRel = manifest.items[recPath] ? copyIcon(manifest.items[recPath]) : null;
  if (manifest.items[recPath] && !iconRel) warnings.push(`icon missing on disk for ${recPath} (${manifest.items[recPath]})`);
  const ctl = controllerOf(rec.itemSkillAutoController);
  const skills = (rec.skillGrants || []).filter((g) => g.name && GRANT_TYPES.has(g.type)).map((g) => grantEntry(g, g.level, rec, ctl));
  return {
    id: slug(recPath),
    name: rec.name || rec.itemNameTag || slug(recPath),
    slot: slotId,
    rarity: rec.itemClassification || "Common",
    levelReq: Number(rec.levelRequirement || rec.itemLevel || 0) || null,   // the record's levelRequirement, as the game shows it
    req: itemReq(recPath),                                                  // { str, dex, int } over the base 50, or undefined
    aclass: ARMOR_CLASS[rec.armorClassification] || undefined,
    icon: iconRel,
    traits: deriveTraits(rec),
    conflicts: [],                      // separate channel; unused in P0 (kept for the house model)
    stats,
    lines: tooltipLines(rec, { item: true }), petBonus: petBonusLines(rec.petBonusName),   // the game's tooltip lines for the card (DAT-9); stats stay for totals
    skills,
    set: rec.itemSetName ? String(rec.itemSetName).replace(/^records.*[\/\\]/, "").replace(/\.dbr$/, "") : null,
    cls: rec.Class,                     // which components / augments fit it (CRAFT-1)
    wtype: WEAPON_TYPE[rec.Class] ? textEn[WEAPON_TYPE[rec.Class]] : undefined,   // UX-10: weapon / off-hand type
    twoHand: TWO_HANDED.has(rec.Class) || undefined,                                // a two-hander empties the off-hand
    dual: weaponNeeds(skillsRaw[rec.itemSkillName]).hands,                          // UX-11: its granted skill enables dual wielding
  };
}

function itemReq(recPath) {
  const r = itemReqs[recPath]; if (!r) return undefined;
  const o = {};
  for (const k of ["str", "dex", "int"]) if (r[k] > 0) o[k] = r[k];
  return Object.keys(o).length ? o : undefined;
}

const items = [];
for (const [recPath, rec] of Object.entries(itemsRaw)) {
  if (!SHIP_RARITY.has(rec.itemClassification)) continue;
  const slotType = classToType.get(rec.Class);
  if (!slotType) continue;            // not an equippable paperdoll class
  items.push(buildItem(recPath, rec, slotType));
}
// relics (ItemArtifact) → the relic slot
for (const [recPath, rec] of Object.entries(relicsRaw)) {
  if (!SHIP_RARITY.has(rec.itemClassification)) continue;
  items.push(buildItem(recPath, rec, "relic"));
}

// item sets (UX-16). The record's per-field arrays are indexed by the count of the set's items worn: the game passes that
// count to ItemSet::SkillAugmentInstall (Game.dll 0x102bb5a0, called from the item attach path after
// Character::AddItemToSet / GetNumberOfItemsInSet), which removes the previous tier and installs the new one. A tier =
// the record read at one count; its lines are the ones new or changed against the tier before (as the game lists them).
const setsRaw = readJSON(path.join(TABLES, "sets.json"));
const setStem = (p) => String(p).replace(/^records.*[\/\\]/, "").replace(/\.dbr$/, "");
const shippedSetIds = new Set(items.map((i) => i.set).filter(Boolean));
const sets = [];
for (const [recPath, rec] of Object.entries(setsRaw)) {
  const id = setStem(recPath);
  if (!shippedSetIds.has(id)) continue;
  const members = (rec.setMembers || []).map((m) => slug(m));
  const atCount = (n) => {                              // the record as the game reads it with n items worn
    const r = {};
    for (const [k, v] of Object.entries(rec)) r[k] = Array.isArray(v) ? v[Math.min(n, v.length) - 1] : v;
    return r;
  };
  const tiers = [];
  let prevKeys = new Set();
  for (let n = 1; n <= members.length; n++) {
    const r = atCount(n);
    const stats = {};
    for (const f of STAT_FIELDS) if (r[f] != null && typeof r[f] !== "string" && Number(r[f]) !== 0) stats[f] = Number(r[f]);
    const ctl = controllerOf(r.itemSkillAutoController);
    const skills = (rec.skillGrants || []).map((g) => grantEntry(g,
      Array.isArray(g.level) ? Number(g.level[Math.min(n, g.level.length) - 1]) || 0 : Number(g.level) || 0, r, ctl))
      .filter((g) => g.name && g.level > 0 && GRANT_TYPES.has(g.type));
    const all = tooltipLines(r, { item: true });
    const keys = new Set(all.map((l) => JSON.stringify(l)));
    const lines = all.filter((l) => !prevKeys.has(JSON.stringify(l)));
    const skillsNew = skills.filter((g) => !(tiers[tiers.length - 1]?.skills || []).some((o) => o.name === g.name && o.level === g.level));
    prevKeys = keys;
    tiers.push({ n, stats, skills, lines, newSkills: skillsNew });
  }
  sets.push({ id, name: rec.name || id, members, tiers: tiers.filter((t) => t.lines.length || t.newSkills.length) });   // the counts where something new starts
}
const setIds = new Set(sets.map((x) => x.id));
for (const it of items) if (it.set && !setIds.has(it.set)) errors.push(`item ${it.id} names set ${it.set}, which is not in sets.json`);
console.log(`  sets: ${sets.length} shipped (${sets.filter((x) => x.tiers.some((t) => t.skills.length)).length} with +skills)`);

// components (ItemRelic) and augments (ItemEnchantment) socket into a gear item (CRAFT-1). Each record says which
// item kinds it fits with a 0/1 flag per kind; the flag names map onto item classes here. Records without a
// resolved name are never shown in game (tag left unresolved): skipped and counted.
const FIT_CLASSES = {
  amulet: ["ArmorJewelry_Amulet"], medal: ["ArmorJewelry_Medal"], ring: ["ArmorJewelry_Ring"],
  head: ["ArmorProtective_Head"], chest: ["ArmorProtective_Chest"], shoulders: ["ArmorProtective_Shoulders"],
  hands: ["ArmorProtective_Hands"], legs: ["ArmorProtective_Legs"], feet: ["ArmorProtective_Feet"],
  waist: ["ArmorProtective_Waist"], shield: ["WeaponArmor_Shield"], offhand: ["WeaponArmor_Offhand"],
  sword: ["WeaponMelee_Sword"], axe: ["WeaponMelee_Axe"], mace: ["WeaponMelee_Mace"], dagger: ["WeaponMelee_Dagger"],
  scepter: ["WeaponMelee_Scepter"], ranged1h: ["WeaponHunting_Ranged1h"], ranged2h: ["WeaponHunting_Ranged2h"],
  sword2h: ["WeaponMelee_Sword2h"], axe2h: ["WeaponMelee_Axe2h"], mace2h: ["WeaponMelee_Mace2h"],
  spear2h: ["WeaponMelee_Spear2h"],
};
const componentsRaw = readJSON(path.join(TABLES, "components.json"));
const augmentsRaw = readJSON(path.join(TABLES, "augments.json"));
function buildCraft(table, cls, kind) {
  const out = []; let unnamed = 0, noIcon = 0;
  for (const [recPath, rec] of Object.entries(table)) {
    if (rec.Class !== cls) continue;
    if (!rec.name || /^tag/.test(rec.name)) { unnamed++; continue; }
    const fits = Object.keys(FIT_CLASSES).filter((f) => Number(rec[f]) === 1).flatMap((f) => FIT_CLASSES[f]);
    if (!fits.length) continue;
    const it = buildItem(recPath, rec, kind);
    it.name = it.name.replace(/^\^\w/, "").trim();          // "^k" = the game's text-colour code (rare tint); rarity carries it
    if (!it.icon) noIcon++;
    out.push({ ...it, fits, faction: rec.factionSource || null });
  }
  if (noIcon) warnings.push(`${noIcon} ${kind} icon(s) not extracted yet: run _gd_extract/tools/extract_assets.py with the game closed`);
  console.log(`  ${kind}s: ${out.length} shipped, ${unnamed} unnamed records skipped`);
  return out.sort((a, b) => a.name.localeCompare(b.name));
}
const components = buildCraft(componentsRaw, "ItemRelic", "component");
const augments = buildCraft(augmentsRaw, "ItemEnchantment", "augment");

// reference-only items (DAT-8): Rare items the guides name (pair gear model + authored strategy) get a card in the
// guide, never a place in the item picker (user 2026-12-16: cards only). One record per name, the highest item level.
const refItems = [];
{
  const shipped = new Set(items.map((i) => i.name)), want = new Set();
  const ge = readJSON(path.join(EXTRACT, "data", "model", "gear_edges.json"));
  for (const e of ge.edges || []) {
    const g = e.gear || {};
    for (const v of Object.values(g.dual_mastery_items || {})) v.forEach((n) => want.add(n));
    [...(g.plus_A_examples || []), ...(g.plus_B_examples || [])].forEach((n) => want.add(n));
    for (const v of Object.values(g.rr_items || {})) v.forEach(([n]) => want.add(n));
    [...(g.conversion_creates || []), ...(g.conversion_negates || [])].forEach((x) => want.add(x.src));
  }
  const notes = readJSON(path.join("tools", "dossier_notes.json"));
  for (const tc of Object.values(notes))
    for (const s of [...(tc.overview || []), ...(tc.watch || []), ...(tc.routes || []).map((r) => r.text)])
      for (const m of String(s).matchAll(/\*\*(.+?)\*\*/g)) want.add(m[1]);
  const best = new Map();
  for (const [recPath, rec] of Object.entries(itemsRaw)) {
    const nm = rec.name || rec.itemNameTag;
    if (!want.has(nm) || shipped.has(nm) || SHIP_RARITY.has(rec.itemClassification)) continue;
    const slotType = classToType.get(rec.Class);
    if (!slotType) continue;
    const cur = best.get(nm);
    if (!cur || Number(rec.itemLevel || 0) > Number(cur[1].itemLevel || 0)) best.set(nm, [recPath, rec, slotType]);
  }
  for (const [recPath, rec, slotType] of best.values()) refItems.push(buildItem(recPath, rec, slotType));
}

// ── masteries (all 9) ──────────────────────────────────────────────────────
const masteries = Object.values(masteryRaw)
  .map((m) => ({ id: m.id, name: m.name, icon: null }))
  .filter((m) => m.name)
  .sort((a, b) => a.id.localeCompare(b.id));

// ── copy paperdoll slot art ────────────────────────────────────────────────
for (const s of SLOTS) {
  const rel = copyIcon(s.art);
  if (!rel) errors.push(`slot "${s.id}" art missing: ${s.art}`);
  else s.art = rel;
}

// ── authentic paperdoll layout (from ui_layout.json) ───────────────────────
// GD's internal equip-slot name → our physical slot id.
const GD_TO_SLOT = {
  head: "head", neck: "neck", chest: "chest", shoulders: "shoulders", hands: "hands",
  legs: "legs", feet: "feet", waist: "waist", medal: "medal", device: "relic",
  finger1: "ring1", finger2: "ring2", handright: "mainhand", handleft: "offhand",
};
const pdSrc = uiLayout.paperdoll;
const paperdoll = {
  canvas: { w: pdSrc.canvas.w, h: pdSrc.canvas.h, bg: copyIcon(pdSrc.canvas.bg) },
  viewport: { ...pdSrc.viewport, art: pdSrc.viewport.art ? copyIcon(pdSrc.viewport.art) : null },
  slots: [],
};
if (!paperdoll.canvas.bg) errors.push(`paperdoll canvas bg missing: ${pdSrc.canvas.bg}`);
for (const s of pdSrc.slots) {
  const slotId = GD_TO_SLOT[s.gdName];
  if (!slotId) { warnings.push(`paperdoll slot "${s.gdName}" has no app mapping`); continue; }
  paperdoll.slots.push({
    id: slotId, gdName: s.gdName,
    x: s.x, y: s.y, w: s.w, h: s.h,
    silhouette: s.silhouette ? copyIcon(s.silhouette) : null,
  });
}
// every physical slot should be placed exactly once on the doll
for (const s of SLOTS) if (!paperdoll.slots.some((p) => p.id === s.id)) errors.push(`paperdoll missing slot "${s.id}"`);

// ── skill trees (ui_layout geometry JOINED to skills.json allocation data) ──
// Each node carries: layout (x/y/icon/circular), rank caps (maxLevel = manual cap,
// ultimateLevel = +skills overcap), tier (mastery-bar gate index), a modifier
// prereq (`requires` → base skill path), and per-rank `scaling` stats (labelled).
const stSrc = uiLayout.skilltree;
const N = (v) => { const n = Number(v); return Number.isFinite(n) ? n : 0; };

// per-rank / scalar labelled stats for a skill record (drives node tooltips)
function skillScaling(rec, ranks) {
  const out = [];
  for (const [field, val] of Object.entries(rec)) {
    const lbl = labelOf(field);
    if (!lbl) continue;                                   // labels.json = curated whitelist
    if (Array.isArray(val)) {
      const vals = val.slice(0, ranks || val.length).map(N);
      if (vals.every((v) => v === 0)) continue;
      out.push({ field, name: lbl.name, conv: lbl.valueConvention || "flat", cat: lbl.cat || "misc", values: vals });
    } else {
      const v = N(val);
      if (v === 0) continue;
      out.push({ field, name: lbl.name, conv: lbl.valueConvention || "flat", cat: lbl.cat || "misc", values: [v], scalar: true });
    }
  }
  return out;
}


// modifier prereq: a modifier / transmuter requires its base skill; `base` on each layout node comes from the
// extract's tools/skill_bases.py (one copy of the rule, shared with the synergy graph).
const isModCls = (cls) => /Modifier|Transmuter|SkillSecondary/.test(cls || "");

// Some tree buttons point to a WRAPPER skill (toggled aura / SkillSecondary / pet-modifier)
// that carries no gameplay fields of its own — the real skillTier + scaling live on the record
// it references via buffSkillName / petSkillName / modifiedSkillName. Follow that chain to the
// record that actually defines the skill. The mastery gate is code-verified as
// skillMasteryTierLevel[skillTier-1] (SkillProfile::LoadProfile @ 0x44dda0); without this
// resolution ~49 wrapper skills have no skillTier and would default to tier 1 (mis-gated).
// A summon's tooltip (Skill_*SpawnPet) adds "<Pet> Attributes:" (its time to live) and "<Pet> Abilities:": each named
// ability the pet spawned at that rank carries, at its level (SkillPetDescriptionHeading, tagSkillPetAbilities; in game:
// Inquisitor Seal -> Arcane Seal Abilities: Barrier, Rebuke). names / lv are per skill rank; an unnamed ability
// (immunities) is not listed.
const petsRaw = readJSON(path.join(TABLES, "pets.json"));
const petByPath = new Map(Object.values(petsRaw).map((p) => [String(p.path).toLowerCase(), p]));
function petBlock(sRec, ranks) {
  const pets = [].concat(sRec.spawnObjects || []).slice(0, ranks).map((p) => petByPath.get(String(p).toLowerCase()));
  if (!pets.some(Boolean)) return undefined;
  const abil = new Map();
  // the name is the ability's display name (skillDisplayName, on the wrapper or its buff); pets.json falls back to the
  // developer's FileDescription ("physical + bleed + MS slow"), which the game never prints
  const shown = (pth) => (skillsRaw[pth] || {}).name || effectiveSkillRec(pth).name || "";
  pets.forEach((p, i) => (p?.abilities || []).forEach((a) => {
    const nm = shown(a.path);
    if (!nm || !(a.level > 0)) return;
    if (!abil.has(nm)) abil.set(nm, { name: nm, path: a.path, lv: Array(pets.length).fill(0) });
    abil.get(nm).lv[i] = a.level;
  }));
  const abilities = [...abil.values()].map((a) => {
    const w = skillsRaw[a.path] || {}, r = effectiveSkillRec(a.path);
    return { name: a.name, lv: a.lv, lines: tooltipLines(r, { ranks: Math.max(...a.lv), skillClass: [w.Class, r.Class], pet: true }) };
  });
  // "<Pet> Attributes:" also prints the pet's Health and Energy from its own equations at the player's level (in game:
  // Hellhound at character level 2 = ((2*21.3)^1.29)+35 = 161 Health, ((2*5)^1.27)+60 = 79 Energy, 2026-12-23)
  const eq = pets.map((p) => p ? { life: p.attributeEquations?.characterLife || null, mana: p.attributeEquations?.characterMana || null } : null);
  return { names: pets.map((p) => p?.name || null), abilities, ...(eq.some((e) => e && (e.life || e.mana)) ? { eq } : {}) };
}
function effectiveSkillRec(path, depth = 0) {
  const rec = skillsRaw[path] || skillsRaw[(path || "").toLowerCase()] || {};
  if (rec.skillTier != null || rec.skillMaxLevel != null || depth >= 5) return rec;
  const next = rec.buffSkillName || rec.petSkillName || rec.modifiedSkillName;
  return next ? effectiveSkillRec(next, depth + 1) : rec;
}

const TIER_LEVELS = progression.skillMasteryTierLevel;   // [1,5,10,15,20,25,32,40,50]

const skilltree = {
  canvas: { w: stSrc.canvas.w, h: stSrc.canvas.h, bg: copyIcon(stSrc.canvas.bg) },
  // per-class mastery art (paneArt) is drawn at (0,0), native 640×605, over the 983×605 pane
  paneArtBox: { x: 0, y: 0, w: 640, h: 605 },
  button: stSrc.button,
  tierLevels: TIER_LEVELS,
  links: null, // DAT-3: cross-mastery synergy links from the extract's synergy graph (filled after the class loop)
  // the game's skill window sits inside an ornate outer frame (skills_classwindowbackgroundimage,
  // 1001×720); the interior 983×605 pane fills its opening. Measured opening insets (fractions):
  frame: copyIcon("ui/skills/skills_classwindowbackgroundimage.png"),
  frameInset: { top: 0.115, right: 0.010, bottom: 0.051, left: 0.009 },
  // the 9 tier-gate circles along the bottom bar (measured x-centers in 983px interior space),
  // each labelled with the mastery level that tier unlocks at
  tierMarks: [266, 346, 426, 506, 586, 666, 746, 826, 906].map((x, i) => ({ x, y: 560, level: TIER_LEVELS[i] })),
  masteryMax: progression.masteryBarMax,           // 50
  classSelectBg: copyIcon("ui/skills/classselection/skills_classselectionbackgroundimage.png"),
  // the game ships only TWO nameplate button skins (alternated by row), not one per class
  bannerArt: ["ui/skills/classselection/skills_buttonclassselectionup01.png",
              "ui/skills/classselection/skills_buttonclassselectionup02.png"].map(copyIcon),
  classes: {},
};
if (!skilltree.canvas.bg) errors.push(`skill-tree bg missing: ${stSrc.canvas.bg}`);
if (!skilltree.classSelectBg) errors.push(`class-selection bg missing`);
skilltree.bannerArt.forEach((a, i) => { if (!a) errors.push(`class-selection nameplate ${i + 1} missing`); });
let stIcons = 0, stNodes = 0, stMods = 0, stModRes = 0, stDeps = 0;

for (const [cid, rawNodes] of Object.entries(stSrc.classes)) {
  // pre-index this class's non-modifier ("base") nodes for prereq resolution
  const enriched = rawNodes.map((n) => {
    const rec = skillsRaw[n.skill] || skillsRaw[(n.skill || "").toLowerCase()] || {};
    // the layout leaves a wrapper button (pet modifier) unnamed; its name is the record's, as on the node below
    const name = n.name || effectiveSkillRec(n.skill).name || rec.name || null;
    return { n, rec, name, mod: isModCls(rec.Class) };
  });
  const mastery = masteryRaw[cid] || {};
  if (!mastery.name) errors.push(`class ${cid} has no mastery name`);
  const ms = mastery.masteryStats || {};
  const barMax = progression.masteryBarMax;
  const barAttr = {};                                     // per-bar-level cumulative attribute totals
  for (const f of ["characterStrength", "characterDexterity", "characterIntelligence", "characterLife", "characterMana"])
    if (Array.isArray(ms[f])) barAttr[f] = ms[f].slice(0, barMax).map(N);

  // per-class art (index N = mastery id N; verified Soldier=01 … Oathkeeper=09)
  //  · art      = the framed class-SELECTION portrait (classselection/skills_classselectedimage) — used on the picker screen
  //  · paneArt  = the skill-ALLOCATION mastery image (skillallocation/skills_classimage) that the game draws behind the
  //               skill nodes. 640×605 over the 983×605 pane, at (0,0): opaque on the left, alpha-fades to 0 on the right
  //               so nodes read cleanly. This is skillPaneMasteryBitmap in records/ui/skills/classNN/classtable.dbr.
  const art = copyIcon(`ui/skills/classselection/skills_classselectedimage${cid}.png`);
  if (!art) errors.push(`class ${cid} art missing`);
  const paneArt = copyIcon(`ui/skills/skillallocation/skills_classimage${cid}.png`);
  if (!paneArt) errors.push(`class ${cid} pane art missing`);
  // the real mastery-pane flavor blurb (classtable.dbr → skillPaneDescriptionTag), not the
  // terse mastery-bar training-node tooltip that skillsRaw[mastery.path].desc holds
  const classDesc = (masteryRaw[cid] || {}).description || null;

  skilltree.classes[cid] = {
    id: cid,
    name: mastery.name,
    art, paneArt, desc: classDesc,
    bar: { attr: barAttr },
    nodes: enriched.map((e) => {
      const { n, rec, mod } = e;
      const sRec = effectiveSkillRec(n.skill);   // gameplay record (follows buff/pet/modifier chain)
      stNodes++;
      const icon = n.icon ? copyIcon(n.icon) : null;
      if (icon) stIcons++;
      // no silent fallback: an icon-less node is named here so it gets fixed (usually in the extract's ui_layout)
      else warnings.push(`skill icon missing: class ${cid} ${mastery.name} · ${n.name || sRec.name || rec.name || n.skill}${n.icon ? ` (${n.icon} not on disk)` : " (no icon in ui_layout)"}`);
      // resolve modifier prereq
      let requires = null;
      if (mod && e.name && !n.masteryBar) {
        stMods++;
        if (n.base) { requires = n.base; stModRes++; }
      }
      // the game's own prerequisite overrides the resolver: record field skillDependancy (Skill::GetSkillDependancies
      // @ 103c0040, read by SkillProfile with skillDependancyAll, default 0 = any one of the list). Weapon pool skills
      // need their passive (Feral Hunger -> Brute Force), Nidalla's Hidden Hand any of the three Nightblade attacks.
      let requiresAny, requiresAll, requiresGame;
      const dep = rec.skillDependancy || sRec.skillDependancy;
      if (dep && !n.masteryBar) {
        const inTree = new Set(enriched.map((x) => x.n.skill.toLowerCase()));
        const byLower = new Map(enriched.map((x) => [x.n.skill.toLowerCase(), x.n.skill]));
        const ds = (Array.isArray(dep) ? dep : String(dep).split(";")).map((d) => d.trim().toLowerCase()).filter((d) => inTree.has(d)).map((d) => byLower.get(d));
        if (ds.length) {
          requires = ds[0]; requiresGame = true; stDeps++;
          if (ds.length > 1) { if (N(rec.skillDependancyAll || sRec.skillDependancyAll) === 1) requiresAll = ds; else requiresAny = ds; }
        } else warnings.push(`skill dependency outside the tree: class ${cid} ${n.name || n.skill} -> ${dep}`);
      }
      const ranks = N(sRec.skillUltimateLevel) || N(sRec.skillMaxLevel) || 1;
      const _scaling = n.masteryBar ? [] : skillScaling(sRec, ranks);
      // a modifier (Skill_Modifier / SkillSecondary_PetModifier) prints its basics signed and takes its base's energy tick
      // a transmuter prints its basics signed too ("+3.8 Second Skill Recharge" on High Potency, in game 2026-12-23)
      const isMod = /^(Skill_Modifier|SkillSecondary_PetModifier|Skill_Transmuter)$/.test(rec.Class || sRec.Class || "");
      // SkillSecondary_PetModifier::Load reads the wrapper's own cooldownTime (funcs_0013.c:42030): the change it makes to
      // the pet skill's recharge, printed with the basics ("-0.1 Second Skill Recharge", Artifact Handling)
      // the wrapper is a Skill too, so its own basics load from its record (cooldownCharges, funcs_0013.c:34429):
      // "+1 Charges" on Artifact Handling
      const petMod = rec.Class === "SkillSecondary_PetModifier";
      const tipRec = { ...sRec,
        ...(petMod && rec.cooldownTime != null && sRec.skillCooldownTime == null ? { skillCooldownTime: rec.cooldownTime } : {}),
        ...(petMod && rec.cooldownCharges != null && sRec.cooldownCharges == null ? { cooldownCharges: rec.cooldownCharges } : {}) };
      const _lines = n.masteryBar ? [] : tooltipLines(tipRec, { ranks, skillClass: [rec.Class, sRec.Class], modifier: isMod,
        tickRec: isMod && requires ? effectiveSkillRec(requires) : sRec, self: [n.skill, requires],
        pet: /SpawnPet|PetModifier/.test(`${rec.Class} ${sRec.Class}`) });   // the game's tooltip lines (DAT-9)
      // classify from the record Class (drives the tooltip subtitle AND local-vs-global edge scope)
      const rc = String(sRec.Class || rec.Class || "");
      const kind = /Passive/.test(rc) ? "Passive"
        : /Transmuter/.test(rc) ? "Transmuter"
        : /Modifier/.test(rc) ? "Modifier"
        : /Toggled/.test(rc) ? "Toggle"
        : /(Buff|Aura)/.test(rc) ? "Buff"
        : /(Attack|WeaponPool|WPAttack)/.test(rc) ? "Active"
        : "";
      return {
        skill: n.skill,
        name: n.name || sRec.name || rec.name || null,
        icon, x: n.x, y: n.y, circular: !!n.circular, masteryBar: !!n.masteryBar,
      // grid columns the game's connector runs to the right of this skill (skillConnectionOn; stub pieces join a
      // transmuter and take no column): a modifier past it gets no line (Ulzuin's Chosen)
      ...((n.connector || []).length ? { conn: n.connector.filter((p) => !/stub/.test(p)).length } : {}),
        tier: N(sRec.skillTier) || 1,
        kind,
        cls: n.masteryBar ? undefined : rec.Class || undefined,   // the record class a celestial power binds by (UX-26)
        exclusive: N(sRec.exclusiveSkill) === 1 || undefined,
        maxLevel: N(sRec.skillMaxLevel) || (n.masteryBar ? barMax : 1),
        ultimateLevel: N(sRec.skillUltimateLevel) || N(sRec.skillMaxLevel) || 1,
        requires, requiresAny, requiresAll, requiresGame,
        ...weaponNeeds(rec, sRec, skillsRaw[rec.buffSkillName], skillsRaw[sRec.buffSkillName]),   // UX-11
        desc: sRec.desc || rec.desc || null,
        scaling: _scaling,
        lines: _lines,
      petBonus: n.masteryBar ? undefined : petBonusLines(rec.petBonusName || sRec.petBonusName, ranks),
        pet: n.masteryBar ? undefined : petBlock(sRec, ranks),
      };
    }),
  };
}

// DAT-3 (D-002, D-011): synergy links between two masteries' skills, from the extract's synergy graph
// (_gd_extract/tools/graph_rows.py -> skill_vault synergy-graph sg_link.py -> data/graph_links.json). Every link joins
// two code-cited rows: `from` produces the channel (deals Fire, lowers Fire resistance, deals % weapon damage, summons a
// pet), `to` consumes it (+% Fire, a Fire dealer, flat damage riding weapon attacks, a to-all-pets bonus). Packed as
// node-index arrays: links = [from, to, channel]; ch = [{ name, cat, rarity }]; combos = the game's two-class names.
{
  const g = readJSON(path.join(EXTRACT, "data", "graph_links.json"));
  const idx = new Map(), nodes = [], ch = [], chIdx = new Map(), links = [];
  for (const cl of Object.values(skilltree.classes)) for (const n of cl.nodes) if (!n.masteryBar) {
    idx.set("skill:" + n.skill.replace(/^records\/skills\//, "").replace(/\.dbr$/, ""), nodes.length);
    nodes.push(n.skill);
  }
  const cidOf = (id) => (id.match(/^skill:playerclass(\d\d)\//) || [])[1];
  for (const l of g.links) {
    const a = cidOf(l.from), b = cidOf(l.to);
    if (!a || !b || a === b) continue;                    // cross-mastery skill links only (one kit never links)
    if (!idx.has(l.from) || !idx.has(l.to)) { errors.push(`synergy link to a skill outside the tree: ${l.from} -> ${l.to}`); continue; }
    if (!chIdx.has(l.ch)) { chIdx.set(l.ch, ch.length); ch.push({ name: l.ch, cat: l.category, rarity: g.rarity[l.ch] || 0 }); }
    links.push([idx.get(l.from), idx.get(l.to), chIdx.get(l.ch)]);
  }
  skilltree.links = { nodes, ch, links, combos: progression.dualClassNames || {} };
  console.log(`  synergy: ${links.length} cross-mastery skill links over ${ch.length} channels (graph: ${g.stats.links} links)`);
  // item card "Works with" (user 2026-12-19): every link between a shipped item and a tree skill, either direction,
  // grouped per item by channel -> itemlinks.js (window.GD_IL, deferred like dossiers.js): items[id] = [[ch, node...]]
  const shipped = new Set(items.map((i) => i.id)), ilCh = [], ilChIdx = new Map(), byItem = new Map();
  for (const l of g.links) {
    const fi = l.from.startsWith("item:"), ti = l.to.startsWith("item:");
    if (fi === ti) continue;
    const [it, sk] = fi ? [l.from, l.to] : [l.to, l.from];
    const id = it.slice(5).replace(/\//g, "_"), n = idx.get(sk);
    if (n === undefined) continue;                        // a devotion end (cut in the graph) or a non-tree skill
    if (!shipped.has(id)) { errors.push(`item link to an item the app does not ship: ${it}`); continue; }
    if (!ilChIdx.has(l.ch)) { ilChIdx.set(l.ch, ilCh.length); ilCh.push(l.ch); }
    const m = byItem.get(id) || byItem.set(id, new Map()).get(id), c = ilChIdx.get(l.ch);
    (m.get(c) || m.set(c, new Set()).get(c)).add(n);
  }
  const ilItems = {};
  for (const [id, m] of [...byItem].sort()) ilItems[id] = [...m].sort((a, b) => a[0] - b[0]).map(([c, ns]) => [c, ...[...ns].sort((a, b) => a - b)]);
  fs.writeFileSync("itemlinks.js", `window.GD_IL = ${JSON.stringify({ ch: ilCh, items: ilItems })};\n`);
  console.log(`  item links: ${byItem.size} items to tree skills over ${ilCh.length} channels -> itemlinks.js`);
}

// ── devotion (galaxy image + FULL allocation model) ─────────────────────────
// Join devotion.json (affinity req/given, ordered stars w/ grants, link graph) to
// ui_layout.devotion.starPos (per-star pixel centre on the composed galaxy image),
// so each star is a clickable hit-target with real allocation semantics.
const dvSrc = uiLayout.devotion;
const starPos = dvSrc.starPos || {};
// affinity colour + icon from the game (tools/build_ui.py: style_nooutline_devotionaffinity0N, tagDevotionAffinity0N,
// ui/skills/devotion/devotion_affinity0N), in the game's 01..05 order
const AFFINITIES = Object.entries(readJSON(path.join("data", "affinities.json"))).map(([name, a]) => {
  const icon = a.icon.replace(/^assets\//, "");
  copied.add(icon);
  return { name, color: a.color, icon };
});
// UX-26 (D-022): a celestial power is the star's skill, or the buff it wraps (buffSkillName), when it carries a
// templateAutoCast controller (63 stars). It binds to a skill whose record class is exactly one of its skillTemplates'
// classes (Game.dll Skill::IsSkillA @ 0x103caef0 compares RTTI classes) and not on skillBlackList (IsSkillBlackListed
// @ 0x103caf30); it levels with devotion experience up to skillExperienceLevels' length. Its card ships in `grants`.
const powerGrants = {};
function powerOf(starSkill) {
  const top = starSkill && skillsRaw[starSkill];
  if (!top) return null;
  const p = top.templateAutoCast ? starSkill : top.buffSkillName && skillsRaw[top.buffSkillName]?.templateAutoCast ? top.buffSkillName : null;
  if (!p) return null;
  const r = skillsRaw[p], ctl = controllerOf(r.templateAutoCast);
  const binds = [...new Set((r.skillTemplates || []).map((t) => {
    const c = rawRecord(t)?.Class;
    if (!c) errors.push(`celestial power ${p}: skill template missing from the raw extract: ${t}`);
    return c;
  }).filter(Boolean))].sort();
  const lv = (r.skillExperienceLevels || []).length || Number(r.skillUltimateLevel || r.skillMaxLevel) || 1;
  const s = effectiveSkillRec(p);
  powerGrants[shortSkill(p)] = { name: r.name || top.name || null, desc: r.desc || top.desc || null, kind: grantKind(r.Class, s.Class),
    lines: tooltipLines(s, { ranks: lv, skillClass: s.Class }) };
  return { path: shortSkill(p), lv, ...(ctl || {}), cd: N(r.skillCooldownTime) || 0, binds,
    ...(r.skillBlackList ? { black: [].concat(r.skillBlackList).map(shortSkill) } : {}) };
}
function starGrants(grants) {
  const stats = [];
  for (const [field, val] of Object.entries(grants || {})) {
    if (/SkillName$/i.test(field)) continue;                     // buffSkillName/petSkillName: the power's wrapper
    if (field === "skillMaxLevel") continue;                     // "+1 rank to a celestial power" (structural, not a display stat)
    const lbl = labelOf(field);
    if (!lbl) continue;
    const v = Array.isArray(val) ? val.map(N) : N(val);
    if (Array.isArray(v) ? v.every((x) => x === 0) : v === 0) continue;
    stats.push({ field, name: lbl.name, conv: lbl.valueConvention || "flat", value: v });
  }
  return { stats };
}
let dvStars = 0, dvPixels = 0, powers = 0;
const constellations = Object.entries(devoRaw).map(([recPath, c]) => {
  const id = (recPath.match(/constellation(\d+)\.dbr$/) || [, recPath])[1];
  const stars = (c.stars || []).map((s, i) => {
    dvStars++;
    const px = starPos[(s.button || "").toLowerCase()];
    if (px) dvPixels++;
    const power = powerOf(s.skill);                  // a power's stats are its proc's, never the character's (UX-26)
    const g = power ? { stats: [] } : starGrants(s.grants);
    if (power) powers++;
    return { i: i + 1, px: px ? px[0] : null, py: px ? px[1] : null,
             name: s.name || c.name, desc: s.desc || "", stats: g.stats, lines: power ? [] : tooltipLines(s.grants || {}),
             ...(power ? { power } : {}) };
  });
  const placed = stars.filter((s) => s.px != null);
  const cx = placed.length ? Math.round(placed.reduce((a, s) => a + s.px, 0) / placed.length) : 0;
  const cy = placed.length ? Math.round(placed.reduce((a, s) => a + s.py, 0) / placed.length) : 0;
  return {
    id, name: c.name,
    affinity: (c.affinityGiven && c.affinityGiven[0] && c.affinityGiven[0].name) || null,
    cx, cy,
    affinityRequired: c.affinityRequired || [],
    affinityGiven: c.affinityGiven || [],
    starCount: c.starCount || stars.length,
    links: c.links || [],
    desc: c.desc || "",
    stars,
  };
});
const devotion = {
  canvas: { w: dvSrc.canvas.w, h: dvSrc.canvas.h, image: copyIcon(dvSrc.canvas.image) },
  maxPoints: progression.maxDevotionPoints,       // 55
  affinities: AFFINITIES,
  constellations,
};
if (!devotion.canvas.image) errors.push(`devotion galaxy image missing: ${dvSrc.canvas.image}`);

// ── guardrails ─────────────────────────────────────────────────────────────
const traitIndex = new Set(traits.map((t) => t.id));
const seen = new Set();
for (const it of items) {
  if (seen.has(it.id)) errors.push(`duplicate item id "${it.id}"`);
  seen.add(it.id);
  for (const tr of it.traits) if (!traitIndex.has(tr)) errors.push(`"${it.id}" has trait "${tr}" (no such trait record)`);
  if (it.icon && !fs.existsSync(path.join(ASSETS_DIR, it.icon))) errors.push(`"${it.id}" -> assets/${it.icon} (missing on disk)`);
}
for (const t of traits) if (!/^#[0-9a-fA-F]{6}$/.test(t.color)) warnings.push(`trait "${t.id}" invalid color`);
// coverage sanity: every slot TYPE should have at least one shippable item
const shippedTypes = new Set(items.map((it) => it.slot));
for (const type of Object.keys(SLOT_CLASSES)) if (!shippedTypes.has(type)) warnings.push(`slot type "${type}" has no items in the shipped subset`);

// ── hygiene report ─────────────────────────────────────────────────────────
const iconCount = copied.size;
// ── character sheet inputs (app.js § CHARACTER SHEET; rules in _gd_extract/code/PROCEDURAL_MAP.md § 3, § 8).
// The app implements the OA/DA equations; a game update that changes their text fails the build here.
const SHEET_EQ = {
  offensiveAbilityEquation: "(offensiveAbilityDV + (characterLevelDV * 12) + ((dexterityDV + bonusDV) *0.5)) * (1 + (offensiveAbilityModifierDV / 100))+53",
  defensiveAbilityEquation: "(defensiveAbilityDV + (characterLevelDV * 12) + ((strengthDV + bonusDV) *0.5)) * (1 + (defensiveAbilityModifierDV / 100))+53",
};
for (const [k, want] of Object.entries(SHEET_EQ))
  if (formulas.combat[k] !== want) errors.push(`game_formulas combat.${k} changed: "${formulas.combat[k]}" (update app.js sheet())`);
if (!progression.character) errors.push("progression.json has no character block (run _gd_extract/tools/build_progression.py)");
// armour protects one body region; the sheet shows the hit-chance-weighted average (combatRegion*Chance)
const REGION_OF_SLOT = { head: "Head", shoulders: "Shoulders", chest: "Torso", waist: "Torso", hands: "Arms", legs: "Legs", feet: "Feet" };
const regionChance = {};
for (const reg of new Set(Object.values(REGION_OF_SLOT))) {
  const v = formulas.combat[`combatRegion${reg}Chance`];
  if (typeof v !== "number") errors.push(`game_formulas combat.combatRegion${reg}Chance missing`);
  regionChance[reg] = v;
}
const sheet = { ...(progression.character || {}), regionOfSlot: REGION_OF_SLOT, regionChance };
delete sheet.source;

console.log("── GD data hygiene report ─────────────────────────");
console.log(`✓ ${items.length} items, ${masteries.length} masteries, ${traits.length} traits, ${iconCount} icons copied`);
const byRarity = items.reduce((a, i) => ((a[i.rarity] = (a[i.rarity] || 0) + 1), a), {});
console.log(`  rarity: ${Object.entries(byRarity).map(([k, v]) => `${k}=${v}`).join(", ")}`);
console.log(`  paperdoll: ${paperdoll.slots.length} slots · skilltree: ${Object.keys(skilltree.classes).length} classes, ${stIcons}/${stNodes} nodes iconed, ${stModRes}/${stMods} modifier prereqs resolved, ${stDeps} game prerequisites (skillDependancy)`);
if (powers < 60) errors.push(`celestial powers: ${powers} found, 63 expected (templateAutoCast on the star skill or its buff)`);
console.log(`  devotion: ${constellations.length} constellations, ${dvPixels}/${dvStars} stars placed, ${powers} celestial powers · budgets: L${progression.maxPlayerLevel}, ${progression.maxDevotionPoints} devo, mastery bar ${progression.masteryBarMax}`);
if (errors.length) { console.log(`✗ ${errors.length} error(s):`); errors.slice(0, 40).forEach((e) => console.log(`    ${e}`)); if (errors.length > 40) console.log(`    …and ${errors.length - 40} more`); }
if (warnings.length) { console.log(`⚠ ${warnings.length} warning(s):`); warnings.forEach((w) => console.log(`    ${w}`)); }
console.log("─".repeat(52));

// UX-24: one card per granted skill record, at the levels items grant it. `kind` sorts it the way the guides place it
// (tools/combo_dossiers.py reads it from here): a button (attack, debuff, buff, summon, movement, default attack), a
// weapon pool skill or an always-on one (passive, toggle). An item with a controller makes any of them a proc instead.
function grantKind(cls, effCls) {
  const c = cls || "", e = effCls || "";
  if (/^Skill_WPAttack/.test(c)) return "wps";
  if (/^Skill_WeaponPool/.test(c)) return "default attack";
  if (/Toggled/.test(c)) return "toggle";
  if (/Passive/.test(c) || (c === "Skill_BuffRadius" && /Passive/.test(e))) return "passive";
  if (/SpawnPet/.test(c)) return "summon";
  if (/Leap|Teleport|Disengage|Blink|Charge/.test(c)) return "movement";
  if (/Debuf|Contageous/.test(e) || /^Skill_AttackBuff/.test(c)) return "debuff";
  if (/^Skill_(Buff|GiveBonus|RefreshCooldown)/.test(c) && !/^Skill_BuffAttack/.test(c)) return "buff";
  return "attack";
}
const grants = {};
for (const [p, lv] of [...grantLevels].sort((a, b) => a[0].localeCompare(b[0]))) {
  const raw = skillsRaw[p] || skillsRaw[p.toLowerCase()];
  if (!raw) { errors.push(`granted skill record missing from skills.json: ${p}`); continue; }
  const s = effectiveSkillRec(p);
  grants[shortSkill(p)] = { name: raw.name || s.name || null, desc: s.desc || raw.desc || null, kind: grantKind(raw.Class, s.Class),
    cls: raw.Class || undefined,                       // DAT-40: a celestial power binds to it by this class
    lines: tooltipLines(s, { ranks: lv, skillClass: s.Class }) };
}
Object.assign(grants, powerGrants);                    // UX-26: celestial power cards, keyed like item grants
{ // a +N line must land on a tree node by record (the app and the guides match by path)
  const nodes = new Set(Object.values(skilltree.classes).flatMap((c) => c.nodes.map((n) => n.skill)));
  const miss = new Set([...items, ...components, ...augments, ...refItems].flatMap((i) => i.skills || [])
    .concat(sets.flatMap((st) => st.tiers.flatMap((t) => t.skills)))
    .filter((g) => g.type === "augmentSkill" && !nodes.has(`records/skills/${g.path}.dbr`)).map((g) => `${g.name} (${g.path})`));
  if (miss.size) warnings.push(`${miss.size} +skill line(s) name no tree node: ${[...miss].slice(0, 5).join(", ")}`);
}
console.log(`  granted skills: ${Object.keys(grants).length} records`);

const hard = errors.length + (STRICT ? warnings.length : 0);
if (hard) { console.error(`BUILD FAILED: ${hard} error(s). data.js left untouched.`); process.exit(1); }

const data = { masteries, items, refItems, components, augments, sets, grants, autoText, traits, slots: SLOTS, statMeta, difficulty, paperdoll, skilltree, devotion, sheet,
  progression: {
    maxLevel: progression.maxPlayerLevel, maxDevotionPoints: progression.maxDevotionPoints,
    masteryBarMax: progression.masteryBarMax, tierLevels: progression.skillMasteryTierLevel,
    skillPointsPerLevel: progression.skillPointsPerLevel, attributePointsPerLevel: progression.attributePointsPerLevel,
    dualClassNames: progression.dualClassNames,
  },
  meta: { source: "_gd_extract", subset: "Epic+Legendary", generated: "unverified extract" } };

// ── cache-bust (rule A-cache-bust): every asset path in data.js carries ?v=<md5[:8]> of its bytes, so a changed
// image is a new URL. A string that looks like an asset path but was never copied is an error (no silent fallback).
const verOf = (rel) => crypto.createHash("md5").update(fs.readFileSync(path.join(ASSETS_DIR, rel))).digest("hex").slice(0, 8);
const versioned = new Map([...copied].map((rel) => [rel, `${rel}?v=${verOf(rel)}`]));
const ASSET_LIKE = /^[\w./-]+\.(png|jpe?g|webp)$/i;
const stamp = (v) => {
  if (typeof v === "string") {
    if (versioned.has(v)) return versioned.get(v);
    if (ASSET_LIKE.test(v)) errors.push(`asset path "${v}" in data.js was never copied into assets/`);
    return v;
  }
  if (Array.isArray(v)) return v.map(stamp);
  if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, stamp(x)]));
  return v;
};
const stamped = stamp(data);
// art left in assets/ by an older build ships but is never loaded
const onDisk = [];
(function walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p); else onDisk.push(path.relative(ASSETS_DIR, p).split(path.sep).join("/"));
  }
})(ASSETS_DIR);
// the UI kit's files (tools/build_ui.py, provenance in data/provenance.json) are shipped by that step
const kit = Object.keys(readJSON(path.join("data", "provenance.json"))).map((p) => p.replace(/^assets\//, ""));
const stale = onDisk.filter((rel) => !copied.has(rel) && !kit.includes(rel));
if (stale.length) warnings.push(`${stale.length} file(s) in assets/ not used by this build (e.g. ${stale[0]}); delete them`);
if (errors.length || (STRICT && warnings.length)) {
  [...errors, ...(STRICT ? warnings : [])].forEach((e) => console.log(`    ${e}`));
  console.error("BUILD FAILED: data.js left untouched."); process.exit(1);
}
fs.writeFileSync(OUT, `window.${ACRONYM}_DATA = ${JSON.stringify(stamped)};\n`);
// service-worker precache list: the exact ?v= URLs the app requests, versioned by their hashes
const kitVersioned = kit.filter((rel) => !copied.has(rel)).map((rel) => `${rel}?v=${verOf(rel)}`);
const precache = [...versioned.values(), ...kitVersioned].sort().map((u) => `assets/${u}`);
const listVersion = crypto.createHash("md5").update(precache.join("\n")).digest("hex").slice(0, 8);
fs.writeFileSync("precache-list.json", JSON.stringify({ version: listVersion, assets: precache }) + "\n");
console.log(`Wrote ${OUT} (window.${ACRONYM}_DATA) — ${items.length} items, ${iconCount} icons; precache-list.json (${precache.length}).`);
// stamp index.html (+ sw.js BUILD) from the new data.js / app.js / styles.css
execFileSync("python", [path.resolve("..", "tools", "app", "stamp_cache.py"), "."], { stdio: "inherit" });
if (DATA_ONLY) { console.log("--data-only: guides and highlights not rebuilt"); process.exit(0); }
// combo guides (DAT-4/5): one dossier per mastery pair, from the skill trees just written into data.js, with the
// authored theorycraft (tools/dossier_notes.json); --strict fails on a theorycraft name not in the game data
{ const uo = unorderedFields(); if (uo.length) console.log(`  tooltips: ${uo.length} skill fields have no place in the game's print order (shown last): ${uo.slice(0, 12).join(", ")}`); }
{ const up = unprintedFields(); if (up.length) console.log(`  tooltips: ${up.length} record fields have values no game tooltip code reads (not shown): ${up.slice(0, 12).map(([f, n]) => f + "(" + n + ")").join(", ")}`); }
execFileSync("python", [path.join("tools", "combo_dossiers.py"), ...(STRICT ? ["--strict"] : [])], { stdio: "inherit" });
// single-mastery pages (DAT-49): facts from the unit packets + authored prose -> docs/single/*.md, singles.js
execFileSync("python", [path.join("tools", "single_page.py"), "build"], { stdio: "inherit" });
// stat highlights (HL-1..HL-5): stat list, colour pairs and one list per guide route, from the dossiers just written
execFileSync("node", [path.join("tools", "highlights.mjs"), ...(STRICT ? ["--strict"] : [])], { stdio: "inherit" });
