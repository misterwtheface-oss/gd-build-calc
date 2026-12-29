/*
  Grim Dawn Build Calculator — app logic.
  Reads window.GD_DATA (generated into data.js by build-data.mjs).

  Scope:
    - Character level → skill/devotion point BUDGETS (from the game's own progression table).
    - Skill trees: authentic per-mastery layout with REAL point allocation — mastery-bar
      investment (unlocks tier-gated skills), per-node ranks, modifier prereqs. This is the
      class picker (choosing a mastery replaces the old "select your class" chips).
    - Devotion: the celestial galaxy with clickable stars, affinity accrual + thresholds,
      link-ordered allocation, and a 55-point budget.
    - GD paperdoll: 14 gear slots; click → item selector overlay.
    - Live totals: gear + mastery-bar attributes + allocated skill/devotion flat bonuses,
      difficulty resist penalties, resists cap at 80.

  House conventions:
    - Overlays statically sized (CSS); every re-render PRESERVES scroll position.
    - Escape / ✕ / backdrop = dismiss. Event delegation: one handler per root.
    - Allocation state is LEGALIZED after every change (cascading un-allocation).
*/
(function () {
  "use strict";

  const DATA = window.GD_DATA || {};
  const ST = DATA.skilltree || { classes: {}, tierLevels: [], masteryMax: 50 };
  const DV = DATA.devotion || { constellations: [], affinities: [], maxPoints: 55, canvas: {} };
  const PROG = DATA.progression || { maxLevel: 100, maxDevotionPoints: 55, masteryBarMax: 50, tierLevels: ST.tierLevels || [], skillPointsPerLevel: [], dualClassNames: {} };
  const STORAGE_KEY = "gdbc.build";
  // Feature toggles (rule A-feature-toggle). synergy: links between the two masteries' skills from the synergy graph
  // (DAT-3: every link joins two code-cited rows; D-002 kept it hidden until then).
  const FEATURES = { synergy: true, dossier: true, highlights: true };
  const DOSS = window.GD_DOSSIERS || { combos: {}, single: {}, records: {} };
  const SINGLES = window.GD_SINGLES || {};   // single-mastery pages (DAT-49), tools/single_page.py
  // stat highlights (D-019): stats by label (the saved key) and by the record field their tooltip line is keyed by;
  // colour pairs { light, dark } of the game's text colour codes, and each code's colour (Engine.dll, HL-5)
  const HL = window.GD_HL || { stats: [], codes: null, routes: {} };
  const hlByLabel = new Map(HL.stats.map((s) => [s.l, s]));
  const hlByKey = new Map(HL.stats.flatMap((s) => (s.k || []).map((k) => [k, s])));
  const hlPairs = (HL.codes && HL.codes.pairs) || {};
  const hlRGB = (HL.codes && HL.codes.letters) || {};

  const byId = new Map((DATA.items || []).map((it) => [it.id, it]));
  // components and augments (CRAFT-1): one of each per gear item, if the item's class is in its `fits`
  const compById = new Map((DATA.components || []).map((c) => [c.id, c]));
  const augById = new Map((DATA.augments || []).map((c) => [c.id, c]));
  const setById = new Map((DATA.sets || []).map((x) => [x.id, x]));   // item sets (UX-16)
  const craftFits = (c, it) => !!(c && it && (c.fits || []).includes(it.cls));
  const traitById = new Map((DATA.traits || []).map((t) => [t.id, t]));
  const slotById = new Map((DATA.slots || []).map((s) => [s.id, s]));
  const affColor = new Map((DV.affinities || []).map((a) => [a.name, a.color]));
  const itemsBySlotType = new Map();
  for (const it of DATA.items || []) {
    if (!itemsBySlotType.has(it.slot)) itemsBySlotType.set(it.slot, []);
    itemsBySlotType.get(it.slot).push(it);
  }
  for (const arr of itemsBySlotType.values())
    arr.sort((a, b) => (rarityRank(b.rarity) - rarityRank(a.rarity)) || a.name.localeCompare(b.name));

  // skill-node index: skill path -> { cid, node }; and constellation index by id
  const fullSkill = (p) => `records/skills/${p}.dbr`;   // data.js ships skill paths without the prefix and suffix
  const nodeByPath = new Map();
  for (const [cid, cls] of Object.entries(ST.classes)) for (const n of cls.nodes) nodeByPath.set(n.skill, { cid, node: n });
  const devoById = new Map((DV.constellations || []).map((c) => [c.id, c]));

  const DIFFICULTIES = ["Normal", "Elite", "Ultimate"];
  const ATTR_KEYS = ["strength", "dexterity", "intelligence"];   // engine names of Physique, Cunning, Spirit
  const TIER_LEVELS = PROG.tierLevels || [1, 5, 10, 15, 20, 25, 32, 40, 50];
  const MASTERY_MAX = PROG.masteryBarMax || 50;
  function rarityRank(r) { return { Legendary: 4, Epic: 3, Rare: 2, Magical: 1, Common: 0 }[r] ?? 0; }

  // ── state ──────────────────────────────────────────────────────────────────
  const state = {
    level: PROG.maxLevel || 100,
    masteries: [],            // ordered class ids (primary first), max 2
    bar: {},                  // { cid: masteryBarPoints }
    attr: {},                 // attribute points spent: { strength, dexterity, intelligence } (Physique/Cunning/Spirit)
    skills: {},               // { skillPath: rank }
    devotion: {},             // { "cid:starIndex": true }
    build: {},                // { slotId: itemId | null }
    comp: {},                 // { slotId: componentId } socketed in that slot's item
    aug: {},                  // { slotId: augmentId } applied to that slot's item
    difficulty: "Ultimate",   // a finished character: every quest skill point (user 2026-12-18)
    ovl: null,                // item selector
    skill: null,              // { cid } skill-tree overlay
    devo: null,               // { z, sel } devotion overlay
    edge: "off",              // synergy focus: "off" | "all" | <damage-type key>
    preview: null,            // a guide route on trial: { name, prev, a, b, i, route } (prev = the saved build it stands in for)
    guide: null,              // UX-23: the kept route's guide link { a, b, route } (route NAME: indexes change on regeneration)
    hl: {},                   // HL-2: highlighted stats { <stat label>: <colour pair name> }
  };

  // DAT-3: the synergy links between the two picked masteries (null unless 2 picked and linked). ST.links packs the
  // extract's synergy graph: links = [from node, to node, channel]; `from` produces the channel, `to` consumes it.
  // shared = the channels that join them, most links first; roles = per skill path, the channels it feeds / is fed by.
  // the links between two masteries' skills (one lookup for the Synergy drop-down and the combo guides)
  const edgeCache = new Map();
  function currentEdge() {
    return state.masteries.length === 2 ? edgeFor(state.masteries) : null;
  }
  function edgeFor(pair) {
    if (!FEATURES.synergy || !ST.links) return null;
    const key = pair.map((c) => Number(c)).sort((a, b) => a - b).join("");
    if (edgeCache.has(key)) return edgeCache.get(key);
    const LK = ST.links, pre = (c) => `records/skills/playerclass${c}/`;
    const pick = new Set(pair.map(pre)), mOf = (i) => LK.nodes[i].slice(0, pre("00").length);
    const links = [], count = new Map();
    for (const l of LK.links) {
      const a = mOf(l[0]), b = mOf(l[1]);
      if (a === b || !pick.has(a) || !pick.has(b)) continue;
      links.push(l); count.set(l[2], (count.get(l[2]) || 0) + 1);
    }
    const shared = [...count].map(([c, n]) => ({ type: LK.ch[c].name, c, n, rr: LK.ch[c].cat === "Resistance Reduction" }))
      .sort((x, y) => y.n - x.n || x.type.localeCompare(y.type));
    const e = shared.length ? { combo: LK.combos[key] || "", shared, links } : null;
    edgeCache.set(key, e);
    return e;
  }
  // the damage-type keys currently focused (null = off); "all" = every shared type, else the one picked
  function selectedEdgeTypes() {
    const e = currentEdge(); if (!e || state.edge === "off") return null;
    const all = e.shared.map((d) => d.type);
    if (state.edge !== "all" && all.includes(state.edge)) return new Set([state.edge]);
    return new Set(all);
  }
  Object.assign(state, load());
  for (const s of DATA.slots || []) if (!(s.id in state.build)) state.build[s.id] = null;
  // NOTE: legalize runs at the very bottom, once all const helpers are initialized.

  // ── persistence ──────────────────────────────────────────────────────────
  // Saved shape v4 = { v, level, masteries, bar, attr, skills, devotion, build, comp, aug, difficulty, guide? }; guide =
  // the kept route's guide link (UX-23), optional, so older v4 saves just lack it. v3 is the same
  // but saved while Normal was the default difficulty, so a v3 or older save loads on Ultimate (user 2026-12-18). v2 is
  // also without comp / aug (no components or augments); v1 (and a save with no `v`, the pre-versioning shape) also
  // lacks `attr`, which loads as no points spent.
  const SAVE_VERSION = 4;
  function fromSaved(v) {
    if (!v || typeof v !== "object") return {};
    // (runs before the html helpers below are initialised, so no clamp() here)
    return { level: Math.max(1, Math.min(PROG.maxLevel, Number(v.level) || PROG.maxLevel)), masteries: (v.masteries || []).filter((c) => ST.classes[c]).slice(0, 2),
             bar: v.bar || {}, skills: v.skills || {},
             attr: Object.fromEntries(ATTR_KEYS.map((a) => [a, Math.max(0, Math.floor(Number((v.attr || {})[a]) || 0))])), devotion: v.devotion || {}, build: v.build || {},
             comp: v.comp || {}, aug: v.aug || {},
             difficulty: (v.v || 0) >= 4 && DIFFICULTIES.includes(v.difficulty) ? v.difficulty : "Ultimate",
             guide: v.guide && typeof v.guide.route === "string" && typeof v.guide.a === "string"
               ? { a: v.guide.a, b: typeof v.guide.b === "string" ? v.guide.b : null, route: v.guide.route } : null,
             // HL-2: optional like guide; a stat or colour no longer in the data drops out
             hl: Object.fromEntries(Object.entries(v.hl && typeof v.hl === "object" ? v.hl : {})
               .filter(([l, h]) => hlByLabel.has(l) && hlPairs[h])) };
  }
  function toSaved() {
    return { v: SAVE_VERSION, level: state.level, masteries: state.masteries, bar: state.bar, attr: state.attr, skills: state.skills,
             devotion: state.devotion, build: state.build, comp: state.comp, aug: state.aug, difficulty: state.difficulty,
             ...(state.guide ? { guide: state.guide } : {}), ...(Object.keys(state.hl).length ? { hl: state.hl } : {}) };
  }
  function load() {
    try { return fromSaved(JSON.parse(localStorage.getItem(STORAGE_KEY))); } catch { return {}; }
  }
  // a preview is never written over the stored build: a reload while previewing comes back to the build it stood in for
  function persist() { if (!state.preview) localStorage.setItem(STORAGE_KEY, JSON.stringify(toSaved())); }
  // replace the whole build with a saved shape (a saved build, a share link, a guide route)
  function applySaved(v) {
    Object.assign(state, { masteries: [], bar: {}, attr: {}, skills: {}, devotion: {}, build: {}, comp: {}, aug: {}, guide: null, hl: {} }, fromSaved(v));
    for (const s of DATA.slots || []) if (!(s.id in state.build)) state.build[s.id] = null;
    legalizeSkills(); legalizeDevotion(); trimToBudget(); trimAttrToBudget(); handsRule("mainhand");
  }
  // UX-10: a two-handed weapon takes both hands, as in the game: equipping one empties the off-hand, and equipping an
  // off-hand item takes the two-hander out. Returns what it removed, for a toast.
  function handsRule(slotId) {
    const mh = byId.get(state.build.mainhand), oh = byId.get(state.build.offhand);
    const clear = (k) => { state.build[k] = null; delete state.comp[k]; delete state.aug[k]; };
    if (mh && mh.twoHand && oh) {
      const drop = slotId === "offhand" ? "mainhand" : "offhand", gone = drop === "mainhand" ? mh : oh;
      clear(drop); return `${gone.name} removed: ${mh.name} is two-handed`;
    }
    // UX-11: a weapon in the off-hand is dual wielding: it needs a skill or item that enables it for its kind
    // (melee or ranged), and a main-hand weapon of the same kind
    if (oh && oh.slot === "mainhand") {
      const d = dualAllowed(), melee = MELEE1H.has(oh.cls);
      const ok = (melee ? d.melee : d.ranged) && mh && (melee ? MELEE1H.has(mh.cls) : mh.cls === PISTOL);
      if (!ok) { clear("offhand"); return `${oh.name} removed from the off-hand: dual wielding needs ${melee ? "two melee weapons and a skill or item that enables melee" : "two pistols and a skill or item that enables ranged"} dual wielding`; }
    }
    return "";
  }
  const hasContent = (v) => !!(v.masteries.length || Object.values(v.build).some(Boolean) || Object.keys(v.devotion).length);

  // saved builds (UX-8): named copies of the saved shape, kept on this device
  const SAVED_KEY = "gdbc.saved";
  function savedList() { try { const a = JSON.parse(localStorage.getItem(SAVED_KEY)); return Array.isArray(a) ? a : []; } catch { return []; } }
  const writeSaved = (a) => localStorage.setItem(SAVED_KEY, JSON.stringify(a));
  const isSaved = (v) => savedList().some((e) => JSON.stringify(e.data) === JSON.stringify(v));
  // a name already in the list is updated in place; returns true on an update
  function saveBuild(name, data) {
    const list = savedList(), i = list.findIndex((e) => e.name === name);
    const entry = { id: i >= 0 ? list[i].id : Date.now().toString(36), name, at: new Date().toLocaleDateString("en-CA"), data };
    if (i >= 0) list[i] = entry; else list.unshift(entry);
    writeSaved(list);
    return i >= 0;
  }

  // share link: #b=<base64url of the deflated save>. Skill paths drop their common "records/skills/" / ".dbr"
  // wrapping and empty gear slots are left out, to keep the link short.
  const SKILL_PRE = "records/skills/", SKILL_EXT = ".dbr";
  const b64url = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const unb64url = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  async function pipeBytes(bytes, stream) { return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer()); }
  async function shareLink() {
    const s = toSaved();
    const skills = {};
    for (const [p, r] of Object.entries(s.skills)) skills[p.startsWith(SKILL_PRE) && p.endsWith(SKILL_EXT) ? p.slice(SKILL_PRE.length, -SKILL_EXT.length) : p] = r;
    const build = Object.fromEntries(Object.entries(s.build).filter(([, id]) => id));
    const json = new TextEncoder().encode(JSON.stringify({ ...s, skills, build }));
    const packed = await pipeBytes(json, new CompressionStream("deflate-raw"));
    return location.origin + location.pathname + "#b=" + b64url(packed);
  }
  async function readShared(hash) {
    const m = /^#b=([\w-]+)$/.exec(hash || ""); if (!m) return null;
    const json = new TextDecoder().decode(await pipeBytes(unb64url(m[1]), new DecompressionStream("deflate-raw")));
    const v = JSON.parse(json);
    const skills = {};
    for (const [p, r] of Object.entries(v.skills || {})) skills[p.includes("/") && !p.startsWith("records/") ? SKILL_PRE + p + SKILL_EXT : p] = r;
    return { ...v, skills };
  }
  async function shareBuild() {
    let url;
    try { url = await shareLink(); } catch { return toast("Couldn't make a link in this browser"); }
    if (navigator.share) { try { await navigator.share({ title: comboName() || "Grim Dawn build", url }); return; } catch (e) { if (e.name === "AbortError") return; } }
    try { await navigator.clipboard.writeText(url); toast("Build link copied"); }
    catch { prompt("Copy this link", url); }
  }
  function toast(msg) {
    const t = document.createElement("div");
    t.className = "toast"; t.textContent = msg;
    document.body.append(t);
    setTimeout(() => t.remove(), 2000);
  }

  // ── missing assets: never hidden. A broken image is logged and outlined red so it gets fixed;
  // icon-less data (the build lists each one as a warning) is reported once at load.
  document.addEventListener("error", (e) => {
    const el = e.target;
    if (el instanceof HTMLImageElement && !el.classList.contains("asset-missing")) {
      el.classList.add("asset-missing");
      console.error(`[GD] missing asset: ${el.getAttribute("src")}`);
    }
  }, true);
  {
    const iconless = Object.values(ST.classes).flatMap((c) => c.nodes.filter((n) => !n.icon).map((n) => `${c.name}: ${n.name || n.skill}`));
    if (iconless.length) console.error(`[GD] ${iconless.length} skill node(s) without an icon:\n  ${iconless.join("\n  ")}`);
  }

  // ── html helpers ───────────────────────────────────────────────────────────
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => (n > 0 ? "+" + n : String(n));
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const raritySlug = (r) => "rar-" + String(r || "common").toLowerCase();
  function textColorFor(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ""));
    if (!m) return "#fff";
    const n = parseInt(m[1], 16), r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 > 0.6 ? "#111" : "#fff";
  }

  // format a labelled value by its convention (flat / percent / seconds)
  function fmtVal(v, conv) {
    const s = v > 0 ? "+" + v : String(v);
    if (conv === "percent") return (v > 0 ? "+" : "") + v + "%";
    if (conv === "seconds") return v + "s";
    return s;
  }

  // ══ BUDGETS ═════════════════════════════════════════════════════════════════
  // Quest skill points (grimdawn.fandom.com Masteries, user 2026-12-18; the quest records are not extracted): Kasparov's
  // Experiment and The Hidden Path on each difficulty, The Other You and the four Forgotten Gods quests on Ultimate.
  // The difficulty picked counts as reached, with every quest on it and below done.
  const QUEST_SKILL_POINTS = { Normal: 2, Elite: 4, Ultimate: 11 };
  // Reaching level L awards skillModifierPoints[L - 2]: the level-up handler FUN_1021a110 (Game.dll 0x1021a110) reads
  // the table at newLevel - 2, so level 1 has none and level 100 has 237 (147 + 80 + 10).
  function skillPointsAvailable(level = state.level, difficulty = state.difficulty) {
    const arr = PROG.skillPointsPerLevel || [];
    let sum = (PROG.initialSkillPoints || 0) + (QUEST_SKILL_POINTS[difficulty] || 0);
    for (let i = 0; i < level - 1 && i < arr.length; i++) sum += arr[i];
    return sum;
  }
  function skillPointsUsed() {
    let sum = 0;
    for (const cid of state.masteries) sum += state.bar[cid] || 0;
    for (const r of Object.values(state.skills)) sum += r;
    return sum;
  }
  // gear skill ranks (user 2026-12-18): +N to a skill (augmentSkill) and +N to all of a mastery's skills (augmentMastery)
  // from the equipped items and their components / augments. They count only on a skill with a point, can lift it past
  // its top manual rank up to its ultimate level, and never raise the mastery bar. tools/combo_dossiers.py gear_ranks()
  // counts the same for the guides.
  function gearRanks() {
    const out = {}, cids = state.masteries || [], g0 = gearState();
    const grants = [...g0.active].flatMap((sid) => slotParts(sid).flatMap((x) => x.skills || []))
      .concat(setTiers(g0.counts).flatMap((t) => t.tier.skills));
    for (const g of grants) {
      const lv = Number(g.level); if (!(lv > 0)) continue;
      if (g.type === "augmentSkill") {                // by record (UX-24): a name can repeat across trees
        const info = g.path && nodeByPath.get(fullSkill(g.path));
        if (info && cids.includes(info.cid) && !info.node.masteryBar) out[info.node.skill] = (out[info.node.skill] || 0) + lv;
      } else if (g.type === "augmentMastery") {
        for (const cid of cids) if (ST.classes[cid]?.name === g.name)
          for (const n of ST.classes[cid].nodes) if (!n.masteryBar) out[n.skill] = (out[n.skill] || 0) + lv;
      }
    }
    return out;
  }
  let gearRankKey = "", gearRankCache = {};
  function gearBonus(path) {                         // recomputed whenever the gear or the masteries change
    const k = gearStateKey();
    if (k !== gearRankKey) { gearRankKey = k; gearRankCache = gearRanks(); }
    return gearRankCache[path] || 0;
  }
  // the rank a skill works at: its points plus gear ranks (only once it has a point), capped at the ultimate level
  function effRank(n, rank = state.skills[n.skill] || 0) {
    return rank > 0 ? Math.min(rank + gearBonus(n.skill), n.ultimateLevel || n.maxLevel) : 0;
  }
  function gearRanksUsed() {
    let sum = 0;
    for (const [p, r] of Object.entries(state.skills)) { const n = nodeByPath.get(p)?.node; if (n && r > 0) sum += effRank(n, r) - r; }
    return sum;
  }
  function devoUsed() { return Object.keys(state.devotion).length; }
  // one attribute point per level after the first (playerlevels.dbr characterModifierPoints)
  const attrPointsAvailable = () => (state.level - 1) * (PROG.attributePointsPerLevel ?? 1);
  const attrPointsUsed = () => ATTR_KEYS.reduce((n, a) => n + (state.attr[a] || 0), 0);
  // Lowering the level refunds attribute points from the attribute with the most points. Returns the count.
  function trimAttrToBudget() {
    let n = 0;
    while (attrPointsUsed() > attrPointsAvailable()) {
      const a = [...ATTR_KEYS].sort((x, y) => (state.attr[y] || 0) - (state.attr[x] || 0))[0];
      state.attr[a] -= 1; n++;
    }
    return n;
  }
  const masteryLevel = (cid) => state.bar[cid] || 0;
  const tierUnlocked = (cid, tier) => masteryLevel(cid) >= (TIER_LEVELS[tier - 1] || 1);
  function comboName(ms = state.masteries) {
    if (!ms.length) return "";
    if (ms.length === 1) return ST.classes[ms[0]]?.name || "";
    const key = ms.map((c) => String(Number(c))).sort((a, b) => a - b).join("");
    return (PROG.dualClassNames || {})[key] || ms.map((c) => ST.classes[c]?.name).join(" / ");
  }

  // ══ LEGALIZE (cascading un-allocation after any change) ══════════════════════
  function legalizeSkills() {
    for (const cid of Object.keys(state.bar)) if (!state.masteries.includes(cid)) delete state.bar[cid];
    for (const cid of state.masteries) state.bar[cid] = clamp(state.bar[cid] || 0, 0, MASTERY_MAX);
    let changed = true;
    while (changed) {
      changed = false;
      for (const path of Object.keys(state.skills)) {
        const info = nodeByPath.get(path);
        if (!info || !state.masteries.includes(info.cid)) { delete state.skills[path]; changed = true; continue; }
        const n = info.node;
        if (!tierUnlocked(info.cid, n.tier)) { delete state.skills[path]; changed = true; continue; }
        if (!skillReqMet(n)) { delete state.skills[path]; changed = true; continue; }
        if (state.skills[path] > n.maxLevel) { state.skills[path] = n.maxLevel; changed = true; }
        if (state.skills[path] <= 0) { delete state.skills[path]; changed = true; }
      }
    }
    if (typeof byId !== "undefined" && state.build) { const m = handsRule("skills"); if (m && typeof toast === "function") toast(m); }   // UX-11
  }

  // Lowering the character level can leave more points spent than the level grants. Refund from the top:
  // skill ranks in the highest tier first (modifiers before their base skill), then mastery-bar levels.
  // Returns the number of points refunded.
  function trimToBudget() {
    const before = skillPointsUsed();
    while (skillPointsUsed() > skillPointsAvailable()) {
      const ranked = Object.keys(state.skills).map((p) => nodeByPath.get(p)).filter(Boolean)
        .sort((a, b) => (b.node.tier - a.node.tier) || ((b.node.requires ? 1 : 0) - (a.node.requires ? 1 : 0)));
      if (ranked.length) {
        const p = ranked[0].node.skill;
        state.skills[p] -= 1;
        if (state.skills[p] <= 0) delete state.skills[p];
      } else {
        const cid = [...state.masteries].sort((a, b) => masteryLevel(b) - masteryLevel(a))[0];
        if (!cid || masteryLevel(cid) <= 0) break;
        state.bar[cid] -= 1;
      }
      legalizeSkills();
    }
    return before - skillPointsUsed();
  }

  const reqMet = (reqs, aff) => (reqs || []).every((r) => (aff[r.name] || 0) >= r.amount);
  function starParents(con, i) { return (con.links || []).filter((l) => l[0] === i).map((l) => l[1]); }
  // Growth simulation: which constellations are reachable + the affinity they grant.
  function devoAffinityState() {
    const allocByCon = {};
    for (const k of Object.keys(state.devotion)) {
      const [cid, i] = k.split(":"); (allocByCon[cid] = allocByCon[cid] || new Set()).add(+i);
    }
    const aff = {}; const opened = new Set(); let grow = true;
    while (grow) {
      grow = false;
      for (const con of DV.constellations) {
        if (opened.has(con.id)) continue;
        if (reqMet(con.affinityRequired, aff)) {
          opened.add(con.id); grow = true;
          const alloc = allocByCon[con.id];
          if (alloc && alloc.size >= con.starCount) for (const g of con.affinityGiven || []) aff[g.name] = (aff[g.name] || 0) + g.amount;
        }
      }
    }
    return { aff, opened, allocByCon };
  }
  function legalizeDevotion() {
    let changed = true;
    while (changed) {
      changed = false;
      const { opened, allocByCon } = devoAffinityState();
      for (const k of Object.keys(state.devotion)) {
        const [cid, iss] = k.split(":"); const i = +iss; const con = devoById.get(cid);
        if (!con || !opened.has(cid)) { delete state.devotion[k]; changed = true; continue; }
        const parents = starParents(con, i);
        const alloc = allocByCon[cid] || new Set();
        if (parents.length && !parents.every((p) => alloc.has(p))) { delete state.devotion[k]; changed = true; }
      }
    }
  }

  // ══ CHARACTER SHEET ═════════════════════════════════════════════════════════
  // Rules from the game code (_gd_extract/code/PROCEDURAL_MAP.md § 3 OA/DA, § 8 attributes / health / energy);
  // inputs from the game records (DATA.sheet: malepc01.dbr base values, playerlevels.dbr increments,
  // combatformulas.dbr region hit chances). Not yet checked against an in-game character (DAT-1).
  const SH = DATA.sheet || {};
  const STAT_SET = new Set((DATA.statMeta || []).map((m) => m.field));
  const metaOf = new Map((DATA.statMeta || []).map((m) => [m.field, m]));
  const ATTR_FIELD = { strength: "characterStrength", dexterity: "characterDexterity", intelligence: "characterIntelligence" };
  const ELEMENTAL = new Set(["defensiveFire", "defensiveCold", "defensiveLightning"]);
  const PCT_GROUPS = new Set(["pct", "resist", "elemental", "maxres"]);
  // skills whose bonuses are on the character sheet: passives and toggled auras, and the modifiers / transmuters
  // of those. Actives and timed buffs only apply while used.
  const SHEET_KINDS = new Set(["Passive", "Toggle"]);
  // UX-11: weapon needs and dual wielding, after the game (SkillProfile weapon flags; Skill::IsQualifyingWeapons: no
  // listed type, or either hand holds one; Skill::QualifyingHandState: the dual / hand-state mask; a non-zero mask on
  // an allocated skill or an equipped item's granted skill enables dual wielding, melee for bit 1, ranged for 0x40).
  const WFLAG = { WeaponMelee_Sword: "Sword", WeaponMelee_Axe: "Axe", WeaponMelee_Mace: "Mace", WeaponMelee_Dagger: "Dagger",
    WeaponMelee_Scepter: "Scepter", WeaponHunting_Ranged1h: "Ranged1h", WeaponHunting_Ranged2h: "Ranged2h",
    WeaponMelee_Sword2h: "Sword2h", WeaponMelee_Axe2h: "Axe2h", WeaponMelee_Mace2h: "Mace2h", WeaponMelee_Spear2h: "Spear2h",
    WeaponArmor_Shield: "Shield", WeaponArmor_Offhand: "Offhand" };
  const MELEE1H = new Set(["WeaponMelee_Sword", "WeaponMelee_Axe", "WeaponMelee_Mace", "WeaponMelee_Dagger", "WeaponMelee_Scepter"]);
  const PISTOL = "WeaponHunting_Ranged1h";
  function dualAllowed(skills = state.skills) {
    let m = 0;
    for (const [p, r] of Object.entries(skills)) if (r > 0) m |= nodeByPath.get(p)?.node?.hands || 0;
    for (const id of [state.build.mainhand, ...(DATA.slots || []).filter((x) => !/hand$/.test(x.id)).map((x) => state.build[x.id])])
      m |= byId.get(id)?.dual || 0;
    return { melee: !!(m & 1), ranged: !!(m & 0x40) };
  }
  function skillQualifies(n) {
    const mh = byId.get(state.build.mainhand), oh = byId.get(state.build.offhand);
    if (!mh && !oh) return true;                         // no weapon equipped: nothing to judge yet
    if (n.weap && !n.weap.some((f) => f === WFLAG[mh?.cls] || f === WFLAG[oh?.cls])) return false;
    const h = n.hands || 0;
    if (!h) return true;
    const dm = MELEE1H.has(mh?.cls) && MELEE1H.has(oh?.cls), dr = mh?.cls === PISTOL && oh?.cls === PISTOL;
    const r2 = mh?.cls === "WeaponHunting_Ranged2h", anyR = dr || r2 || mh?.cls === PISTOL;
    if ((h & 0xc4) === 0xc4) return anyR;
    if ((h & 0x44) === 0x44) return dr || r2;
    if ((h & 0x41) === 0x41) return dm || dr;
    if ((h & 0x22) === 0x22) return oh?.cls === "WeaponArmor_Shield" && !!mh && mh.cls !== PISTOL && !r2;
    return (h & 1 ? dm : true) && (h & 0x40 ? dr : true);
  }
  function weaponNeedText(n) {
    const h = n.hands || 0, w = [];
    if (n.weap) w.push(n.weap.map((f) => ({ Ranged1h: "Pistol", Ranged2h: "Two-Handed Ranged", Sword2h: "Two-Handed Sword",
      Axe2h: "Two-Handed Axe", Mace2h: "Two-Handed Mace", Spear2h: "Two-Handed Spear", Offhand: "Off-Hand" }[f] || f)).join(", "));
    if ((h & 0xc4) === 0xc4) w.push("any ranged weapon");
    else if ((h & 0x44) === 0x44) w.push("two pistols or a two-handed ranged weapon");
    else if ((h & 0x41) === 0x41) w.push("two weapons");
    else if ((h & 0x22) === 0x22) w.push("a melee weapon and a shield");
    else if (h & 1) w.push("two melee weapons");
    else if (h & 0x40) w.push("two pistols");
    return w.join("; ");
  }
  function onSheet(n) {
    let cur = n;
    while (cur && (cur.kind === "Modifier" || cur.kind === "Transmuter")) cur = cur.requires ? nodeByPath.get(cur.requires)?.node : null;
    return !!cur && SHEET_KINDS.has(cur.kind);
  }

  function equippedItems() {
    return (DATA.slots || []).map((s) => state.build[s.id]).filter(Boolean).map((id) => byId.get(id)).filter(Boolean);
  }
  // an equipped slot's item and the component / augment that fit it
  function slotParts(sid) {
    const it = byId.get(state.build[sid]); if (!it) return [];
    return [it, compById.get(state.comp[sid]), augById.get(state.aug[sid])].filter((x, i) => x && (!i || craftFits(x, it)));
  }
  // ── item sets (UX-16): the count of a set's distinct items worn picks the tier (ItemSet::SkillAugmentInstall,
  // Game.dll 0x102bb5a0, after Character::AddItemToSet keyed by the item's record name). Tiers are cumulative: the
  // highest one reached holds the set's whole bonus.
  function setCounts(sids) {
    const c = new Map(), seen = new Set();
    for (const sid of sids) {
      const it = byId.get(state.build[sid]);
      if (!it || !it.set || seen.has(it.id)) continue;
      seen.add(it.id); c.set(it.set, (c.get(it.set) || 0) + 1);
    }
    return c;
  }
  function setTiers(counts) {                         // [{ set, tier }]: each set's highest tier reached
    const out = [];
    for (const [id, n] of counts) {
      const st = setById.get(id); if (!st) continue;
      const tier = st.tiers.filter((t) => t.n <= n).pop();
      if (tier) out.push({ set: st, tier });
    }
    return out;
  }
  // ── gear that counts (UX-17). EquipmentCtrl::AreRequirementsMet (Game.dll 0x10215c10) compares each requirement with
  // the character's live attribute: flat total x (1 + % bonus), both read from the Character. Worn items feed that total
  // once attached; AttributesHaveChanged (0x102162f0) re-checks every worn item and detaches the ones that fall short.
  // An item attaches only when its requirements are met without it, so it never pays for itself. The worn set that
  // some equip order reaches: start from none, keep attaching what the rest already pays for. Gear skill ranks are
  // left out of the talents here (those ranks come from this very set).
  function attrTotals(flat) {
    const B = SH.base || {}, out = {};
    for (const [a, fld] of Object.entries(ATTR_FIELD))
      out[a] = (B[fld] + (state.attr[a] || 0) * SH.pointValue[a] + (flat[fld] || 0)) * (1 + (flat[fld + "Modifier"] || 0) / 100);
    return out;
  }
  function flatOf(tal, sids) {                       // talents + the given slots' items + the set bonuses they reach
    const f = { ...tal };
    const add = (stats) => { for (const [k, v] of Object.entries(stats || {})) f[k] = (f[k] || 0) + Number(v || 0); };
    for (const sid of sids) slotParts(sid).forEach((x) => add(x.stats));
    for (const { tier } of setTiers(setCounts(sids))) add(tier.stats);
    return f;
  }
  // UX-25: Item::AreRequirementsMet (0x1029ba10) lowers the level requirement by R percent of itself, rounded, where R
  // is the character's characterLevelReqReduction (Fewmet Grips, 1): 101 -> 100. The character stays at level 100.
  const effLevelReq = (it, R) => Math.floor((it.levelReq || 1) * (1 - (R || 0) * 0.01) + 0.5);
  const levelRed = (flat) => Number(flat.characterLevelReqReduction || 0);
  const reqsMetAt = (it, at, R) => effLevelReq(it, R) <= state.level
    && Object.entries(it.req || {}).every(([k, v]) => at[REQ_KEY[k]] >= v);
  const gearStateKey = () => JSON.stringify([state.build, state.comp, state.aug, state.masteries, state.bar, state.skills,
                                             state.devotion, state.attr, state.level]);
  let gsKey = "", gsCache = null;
  function gearState() {
    const k = gearStateKey();
    if (k === gsKey) return gsCache;
    const tal = talentContrib(false);
    const worn = (DATA.slots || []).map((s) => s.id).filter((sid) => byId.get(state.build[sid]));
    const active = new Set();
    for (let grew = true; grew;) {
      grew = false;
      const f = flatOf(tal, active), at = attrTotals(f);
      for (const sid of worn) if (!active.has(sid) && reqsMetAt(byId.get(state.build[sid]), at, levelRed(f))) { active.add(sid); grew = true; }
    }
    gsKey = k;
    gsCache = { tal, active, counts: setCounts(active) };
    return gsCache;
  }
  // the attributes an item is checked against: everything that counts now, less whatever sits in `sid` (the slot it
  // would go in, or its own slot)
  function attrsWithout(sid) {
    const g = gearState(), f = flatOf(g.tal, [...g.active].filter((x) => x !== sid));
    return { ...attrTotals(f), levelRed: levelRed(f) };
  }
  // gear: flat sums per field over the items that count, plus set bonuses; armour on an armour piece is kept per body
  // region (it only protects that region)
  function gearContrib() {
    const flat = {}, armour = {}, g = gearState();
    for (const s of DATA.slots || []) {
      if (!g.active.has(s.id)) continue;
      for (const [k, v] of slotParts(s.id).flatMap((x) => Object.entries(x.stats || {}))) {
        const reg = k === "defensiveProtection" ? (SH.regionOfSlot || {})[s.type] : null;
        if (reg) armour[reg] = (armour[reg] || 0) + Number(v);
        else flat[k] = (flat[k] || 0) + Number(v || 0);
      }
    }
    for (const { tier } of setTiers(g.counts))
      for (const [k, v] of Object.entries(tier.stats)) flat[k] = (flat[k] || 0) + Number(v || 0);
    return { flat, armour };
  }
  // mastery bars + sheet skills at their rank (with gear ranks unless withGear is false) + devotion stars (not the
  // celestial-power star)
  function talentContrib(withGear = true) {
    const t = {};
    const add = (f, v) => { if (v && STAT_SET.has(f)) t[f] = (t[f] || 0) + Number(v); };
    for (const cid of state.masteries) {
      const lvl = masteryLevel(cid); if (!lvl) continue;
      for (const [f, arr] of Object.entries(ST.classes[cid]?.bar?.attr || {})) add(f, arr[lvl - 1]);
    }
    for (const [path, rank] of Object.entries(state.skills)) {
      const n = nodeByPath.get(path)?.node; if (!n || !onSheet(n) || !skillQualifies(n)) continue;
      const r = withGear ? effRank(n, rank) : rank;
      for (const sc of n.scaling || []) {
        if (!sc.field || sc.conv === "flag") continue;
        add(sc.field, sc.scalar ? sc.values[0] : sc.values[Math.min(r, sc.values.length) - 1]);
      }
    }
    for (const k of Object.keys(state.devotion)) {
      const [cid, iss] = k.split(":"); const star = devoById.get(cid)?.stars[(+iss) - 1];
      if (!star || star.power) continue;
      for (const s of star.stats || []) if (!Array.isArray(s.value)) add(s.field, s.value);
    }
    return t;
  }

  // The sheet for flat contributions f(field) and per-region gear armour.
  function computeSheet(f, armour) {
    const B = SH.base || {};
    const attr = {};
    for (const [a, fld] of Object.entries(ATTR_FIELD)) {
      const own = B[fld] + (state.attr[a] || 0) * SH.pointValue[a];           // base + points bought
      attr[a] = { own, total: (own + f(fld)) * (1 + f(fld + "Modifier") / 100) };
    }
    // points bought add their own health / energy; every other point of attribute adds at the per-attribute rate
    let life = B.characterLife + f("characterLife"), mana = B.characterMana + f("characterMana");
    for (const a of ATTR_KEYS)
      life += (state.attr[a] || 0) * SH.lifePerPoint[a] + SH.lifePerAttribute[a] * (attr[a].total - attr[a].own);
    mana += (state.attr.intelligence || 0) * SH.energyPerPoint.intelligence
      + SH.energyPerAttribute.intelligence * (attr.intelligence.total - attr.intelligence.own);
    life *= 1 + f("characterLifeModifier") / 100;
    mana *= 1 + f("characterManaModifier") / 100;
    const ability = (flat, attrTotal, pct) => Math.max(0, (flat + state.level * 12 + attrTotal * 0.5) * (1 + pct / 100) + 53);
    const oa = ability(B.characterOffensiveAbility + f("characterOffensiveAbility"), attr.dexterity.total, f("characterOffensiveAbilityModifier"));
    const da = ability(B.characterDefensiveAbility + f("characterDefensiveAbility"), attr.strength.total, f("characterDefensiveAbilityModifier"));
    // armour: hit-chance-weighted average over the body regions
    let arm = 0, w = 0;
    for (const [reg, ch] of Object.entries(SH.regionChance || {})) {
      arm += ch * ((armour[reg] || 0) + f("defensiveProtection")) * (1 + f("defensiveProtectionModifier") / 100); w += ch;
    }
    return { characterStrength: attr.strength.total, characterDexterity: attr.dexterity.total,
             characterIntelligence: attr.intelligence.total, characterLife: life, characterMana: mana,
             characterOffensiveAbility: oa, characterDefensiveAbility: da, defensiveProtection: w ? arm / w : 0 };
  }

  const SHEET_ROWS = ["characterStrength", "characterDexterity", "characterIntelligence", "characterLife",
                      "characterMana", "characterOffensiveAbility", "characterDefensiveAbility", "defensiveProtection"];
  function sheetData() {
    const gear = gearContrib(), tal = talentContrib();
    const both = (k) => (gear.flat[k] || 0) + (tal[k] || 0);
    const total = computeSheet(both, gear.armour);
    const base = computeSheet(() => 0, {});
    const gearArm = computeSheet(() => 0, gear.armour).defensiveProtection;   // region-weighted gear armour alone
    const pen = DATA.difficulty[state.difficulty] || {};
    const resists = [];
    for (const m of DATA.statMeta || []) {
      if (m.group !== "resist") continue;
      const el = ELEMENTAL.has(m.field) ? "defensiveElementalResistance" : null;
      const g = (gear.flat[m.field] || 0) + (el ? gear.flat[el] || 0 : 0);
      const t = (tal[m.field] || 0) + (el ? tal[el] || 0 : 0);
      const b = Number(pen[m.field] || 0);
      const cap = m.cap + both(m.field + "MaxResist") + both("defensiveAllMaxResist");
      resists.push({ name: m.name, base: b, gear: g, talents: t, raw: b + g + t, cap });
    }
    const pcts = (DATA.statMeta || []).filter((m) => m.group === "pct" && both(m.field))
      .map((m) => ({ name: m.name, gear: gear.flat[m.field] || 0, talents: tal[m.field] || 0 }));
    return { gear, tal, total, base, gearArm, resists, pcts };
  }

  // Character sheet: Stat | Base | Gear | Talents | Total. Base = no gear, no talents; Gear / Talents = their flat
  // bonuses; Total runs the game's formulas (attributes feed health / energy / OA / DA; % bonuses multiply).
  function totalsTableHTML() {
    const d = sheetData();
    const r = (v) => Math.round(v);
    const cell = (v) => `<span class="stat-src stat-val${v > 0 ? " pos" : v < 0 ? " neg" : ""}">${v ? fmt(r(v)) : "—"}</span>`;
    const head = `<div class="stat-header"><span>Stat</span><span>Base</span><span>Gear</span><span>Talents</span><span>Total</span></div>`;
    let rows = "";
    for (const f of SHEET_ROWS) {
      const g = f === "defensiveProtection" ? d.gearArm + (d.gear.flat[f] || 0) : (d.gear.flat[f] || 0);
      rows += `<div class="stat-row"><span class="stat-key">${esc(metaOf.get(f)?.name || f)}</span>
        <span class="stat-base">${r(d.base[f])}</span>${cell(g)}${cell(d.tal[f] || 0)}
        <span class="stat-total">${r(d.total[f])}</span></div>`;
    }
    for (const p of d.pcts)
      rows += `<div class="stat-row"><span class="stat-key">${esc(p.name)}</span><span class="stat-base">0</span>
        ${cell(p.gear)}${cell(p.talents)}<span class="stat-total">${r(p.gear + p.talents)}%</span></div>`;
    let res = "";
    for (const x of d.resists) {
      if (!x.raw && !x.gear && !x.talents) continue;
      const capped = x.raw > x.cap;
      res += `<div class="stat-row${capped ? " capped" : ""}">
        <span class="stat-key">${esc(x.name)}</span>
        <span class="stat-base ${x.base < 0 ? "stat-val neg" : ""}">${x.base}</span>${cell(x.gear)}${cell(x.talents)}
        <span class="stat-total" title="Maximum ${r(x.cap)}%">${r(Math.min(x.raw, x.cap))}%</span></div>`;
    }
    return `<div class="stat-grid four">${head}${rows}</div>${res ? `<div class="stat-grid four sheet-res">${head}${res}</div>` : ""}`;
  }

  // ── item detail helpers (unchanged) ─────────────────────────────────────────
  function traitBanner(trait) {
    if (!trait) return "";
    const color = trait.color || "var(--surface2)";
    return `<div class="trait-banner" data-action="nav-trait" data-trait="${esc(trait.id)}"
        style="--aff-color:${esc(color)};--aff-text:${textColorFor(color)}" title="${esc(trait.name)}">
      <span class="trait-banner-label">${esc(trait.name)}</span></div>`;
  }
  function traitBannersHTML(item) {
    const assoc = (item.traits || []).map((id) => traitById.get(id)).filter(Boolean);
    return assoc.length ? `<div class="primary-traits">${assoc.map(traitBanner).join("")}</div>` : "";
  }
  // item requirements (user 2026-12-18): thresholds the character's level and attributes must reach, not points spent.
  // UX-17: the attribute is the live total (base, points, mastery bars, skills, devotions, the other worn items and
  // their set bonuses, with % bonuses), without the item in the slot in question: its own slot when worn, the picker's
  // slot otherwise. A worn item that falls short is off: none of its stats, ranks or set count apply (gearState).
  const REQ_KEY = { str: "strength", dex: "dexterity", int: "intelligence" };
  const attrName = (a) => metaOf.get(ATTR_FIELD[a])?.name || a;
  const wornSlot = (it) => (DATA.slots || []).map((x) => x.id).find((sid) => state.build[sid] === it.id) || null;
  function itemReqs(it, sid = state.ovl ? state.ovl.slotId : wornSlot(it)) {   // [{ label, value, met }]: level, then attributes
    const out = [], at = attrsWithout(sid);
    if (it.levelReq) { const lv = effLevelReq(it, at.levelRed); out.push({ label: "Player Level", value: lv, met: lv <= state.level }); }
    for (const [k, v] of Object.entries(it.req || {})) out.push({ label: attrName(REQ_KEY[k]), value: v, met: at[REQ_KEY[k]] >= v });
    return out;
  }
  const itemUsable = (it, sid) => itemReqs(it, sid).every((r) => r.met);
  // the game's MeetsRequirement line, "Required Physique: 636", red when the character falls short
  // a worn item that falls short stays in its slot but counts for nothing, as in the game
  function itemReqHTML(it) {
    const r = itemReqs(it); if (!r.length) return "";
    const sid = wornSlot(it), off = sid && !gearState().active.has(sid);
    return `<ul class="item-reqs">${off ? `<li class="unmet">Inactive: requirements not met, so its bonuses do not count</li>` : ""}${r.map((x) => `<li class="${x.met ? "" : "unmet"}">Required ${esc(x.label)}: ${x.value}</li>`).join("")}</ul>`;
  }
  // "Light / Heavy / Caster" armour, a weapon type, or nothing
  const itemKind = (it) => it.wtype || (it.aclass ? `${it.aclass} armor` : "");
  function itemStatsHTML(item) {
    if (item.lines && item.lines.length) return `<ul class="tip-stats">${item.lines.map((l) => `<li>${tipLineHTML(l)}</li>`).join("")}</ul>${petBonusHTML(item.petBonus)}`;
    let rows = "";
    for (const m of DATA.statMeta) {
      const v = Number((item.stats || {})[m.field] || 0);
      if (!v) continue;
      rows += `<div class="stat-row"><span class="stat-key">${esc(m.name)}</span>
        <span class="stat-total stat-val ${v > 0 ? "pos" : "neg"}">${fmt(v)}${PCT_GROUPS.has(m.group) ? "%" : ""}</span></div>`;
    }
    if (!rows) return `<p class="muted">No summary stats.</p>`;
    return `<div class="stat-grid single"><div class="stat-header"><span>Stat</span><span>Value</span></div>${rows}</div>`;
  }
  // UX-16: the set block as the game's tooltip lays it out: set name, its items (worn ones lit), then each tier's
  // bonuses under "(n)" lit once that many set items count
  function itemSetHTML(item) {
    const st = item && item.set && setById.get(item.set); if (!st) return "";
    const g = gearState(), worn = new Set([...g.active].map((sid) => state.build[sid]));
    const n = g.counts.get(st.id) || 0;
    const members = st.members.map((id) => `<li class="${worn.has(id) ? "on" : ""}">${esc(byId.get(id)?.name || id)}</li>`).join("");
    const tiers = st.tiers.map((t) => {
      const li = t.lines.map((l) => `<li>${tipLineHTML(l)}</li>`)
        .concat(t.newSkills.map((k) => grantLineHTML(k, t.n <= n)));
      return `<div class="set-tier ${t.n <= n ? "on" : ""}"><span class="set-n">(${t.n})</span><ul>${li.join("")}</ul></div>`;
    }).join("");
    return `<div class="item-set"><h3 class="set-name">${esc(st.name)} <span class="set-count">${n} / ${st.members.length}</span></h3>
      <ul class="set-members">${members}</ul>${tiers}</div>`;
  }
  function itemSkillsHTML(item) {
    if (!item.skills || !item.skills.length) return "";
    const worn = [...gearState().active].some((sid) => slotParts(sid).includes(item));
    return `<h3>Granted / +Skills</h3><ul class="item-skills">${item.skills.map((g) => grantLineHTML(g, worn)).join("")}</ul>`;
  }
  // Item links (user 2026-12-19): the skills this build has points in that the item links to in the synergy graph
  // (itemlinks.js, window.GD_IL: either direction, grouped by channel), each with the channels that join them
  function worksWithHTML(item) {
    const IL = window.GD_IL, rows = FEATURES.synergy && IL && IL.items[item.id];
    if (!rows || !ST.links) return "";
    const by = new Map();
    for (const [c, ...ns] of rows) for (const i of ns) {
      const info = nodeByPath.get(ST.links.nodes[i]);
      if (!info || !state.masteries.includes(info.cid) || !(state.skills[info.node.skill] > 0)) continue;
      (by.get(info.node) || by.set(info.node, []).get(info.node)).push(IL.ch[c]);
    }
    if (!by.size) return "";
    return `<h3>Works with</h3><ul class="item-skills">${[...by].map(([n, chs]) => `<li><span class="gs-link" data-gnode="${esc(n.skill)}">${esc(n.name)}</span> <span class="gs-tag">${esc(chs.join(", "))}</span></li>`).join("")}</ul>`;
  }
  // UX-24 (D-018): one line of an item's or set tier's skills. "Grants" opens the granted skill's card (by record) with a
  // role tag, gear blue while the item is worn and active; "+N to" opens the tree skill's card, gear blue when it adds
  // ranks to a skill the build has points in, dimmed when the skill is already at its ultimate cap.
  function grantRole(g) {
    const G = (DATA.grants || {})[g.path];
    if (g.trig === "OnEquip") return { tag: "always on" };
    if (g.trig) return { tag: "proc", when: (DATA.autoText || {})[g.trig]?.replace("{%d0}", g.chance).replace("{%.0f1}", g.param ?? 25) || "" };
    if (!G) return { tag: "" };
    if (G.kind === "passive" || G.kind === "toggle") return { tag: "always on" };
    if (G.kind === "wps") return { tag: "proc", when: "on default weapon attacks" };
    return { tag: "in rotation" };
  }
  function grantLineHTML(g, worn) {
    const lv = esc(g.level ?? "");
    if (g.type === "grantedSkill") {
      const G = (DATA.grants || {})[g.path], r = grantRole(g);
      const name = G ? `<span class="gs-link" data-gskill="${esc(g.path)}" data-glv="${Number(g.level) || 1}"${r.when ? ` data-gtrig="${esc(r.when)}"` : ""}>${esc(g.name)}</span>` : esc(g.name);
      return `<li class="gs-grant">Grants ${name}${g.level ? ` <span class="gs-lv">level ${lv}</span>` : ""}${r.tag
        ? ` <span class="gs-tag${worn ? " on" : ""}">${esc(r.tag)}${r.when ? `: ${esc(r.when)}` : ""}</span>` : ""}</li>`;
    }
    if (g.type === "augmentMastery") {
      const cid = state.masteries.find((c) => ST.classes[c]?.name === g.name);
      const on = cid && ST.classes[cid].nodes.some((n) => !n.masteryBar && state.skills[n.skill] > 0);
      return `<li class="${on ? "gs-gear" : ""}"><b>+${lv}</b> to all skills in ${esc(g.name)}</li>`;
    }
    const info = g.path && nodeByPath.get(fullSkill(g.path));
    let st = "";
    if (info && state.masteries.includes(info.cid) && state.skills[info.node.skill] > 0) {
      const n = info.node, total = state.skills[n.skill] + gearBonus(n.skill) + (worn ? 0 : Number(g.level) || 0);
      st = total > (n.ultimateLevel || n.maxLevel) ? "wasted" : "gear";
    }
    // the node's own name: some records carry an internal one (32 items say "Attack Buff Radius" for Olexra's Flash Freeze)
    const name = info ? `<span class="gs-link" data-gnode="${esc(info.node.skill)}">${esc(info.node.name || g.name)}</span>` : esc(g.name);
    return `<li class="${st ? `gs-${st}` : ""}"><b>+${lv}</b> to ${name}${st === "wasted" ? ` <span class="gs-note">over its cap</span>` : ""}</li>`;
  }
  // UX-26: a celestial power under its star: its card (by record, at max level) with the game's trigger words, and the
  // build's ranked skills it can bind to (record class in its skill templates, not blacklisted: Skill::IsSkillA).
  // DAT-40: also the default weapon attack (Skill_WPAttack_BasicAttack) and the skills the worn gear grants (not procs)
  function powerBinds(pw) {
    const black = new Set((pw.black || []).map(fullSkill)), out = [];
    for (const cid of state.masteries) for (const n of ST.classes[cid]?.nodes || [])
      if (!n.masteryBar && state.skills[n.skill] > 0 && pw.binds.includes(n.cls) && !black.has(n.skill)) out.push(n.name);
    if (pw.binds.includes("Skill_WPAttack_BasicAttack") && !black.has("records/skills/default/defaultwpbasicattack.dbr"))
      out.push("the default weapon attack");
    const sids = (DATA.slots || []).map((s) => s.id);
    const gear = sids.flatMap(slotParts).flatMap((x) => x.skills || [])
      .concat(setTiers(setCounts(sids)).flatMap(({ tier }) => tier.skills || []));
    for (const g of gear) {
      const G = (DATA.grants || {})[g.path];
      if (g.type === "grantedSkill" && !g.trig && G && pw.binds.includes(G.cls) && !black.has(fullSkill(g.path))
        && !out.includes(G.name || g.name)) out.push(G.name || g.name);
    }
    return out;
  }
  function powerRowHTML(pw) {
    const G = (DATA.grants || {})[pw.path]; if (!G) return "";
    const when = [(DATA.autoText || {})[pw.trig]?.replace("{%d0}", pw.chance).replace("{%.0f1}", pw.param ?? 25),
      pw.cd ? `${+pw.cd.toFixed(1)}s cooldown` : ""].filter(Boolean).join(", ");
    const can = powerBinds(pw), any = state.masteries.some((c) => (ST.classes[c]?.nodes || []).some((n) => !n.masteryBar && state.skills[n.skill] > 0));
    return `<div class="dsr-powerrow"><span class="gs-link" data-gskill="${esc(pw.path)}" data-glv="${pw.lv}"${when ? ` data-gtrig="${esc(when)}"` : ""}>${esc(G.name || "")}</span>
      <span class="gs-tag">${esc(when)}</span>
      ${any ? `<div class="dsr-binds ${can.length ? "" : "muted"}">${can.length ? `Binds to ${esc(can.join(", "))}` : "None of this build's skills can carry it"}</div>` : ""}</div>`;
  }
  // the card of a granted skill at the level the item grants it (UX-24)
  const GRANT_KIND = { attack: "Attack", debuff: "Debuff", buff: "Buff", summon: "Summon", movement: "Movement",
    "default attack": "Default attack", wps: "Weapon pool skill", passive: "Passive", toggle: "Toggle" };
  function grantCardHTML(p, lv, when) {
    const G = (DATA.grants || {})[p]; if (!G) return "";
    const line = (sc) => `<li>${tipLineHTML(sc, lv)}</li>`;
    const mech = G.lines.filter((l) => l.cat === "skill"), eff = G.lines.filter((l) => l.cat !== "skill");
    return `<div class="tip-head">${esc(G.name || "")}</div>
      <div class="tip-sub">${p.startsWith("devotion/") ? "Celestial power" : "Granted skill"} · ${esc(GRANT_KIND[G.kind] || "Skill")} · Level ${lv}</div>
      ${when ? `<div class="tip-sub">${esc(when)}</div>` : ""}
      ${G.desc ? `<p class="tip-desc">${fmtDesc(G.desc)}</p>` : ""}
      ${mech.length ? `<ul class="tip-stats tip-mech">${mech.map(line).join("")}</ul>` : ""}
      ${eff.length ? `<ul class="tip-stats">${eff.map(line).join("")}</ul>` : ""}`;
  }

  // ── cross-reference matrix (unchanged) ──────────────────────────────────────
  function xrefMatrixHTML() {
    const filled = equippedItems();
    if (!filled.length) return "";
    const count = new Map();
    for (const it of filled) for (const t of it.traits || []) count.set(t, (count.get(t) || 0) + 1);
    const cols = [...count.keys()].map((id) => traitById.get(id)).filter(Boolean)
      .sort((a, b) => (count.get(b.id) - count.get(a.id)) || a.name.localeCompare(b.name));
    if (!cols.length) return "";
    const colHead = (t) => `<th class="xref-colhead"><div class="xref-col" data-action="nav-trait" data-trait="${esc(t.id)}"
        style="--aff-color:${esc(t.color)};--aff-text:${textColorFor(t.color)}"><span class="xref-col-name">${esc(t.name)}</span></div></th>`;
    const cell = (has) => `<td class="${has ? "xref-on" : ""}">${has ? "●" : ""}</td>`;
    const rows = filled.map((it) => {
      const set = new Set(it.traits || []);
      return `<tr><th class="xref-rowhead ${raritySlug(it.rarity)}" data-action="nav-item" data-id="${esc(it.id)}"><span>${esc(it.name)}</span></th>
        ${cols.map((t) => cell(set.has(t.id))).join("")}</tr>`;
    }).join("");
    const shared = `<tr class="xref-shared"><th class="xref-rowhead">Shared</th>
      ${cols.map((t) => { const n = count.get(t.id) || 0; return `<td class="${n >= 2 ? "xref-sh" : ""}">${n}</td>`; }).join("")}</tr>`;
    return `<section class="xref-section"><h2>Damage-type coverage</h2>
      <div class="xref-wrap"><table class="player-xref">
        <thead><tr><th class="xref-corner"></th>${cols.map(colHead).join("")}</tr></thead>
        <tbody>${rows}${shared}</tbody></table></div>
    </section>`;
  }

  // ── paperdoll (unchanged geometry) ──────────────────────────────────────────
  function renderPaperdoll() {
    const pd = DATA.paperdoll;
    if (!pd) return "";
    const { w: cw, h: ch } = pd.canvas;
    const pct = (v, d) => (v / d * 100).toFixed(3) + "%";
    const vp = pd.viewport;
    const label = comboName();
    const viewport = vp ? `<div class="pd-viewport" style="left:${pct(vp.x, cw)};top:${pct(vp.y, ch)};width:${pct(vp.w, cw)};height:${pct(vp.h, ch)}">
        <span class="pd-classlabel">${esc(label)}</span></div>` : "";
    const slots = pd.slots.map((s) => {
      const it = state.build[s.id] ? byId.get(state.build[s.id]) : null;
      const style = `left:${pct(s.x, cw)};top:${pct(s.y, ch)};width:${pct(s.w, cw)};height:${pct(s.h, ch)}`;
      const inner = it
        ? `<img class="pd-item" src="assets/${esc(it.icon)}" alt="" title="${esc([it.name, compById.get(state.comp[s.id])?.name,
            augById.get(state.aug[s.id])?.name].filter(Boolean).join(" + "))}">`
        : (s.silhouette ? `<img class="pd-silhouette" src="assets/${esc(s.silhouette)}" alt="">` : "");
      const off = it && !gearState().active.has(s.id);         // UX-17: worn but its requirements are not met
      return `<div class="pd-slot ${it ? "filled " + raritySlug(it.rarity) : ""}${off ? " inactive" : ""}" style="${style}"
          data-action="open-slot" data-slot="${esc(s.id)}" title="${esc(slotById.get(s.id)?.name || s.id)}">${inner}</div>`;
    }).join("");
    return `<div class="paperdoll-canvas" style="aspect-ratio:${cw}/${ch};background-image:url('assets/${esc(pd.canvas.bg)}')">
      ${viewport}${slots}</div>`;
  }

  // ── CLASS & POINTS panel (replaces the old mastery chips) ───────────────────
  function classPanelHTML() {
    const spAvail = skillPointsAvailable(), spUsed = skillPointsUsed();
    const devAvail = DV.maxPoints || 55, devUsedN = devoUsed();
    const name = comboName();
    const classText = name
      ? `<span class="cp-class">${esc(name)}</span>`
      : `<span class="cp-class muted">No class selected</span>`;
    const sub = state.masteries.map((c) => `${esc(ST.classes[c]?.name)} <b>${masteryLevel(c)}</b>`).join(" · ");
    return `<section class="class-panel">
      <div class="cp-level">
        <label>Level</label>
        <input class="cp-level-input" type="number" min="1" max="${PROG.maxLevel}" value="${state.level}" data-action="set-level">
      </div>
      <div class="cp-identity">
        ${classText}
        ${sub ? `<span class="cp-sub muted">${sub}</span>` : ""}
      </div>
      <div class="cp-budgets">
        <button class="cp-budget" data-action="skills">
          <span class="cpb-label">${state.masteries.length ? "Allocate skills" : "Choose a mastery"}</span>
          <span class="cpb-count ${spUsed > spAvail ? "over" : ""}">${spUsed} / ${spAvail}</span>
        </button>
        <button class="cp-budget" data-action="devotion">
          <span class="cpb-label">Allocate devotion</span>
          <span class="cpb-count ${devUsedN > devAvail ? "over" : ""}">${devUsedN} / ${devAvail}</span>
        </button>
      </div>
      ${FEATURES.dossier ? `<button class="cp-guide" data-action="dossier">${dossierFor() ? `Read the ${esc(comboName())} guide` : "Read class guides"}</button>` : ""}
      ${previewRowHTML()}
      ${attrPanelHTML()}
    </section>`;
  }
  // UX-23: the previewed or kept route's guide link and, while previewing, Keep / Discard; between the class guide
  // button and the attributes. The same slot will hold custom build guide links (UX-21).
  function previewRowHTML() {
    const P = state.preview, link = P ? (P.route && { route: P.route }) : state.guide;
    if (!P && !link) return "";
    return `<div class="cp-preview">
      ${P ? `<span class="cpp-name">Previewing <b>${esc(P.name)}</b></span>` : ""}
      ${link ? `<button class="ghost" data-action="preview-guide">Read the ${esc(link.route)} guide</button>` : ""}
      ${P ? `<button data-action="keep-preview">Keep build</button>
      <button class="ghost" data-action="discard-preview">Discard preview</button>` : ""}
    </div>`;
  }

  // attribute points: − / + per attribute, the attribute's own value (base + points), points left
  function attrPanelHTML() {
    const left = attrPointsAvailable() - attrPointsUsed();
    const B = SH.base || {};
    const rows = ATTR_KEYS.map((a) => {
      const pts = state.attr[a] || 0;
      const name = metaOf.get(ATTR_FIELD[a])?.name || a;
      return `<div class="cp-attr">
        <span class="cpa-name">${esc(name)}</span>
        <button class="mb-btn" data-action="attr-dec" data-attr="${a}" ${pts <= 0 ? "disabled" : ""} aria-label="Remove a point from ${esc(name)}">−</button>
        <span class="cpa-val">${B[ATTR_FIELD[a]] + pts * SH.pointValue[a]}</span>
        <button class="mb-btn" data-action="attr-inc" data-attr="${a}" ${left <= 0 ? "disabled" : ""} aria-label="Add a point to ${esc(name)}">＋</button>
      </div>`;
    }).join("");
    return `<div class="cp-attrs">${rows}<span class="cpa-left ${left < 0 ? "over" : ""}">Attribute points <b>${left}</b></span></div>`;
  }

  // allocated skills (UX-9): each mastery's ranked skills in tree order, a modifier under its base; tap = its card
  function allocatedSkillsHTML() {
    if (!state.masteries.length) return "";
    const cols = state.masteries.map((cid) => {
      const cls = ST.classes[cid]; if (!cls) return "";
      const ranked = cls.nodes.filter((n) => !n.masteryBar && state.skills[n.skill] > 0);
      const has = new Set(ranked.map((n) => n.skill));
      const rows = [];
      const add = (n, depth) => {
        rows.push(`<button class="as-skill${depth ? " mod" : ""}" style="--d:${depth}" data-skillcard="${esc(n.skill)}">
          ${n.icon ? `<img src="assets/${esc(n.icon)}" alt="">` : `<span class="asset-missing">?</span>`}
          <span class="as-name">${esc(n.name)}</span><span class="as-rank${gearBonus(n.skill) ? " gear" : ""}">${effRank(n)} / ${n.maxLevel}</span></button>`);
        for (const m of ranked) if (m.requires === n.skill) add(m, depth + 1);
      };
      ranked.filter((n) => !n.requires || !has.has(n.requires)).sort((a, b) => a.tier - b.tier).forEach((n) => add(n, 0));
      return `<div class="as-class"><div class="as-head">${esc(cls.name)} <b>${masteryLevel(cid)}</b></div>${rows.join("")}</div>`;
    }).join("");
    return `<section class="alloc-skills"><div class="totals-head"><h2>Skills</h2></div><div class="as-grid">${cols}</div></section>`;
  }
  document.addEventListener("click", (e) => {
    const el = e.target.closest?.("#app [data-skillcard]");
    const info = el && nodeByPath.get(el.dataset.skillcard);
    if (!info) return;
    tipPath = null;                                  // read-only card at the allocated rank
    const tip = ensureTip();
    tip.innerHTML = buildTooltipHTML(info.node, info.cid, state.skills[info.node.skill] || 0, true); tip.classList.add("ref-card");
    placeTip(tip, el.getBoundingClientRect());
  });

  // ══ SAVED BUILDS + ROUTE PREVIEWS ═════════════════════════════════════════════
  // close every open layer (one history step per layer; popstate closes the last)
  function closeAllLayers() {
    hideTip();
    const n = layers.length; if (!n) return;
    while (layers.length > 1) layers.pop() === "det" ? hideDetail() : closeOverlayRoot();
    history.go(-n);
  }
  function openBuilds() {
    const name = state.preview ? state.preview.name : comboName() || "New build";
    const rows = savedList().map((e) => {
      const v = fromSaved(e.data);
      return `<div class="sb-row"><div class="sb-info"><span class="sb-name">${esc(e.name)}</span>
        <span class="muted sb-sub">${esc([comboName(v.masteries) || "No class", "Level " + v.level, e.at].join(" · "))}</span></div>
        <span class="sb-actions"><button data-action="sb-load" data-id="${esc(e.id)}">Load build</button>
        <button class="ghost" data-action="sb-del" data-id="${esc(e.id)}">Delete</button></span></div>`;
    }).join("");
    renderDetail("Manage builds", `<div class="sb-save"><input class="sb-input" data-role="sb-name" maxlength="60" value="${esc(name)}" aria-label="Build name">
      <button data-action="sb-save">Save build</button></div>${rows || `<p class="muted">No saved builds.</p>`}`);
  }
  function loadBuild(id) {
    const e = savedList().find((x) => x.id === id); if (!e) return;
    if (!state.preview && hasContent(toSaved()) && !isSaved(toSaved()) && !confirm("Replace your current build? It is not saved.")) return;
    state.preview = null;
    applySaved(e.data); persist(); renderApp(); closeAllLayers();
    toast(`Loaded ${e.name}`);
  }
  // a guide route as a build (DAT-12): its masteries at the levels the route needs, its skills at one rank, then the
  // core skills and the rest raised to full rank in that order while the level-100 points last; with the guide's gear
  // loadout, devotion path and attribute split (DAT-14).
  function routeBuild(D, i) {
    const plan = D.plans[i], route = D.tc.routes[i];
    const cids = plan.bars.map((b) => b.t).filter((c) => ST.classes[c]);
    const find = (name) => { for (const c of cids) { const n = ST.classes[c].nodes.find((x) => x.name === name && !x.masteryBar); if (n) return n; } return null; };
    const skills = {}, bar = {};
    // DAT-13: the core build first, then the guide's suggested optional paths (skills the route's mastery levels
    // already unlock) while the level-100 points last
    // a core name the guide dropped (a second main attack or Exclusive, a were-form beside weapon attacks: DAT-15, DAT-19) stays out
    const core = plan.skills ? route.core.filter((n) => plan.skills.includes(n) || !find(n)) : route.core;
    const want = [...new Set([...core, ...(plan.coreSkills || plan.skills), ...(plan.extra || [])])].map(find).filter(Boolean);
    for (const n of want) for (let x = n; x; x = x.requires && nodeByPath.get(x.requires)?.node) {
      skills[x.skill] = 1;
      if (x.requiresAny && x.requiresAny.some((p) => skills[p] || want.some((w) => w.skill === p))) break;   // one of them is enough
    }
    for (const b of plan.coreBars || plan.bars) bar[b.t] = Math.max(1, b.lvl);   // optional paths raise bars by tier below
    for (const p of Object.keys(skills)) { const { cid, node } = nodeByPath.get(p); bar[cid] = Math.max(bar[cid] || 1, TIER_LEVELS[node.tier - 1] || 1); }
    let room = skillPointsAvailable(PROG.maxLevel, "Ultimate") - Object.values(bar).reduce((a, b) => a + b, 0) - Object.keys(skills).length;
    // full rank with points; the loadout's gear ranks are a bonus on top (user 2026-12-18)
    for (const n of want) while (room > 0 && skills[n.skill] < n.maxLevel) { skills[n.skill]++; room--; }
    // DAT-26: every point spent: the rest raises the mastery bars (attributes and health per level) in route order,
    // then the prerequisites taken at one rank, then the ranked paths the fill left out (plan.more), each with its
    // prerequisites, to full rank while points last. tools/combo_dossiers.py point_split() spends the same.
    for (const c of cids) while (room > 0 && (bar[c] || 1) < MASTERY_MAX) { bar[c] = (bar[c] || 1) + 1; room--; }
    for (const p of Object.keys(skills)) { const n = nodeByPath.get(p).node; while (room > 0 && skills[p] < n.maxLevel) { skills[p]++; room--; } }
    for (const n of (plan.more || []).map(find)) {
      if (!n || room <= 0 || skills[n.skill]) continue;
      const chain = [];
      for (let x = n; x && !skills[x.skill]; x = x.requires && nodeByPath.get(x.requires)?.node) {
        chain.push(x);
        if (x.requiresAny && x.requiresAny.some((p) => skills[p])) break;
      }
      if (chain.length > room) continue;
      for (const x of chain) { skills[x.skill] = 1; room--; }
      while (room > 0 && skills[n.skill] < n.maxLevel) { skills[n.skill]++; room--; }
    }
    // DAT-14: the guide's gear loadout (its requirements take attribute points first), devotion path, components, augments
    const attrKey = ATTR_KEYS.find((a) => metaOf.get(ATTR_FIELD[a])?.name === plan.attr) || (plan.load ? "strength" : null);
    const ap = plan.attrPts || {}, attr = { strength: ap.str || 0, dexterity: ap.dex || 0, intelligence: ap.int || 0 };
    const rest = (PROG.maxLevel - 1) * (PROG.attributePointsPerLevel ?? 1) - attr.strength - attr.dexterity - attr.intelligence;
    if (attrKey && rest > 0) attr[attrKey] += rest;
    const devotion = {};
    for (const id of plan.devo || []) for (const st of devoById.get(id)?.stars || []) devotion[`${id}:${st.i}`] = true;
    const build = {};
    for (const s of DATA.slots || []) build[s.id] = (plan.load || {})[s.id] || null;
    return { v: SAVE_VERSION, level: PROG.maxLevel, masteries: cids, bar, attr, skills, devotion, build,
             comp: { ...(plan.comp || {}) }, aug: { ...(plan.aug || {}) }, difficulty: "Ultimate",   // a level-100 build: every quest point
             hl: hlRoute(D, i) };
  }
  function previewRoute(i) {
    const D = curGuide; if (!D || !D.plans || !D.plans[i]) return;
    const prev = state.preview ? state.preview.prev : toSaved();
    applySaved(routeBuild(D, i));
    state.preview = { name: `${D.tc.routes[i].name} (${D.name})`, prev, a: D.a, b: D.b || null, i,
                      route: D.plans[i].guide ? D.tc.routes[i].name : null };
    renderApp(); closeAllLayers();
  }
  function keepPreview() {
    const { name, prev, a, b, route } = state.preview;
    const kept = hasContent(fromSaved(prev)) && !isSaved(prev);
    if (kept) saveBuild(`Earlier build: ${comboName(fromSaved(prev).masteries) || "no class"} (${new Date().toLocaleDateString("en-CA")})`, prev);
    state.preview = null;
    state.guide = route ? { a, b, route } : null;   // D-018: stays through edits until Reset / Load / a share link
    saveBuild(name, toSaved()); persist(); renderApp();
    toast(kept ? "Build kept; your earlier build is in Manage builds" : "Build kept");
  }
  function discardPreview() {
    const prev = state.preview.prev;
    state.preview = null;
    applySaved(prev); persist(); renderApp();
  }

  // ══ STAT HIGHLIGHTS (HL-1..HL-5, D-019) ══════════════════════════════════════
  // The build's list of tooltip stats, each with a colour pair of the game's own text colour codes. Download writes it
  // as a text override for Grim Dawn's Settings\text_en folder: the game loads it at start and draws those lines with
  // the number in the light code and the name in the dark one. The same list colours this app's tooltips (HL-4).
  // A route preview brings its route's list (HL-3, tools/highlights.mjs); edits then belong to the build.
  function hlRoute(D, i) {
    const list = ((D.b ? HL.routes.combos : HL.routes.single) || {})[D.key]?.[i] || [];
    return Object.fromEntries(list.map(([si, hue]) => [HL.stats[si]?.l, hue]).filter(([l, h]) => l && hlPairs[h]));
  }
  // a game text line recoloured: its colour codes dropped, then each number run (a placeholder or a range of them,
  // with its sign and %) takes the light code and each word run the dark one. A line whose number the game prints in
  // code (nameOnly) is all words.
  const HL_NUM = /([+-]?\{[+-]?%[^}]*\}(?:\s*-\s*\{[+-]?%[^}]*\})?%?)/;
  function hlRecolour(text, pair) {
    return text.replace(/\{\^\w\}/g, "").split(HL_NUM).map((part, j) => !part.trim() ? part
      : `{^${j % 2 ? pair.light : pair.dark}}${part}`).join("");
  }
  // the override file: UTF-8 with BOM and CRLF, as the game's own tags files
  function hlFileText() {
    const lines = ["# Grim Dawn stat highlights from the GD Build Calculator (" + (comboName() || "no class") + ")"];
    for (const [label, hue] of Object.entries(state.hl)) {
      const s = hlByLabel.get(label), pair = hlPairs[hue]; if (!s || !pair) continue;
      for (const [tag, text] of Object.entries(s.t)) lines.push(`${tag}=${hlRecolour(text, pair)}`);
    }
    return "﻿" + lines.join("\r\n") + "\r\n";
  }
  const hlSave = (href, download) => {
    const a = Object.assign(document.createElement("a"), { href, download });
    document.body.appendChild(a); a.click(); a.remove();
    return a;
  };
  function hlDownload() {
    const url = URL.createObjectURL(new Blob([hlFileText()], { type: "text/plain;charset=utf-8" }));
    const a = hlSave(url, HL.codes?.file || "tags_highlights.txt");
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    // Grim Dawn 1.3 reads no loose text files (log-verified 2026-12-18); apply_highlights.cmd puts the list into the
    // newest expansion's Text_EN.arc, whose text is read first (the first copy of a tag wins)
    toast(`Saved ${a.download}: run Apply highlights with Grim Dawn closed`);
  }
  // in-app colours for a tooltip line keyed by its record field (HL-4): CSS variables read by .hl
  function hlStyle(field) {
    const s = field && hlByKey.get(field), pair = s && hlPairs[state.hl[s.l]];
    return pair ? { css: `--hl-n:${hlRGB[pair.light]};--hl-t:${hlRGB[pair.dark]}`, nameOnly: !!s.n } : null;
  }
  // a stat label shown in its colours: N runs light, words dark
  const hlSample = (label, hue) => {
    const pair = hlPairs[hue];
    return `<span class="hl" style="--hl-n:${hlRGB[pair.light]};--hl-t:${hlRGB[pair.dark]}">${esc(label).split(/([+-]?N%?)/)
      .map((p, j) => j % 2 ? `<b>${p}</b>` : p).join("")}</span>`;
  };
  function openHighlights() {
    const scroller = document.querySelector("#detail-overlay-root .detail-main"), top = scroller ? scroller.scrollTop : 0;
    const hues = Object.entries(hlPairs);
    const rows = Object.entries(state.hl).map(([label, hue]) => `<div class="sb-row">
      <span class="hl-label">${hlSample(label, hue)}</span>
      <span class="sb-actions"><select class="diff-select" data-role="hl-hue" data-label="${esc(label)}" aria-label="Colour">${hues.map(([h, p]) =>
        `<option value="${esc(h)}"${h === hue ? " selected" : ""}>${esc(p.name || h)}</option>`).join("")}</select>
      <button class="ghost" data-action="hl-del" data-label="${esc(label)}">Remove</button></span></div>`).join("");
    const opts = HL.stats.filter((s) => !(s.l in state.hl)).map((s) => `<option value="${esc(s.l)}"></option>`).join("");
    const n = Object.keys(state.hl).length;
    renderDetail("Manage highlights", `<div class="sb-save">
        <input class="sb-input" list="hl-stats" data-role="hl-pick" placeholder="Find a stat" aria-label="Find a stat">
        <datalist id="hl-stats">${opts}</datalist><button data-action="hl-add">Add stat</button></div>
      <div class="sb-save hl-get"><button data-action="hl-file"${n && hues.length ? "" : " disabled"}>Download file</button>
        ${HL.script ? `<button class="ghost" data-action="hl-script">Download installer</button>` : ""}</div>
      ${rows || `<p class="muted">No highlighted stats.</p>`}`,
      `${n ? `<button class="ghost" data-action="hl-clear">Clear list</button>` : ""}`);
    const s2 = document.querySelector("#detail-overlay-root .detail-main"); if (s2) s2.scrollTop = top;
  }
  function hlAdd(label) {
    if (!hlByLabel.has(label)) return toast("Pick a stat from the list");
    const used = new Set(Object.values(state.hl)), hues = Object.keys(hlPairs);
    state.hl[label] = hues.find((h) => !used.has(h)) || hues[0];
    persist(); openHighlights();
  }
  if (FEATURES.highlights) {
    const root = document.getElementById("detail-overlay-root");
    root.addEventListener("click", (e) => {
      const el = e.target.closest("[data-action]"); if (!el) return;
      switch (el.dataset.action) {
        case "hl-add": hlAdd(root.querySelector('[data-role="hl-pick"]')?.value.trim()); break;
        case "hl-del": delete state.hl[el.dataset.label]; persist(); openHighlights(); break;
        case "hl-clear":
          if (el.dataset.armed) { state.hl = {}; persist(); openHighlights(); }
          else { el.dataset.armed = "1"; el.textContent = "Confirm clear"; }
          break;
        case "hl-file": hlDownload(); break;
        case "hl-script": hlSave(HL.script, "apply_highlights.cmd"); toast("Run it with Grim Dawn closed: it applies the newest downloaded list"); break;
      }
    });
    root.addEventListener("change", (e) => {
      const el = e.target;
      if (el.dataset.role === "hl-hue" && hlPairs[el.value]) { state.hl[el.dataset.label] = el.value; persist(); openHighlights(); }
      else if (el.dataset.role === "hl-pick" && hlByLabel.has(el.value.trim())) hlAdd(el.value.trim());
    });
    document.getElementById("app").addEventListener("click", (e) => {
      if (e.target.closest('[data-action="highlights"]')) openHighlights();
    });
  }

  // ══ HOME VIEW ════════════════════════════════════════════════════════════════
  function renderApp() {
    const app = document.getElementById("app");
    const prevMain = app.querySelector(".planning-main");
    const prevScroll = prevMain ? prevMain.scrollTop : 0;
    const totals = totalsTableHTML();
    const diffSel = `<select class="diff-select" data-role="difficulty" aria-label="Difficulty">${DIFFICULTIES.map((d) =>
      `<option value="${d}" ${state.difficulty === d ? "selected" : ""}>${d}</option>`).join("")}</select>`;
    app.innerHTML = `
      <header class="app-header">
        <h1>Grim Dawn <span>Build Calculator</span></h1>
        <div class="header-actions">
          <button class="ghost" data-action="builds">Manage builds</button>
          <button class="ghost" data-action="share">Share build</button>
          ${FEATURES.highlights ? `<button class="ghost" data-action="highlights">Manage highlights</button>` : ""}
          <button class="ghost" data-action="clear">Reset build</button>
        </div>
      </header>
      <main class="planning-main">
        ${classPanelHTML()}
        <section class="paperdoll">${renderPaperdoll()}</section>
        ${allocatedSkillsHTML()}
        ${totals ? `<section class="totals">
          <div class="totals-head"><h2>Totals</h2>${diffSel}</div>
          ${totals}
        </section>` : ""}
        ${xrefMatrixHTML()}
        <footer class="app-foot muted">Game art and data © Crate Entertainment.</footer>
      </main>`;
    const newMain = app.querySelector(".planning-main");
    if (newMain) newMain.scrollTop = prevScroll;
  }

  // ══ ITEM SELECTOR OVERLAY ═══════════════════════════════════════════════════
  // UX-13: an empty slot opens the search (filters pinned on top, each row expands in place to its component, augment,
  // stats and Equip); a filled slot opens on the equipped item alone (component/augment changed live, then its stats).
  // Unequip goes back to the search.
  function openOverlay(slotId) {
    const slot = slotById.get(slotId);
    if (!slot) return;
    state.ovl = { slotId, open: null, search: "", comp: state.comp[slotId] || "", aug: state.aug[slotId] || "" };
    const root = document.getElementById("overlay-root");
    root.innerHTML = `
      <div class="overlay-panel ovl-picker" role="dialog" aria-modal="true">
        <div class="overlay-header"><h2>${esc(slot.name)}</h2>
          <button class="overlay-close" data-action="cancel" aria-label="Close">&times;</button></div>
        <div class="overlay-body"></div>
        <div class="overlay-footer"></div>
      </div>`;
    root.classList.remove("hidden"); root.setAttribute("aria-hidden", "false");
    openLayer("ovl");
    renderPickerBody();
  }
  // the overlay's body + footer for the slot's state: the equipped item, or the search
  function renderPickerBody() {
    const panel = document.querySelector("#overlay-root .overlay-panel");
    if (!panel || !state.ovl) return;
    const slot = slotById.get(state.ovl.slotId);
    const body = panel.querySelector(".overlay-body"), foot = panel.querySelector(".overlay-footer");
    if (state.build[slot.id]) {
      body.innerHTML = `<div class="ovl-equipped"></div>`;
      foot.innerHTML = `<button class="ghost" data-action="unequip">Unequip</button><button data-action="cancel">Close</button>`;
      refreshOverlay();
      return;
    }
    const pool = slotPool(slot);
    const opt = (v, label, c) => `<option value="${esc(v)}" ${c === v ? "selected" : ""}>${esc(label)}</option>`;
    const rarities = [...new Set(pool.map((it) => it.rarity))].sort((a, b) => rarityRank(b) - rarityRank(a));
    const types = (DATA.traits || []).filter((t) => pool.some((it) => (it.traits || []).includes(t.id)));
    if (!types.some((t) => t.id === pickerFilter.trait)) pickerFilter.trait = "";
    const wtypes = [...new Set(pool.map((it) => it.wtype).filter(Boolean))].sort();   // UX-10: the game's weapon type names
    if (!wtypes.includes(pickerFilter.wtype)) pickerFilter.wtype = "";
    const aclasses = ["Light", "Heavy", "Caster"].map((c) => pool.find((it) => it.aclass && it.aclass.startsWith(c))?.aclass).filter(Boolean);
    if (!aclasses.includes(pickerFilter.aclass)) pickerFilter.aclass = "";
    body.innerHTML = `
      <div class="ovl-center">
        <div class="ovl-center-search">
          <input class="ovl-search" type="search" placeholder="Search names or bonuses…" value="${esc(state.ovl.search)}" />
          <div class="ovl-filters">
            <select data-filter="rarity" aria-label="Rarity">${opt("", "All rarities", pickerFilter.rarity)}${rarities.map((r) => opt(r, r, pickerFilter.rarity)).join("")}</select>
            <select data-filter="level" aria-label="Level">${opt("near", `Level ${nearLevel()}–${state.level}`, pickerFilter.level)}${opt("mine", `Up to level ${state.level}`, pickerFilter.level)}${opt("usable", "Usable by this character", pickerFilter.level)}${opt("", "Any level", pickerFilter.level)}</select>
            ${aclasses.length > 1 ? `<select data-filter="aclass" aria-label="Armor class">${opt("", "All armor classes", pickerFilter.aclass)}${aclasses.map((c) => opt(c, `${c} armor`, pickerFilter.aclass)).join("")}</select>` : ""}
            ${wtypes.length > 1 ? `<select data-filter="wtype" aria-label="Weapon type">${opt("", "All weapon types", pickerFilter.wtype)}${wtypes.map((w) => opt(w, w, pickerFilter.wtype)).join("")}</select>` : ""}
            ${types.length ? `<select data-filter="trait" aria-label="Damage type">${opt("", "All damage types", pickerFilter.trait)}${types.map((t) => opt(t.id, t.name, pickerFilter.trait)).join("")}</select>` : ""}
          </div>
        </div>
        <div class="ovl-cols" role="toolbar" aria-label="Sort by">${PICK_COLS.map((c) => `<button class="ovl-col ovl-col-${c.k}" data-action="pick-sort" data-key="${c.k}">${esc(c.label)}</button>`).join("")}</div>
        <div class="ovl-center-scroll"><div class="ovl-list"></div></div>
      </div>`;
    foot.innerHTML = `<button class="ghost" data-action="cancel">Cancel</button>`;
    refreshOverlay();
    const input = body.querySelector(".ovl-search");
    const isTouch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    if (input && !isTouch) input.focus();
  }
  // picker filters persist across slots for the session (rarity, level: "near" = the top levels for the character (a
  // level-100 character wears level 94+ gear, user 2026-12-18), "mine" = up to its level, "usable" = requirements met;
  // trait id)
  const pickerFilter = { rarity: "", level: "near", trait: "", wtype: "", aclass: "" };
  const nearLevel = () => Math.max(1, state.level - 6);
  const pickLv = (it) => effLevelReq(it, attrsWithout(state.ovl && state.ovl.slotId).levelRed);   // UX-25: with the Grips' cut
  // sortable columns (user 2026-12-18): tap a heading to sort by it, again to reverse; level, highest first, by default
  const PICK_COLS = [{ k: "name", label: "Name" }, { k: "lv", label: "Level" }, { k: "str", label: "Phy" },
                     { k: "dex", label: "Cun" }, { k: "int", label: "Spi" }];
  const pickerSort = { key: "lv", dir: -1 };
  const sortVal = (it, k) => k === "name" ? it.name : k === "lv" ? it.levelReq || 0 : (it.req || {})[k] || 0;
  function sortPicker(items) {
    const { key, dir } = pickerSort;
    return items.slice().sort((a, b) => {
      const x = sortVal(a, key), y = sortVal(b, key);
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir || a.name.localeCompare(b.name);
    });
  }
  // the items a slot can take; the off-hand adds one-handed weapons of the kinds the build can dual wield (UX-11)
  function slotPool(slot) {
    const pool = itemsBySlotType.get(slot.type) || [];
    if (slot.id !== "offhand") return pool;
    const d = dualAllowed();
    if (!d.melee && !d.ranged) return pool;
    return pool.concat((itemsBySlotType.get("mainhand") || []).filter((it) => (d.melee && MELEE1H.has(it.cls)) || (d.ranged && it.cls === PISTOL)));
  }
  // picker search (user 2026-12-21): a name match, or an item bonus line holding the query's words in order, so
  // "elemental chaos" finds "Elemental Damage converted to Chaos Damage" (not the reverse); filler words drop out and
  // "convert…" may sit anywhere, so "converts fire to chaos" reads the game's "Fire Damage converted to Chaos Damage"
  const SEARCH_FILLER = new Set(["into", "to", "the", "a", "an", "of", "for", "with", "that", "which"]);
  const searchWords = (q) => q.split(/\s+/).filter((w) => w && !SEARCH_FILLER.has(w)).map((w) => w.length > 3 ? w.replace(/s$/, "") : w);
  const tipText = (sc) => sc.tpl.replace(/\{(\d)\|([^}]*)\}/g, (m, i, spec) => tipNum(sc.args[i][0], spec));
  const lineTexts = new Map();
  function itemTexts(it) {
    let t = lineTexts.get(it.id);
    if (!t) lineTexts.set(it.id, t = (it.lines || []).map(tipText).concat((it.skills || []).map((g) =>
      g.type === "grantedSkill" ? `Grants ${g.name}` : g.type === "augmentMastery" ? `+${g.level} to all skills in ${g.name}` : `+${g.level} to ${g.name}`)));
    return t;
  }
  const inOrder = (text, words) => { let at = 0; for (const w of words) { const i = text.indexOf(w, at); if (i < 0) return false; at = i + w.length; } return true; };
  // the item's matching bonus line (shown under its name), "" for a name match, null for no match
  function searchHit(it, q, words) {
    if (!q || it.name.toLowerCase().includes(q)) return "";
    if (!words.length) return null;
    const conv = words.some((w) => w.startsWith("convert")), seq = words.filter((w) => !w.startsWith("convert"));
    return itemTexts(it).find((t) => { t = t.toLowerCase(); return (!conv || t.includes("convert")) && inOrder(t, seq); }) ?? null;
  }
  const SCROLLERS = [".ovl-center-scroll", ".ovl-equipped"];
  // a picker row's Level / Physique / Cunning / Spirit cells under the sort headings (red = the character falls short)
  function reqCellsHTML(it) {
    const r = itemReqs(it), lv = r.find((x) => x.label === "Player Level");
    const cell = (k, x) => `<span class="ovl-cell ovl-col-${k}${x && !x.met ? " unmet" : ""}">${x ? x.value : ""}</span>`;
    return cell("lv", lv) + ["str", "dex", "int"].map((k) => cell(k, it.req && it.req[k] ? r.find((x) => x.label === attrName(REQ_KEY[k])) : null)).join("");
  }
  // one item's panel, shared by an expanded row and the equipped view: component + augment, then the item's stats
  function itemPanelHTML(it) {
    return `${craftPickHTML(it)}${itemReqHTML(it)}${itemStatsHTML(it)}${itemSkillsHTML(it)}${worksWithHTML(it)}${itemSetHTML(it)}`;
  }
  function refreshOverlay() {
    const panel = document.querySelector("#overlay-root .overlay-panel");
    if (!panel || !state.ovl) return;
    const saved = SCROLLERS.map((sel) => { const el = panel.querySelector(sel); return el ? el.scrollTop : 0; });
    const slot = slotById.get(state.ovl.slotId), cur = byId.get(state.build[slot.id]);
    const eq = panel.querySelector(".ovl-equipped");
    if (cur && eq) {
      eq.innerHTML = `<div class="ovl-eq-head"><span class="ovl-row-icon">${cur.icon ? `<img src="assets/${esc(cur.icon)}" alt="">` : ""}</span>
          <div><h3 class="${raritySlug(cur.rarity)}">${esc(cur.name)}</h3>
          <div class="ovl-sub muted">${esc(cur.rarity)}${itemKind(cur) ? " · " + esc(itemKind(cur)) : ""}</div></div></div>
        ${itemPanelHTML(cur)}`;
    }
    const list = panel.querySelector(".ovl-list");
    if (list) {
      const q = state.ovl.search.trim().toLowerCase();
      const f = pickerFilter, words = searchWords(q), hits = new Map();
      const found = (it) => { const h = searchHit(it, q, words); hits.set(it.id, h); return h !== null; };
      const items = sortPicker(slotPool(slot).filter((it) => found(it)
        && (!f.rarity || it.rarity === f.rarity)
        && (f.level !== "near" || (pickLv(it) <= state.level && pickLv(it) >= nearLevel()))
        && (f.level !== "mine" || pickLv(it) <= state.level)
        && (f.level !== "usable" || itemUsable(it))
        && (!f.aclass || it.aclass === f.aclass)
        && (!f.trait || (it.traits || []).includes(f.trait))
        && (!f.wtype || it.wtype === f.wtype)));
      panel.querySelectorAll(".ovl-col").forEach((b) => {
        const on = b.dataset.key === pickerSort.key;
        b.classList.toggle("on", on); b.dataset.dir = on ? (pickerSort.dir < 0 ? "down" : "up") : "";
        b.setAttribute("aria-pressed", on);
      });
      list.innerHTML = items.length
        ? items.map((it) => { const open = it.id === state.ovl.open;
            return `<div class="ovl-item${open ? " open" : ""}"><button class="ovl-row ${open ? "selected" : ""}" data-action="pick" data-id="${esc(it.id)}" aria-expanded="${open}">
              <span class="ovl-row-icon">${it.icon ? `<img src="assets/${esc(it.icon)}" alt="">` : ""}</span>
              <span class="ovl-row-title"><span class="ovl-row-name ${raritySlug(it.rarity)}">${esc(it.name)}</span>
                ${itemKind(it) ? `<span class="ovl-row-type muted">${esc(itemKind(it))}</span>` : ""}
                ${hits.get(it.id) ? `<span class="ovl-row-hit">${esc(hits.get(it.id))}</span>` : ""}</span>
              ${reqCellsHTML(it)}</button>
              ${open ? `<div class="ovl-expand">${itemPanelHTML(it)}<div class="ovl-expand-actions"><button data-action="confirm" data-id="${esc(it.id)}">Equip</button></div></div>` : ""}</div>`; }).join("")
        : `<p class="muted">No matching items.</p>`;
    }
    SCROLLERS.forEach((sel, i) => { const el = panel.querySelector(sel); if (el) el.scrollTop = saved[i]; });
  }
  // component + augment for the item being picked: drop-downs of what fits its class, the chosen one's lines below
  function craftPickHTML(it) {
    if (!it || it.slot === "relic") return "";
    const o = state.ovl;
    if (!craftFits(compById.get(o.comp), it)) o.comp = "";
    if (!craftFits(augById.get(o.aug), it)) o.aug = "";
    const sel = (role, list, cur, label) => {
      const fit = list.filter((c) => craftFits(c, it));
      return `<label class="craft-pick"><span>${label}</span><select data-role="${role}" aria-label="${label}">
        <option value="">None</option>${fit.map((c) => `<option value="${esc(c.id)}" ${c.id === cur ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>`;
    };
    const chosen = [compById.get(o.comp), augById.get(o.aug)].filter(Boolean);
    return `<div class="craft-picks">${sel("craft-comp", DATA.components || [], o.comp, "Component")}${sel("craft-aug", DATA.augments || [], o.aug, "Augment")}</div>`
      + chosen.map((c) => `<div class="craft-lines"><div class="craft-head">${c.icon ? `<img src="assets/${esc(c.icon)}" alt="">` : ""}<span class="${raritySlug(c.rarity)}">${esc(c.name)}</span></div>${itemStatsHTML(c)}${itemSkillsHTML(c)}</div>`).join("");
  }
  function unequipSlot() {
    const sid = state.ovl.slotId;
    state.build[sid] = null; delete state.comp[sid]; delete state.aug[sid];
    Object.assign(state.ovl, { comp: "", aug: "", open: null });
    persist(); renderPickerBody();
  }
  function equipPending(id) {
    if (!state.ovl) return;
    state.build[state.ovl.slotId] = id;
    const it = byId.get(id);
    const freed = handsRule(state.ovl.slotId);
    if (freed) toast(freed);
    state.comp[state.ovl.slotId] = it && craftFits(compById.get(state.ovl.comp), it) ? state.ovl.comp : undefined;
    state.aug[state.ovl.slotId] = it && craftFits(augById.get(state.ovl.aug), it) ? state.ovl.aug : undefined;
    persist();
    if (layers[layers.length - 1] === "det") { layers.pop(); hideDetail(); history.go(-2); }   // equipped from the detail page
    else closeTop();
  }

  // ══ LAYERS: one history entry per open layer, so Back / Escape / ✕ / backdrop close the top one ══════════
  // "ovl" = whichever #overlay-root screen is open (item picker, skill tree, devotion); "det" = the detail page
  // stacked above it. Every UI close goes through history.back(); popstate does the actual closing.
  const layers = [];
  function openLayer(name) { layers.push(name); history.pushState({ gdLayer: layers.length }, ""); }
  function closeTop() { if (layers.length) history.back(); }
  function closeOverlayRoot() {
    state.ovl = null; state.skill = null; state.devo = null;
    hideTip();
    const root = document.getElementById("overlay-root");
    root.classList.add("hidden"); root.setAttribute("aria-hidden", "true"); root.innerHTML = "";
    renderApp();
  }
  // installed app only: an exit sentinel under the layers, so Back on the bare planner asks once before leaving
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  let exitAt = 0;
  if (standalone) history.pushState({ gdLayer: 0 }, "");
  addEventListener("popstate", () => {
    if (layers.length) return layers.pop() === "det" ? hideDetail() : closeOverlayRoot();
    if (!standalone) return;
    if (Date.now() - exitAt < 2000) return history.back();
    exitAt = Date.now();
    history.pushState({ gdLayer: 0 }, "");
    toast("Press Back again to exit");
  });

  // ══ SKILL TREE OVERLAY — allocation ═══════════════════════════════════════════
  function openSkillTree(cid) {
    // no mastery yet → open on the class-selection screen; else the first tree
    const active = cid || state.masteries[0] || "__pick__0";
    state.skill = { cid: active, pickSel: null };
    const root = document.getElementById("overlay-root");
    root.innerHTML = `
      <div class="overlay-panel skilltree-panel" role="dialog" aria-modal="true">
        <div class="overlay-header st-header">
          <div class="st-tabs"></div>
          <button class="overlay-close" data-action="st-close" aria-label="Close">&times;</button>
        </div>
        <div class="st-layout">
          <aside class="st-rail"></aside>
          <div class="overlay-body st-body"></div>
        </div>
        <div class="overlay-footer">
          <span class="flash-msg"></span>
          <button data-action="st-close">Close</button>
        </div>
      </div>`;
    root.classList.remove("hidden"); root.setAttribute("aria-hidden", "false");
    openLayer("ovl");
    renderSkillTree();
  }
  function stTabsHTML() {
    // one tab per mastery SLOT (assigned class or "＋")
    const slots = [];
    for (let i = 0; i < 2; i++) {
      const cid = state.masteries[i];
      if (cid) slots.push(`<button class="st-tab ${cid === state.skill.cid ? "on" : ""}" data-action="st-class" data-cid="${esc(cid)}">
          <span class="st-tab-name">${esc(ST.classes[cid]?.name)}</span> <span class="st-tab-lvl">${masteryLevel(cid)}</span>
          <span class="st-tab-x" data-action="st-remove" data-cid="${esc(cid)}" role="button" aria-label="Remove ${esc(ST.classes[cid]?.name)}" title="Remove mastery">✕</span></button>`);
      else slots.push(`<button class="st-tab add ${state.skill.cid === "__pick__" + i ? "on" : ""}" data-action="st-pick" data-slot="${i}">＋ Add Mastery</button>`);
    }
    const spAvail = skillPointsAvailable(), spUsed = skillPointsUsed();
    const gr = gearRanksUsed();
    slots.push(`<span class="st-points ${spUsed > spAvail ? "over" : ""}">Skill Points <b>${spUsed}</b> / ${spAvail}${gr ? ` <span class="tip-gear">+${gr} from gear</span>` : ""}</span>`);
    // synergy edge dropdown: pick a shared damage type to focus (only with 2 masteries sharing one)
    const e = currentEdge();
    if (e) {
      const opt = (v, label, on) => `<option value="${esc(v)}" ${state.edge === v ? "selected" : ""}>${esc(label)}</option>`;
      const typeOpts = e.shared.map((d) => opt(d.type, `${d.type} (${d.n})`)).join("");
      slots.push(`<select class="st-edgesel ${state.edge !== "off" ? "on" : ""}" data-role="edge" aria-label="Synergy edge"
        title="Highlight the skills that work together${e.combo ? ` — ${esc(e.combo)}` : ""}">
        ${opt("off", "⚡ Synergy: off")}${opt("all", "⚡ All links")}${typeOpts}</select>`);
    }
    return slots.join("");
  }
  function renderSkillTree() {
    const panel = document.querySelector("#overlay-root .skilltree-panel");
    if (!panel || !state.skill) return;
    panel.querySelector(".st-tabs").innerHTML = stTabsHTML();
    const body = panel.querySelector(".st-body");
    const rail = panel.querySelector(".st-rail");
    const cid = state.skill.cid;

    // class-selection mode (empty slot) — authentic class-selection screen
    if (String(cid).startsWith("__pick__")) {
      panel.classList.add("mode-pick");
      const classes = Object.values(ST.classes).sort((a, b) => a.id.localeCompare(b.id));
      const chosen = new Set(state.masteries);
      const hasSel = !!ST.classes[state.skill.pickSel];
      const sel = ST.classes[state.skill.pickSel] || classes.find((c) => !chosen.has(c.id)) || classes[0];
      const plates = ST.bannerArt || [];
      const banners = classes.map((c, i) => {
        const taken = chosen.has(c.id);
        const plate = plates[i % (plates.length || 1)];
        return `<button class="st-banner ${sel && c.id === sel.id ? "on" : ""} ${taken ? "taken" : ""}"
            data-action="st-preview" data-cid="${esc(c.id)}"
            style="${plate ? `background-image:url('assets/${esc(plate)}')` : ""}">
          <span class="st-banner-name">${esc(c.name)}</span>${taken ? `<span class="st-banner-tag">✓</span>` : ""}</button>`;
      }).join("");
      const taken = sel && chosen.has(sel.id);
      const slot = String(cid).replace("__pick__", "");
      const confirmHTML = `<button class="st-select-confirm" data-action="st-choose" data-cid="${esc(sel ? sel.id : "")}" ${taken ? "disabled" : ""}>
        ${taken ? "Already chosen" : `Choose ${esc(sel ? sel.name : "")}`}</button>`;
      body.innerHTML = `<div class="st-select ${hasSel ? "has-sel" : ""}" ${ST.classSelectBg ? `style="background-image:url('assets/${esc(ST.classSelectBg)}')"` : ""}>
        <div class="st-select-list">${banners}</div>
        <div class="st-select-preview">
          ${sel && sel.art ? `<img class="st-select-art" src="assets/${esc(sel.art)}" alt="${esc(sel.name)}">` : ""}
          <div class="st-select-body">
            <h2 class="st-select-name">${esc(sel ? sel.name : "")}</h2>
            ${sel && sel.desc ? `<p class="st-select-desc">${esc(sel.desc)}</p>` : ""}
          </div>
          <div class="st-select-actions">
            <button class="st-back ghost" data-action="st-pick" data-slot="${esc(slot)}">← Back</button>
            ${confirmHTML}
          </div>
        </div>
      </div>`;
      return;
    }

    panel.classList.remove("mode-pick");
    rail.innerHTML = masteryRailHTML(cid);
    renderTreeCanvas(body, cid);
  }
  function masteryRailHTML(cid) {
    const cls = ST.classes[cid]; if (!cls) return "";
    const lvl = masteryLevel(cid);
    // Investment tracker only — no art, no chrome: just the level readout, the 50 CSS
    // squares (tier segments keep their marker border), and the −/+ steppers.
    const segs = [];
    for (let i = 1; i <= MASTERY_MAX; i++) {
      const isTier = TIER_LEVELS.includes(i);
      segs.push(`<button class="mb-seg ${i <= lvl ? "on" : ""} ${isTier ? "tier" : ""}" data-action="mb-set" data-cid="${esc(cid)}" data-lvl="${i}"
        title="Mastery level ${i}${isTier ? " — unlocks a skill tier" : ""}"></button>`);
    }
    return `<div class="mb-level">Level <b>${lvl}</b> / ${MASTERY_MAX}</div>
      <div class="mb-ctrls">
        <button class="mb-btn" data-action="mb-dec" data-cid="${esc(cid)}" ${lvl <= 0 ? "disabled" : ""}>−</button>
        <div class="mb-bar">${segs.join("")}</div>
        <button class="mb-btn" data-action="mb-inc" data-cid="${esc(cid)}" ${lvl >= MASTERY_MAX ? "disabled" : ""}>＋</button>
      </div>`;
  }
  function renderTreeCanvas(body, cid) {
    const scroller = body.querySelector(".st-scroll");
    const sx = scroller ? scroller.scrollLeft : 0, sy = scroller ? scroller.scrollTop : 0;
    const cls = ST.classes[cid];
    const { w: cw, h: ch } = ST.canvas, bw = ST.button.w, bh = ST.button.h;
    const pct = (v, d) => (v / d * 100).toFixed(3) + "%";
    const named = cls.nodes.filter((n) => n.name);
    const bySkill = new Map(named.map((n) => [n.skill, n]));

    // connectors: a modifier skill is drawn wired to the base skill it requires, as a rounded
    // elbow — horizontal out from the base, a rounded quarter-turn, then vertical into the
    // modifier (collapses to a straight run when they share a row/column). The join lights up
    // (gold) once the prerequisite point is invested AND the mastery tier is unlocked.
    const ccx = (n) => n.x + bw / 2, ccy = (n) => n.y + bh / 2;
    // An off-row modifier is an OFFSHOOT of its base's horizontal spine: run along the spine to
    // the midpoint between base and modifier (e.g. Tremor branches midway between Forcewave "1"
    // and its own "5" column), a rounded turn, drop to the modifier's row, another rounded turn,
    // then horizontal INTO the modifier's left edge. Same-row modifiers are a straight run.
    const branch = (bx, by, mcx, mleft, my) => {
      const dy = my - by;
      if (Math.abs(dy) < 2 || mcx <= bx) return `M${bx},${by} L${mleft},${my}`;
      // the game's onbranch piece splits mid-gap just left of the modifier's column, not halfway between the two
      // skills: Fevered Rage sits two columns past Bloody Pox, and a halfway turn ran up through Focused Gaze
      const gap = mleft - (80 - bw) / 2, midX = gap > bx ? gap : (bx + mcx) / 2, sy = Math.sign(dy);
      const r = Math.max(2, Math.min(9, Math.abs(dy) / 2, mleft - midX));
      return `M${bx},${by} H${midX - r} Q${midX},${by} ${midX},${by + sy * r} V${my - sy * r} Q${midX},${my} ${midX + r},${my} H${mleft}`;
    };
    // only the lines the game draws: a base's connector spans `conn` 80-unit grid columns to its right; a modifier
    // beyond it (Ulzuin's Chosen, unlocked by any of three skills) stands alone, as in game
    // a line belongs to the base whose connector passes the node: Nidalla's Hidden Hand (requires any of three) sits
    // on Dual Blades' row line
    const reaches = (p, n) => p && p.conn && n.x > p.x && n.x <= p.x + 80 * p.conn + 4;
    const owner = (n) => { const p = bySkill.get(n.requires); if (reaches(p, n)) return p;
      return named.find((q) => Math.abs(q.y - n.y) < 4 && reaches(q, n)) || null; };
    const links = named.filter((n) => n.requires && owner(n)).map((n) => {
      const p = owner(n);
      const on = (state.skills[n.requires] > 0) && tierUnlocked(cid, n.tier);
      return `<path class="st-link ${on ? "on" : ""}" d="${branch(ccx(p), ccy(p), ccx(n), n.x, ccy(n))}" fill="none" vector-effect="non-scaling-stroke" />`;
    }).join("");
    const linksSVG = links
      ? `<svg class="st-links" viewBox="0 0 ${cw} ${ch}" preserveAspectRatio="none" aria-hidden="true">${links}</svg>`
      : "";

    const sel = selectedEdgeTypes();   // Set of focused channels (null = synergy off)
    const edgeRoles = new Map();       // skill path -> { amp, deal } on the focused channels
    if (sel) {
      const LK = ST.links, put = (i, k) => { const p = LK.nodes[i]; const r = edgeRoles.get(p) || {}; r[k] = true; edgeRoles.set(p, r); };
      for (const l of currentEdge().links) {
        const ch = LK.ch[l[2]];
        if (!sel.has(ch.name)) continue;
        const rr = ch.cat === "Resistance Reduction";
        put(l[0], rr ? "amp" : "deal"); put(l[1], rr ? "deal" : "amp");
      }
    }
    const nodeHTML = named.map((n) => {
      const rank = state.skills[n.skill] || 0;
      const unlocked = tierUnlocked(cid, n.tier) && skillReqMet(n);
      const maxed = rank >= n.maxLevel;
      // DAT-3: on the focused channels a skill feeds the partner (deals the type, carries weapon damage, summons) or is
      // fed by it (its +% raises the partner's damage); a resistance reduction feeds the partner's dealers
      const role = sel ? edgeRoles.get(n.skill) : null;
      const amp = !!(role && role.amp), dealer = !!(role && role.deal);
      const edgeCls = amp ? "edge-amp" : (dealer ? "edge-deal" : "");
      const off = rank > 0 && !skillQualifies(n);          // UX-11: the equipped weapons switch it off
      const cls2 = [n.circular ? "circ" : "", rank > 0 ? "allocated" : "", !unlocked ? "locked" : "", maxed ? "maxed" : "", off ? "weapon-off" : "", edgeCls].join(" ");
      const eff = effRank(n, rank);                         // gear ranks on top of the points (blue)
      const badge = rank > 0 || unlocked ? `<span class="st-rank${eff > rank ? " gear" : ""}">${eff}/${n.maxLevel}</span>` : `<span class="st-lock">🔒</span>`;
      return `<div class="st-node ${cls2}" style="left:${pct(n.x, cw)};top:${pct(n.y, ch)};width:${pct(bw, cw)};height:${pct(bh, ch)}"
          data-action="st-node" data-skill="${esc(n.skill)}" title="${esc(n.name)}${off ? ` (needs ${weaponNeedText(n)})` : ""}">
        ${n.icon ? `<img src="assets/${esc(n.icon)}" alt="">` : `<span class="asset-missing" title="Missing icon: ${esc(n.skill)}">?</span>`}
        ${badge}</div>`;
    }).join("");
    // per-class mastery art: the game's skillallocation/skills_classimage (paneArt), drawn crisp at
    // (0,0) over the pane — opaque figure on the left, alpha-fading right where the nodes sit. Sized to
    // its native box (640×605 within the 983×605 canvas) so it matches the in-game skill window exactly.
    const pab = ST.paneArtBox || { x: 0, y: 0, w: cw, h: ch };
    const artVars = cls.paneArt
      ? `--pane-art:url('assets/${esc(cls.paneArt)}');--pane-art-w:${pct(pab.w, cw)};--pane-art-h:${pct(pab.h, ch)};--pane-art-x:${pct(pab.x, cw)};--pane-art-y:${pct(pab.y, ch)}`
      : "";

    // number the 9 tier-gate circles along the bottom bar (1/5/10/…/50), and light each circle's
    // beam of rays upward, once the mastery bar reaches that level (lvl 5 lights tiers 1 and 5).
    const lvl = masteryLevel(cid);
    const marksHTML = (ST.tierMarks || []).map((m) =>
      `<span class="st-ray ${lvl >= m.level ? "on" : ""}" style="left:${pct(m.x, cw)}"></span>
       <span class="st-tiermark ${lvl >= m.level ? "on" : ""}" style="left:${pct(m.x, cw)};top:${pct(m.y, ch)}">${m.level}</span>`
    ).join("");

    const canvas = `<div class="skilltree-canvas ${cls.paneArt ? "has-art" : ""} ${sel ? "synergy" : ""}"
      style="aspect-ratio:${cw}/${ch};background-image:url('assets/${esc(ST.canvas.bg)}');${artVars}">${linksSVG}${nodeHTML}${marksHTML}</div>`;
    // nest the interior inside the game's ornate outer window frame
    const fi = ST.frameInset || { top: 0, right: 0, bottom: 0, left: 0 };
    const framed = ST.frame
      ? `<div class="st-frame" style="background-image:url('assets/${esc(ST.frame)}');--fi-t:${(fi.top * 100).toFixed(2)}%;--fi-r:${(fi.right * 100).toFixed(2)}%;--fi-b:${(fi.bottom * 100).toFixed(2)}%;--fi-l:${(fi.left * 100).toFixed(2)}%"><div class="st-scroll">${canvas}</div></div>`
      : `<div class="st-scroll">${canvas}</div>`;
    body.innerHTML = framed;
    const ns = body.querySelector(".st-scroll");
    // remember the restored position so the scroll event it fires isn't taken for a pan (which drops the tooltip)
    if (ns) { ns.scrollLeft = sx; ns.scrollTop = sy; ns._restored = { x: ns.scrollLeft, y: ns.scrollTop }; }
    refreshTip();
  }

  // skill allocation actions
  function allocSkill(path, delta) {
    const info = nodeByPath.get(path); if (!info) return;
    const { cid, node } = info;
    if (!state.masteries.includes(cid)) return;
    const rank = state.skills[path] || 0;
    if (delta > 0) {
      const why = addBlock(node, cid, rank);
      if (why) return why === "max" ? undefined : flash(why);
      state.skills[path] = rank + 1;
    } else {
      if (rank <= 0) return;
      state.skills[path] = rank - 1;
      if (state.skills[path] <= 0) delete state.skills[path];
    }
    legalizeSkills(); persist(); renderSkillTree();
  }
  // why a rank can't be added right now ("" = it can; "max" = already full) — the tap handler and the skill card share it
  function addBlock(node, cid, rank) {
    if (!tierUnlocked(cid, node.tier)) return `Requires mastery level ${TIER_LEVELS[node.tier - 1]} (now ${masteryLevel(cid)})`;
    if (!skillReqMet(node)) return `Requires ${reqText(node)} first`;
    if (rank >= node.maxLevel) return "max";
    if (skillPointsUsed() >= skillPointsAvailable()) return "No skill points remaining";
    return "";
  }
  function setMasteryBar(cid, lvl) {
    if (!state.masteries.includes(cid)) return;
    lvl = clamp(lvl, 0, MASTERY_MAX);
    const cur = masteryLevel(cid);
    if (lvl > cur) {
      const room = skillPointsAvailable() - skillPointsUsed();
      lvl = Math.min(lvl, cur + Math.max(0, room));
      if (lvl === cur) return flash("No skill points remaining");
    }
    state.bar[cid] = lvl;
    legalizeSkills(); persist(); renderSkillTree();
  }
  function chooseMastery(cid) {
    if (state.masteries.includes(cid) || state.masteries.length >= 2) return;
    if (skillPointsUsed() >= skillPointsAvailable()) return flash("No skill points remaining");
    state.masteries.push(cid);
    state.bar[cid] = 1;                     // selecting a mastery = level 1 (costs 1 point)
    state.skill.cid = cid;
    legalizeSkills(); persist(); renderSkillTree();
  }
  function removeMastery(cid) {
    // confirm only when there's real investment (past the free level-1 pick) so the
    // small ✕ can't nuke a built-out tree by accident; refunded points return to the pool.
    const invested = masteryLevel(cid) > 1 || Object.keys(state.skills).some((p) => p.includes(`playerclass${cid}/`));
    if (invested && !confirm(`Remove ${ST.classes[cid]?.name || "this mastery"}? Its allocated points are refunded to your pool.`)) return;
    state.masteries = state.masteries.filter((c) => c !== cid);
    delete state.bar[cid];
    legalizeSkills(); persist();
    state.skill.cid = state.masteries[0] || "__pick__0";
    renderSkillTree();
  }
  // a refusal reason ("Requires mastery level 10") shown briefly in the open overlay's footer
  let flashT = null;
  function flash(msg) {
    const el = document.querySelector("#overlay-root .flash-msg");
    if (!el) return;
    el.textContent = msg; el.classList.add("on");
    clearTimeout(flashT); flashT = setTimeout(() => { el.classList.remove("on"); el.textContent = ""; }, 1400);
  }

  // ══ DEVOTION OVERLAY — allocation ═════════════════════════════════════════════
  const ZOOMS = [1, 1.6, 2.4, 3.2];
  function openDevotion() {
    if (!DV.canvas || !DV.canvas.image) return;
    state.devo = { z: 1, sel: null };
    const root = document.getElementById("overlay-root");
    root.innerHTML = `
      <div class="overlay-panel devo-panel" role="dialog" aria-modal="true">
        <div class="overlay-header">
          <h2>Devotion</h2>
          <div class="devo-affbar"></div>
          <div class="devo-zoom">
            <button data-action="devo-zoom" data-d="-1" aria-label="Zoom out">−</button>
            <button data-action="devo-zoom" data-d="1" aria-label="Zoom in">+</button>
          </div>
          <button class="overlay-close" data-action="devo-close" aria-label="Close">&times;</button>
        </div>
        <div class="devo-layout">
          <div class="overlay-body devo-body">
            <div class="devo-scroll"><div class="devo-stage" style="--z:${ZOOMS[state.devo.z]}">
              <img class="devo-img" src="assets/${esc(DV.canvas.image)}" alt="Devotion map" width="${DV.canvas.w}" height="${DV.canvas.h}">
              <div class="devo-stars"></div>
            </div></div>
          </div>
          <aside class="devo-info"></aside>
        </div>
        <div class="overlay-footer"><span class="flash-msg"></span>
          <button data-action="devo-close">Close</button></div>
      </div>`;
    root.classList.remove("hidden"); root.setAttribute("aria-hidden", "false");
    openLayer("ovl");
    renderDevotion();
    enableStarPan(root.querySelector(".devo-scroll"));
  }
  function renderDevotion() {
    const panel = document.querySelector("#overlay-root .devo-panel");
    if (!panel || !state.devo) return;
    const { aff, opened, allocByCon } = devoAffinityState();
    const W = DV.canvas.w, H = DV.canvas.h;
    const pct = (v, d) => (v / d * 100).toFixed(3) + "%";
    // stars
    const stars = [];
    for (const con of DV.constellations) {
      const alloc = allocByCon[con.id] || new Set();
      const conOpen = opened.has(con.id);
      for (const s of con.stars) {
        if (s.px == null) continue;
        const on = !!state.devotion[`${con.id}:${s.i}`];
        const parents = starParents(con, s.i);
        const parentOk = !parents.length || parents.every((p) => alloc.has(p));
        const avail = conOpen && parentOk && !on;
        const c = [on ? "on" : "", avail ? "avail" : "", s.power ? "power" : "", con.id === (state.devo.sel && state.devo.sel.id) ? "sel-con" : ""].join(" ");
        stars.push(`<button class="devo-star ${c}" style="left:${pct(s.px, W)};top:${pct(s.py, H)}"
          data-action="devo-star" data-cid="${esc(con.id)}" data-i="${s.i}" title="${esc(con.name)} — ${esc(s.name)}"></button>`);
      }
    }
    panel.querySelector(".devo-stars").innerHTML = stars.join("");
    // affinity bar
    panel.querySelector(".devo-affbar").innerHTML = (DV.affinities || []).map((a) =>
      `<span class="aff-chip" style="--aff:${esc(a.color)};--aff-icon:url('assets/${esc(a.icon)}')"><i></i>${esc(a.name)} <b>${aff[a.name] || 0}</b></span>`).join("")
      + `<span class="devo-count ${devoUsed() > (DV.maxPoints || 55) ? "over" : ""}">${devoUsed()} / ${DV.maxPoints || 55}</span>`;
    // info panel (scroll kept, rule A-no-scroll-reset)
    const info = panel.querySelector(".devo-info"), keep = info.scrollTop;
    info.innerHTML = devoJumpHTML() + devoInfoHTML(aff);
    info.scrollTop = keep;
  }
  // jump to a constellation by name, grouped by its affinity
  const devoSorted = [...(DV.constellations || [])].sort((a, b) => a.name.localeCompare(b.name));
  function devoJumpHTML() {
    const cur = state.devo.sel && state.devo.sel.id;
    const groups = (DV.affinities || []).map((a) => {
      const opts = devoSorted.filter((c) => c.affinity === a.name)
        .map((c) => `<option value="${esc(c.id)}" ${c.id === cur ? "selected" : ""}>${esc(c.name)}</option>`).join("");
      return opts ? `<optgroup label="${esc(a.name)}">${opts}</optgroup>` : "";
    }).join("");
    const rest = devoSorted.filter((c) => !affColor.has(c.affinity))
      .map((c) => `<option value="${esc(c.id)}" ${c.id === cur ? "selected" : ""}>${esc(c.name)}</option>`).join("");
    return `<select class="devo-jump" data-role="devo-jump" aria-label="Find a constellation">
      <option value="" ${cur ? "" : "selected"}>Find a constellation…</option>${groups}${rest ? `<optgroup label="Crossroads">${rest}</optgroup>` : ""}</select>`;
  }
  function devoJump(cid) {
    const con = devoById.get(cid); if (!con) return;
    state.devo.sel = { id: cid };
    renderDevotion();
    const pts = con.stars.filter((st) => st.px != null); if (!pts.length) return;
    const scroll = document.querySelector("#overlay-root .devo-scroll");
    const k = scroll.scrollWidth / DV.canvas.w;
    const cx = pts.reduce((a, st) => a + st.px, 0) / pts.length * k, cy = pts.reduce((a, st) => a + st.py, 0) / pts.length * k;
    scroll.scrollTo({ left: cx - scroll.clientWidth / 2, top: cy - scroll.clientHeight / 2, behavior: "smooth" });
  }
  function devoInfoHTML(aff) {
    const sel = state.devo.sel && devoById.get(state.devo.sel.id);
    return sel ? devoConHTML(sel, aff, false) : "";
  }
  // one constellation panel; view = read-only (guide reference card: no star toggling)
  function devoConHTML(sel, aff, view) {
    const allocN = Object.keys(state.devotion).filter((k) => k.startsWith(sel.id + ":")).length;
    const complete = allocN >= sel.starCount;
    const reqHTML = (sel.affinityRequired || []).map((r) => {
      const have = aff[r.name] || 0, ok = have >= r.amount;
      return `<span class="aff-req ${ok ? "ok" : "no"}" style="--aff:${esc(affColor.get(r.name) || "#888")}">${esc(r.name)} ${have}/${r.amount}</span>`;
    }).join("") || `<span class="muted">None</span>`;
    const giveHTML = (sel.affinityGiven || []).map((g) =>
      `<span class="aff-give" style="--aff:${esc(affColor.get(g.name) || "#888")}">+${g.amount} ${esc(g.name)}</span>`).join("");
    const starsHTML = sel.stars.map((s) => {
      const on = !!state.devotion[`${sel.id}:${s.i}`];
      const stats = s.lines ? s.lines.map((l) => `<li class="tip-line">${tipLineHTML(l)}</li>`).join("")
        : (s.stats || []).map((st) => `<li>${esc(st.name)} <b>${esc(fmtVal(Array.isArray(st.value) ? st.value[0] : st.value, st.conv))}</b></li>`).join("");
      return `<div class="devo-starrow ${on ? "on" : ""}"${view ? "" : ` data-action="devo-star" data-cid="${esc(sel.id)}" data-i="${s.i}"`}>
        <div class="dsr-head"><span class="dsr-dot ${on ? "on" : ""}"></span><span class="dsr-name">${esc(s.name)}</span>${s.power ? `<span class="dsr-power">✦ Celestial Power</span>` : ""}</div>
        ${stats ? `<ul class="dsr-stats">${stats}</ul>` : ""}</div>${s.power ? powerRowHTML(s.power) : ""}`;
    }).join("");
    return `<div class="devo-con">
        <div class="devo-con-head"><span class="devo-con-name" style="--aff:${esc(affColor.get(sel.affinity) || "#888")}">${esc(sel.name)}</span>
          <span class="devo-con-prog ${complete ? "done" : ""}">${allocN}/${sel.starCount}</span></div>
        ${sel.desc ? `<p class="devo-con-desc muted">${esc(sel.desc)}</p>` : ""}
        <div class="devo-con-aff"><div><span class="daff-label">Requires</span> ${reqHTML}</div>
          ${giveHTML ? `<div><span class="daff-label">Grants</span> ${giveHTML}</div>` : ""}</div>
        <div class="devo-stars-list">${starsHTML}</div>
      </div>`;
  }
  // allocate/deallocate a devotion star
  function toggleStar(cid, i) {
    const con = devoById.get(cid); if (!con) return;
    state.devo.sel = { id: cid };
    const key = `${cid}:${i}`;
    if (state.devotion[key]) {
      const before = { ...state.devotion };
      delete state.devotion[key];
      legalizeDevotion();
      const lost = Object.keys(before).length - devoUsed() - 1;
      if (lost > 0 && !confirm(`Removing this star also removes ${lost} other star${lost > 1 ? "s" : ""} that depend on it. Remove?`)) state.devotion = before;
      else persist();
      renderDevotion(); return;
    }
    // allocate: budget + reachability + link order
    if (devoUsed() >= (DV.maxPoints || 55)) { renderDevotion(); return flash("No devotion points remaining"); }
    const { aff, opened, allocByCon } = devoAffinityState();
    if (!opened.has(cid)) { renderDevotion(); return flash("Affinity requirement not met"); }
    const parents = starParents(con, i);
    const alloc = allocByCon[cid] || new Set();
    if (parents.length && !parents.every((p) => alloc.has(p))) { renderDevotion(); return flash("Allocate the connected star first"); }
    state.devotion[key] = true;
    legalizeDevotion(); persist(); renderDevotion();
  }
  function devoZoom(d) {
    if (!state.devo) return;
    const scroll = document.querySelector("#overlay-root .devo-scroll");
    const stage = document.querySelector("#overlay-root .devo-stage");
    if (!scroll || !stage) return;
    const cx = (scroll.scrollLeft + scroll.clientWidth / 2) / (scroll.scrollWidth || 1);
    const cy = (scroll.scrollTop + scroll.clientHeight / 2) / (scroll.scrollHeight || 1);
    state.devo.z = clamp(state.devo.z + d, 0, ZOOMS.length - 1);
    stage.style.setProperty("--z", ZOOMS[state.devo.z]);
    requestAnimationFrame(() => {
      scroll.scrollLeft = cx * scroll.scrollWidth - scroll.clientWidth / 2;
      scroll.scrollTop = cy * scroll.scrollHeight - scroll.clientHeight / 2;
    });
  }
  // pan the galaxy; suppress the star click if the pointer actually dragged
  function enableStarPan(el) {
    if (!el) return;
    let down = false, sx = 0, sy = 0, l = 0, t = 0, moved = false;
    el.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      down = true; moved = false; sx = e.clientX; sy = e.clientY; l = el.scrollLeft; t = el.scrollTop;
    });
    el.addEventListener("pointermove", (e) => {
      if (!down) return;
      const dx = e.clientX - sx, dy = e.clientY - sy;
      if (Math.abs(dx) + Math.abs(dy) > 6) { moved = true; el.classList.add("grabbing"); }
      if (moved) { el.scrollLeft = l - dx; el.scrollTop = t - dy; }
    });
    const end = () => { down = false; el.classList.remove("grabbing"); };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
    el.addEventListener("click", (e) => { if (moved) { e.stopPropagation(); e.preventDefault(); } }, true);
  }

  // ══ DETAIL OVERLAY (item / trait / skill node) ════════════════════════════════
  function itemBodyHTML(it) {
    return `<div class="detail-sub muted">${esc(it.rarity)}${itemKind(it) ? " · " + esc(itemKind(it)) : ""}</div>${itemReqHTML(it)}
      ${traitBannersHTML(it)}${itemSkillsHTML(it)}${worksWithHTML(it)}<h3>Stats</h3>${itemStatsHTML(it)}${itemSetHTML(it)}`;
  }
  function openDetail(id) {
    const it = byId.get(id);
    if (!it) return;
    renderDetail(`<span class="${raritySlug(it.rarity)}">${esc(it.name)}</span>`, itemBodyHTML(it),
      state.ovl && slotPool(slotById.get(state.ovl.slotId)).includes(it) ? `<button data-action="equip-detail" data-id="${esc(it.id)}">Equip</button>` : "");
  }
  function openTraitDetail(id) {
    const t = traitById.get(id);
    if (!t) return;
    const users = equippedItems().filter((it) => (it.traits || []).includes(id));
    const usersHtml = users.length
      ? `<h3>Equipped pieces with this type</h3><ul class="trait-users">${users.map((u) => `<li class="${raritySlug(u.rarity)}" data-action="nav-item" data-id="${esc(u.id)}">${esc(u.name)}</li>`).join("")}</ul>`
      : `<p class="muted">No equipped pieces carry this type.</p>`;
    renderDetail(esc(t.name), `<div class="primary-traits">${traitBanner(t)}</div><p>${esc(t.blurb || "")}</p>${usersHtml}`);
  }
  // ── skill tooltip (game-accurate composition) ─────────────────────────────
  // hide raw internals that never appear on a tooltip
  const TIP_HIDE = new Set(["skillMaxLevel", "skillTier", "skillUltimateLevel", "skillChargeTime",
    "skillChargeDuration", "skillChargeTimeRanged", "excludeRacialDamage", "instantCast",
    "projectileLaunchNumber", "skillChargeLevel"]);
  // the game emits one fixed stat order; labels.json `cat` approximates it (mechanical → offense → …)
  const TIP_CAT = { skill: 0, offense: 1, dot: 2, resist: 3, cc: 4, conversion: 5, defense: 6, support: 7, misc: 8, auto: 9 };

  // the in-game format codes: {^n}/^n = break; any other ^X switches the text colour in place, no break (^o = the
  // orange accent note, ^h / ^w back to the body colour; letters from Engine.dll, HL-5); {%…} value tokens are
  // dropped (already substituted in our data), [ms]/[fs] → male form.
  function fmtDesc(raw) {
    if (!raw) return "";
    const s = String(raw)
      .replace(/\{%[^}]*\}/g, "")
      .replace(/\[ms\]([^\[]*)\[fs\][^~\]]*/g, "$1")
      .replace(/\{(\^[A-Za-z-])\}/g, "$1")
      .replace(/[{}]/g, "")
      .trim();
    let out = "", open = false;
    for (const part of s.split(/(\^[A-Za-z-])/)) {
      const m = /^\^([A-Za-z-])$/.exec(part);
      if (!m) { out += esc(part); continue; }
      const k = m[1].toLowerCase();
      if (k === "n") { out += "<br>"; continue; }
      if (open) { out += "</span>"; open = false; }
      if (k === "o") { out += '<span class="tip-note">'; open = true; }
      else if (k !== "h" && k !== "w" && k !== "-" && hlRGB[k.toUpperCase()]) { out += `<span style="color:${hlRGB[k.toUpperCase()]}">`; open = true; }
    }
    return open ? out + "</span>" : out;
  }
  // tidy a stat label: drop trailing "%"/"(%)", the internal " Min/Max" split, and a leading
  // "Offensive " on the auto-generated labels
  const tipName = (n) => n.replace(/\s*\(%\)$/, "").replace(/\s*%$/, "").replace(/^Offensive\s+/i, "").replace(/\s+(Min|Max)$/, "");
  const tipUnit = (conv) => conv === "percent" ? "%" : conv === "seconds" ? "s" : "";
  // one stat line, game style: "130% Weapon Damage", "24 Physical Damage", "+45% Physical Damage"
  function tipStat(sc, v) {
    const nm = tipName(sc.name);
    if (v == null) return esc(nm);
    const mod = /Modifier$/.test(sc.field) || /modifier/i.test(sc.name);
    const sign = v > 0 && mod ? "+" : "";
    return `<b>${sign}${v}${tipUnit(sc.conv)}</b> ${esc(nm)}`;
  }
  // One tooltip line (DAT-9, tools/tooltip_lines.mjs): tpl with {i|spec} over per-rank args, spec from the game's
  // format code: d integer, t number without a trailing .0, 0/1 fixed decimals, leading + signed. Shared by skill
  // cards, item cards and devotion stars. nextR adds the next-rank preview.
  function tipNum(v, spec) {
    const sign = spec[0] === "+" && v > 0 ? "+" : "", s = spec.replace("+", "");
    // the game drops a trailing zero from a fixed-decimal number: "{%.1f0}" prints 45 Energy Cost, 3.8 Meter Radius
    const txt = s === "d" ? String(Math.round(v)) : s === "t" ? String(Math.round(v * 10) / 10) : String(Number(v.toFixed(Number(s) || 0)));
    return sign + txt;
  }
  // "Bonus to All Pets" (tagPetBonusNameAllPets): what a skill or item gives every pet the player owns, its own block
  function petBonusHTML(lines, line = (l) => `<li>${tipLineHTML(l)}</li>`) {
    return lines && lines.length ? `<div class="tip-pet-head">Bonus to All Pets</div><ul class="tip-stats">${lines.map(line).join("")}</ul>` : "";
  }
  // a pet attribute equation from the game data ("((charLevel*21.3)^1.29)+35"): arithmetic over charLevel only
  function evalPetEq(eq, level) {
    if (!/^[\d.\s+\-*/()^a-zA-Z]+$/.test(eq) || /[a-zA-Z]/.test(eq.replace(/charLevel/g, ""))) return null;
    try { return Function("charLevel", `return (${eq.replace(/\^/g, "**")});`)(level); } catch { return null; }
  }
  // the game appends this to an Exclusive skill's description, in orange (text_en tagExclusiveSkill)
  const EXCLUSIVE_NOTE = " ^oExclusive Skill - Only one Exclusive Skill can be active at any one time.";
  // the equipped main-hand weapon's base damage range (its leading damage lines, before Armor Piercing), for the
  // game's "% Main Hand Damage (min - max)" (SkillWeaponDamageMainhandFormat); null with no weapon
  function mainHandRange() {
    const mh = byId.get(state.build.mainhand);
    if (!mh || !mh.lines) return null;
    let lo = 0, hi = 0;
    for (const l of mh.lines) {
      if (!/^offensive\w+Min$/.test(l.field) || /Slow|Modifier/.test(l.field)) break;
      const a = l.args.map((x) => x[0]);
      lo += a[0]; hi += a.length > 1 ? a[1] : a[0];
    }
    return hi ? [Math.round(lo), Math.round(hi)] : null;
  }
  function tipLineHTML(sc, r = 1, nextR = null) {
    if (sc.field === "weaponDamagePct" && / Weapon Damage$/.test(sc.tpl)) {
      const mr = mainHandRange();
      if (mr) sc = { ...sc, tpl: sc.tpl.replace(/ Weapon Damage$/, ` Main Hand Damage (${mr[0]} - ${mr[1]})`) };
    }
    const argAt = (a, rr) => a[Math.min(Math.max(rr, 1), a.length) - 1];
    const vals = (rr) => sc.args.map((a) => argAt(a, rr));
    const render = (rr, bold) => esc(sc.tpl).replace(/\{(\d)\|([^}]*)\}/g, (m, i, spec) => {
      const v = tipNum(vals(rr)[i], spec);
      return bold ? `<b>${v}</b>` : v;
    }).replace(/(^|[^\d.])(1(?:\.0)?)(<\/b>)? Seconds/g, "$1$2$3 Second")   // the game says "1 Second"
      // a range whose ends meet at this rank prints as one number (the game picks the range form only when max > min)
      .replace(/(<b>)?(?<![\d.])(-?[\d.]+)(<\/b>)?( ?- ?)(<b>)?\2(<\/b>)?(?![\d.])/g, "$1$2$3");
    const specs = [...sc.tpl.matchAll(/\{(\d)\|([^}]*)\}/g)].reduce((o, m) => ((o[m[1]] = m[2]), o), {});
    const pv = (rr) => vals(rr).slice(0, sc.nx || 1).map((v, i) => tipNum(v, specs[i] || "t")).join("-");
    const more = nextR != null && pv(nextR) !== pv(r) ? ` <span class="tip-next">→ ${esc(pv(nextR))}</span>` : "";
    // HL-4: a highlighted stat in its colour pair (the game prints a nameOnly line's number uncoloured)
    const hl = FEATURES.highlights && hlStyle(sc.field);
    return hl ? `<span class="hl${hl.nameOnly ? " hl-name" : ""}" style="${hl.css}">${render(r, true)}</span>${more}` : render(r, true) + more;
  }
  // prerequisite (build-data `requires`; the game's skillDependancy lists add requiresAny / requiresAll)
  function skillReqMet(n, skills = state.skills) {
    if (n.requiresAll) return n.requiresAll.every((p) => skills[p] > 0);
    if (n.requiresAny) return n.requiresAny.some((p) => skills[p] > 0);
    return !n.requires || skills[n.requires] > 0;
  }
  function reqText(n) {
    const nm = (p) => nodeByPath.get(p)?.node?.name || "?";
    if (n.requiresAll) return n.requiresAll.map(nm).join(" and ");
    if (n.requiresAny) return "one of " + n.requiresAny.map(nm).join(", ");
    return n.requires ? nm(n.requires) : "";
  }
  function buildTooltipHTML(node, cid, rank, view = false) {
    const cname = ST.classes[cid]?.name || "";
    const tierReq = TIER_LEVELS[node.tier - 1] || 1;
    const type = node.kind || (node.circular ? "Modifier" : "Skill");
    const baseName = node.requires ? reqText(node) : null;
    const valAt = (sc, r) => sc.scalar ? sc.values[0] : sc.values[Math.min(Math.max(r, 1), sc.values.length) - 1];
    // node.lines (DAT-9): the game's tooltip lines, tpl with {i} / {i:1} placeholders over per-rank args; a line
    // without tpl is a generic labelled stat (labels.json fallback)
    // node.lines are already the game's lines in the game's order; the old raw list keeps its hide-list and sort
    const stats = node.lines ? node.lines : (node.scaling || []).filter((sc) => !TIP_HIDE.has(sc.field) && sc.conv !== "flag")
      .sort((a, b) => (TIP_CAT[a.cat] ?? 8) - (TIP_CAT[b.cat] ?? 8));
    const er = effRank(node, rank), gb = er - rank;
    const why = view ? "" : addBlock(node, cid, rank);
    const line = (sc) => {
      const r = Math.max(er, 1), last = rank > 0 && rank < node.maxLevel && er < (node.ultimateLevel || node.maxLevel) && !sc.scalar;
      if (sc.tpl) return `<li>${tipLineHTML(sc, r, last ? r + 1 : null)}</li>`;
      const cur = valAt(sc, r);
      const nxt = last ? valAt(sc, r + 1) : null;
      return `<li>${tipStat(sc, cur)}${nxt != null && nxt !== cur ? ` <span class="tip-next">→ ${esc(String(nxt) + tipUnit(sc.conv))}</span>` : ""}</li>`;
    };
    // a summon (build-data petBlock): "<Pet> Attributes:" takes its time to live, "<Pet> Abilities:" lists each named
    // ability at the level the pet has at this rank (the game's SkillPetDescriptionHeading / tagSkillPetAbilities)
    const pet = node.pet, pr = Math.max(er, 1), at = (a) => a[Math.min(pr, a.length) - 1];
    const petName = pet ? at(pet.names) || "" : "";
    const isPetAttr = (s) => !!pet && s.field === "spawnObjectsTimeToLive";
    const showNext = rank > 0 && rank < node.maxLevel && er < (node.ultimateLevel || node.maxLevel);
    // the pet's Health / Energy from its own equations at the player's level (build-data petBlock eq)
    // shown for a level-scaled, permanent pet only (in game: Hellhound yes; Thermite Mine, totems, runes with fixed stats
    // and timed Blade Spirit / Guardian of Empyrion no)
    const petEq0 = pet && pet.eq ? at(pet.eq) : null;
    const petEq = petEq0 && !stats.some(isPetAttr) && /charLevel/.test(`${petEq0.life} ${petEq0.mana}`) ? petEq0 : null;
    const petStat = (e, nm) => { const v = e && evalPetEq(e, state.level); return v ? `<li><b>${Math.round(v)}</b> ${nm}</li>` : ""; };
    const petAttr = stats.filter(isPetAttr).map(line).join("") + (petEq ? petStat(petEq.life, "Health") + petStat(petEq.mana, "Energy") : "");
    const petHTML = !pet ? "" : `${petAttr ? `<div class="tip-pet-head">${esc(petName)} Attributes:</div>
      <ul class="tip-stats tip-mech">${petAttr}</ul>` : ""}
      ${pet.abilities.some((a) => at(a.lv)) ? `<div class="tip-pet-head">${esc(petName)} Abilities:</div>` : ""}
      ${pet.abilities.map((a) => {
        const lv = at(a.lv), nl = showNext ? a.lv[Math.min(pr + 1, a.lv.length) - 1] : null;
        return lv ? `<div class="tip-pet-abil">${esc(a.name)}</div><ul class="tip-stats tip-pet-lines">${a.lines.map((sc) =>
          `<li>${tipLineHTML(sc, lv, nl && nl !== lv && !sc.scalar ? nl : null)}</li>`).join("")}</ul>` : "";
      }).join("")}`;
    const mech = stats.filter((s) => s.cat === "skill" && !isPetAttr(s)), eff = stats.filter((s) => s.cat !== "skill");
    return `<div class="tip-head">${esc(node.name || "")}</div>
      <div class="tip-sub">${esc(cname)} · ${esc(type)} · Requires Mastery ${tierReq}${baseName ? ` · ${/Modifier|Transmuter/.test(type) ? "Modifies" : "Requires"} ${esc(baseName)}` : ""}</div>
      ${weaponNeedText(node) && !skillQualifies(node) ? `<div class="tip-sub tip-warn">Needs ${esc(weaponNeedText(node))} (not equipped: inactive)</div>` : ""}
      ${view ? `<div class="tip-rank"><span>Rank <b>${view === "build" ? er : rank}</b> / ${node.maxLevel} <span class="muted">${view !== "build" ? "(top rank, as in the guide)"
        : rank ? `(your build${gb ? `: ${rank} + ${gb} from gear` : ""})` : "(no points in your build)"}</span></span></div>` : `<div class="tip-rank"><button class="tip-step" data-tip="-1" aria-label="Remove a rank" ${rank <= 0 ? "disabled" : ""}>−</button>
        <span>Rank <b>${er}</b> / ${node.maxLevel}${gb ? ` <span class="tip-gear">(${rank} + ${gb} from gear)</span>` : node.ultimateLevel > node.maxLevel ? ` <span class="muted">(${node.ultimateLevel} w/ +skills)</span>` : ""}</span>
        <button class="tip-step" data-tip="1" aria-label="Add a rank" ${why ? "disabled" : ""}>+</button></div>
      ${why && why !== "max" ? `<div class="tip-sub tip-warn">${esc(why)}</div>` : ""}`}
            ${node.desc || node.exclusive ? `<p class="tip-desc">${fmtDesc((node.desc || "") + (node.exclusive ? EXCLUSIVE_NOTE : ""))}</p>` : ""}
      ${mech.length ? `<ul class="tip-stats tip-mech">${mech.map(line).join("")}</ul>` : ""}
      ${eff.length ? `<ul class="tip-stats">${eff.map(line).join("")}</ul>` : ""}
      ${petHTML}
      ${petBonusHTML(node.petBonus, line)}
      ${view ? "" : synergyHTML(node, cid)}`;
  }
  // DAT-3: this skill's links to the partner mastery on the focused channels, in plain words, partners grouped per line
  function synergyHTML(node, cid) {
    const e = currentEdge(), sel = selectedEdgeTypes(), partner = state.masteries.find((m) => m !== cid);
    if (!e || !sel || !partner) return "";
    const LK = ST.links, groups = new Map();
    const said = (ch, out) => {
      const res = ch.name.replace(/^Reduced /, "");
      if (ch.cat === "Resistance Reduction") return out ? `Lowers enemy ${res} for` : `Enemy ${res} lowered by`;
      if (ch.name === "Weapon Attack") return out ? "Carries the flat damage of" : "Its flat damage rides on";
      if (ch.name === "Pet") return out ? "Its pets get the bonuses of" : "Boosts the pets of";
      const t = ch.name === "Damage" ? "damage" : `${ch.name} damage`;
      return out ? `Its ${t} is raised by` : `Raises the ${t} of`;
    };
    for (const l of e.links) {
      const ch = LK.ch[l[2]];
      if (!sel.has(ch.name)) continue;
      const out = LK.nodes[l[0]] === node.skill;
      if (!out && LK.nodes[l[1]] !== node.skill) continue;
      const other = nodeByPath.get(LK.nodes[out ? l[1] : l[0]]);
      const k = said(ch, out), rr = ch.cat === "Resistance Reduction";
      if (!groups.has(k)) groups.set(k, { amp: rr ? out : !out, ns: new Set() });   // colour as on the tree
      groups.get(k).ns.add(other ? other.node.name : "?");
    }
    if (!groups.size) return "";
    const rows = [...groups].map(([k, g]) => {
      const list = [...g.ns].sort(), more = list.length > 6 ? ` and ${list.length - 6} more` : "";
      return `<li><span class="tip-syn-${g.amp ? "amp" : "deal"}">${esc(k)}</span> ${esc(list.slice(0, 6).join(", "))}${more}</li>`;
    });
    const pName = ST.classes[partner]?.name || "";
    return `<div class="tip-syn"><div class="tip-syn-head">⚡ With ${esc(pName)}${e.combo ? ` — ${esc(e.combo)}` : ""}</div>
      <ul class="tip-syn-list">${rows.join("")}</ul></div>`;
  }

  // floating tooltip — on hover (desktop) and tap (mobile). Positioned BESIDE the node
  // (right → left → below) so it never covers the button; it's interactive (pointer-events
  // auto) so its own overflow can be scrolled. Dismissed by leaving the node/tooltip
  // (desktop) or tapping off any node (mobile).
  let tipEl = null, tipPath = null, tipHideT = null;
  const clearHide = () => clearTimeout(tipHideT);
  const scheduleHide = () => { clearHide(); tipHideT = setTimeout(hideTip, 160); };
  function ensureTip() {
    if (!tipEl) {
      tipEl = document.createElement("div"); tipEl.className = "st-tooltip";
      tipEl.addEventListener("mouseenter", clearHide);   // hovering the tooltip keeps it open (to scroll)
      tipEl.addEventListener("mouseleave", scheduleHide);
      tipEl.addEventListener("click", (e) => { const b = e.target.closest("[data-tip]"); if (b && tipPath) allocSkill(tipPath, Number(b.dataset.tip));
        if (e.target.closest(".tip-back") && tipStack.length) { tipEl.innerHTML = tipStack.pop(); tipEl.scrollTop = 0; } });
      document.body.appendChild(tipEl);
    }
    return tipEl;
  }
  function showTip(nodeEl) {
    const path = nodeEl.dataset.skill; const info = path && nodeByPath.get(path);
    if (!info) return;
    tipPath = path; clearHide();
    const el = ensureTip();
    el.innerHTML = buildTooltipHTML(info.node, info.cid, state.skills[path] || 0); el.classList.remove("ref-card");
    placeTip(el, nodeEl.getBoundingClientRect());
  }
  // show the tooltip beside the anchor rect, or above/below it when neither side fits (phones)
  function placeTip(el, r) {
    el.style.display = "block"; el.scrollTop = 0; el.style.maxHeight = "";
    const gap = 12;
    let tw = el.offsetWidth, x = r.right + gap, y = r.top - 4, beside = true;
    if (x + tw > innerWidth - 8) {                    // no room on the right
      const lx = r.left - tw - gap;
      if (lx >= 8) x = lx;                            // fits on the left
      else beside = false;                            // neither side fits (typical on phones)
    }
    if (beside) {
      x = Math.max(8, Math.min(x, innerWidth - tw - 8));
      y = Math.max(8, Math.min(y, innerHeight - el.offsetHeight - 8));
    } else {
      // put it in the taller gap (above or below the node) and CAP its height to that gap so it
      // can never clamp back over the icon
      const below = innerHeight - r.bottom - gap - 8, above = r.top - gap - 8;
      x = Math.max(8, Math.min(r.left, innerWidth - tw - 8));
      if (below >= above) { el.style.maxHeight = below + "px"; y = r.bottom + gap; }
      else { el.style.maxHeight = above + "px"; y = r.top - gap - Math.min(el.offsetHeight, above); }
    }
    el.style.left = x + "px"; el.style.top = y + "px";
  }
  function hideTip() { clearHide(); tipPath = null; if (tipEl) tipEl.style.display = "none"; }
  // after the tree re-renders (a point was allocated) keep the open tooltip in sync
  function refreshTip() {
    if (!tipPath || !tipEl || tipEl.style.display === "none") return;
    const nd = document.querySelector(`#overlay-root .st-node[data-skill="${tipPath}"]`);
    const st = tipEl.scrollTop;
    if (nd) { showTip(nd); tipEl.scrollTop = st; } else hideTip();
  }
  const hoverCapable = () => window.matchMedia("(hover: hover)").matches;
  document.addEventListener("mouseover", (e) => { const nd = e.target.closest?.(".st-node"); if (nd && nd.dataset.skill) showTip(nd); });
  document.addEventListener("mouseout", (e) => { if (!hoverCapable()) return; const nd = e.target.closest?.(".st-node"); if (nd && !nd.contains(e.relatedTarget)) scheduleHide(); });
  // tapping/clicking off any node (and not on the tooltip itself) drops the tooltip
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest?.(".st-node") && !e.target.closest?.(".st-tooltip")) hideTip(); });
  // hide when the TREE is panned, but not when scrolling inside the tooltip
  document.addEventListener("scroll", (e) => {
    const t = e.target, r = t._restored;
    if (r && t.scrollLeft === r.x && t.scrollTop === r.y) return;    // re-render restoring its scroll, not a pan
    if (!t.closest?.(".st-tooltip")) hideTip();
  }, true);
  // synergy-edge dropdown
  document.addEventListener("change", (e) => { const s = e.target.closest?.('[data-role="edge"]'); if (s) { state.edge = s.value; renderSkillTree(); } });

  function renderDetail(title, bodyHtml, footerHtml = "") {
    const root = document.getElementById("detail-overlay-root");
    const wasOpen = !root.classList.contains("hidden");
    root.innerHTML = `
      <div class="overlay-panel" role="dialog" aria-modal="true">
        <div class="overlay-header"><h2>${title}</h2><button class="overlay-close" data-action="close-detail" aria-label="Close">&times;</button></div>
        <div class="overlay-body"><div class="ovl-center"><div class="ovl-center-scroll detail-main">${bodyHtml}</div></div></div>
        <div class="overlay-footer">${footerHtml}<button class="ghost" data-action="close-detail">Close</button></div>
      </div>`;
    root.classList.remove("hidden"); root.setAttribute("aria-hidden", "false");
    if (!wasOpen) openLayer("det");
  }
  function hideDetail() {
    const root = document.getElementById("detail-overlay-root");
    root.classList.add("hidden"); root.setAttribute("aria-hidden", "true"); root.innerHTML = "";
  }

  // ══ COMBO GUIDE (DAT-4) ═══════════════════════════════════════════════════════
  // One dossier per mastery pair (where the two trees overlap as a build) and one per single mastery (DAT-6: the
  // same sections over one tree, b = null). Data and wording come from tools/combo_dossiers.py (same source as
  // docs/dossiers/*.md); this only lays it out for a phone.
  function dossierFor() {
    if (state.masteries.length === 1) return (DOSS.single || {})[state.masteries[0]] || null;
    if (state.masteries.length !== 2) return null;
    return DOSS.combos[state.masteries.slice().sort().join("")] || null;
  }
  // magnitude bar (A-magnitude-bars): v as a share of the largest value of the same field among shown entries
  function magBarHTML(v, max) {
    const pct = max > 0 ? Math.round((v / max) * 100) : 0;
    return `<span class="mag"><i style="width:${pct}%"></i></span>`;
  }
  // Guide references (DAT-8): every skill, devotion and item a guide names opens a read-only card on tap. Names
  // resolve to the guide's own masteries first (a name can repeat across trees), then any tree, a constellation,
  // an item; an unresolved name stays plain text.
  let refMaps = null, guideIds = [], curGuide = null;
  function refFind(name) {
    if (!refMaps) {
      refMaps = { skill: new Map(), devo: new Map(), item: new Map() };
      for (const [, info] of nodeByPath) if (info.node.name && !info.node.masteryBar)
        (refMaps.skill.get(info.node.name) || refMaps.skill.set(info.node.name, []).get(info.node.name)).push(info);
      for (const c of DV.constellations || []) if (!refMaps.devo.has(c.name)) refMaps.devo.set(c.name, c);
      for (const it of [...(DATA.items || []), ...(DATA.refItems || []), ...(DATA.components || []), ...(DATA.augments || [])])
        if (!refMaps.item.has(it.name)) refMaps.item.set(it.name, it);   // refItems: guide-only cards; components / augments (CRAFT-2)
    }
    const sk = refMaps.skill.get(name);
    if (sk) return { kind: "skill", info: sk.find((i) => guideIds.includes(i.cid)) || sk[0] };
    if (refMaps.devo.has(name)) return { kind: "devo", con: refMaps.devo.get(name) };
    if (refMaps.item.has(name)) return { kind: "item", it: refMaps.item.get(name) };
    return null;
  }
  function refCardHTML(ref) {
    if (ref.kind === "skill") return buildTooltipHTML(ref.info.node, ref.info.cid, ref.info.node.maxLevel, true);
    if (ref.kind === "devo") return devoConHTML(ref.con, devoAffinityState().aff, true);
    return `<div class="tip-head ${raritySlug(ref.it.rarity)}">${esc(ref.it.name)}</div>${itemBodyHTML(ref.it)}`;
  }
  document.addEventListener("click", (e) => {
    const el = e.target.closest?.("#detail-overlay-root [data-ref]");
    const ref = el && refFind(el.dataset.ref);
    if (!ref) return;
    tipPath = null;                                  // read-only: the rank buttons are not drawn, nothing to allocate
    const tip = ensureTip();
    tip.innerHTML = refCardHTML(ref); tip.classList.add("ref-card");
    placeTip(tip, el.getBoundingClientRect());
  });
  // UX-24: "Grants" and "+N to" links open their card wherever a card or list shows them (picker, item cards, guides,
  // inside an open card); a card opened from inside a card gets a Back to the one before
  let tipStack = [];
  document.addEventListener("click", (e) => {
    const el = e.target.closest?.("[data-gskill], [data-gnode]"); if (!el) return;
    let html = "";
    if (el.dataset.gskill) html = grantCardHTML(el.dataset.gskill, Number(el.dataset.glv) || 1, el.dataset.gtrig || "");
    else { const info = nodeByPath.get(el.dataset.gnode); if (info) html = buildTooltipHTML(info.node, info.cid, state.skills[info.node.skill] || 0, "build"); }
    if (!html) return;
    const tip = ensureTip(), inside = tip.contains(el) && tip.style.display !== "none";
    tipStack = inside ? [...tipStack, tip.innerHTML] : [];
    tipPath = null;
    tip.innerHTML = (tipStack.length ? `<button class="ghost tip-back">Back</button>` : "") + html; tip.classList.add("ref-card");
    if (inside) tip.scrollTop = 0; else placeTip(tip, el.getBoundingClientRect());
  });
  // shared by the class guide and the route guides (DAT-13): tappable names and the generator's **bold** prose
  function guideKit(D) {
    guideIds = D.b ? [D.a, D.b] : [D.a];
    // a name the reader can tap for its card (plain text when the game data has no card for it)
    const ref = (n, cls = "dz-ref") => refFind(n) ? `<span class="${cls}" data-ref="${esc(n)}">${esc(n)}</span>` : `<span class="${cls === "dz-ref" ? "" : cls}">${esc(n)}</span>`;
    // prose from the generator: escaped, then **x** -> bold
    const prose = (t) => String(t).split(/\*\*(.+?)\*\*/).map((s, i) => (i % 2
      ? (refFind(s) ? `<b class="dz-ref" data-ref="${esc(s)}">${esc(s)}</b>` : `<b>${esc(s)}</b>`) : esc(s))).join("");
    const row = (head, sub) => `<li>${head}${sub ? `<div class="dz-sub">${sub}</div>` : ""}</li>`;
    return { T: (c) => esc(c === D.a ? D.A : D.B), ref, sk: (n) => ref(n, "dz-skill"), prose, row };
  }
  // Single-mastery page (DAT-49, DAT-50; docs/SINGLE_PAGE_SPEC.md): facts sections from tools/single_page.py over
  // the unit packets, prose from docs/single/<mastery>.prose.json; replaces the DAT-22 reference where it exists
  function singleHTML(D, S) {
    const { sk, prose, row } = guideKit(D);
    const tname = (c) => esc(c === S.a ? S.A : (ST.classes[c]?.name || c));
    const none = `<span class="muted">none</span>`;
    const names = (xs) => (xs.length ? xs.map((n) => sk(n)).join(", ") : none);
    const pending = `<p class="muted">Prose pending.</p>`;
    const out = [];
    out.push(`<details class="dz-how"><summary>How to read this</summary>
      <p>A <b>lane</b> is one damage type with its damage over time. <b>Weapon</b> skills carry weapon damage, so the
      weapon's and gear's flat damage reaches them. <b>Primary skills</b> are the attack you press most: main attacks,
      skills a transmuter turns into one, default attack substitutes, and weapon pool skills that fire from the default
      attack or a substitute. <b>Active cooldowns</b> take a button on a cooldown, summons included. <b>Passive
      effects</b> take no button in combat: passives, toggles, procs and pets that stay until killed. A skill that a
      transmuter turns from one into the other is listed in both, tagged "with" it.</p>
      <p>A <b>combo brief</b> takes this mastery as the primary: it scores each of its primaries by the partner's skills
      that deal, boost or lower resistance for two or more of its lanes. An effect a supporting node gives is shown
      "with" that node: it counts only while the node is taken. <b>Gear focus</b> counts the skills of the pair dealing each of the
      primary's lanes: the lanes where one gear bonus serves the most skills.</p></details>`);
    if (S.prose.stale) out.push(`<p class="dz-note">The prose was written against older facts; it is due a recheck.</p>`);
    // 1 lane presence
    const P = S.presence;
    out.push(`<h3>Lane presence</h3>`);
    // a facts row only when it has entries (user 2026-12-29: no "none" rows)
    const dd = (head, body) => (body ? `<dt>${head}</dt><dd>${body}</dd>` : "");
    // a skill with the supporting nodes that give the effect (it reaches the skill only while the node is taken)
    const withOn = (xs) => xs.map((x) => sk(x.n) + (x.on.length ? ` <span class="dz-note">with ${x.on.map(esc).join(", ")}</span>` : "")).join(", ");
    out.push(`<div class="dz-card"><div class="dz-card-h">Weapons</div><dl class="dz-dl">${dd("Weapon damage", P.weapon.skills.length && names(P.weapon.skills))}
      ${P.weapon.needs.map((x) => `<dt>Needs ${esc(x.label)}</dt><dd>${x.skills.map((n) => {
        const m = /^(.*) \((.*)\)$/.exec(n); return m ? `${sk(m[1])} <span class="dz-note">${esc(m[2])}</span>` : sk(n);
      }).join(", ")}</dd>`).join("")}</dl></div>`);
    for (const r of P.lanes) out.push(`<div class="dz-card"><div class="dz-card-h">${esc(r.lane)}</div><dl class="dz-dl">
      ${dd("Deals", r.deals.map((x) => sk(x.n) + (x.on.length ? ` <span class="dz-note">with ${x.on.map(esc).join(", ")}</span>` : "")
        + (x.pet ? ` <span class="dz-tag">pet</span>` : "")).join(", "))}
      ${dd("Boosts", r.boosts.map((x) => sk(x.n) + (x.on.length ? ` <span class="dz-note">with ${x.on.map(esc).join(", ")}</span>` : "")).join(", "))}
      ${dd("Lowers resistance", r.rr.length && withOn(r.rr))}</dl></div>`);
    if (P.all.boosts.length || P.all.rr.length) out.push(`<div class="dz-card"><div class="dz-card-h">All damage</div><dl class="dz-dl">
      ${dd("Boosts", P.all.boosts.length && withOn(P.all.boosts))}${dd("Lowers resistance", P.all.rr.length && withOn(P.all.rr))}</dl></div>`);
    if (P.other.length) out.push(`<div class="dz-card"><div class="dz-card-h">Other</div><dl class="dz-dl">${P.other.map((o) =>
      `<dt>${esc(o.k)}</dt><dd>${o.deals.map((x) => sk(x.n) + (x.lanes ? ` <span class="dz-tag">${esc(x.lanes)}</span>` : "")).join(", ") || none}${
        o.boosts.length ? `<div class="dz-sub">boosted by ${withOn(o.boosts)}</div>` : ""}</dd>`).join("")}</dl></div>`);
    // 2 overview
    const O = S.overview || {};
    out.push(`<h3>Overview</h3>`);
    for (const [k, head] of [["primaries", "Primary skill options"], ["packages", "Supported packages"], ["lends", "Lanes it can lend"]])
      out.push(`<div class="dz-card"><div class="dz-card-h">${head}</div>${O[k] ? `<p class="dz-lead">${prose(O[k])}</p>` : pending}</div>`);
    // 3 skill categories
    out.push(`<h3>Skill categories</h3>`);
    for (const c of S.categories) {
      out.push(`<h4>${esc(c.label)}</h4>`);
      for (const g of c.groups) out.push(`<div class="dz-card"><div class="dz-card-h">${esc(g.label)}</div><ul class="dz-rows">${g.items.map((x) =>
        row(`${sk(x.n)}${x.via.length ? ` <span class="dz-note">with ${x.via.map(esc).join(", ")}</span>` : ""}${x.cd ? ` <span class="dz-tag">${x.cd}s${x.lasts ? ` · lasts ${x.lasts}s` : ""}</span>` : x.lasts ? ` <span class="dz-tag">lasts ${x.lasts}s</span>` : ""}${
          x.exclusive ? ` <span class="dz-excl">Exclusive</span>` : ""}`,
          // one line per lane change: the base, then "with <node>: ..." for what a node or transmuter adds
          [...x.lines.map((l) => (l.w.length ? `<span class="muted">with ${l.w.map(esc).join(", ")}:</span> ` : "") + esc(l.lanes)),
            [x.boosts.length && `boosts ${esc(x.boosts.join(", "))}`,
            ...x.boostsWith.map((g) => `<span class="muted">with ${g.w.map(esc).join(", ")}:</span> boosts ${esc(g.lanes.join(", "))}`),
            x.rr.length && `lowers ${esc(x.rr.join(", "))} resistance`, x.rrAll && "lowers every resistance",
            ...(x.rrWith || []).map((g) => `<span class="muted">with ${g.w.map(esc).join(", ")}:</span> lowers ${esc(g.lanes.join(", "))} resistance`),
            x.needs.length && `needs ${esc(x.needs.join(", "))}`,
            x.note && esc(x.note)].filter(Boolean).join(" · ")].filter(Boolean).join("<br>"))).join("")}</ul></div>`);
    }
    // 4 combo briefs
    out.push(`<h3>Mastery combo briefs</h3>`);
    for (const cb of S.combos) {
      out.push(`<div class="dz-card"><div class="dz-card-h">${esc(cb.name)} <span class="dz-tag">with ${esc(cb.B)}</span></div>
        ${cb.prose ? `<p class="dz-lead">${prose(cb.prose)}</p>` : pending}
        ${cb.compete.map((n) => `<p class="dz-sub">${esc(n)}</p>`).join("")}
        ${cb.every.length ? `<p class="dz-sub"><b>Backs every ${esc(S.A)} option:</b> ${cb.every.map((x) =>
          `${sk(x.n)} <span class="dz-tag">${tname(x.t)}</span> <span class="muted">${esc(x.how)}</span>`).join(", ")}</p>` : ""}
        ${cb.rows.length ? `<ul class="dz-rows">${cb.rows.map((r) => row(
          `${sk(r.n)}${r.via ? ` <span class="muted">+ ${sk(r.via)}</span>` : ""} <span class="dz-tag">${tname(r.t)}</span><div class="dz-sub">${esc(r.lanes)}</div>`,
          `${r.backers.map((x) => `${sk(x.n)} <span class="muted">${esc(x.how)}</span>`).join("<br>")}${r.more ? `<br><span class="muted">+${r.more} more</span>` : ""}
           <div class="dz-sub"><b>Gear focus:</b> ${esc(r.focus.join(", "))}</div>`)).join("")}</ul>`
          : `<p class="dz-sub">No ${esc(S.A)} primary is backed on two or more lanes by ${esc(cb.B)}.</p>`}
        <div class="dz-actions"><button data-action="pair-guide" data-b="${esc(cb.b)}">Read the ${esc(cb.name)} guide</button></div></div>`);
    }
    for (const h of S.placeholders) out.push(`<h3>${esc(h)}</h3><p class="muted">To be designed.</p>`);
    return `<div class="dossier">${out.join("")}</div>`;
  }
  function dossierHTML(D) {
    if (!D.b && SINGLES[D.a]) return singleHTML(D, SINGLES[D.a]);
    const { T, ref, sk, prose, row } = guideKit(D);
    const single = !D.b, ids = single ? [D.a] : [D.a, D.b];
    const refs = (xs) => xs.map((n) => ref(n)).join(", ");
    const none = `<span class="muted">none</span>`;
    const list = (xs) => (xs.length ? xs.map(sk).join(", ") : none);
    const secs = (v) => (v ? `${v}s` : "none");
    const fam = (e) => `${sk(e.n)}${e.mods.length ? ` <span class="muted">+ ${refs(e.mods)}</span>` : ""}`
      + ` <span class="dz-tag">${T(e.t)}${e.cd ? ` · ${secs(e.cd)}` : ""}${e.lasts ? ` · lasts ${e.lasts}s` : ""}</span>`
      + ((on) => on.length ? ` <span class="dz-note">only with ${on.map(esc).join(" and ")}</span>` : "")([e.only, e.cdOnly].filter(Boolean))
      + ((off) => off.length ? ` <span class="dz-note">not with ${off.map(esc).join(" or ")}</span>` : "")([...(e.without || []), ...(e.cdWithout || [])]);
    // a 100% conversion on a child (Tainted Flame) takes the skill out of the lane it converts away from: "not with"
    const dealt = (x) => sk(x.n) + (x.with && x.with.length ? ` <span class="dz-note">with ${refs(x.with)}</span>` : "")
      + (x.without ? ` <span class="dz-note">not with ${x.without.map((n) => ref(n)).join(" or ")}</span>` : "");
    const lead = (k) => (D.lead && D.lead[k] ? `<p class="dz-lead">${prose(D.lead[k])}</p>` : "");
    const out = [];
    out.push(`<details class="dz-how"><summary>How to read this</summary>
      <p>A <b>lane</b> is one damage type: its hit and its damage over time together. <b>Deals</b> lists skills, with
      their modifiers, that put out that type; <b>boosts</b> are always-on or buff skills that raise it for everything;
      <b>RR</b> skills lower the enemy's resistance to it. The <b>bars</b> weigh ${single ? "the tree's" : "each tree's"} stake in a lane (a skill
      that deals it counts 1, a boost counts half)${single ? "" : "; a lopsided pair means one tree carries the lane"}.</p>
      <p>The <b>hotbar</b> is the few buttons you press: one main attack plus some cooldowns. Modifiers ride on their
      base skill and cost no slot. A main attack has a cooldown of 2s or less and leaves nothing behind; a skill that leaves a trap, pool or field counts as a cooldown, and a modifier that changes the cooldown gets its own line. <b>Always-on</b> skills need no button: passives, toggled auras, procs and weapon
      pool skills (<b>WPS</b>, which fire on your default attack). Values are at each skill's top manual rank.</p>
      <p>Tap any skill, devotion or item name to check its card (values at the top rank, as used here).</p>
      <p>Only one <b>Exclusive</b> skill can be active at any one time (the game's rule). How two reductions of the
      same resistance stack is not yet traced in the game code.</p></details>`);
    // in short
    const short = [], E = single ? null : edgeFor(ids);
    if (single) {
      if (D.strong.length) short.push(`<li><b>Main lanes:</b> ${D.strong.map(esc).join(", ")}</li>`);
      if (D.thin.length) short.push(`<li><b>Minor lanes:</b> ${D.thin.map(esc).join(", ")}</li>`);
    } else if (E) short.push(`<li><b>Joined by:</b> ${E.shared.slice(0, 6).map((d) => esc(d.type)).join(", ")}</li>`);
    else short.push(`<li><b>Not linked:</b> no skill of one tree feeds a skill of the other</li>`);
    for (const c of ids) if (D.solo[c].length) short.push(`<li><b>${T(c)} alone:</b> ${D.solo[c].map(esc).join(", ")}</li>`);
    if (D.exclusive.length) short.push(`<li><b>Exclusive, pick one:</b> ${D.exclusive.map((x) => `${sk(x.n)} <span class="dz-tag">${T(x.t)}</span>`).join(", ")}</li>`);
    if (D.pets) short.push(`<li><b>Pets:</b> ${single ? "yes" : D.pets === "both" ? "both trees" : `${T(D.pets)} only`}</li>`);
    out.push(`<ul class="dz-short">${short.join("")}</ul>`);
    // strategy (DAT-5): authored theorycraft from tools/dossier_notes.json
    const tc = D.tc;
    if (tc) {
      out.push(`<h3>${single ? "Overview" : "Strategy"}</h3>${(tc.overview || []).map((p) => `<p class="dz-lead">${prose(p)}</p>`).join("")}`);
      // DAT-11: each route's points (mastery levels + skill points vs the level-100 budget) and what to boost
      (tc.routes || []).forEach((r, i) => out.push(`<div class="dz-card"><div class="dz-card-h">${esc(r.name)} <span class="dz-tag">${esc(r.lane)}</span></div>
        <div class="dz-sub">${r.core.map(sk).join(", ")}</div><p class="dz-lead">${prose(r.text)}</p>
        ${D.plans && D.plans[i] ? `<p class="dz-sub">${esc(D.plans[i].text)}</p><div class="dz-actions">${D.plans[i].guide
          ? `<button data-action="route-guide" data-i="${i}">Open build guide</button>` : ""}<button data-action="route-preview" data-i="${i}">Preview build</button></div>` : ""}</div>`));
      if ((tc.watch || []).length) out.push(`<div class="dz-card"><div class="dz-card-h">Watch out for</div><ul class="dz-watch">${tc.watch.map((x) => `<li>${prose(x)}</li>`).join("")}</ul></div>`);
    }
    // DAT-4 on the DAT-3 links (user 2026-12-19): a pair guide shows how the trees connect, one card per channel, each
    // line a skill of one tree feeding skills of the other; a single mastery keeps its own lane table
    if (E) {
      out.push(`<h3>How the trees connect</h3>`);
      const LK = ST.links, nd = (i) => nodeByPath.get(LK.nodes[i]);
      for (const d of E.shared) {
        const by = new Map();
        for (const l of E.links) if (l[2] === d.c) (by.get(l[0]) || by.set(l[0], new Set()).get(l[0])).add(l[1]);
        out.push(`<div class="dz-card"><div class="dz-card-h">${esc(d.type)}</div><dl class="dz-dl">${[...by].map(([f, tos]) => {
          const a = nd(f);
          return `<dt>${sk(a.node.name)} <span class="dz-tag">${T(a.cid)}</span></dt><dd>${[...tos].map((t) => sk(nd(t).node.name)).join(", ")}</dd>`;
        }).join("")}</dl></div>`);
      }
    }
    // lanes
    if (single && D.lanes.length) {
      const max = ids.map((_, i) => Math.max(...D.lanes.map((r) => r.w[i])));
      out.push(`<h3>${single ? "Damage lanes" : "Shared damage lanes"}</h3>${lead("lanes")}`);
      for (const r of D.lanes) out.push(`<div class="dz-card"><div class="dz-card-h">${esc(r.lane)}</div>
        <div class="dz-w">${ids.map((c, i) => `<span>${T(c)}</span>${magBarHTML(r.w[i], max[i])}`).join("")}</div>
        <dl class="dz-dl">
          ${ids.map((c, i) => `<dt>${single ? "Deals" : `${T(c)} deals`}</dt><dd>${r.deal[i].length ? r.deal[i].map(dealt).join(", ") : none}</dd>`).join("")}
          <dt>Boosts</dt><dd>${r.boost.length ? r.boost.map((n) => sk(n) + (r.boostOnly && r.boostOnly[n]
            ? ` <span class="dz-note">${esc(r.boostOnly[n])}</span>` : "")).join(", ") : none}</dd>
          <dt>RR</dt><dd>${list(r.rr)}</dd>
        </dl></div>`);
    }
    // mastery reference (DAT-22): roles, abilities across lanes, the bar's shape, every pairing
    const RF = D.ref;
    if (RF) {
      const deals = (x) => {
        const own = x.deals.filter((l) => !x.via[l]), by = {};
        for (const l of x.deals) if (x.via[l]) (by[x.via[l]] = by[x.via[l]] || []).push(l);
        return [own.length ? esc(own.join(", ")) : "", ...Object.entries(by).map(([k, ls]) => `${esc(ls.join(", "))} with ${ref(k)}`)]
          .filter(Boolean).join("; ");
      };
      const ROLES = [["main", "Main attacks"], ["weapon", "Weapon attacks"], ["cooldown", "Cooldowns and lingering skills"],
        ["summon", "Summons"], ["always", "Always-on"]];
      out.push(`<h3>Abilities by role</h3>`);
      for (const [k, head] of ROLES) {
        const xs = RF.roles.filter((x) => x.role === k);
        if (xs.length) out.push(`<div class="dz-card"><div class="dz-card-h">${head}</div><ul class="dz-rows">${xs.map((x) =>
          row(`${sk(x.n)}${x.mods.length ? ` <span class="muted">+ ${refs(x.mods)}</span>` : ""} <span class="dz-tag">tier ${x.tier}${
            k !== "always" && k !== "weapon" && x.cd ? ` · ${secs(x.cd)}` : ""}${x.lasts ? ` · lasts ${x.lasts}s` : ""}${
            k === "always" || k === "weapon" ? ` · ${esc(x.kind)}` : ""}</span>`,
            [x.deals.length && `deals ${deals(x)}`, x.boosts.length && `boosts ${esc(x.boosts.join(", "))}`,
              x.rr.length && `lowers ${esc(x.rr.join(", "))} resistance`].filter(Boolean).join(" · "))).join("")}</ul></div>`);
      }
      if (RF.straddle.length) out.push(`<h3>Abilities across lanes</h3><ul class="dz-rows">${RF.straddle.map((x) =>
        row(sk(x.n), [x.deals.length > 1 && `deals ${deals(x)}`, x.boosts.length > 1 && `boosts ${esc(x.boosts.join(", "))}`]
          .filter(Boolean).join(" · "))).join("")}</ul>`);
      out.push(`<h3>Mastery bar</h3><p class="dz-lead">${prose(RF.barLead)}</p><ul class="dz-rows">${RF.path.map((p) =>
        row(`Level ${p.lvl} <span class="dz-tag">+${p.steps} points · ${p.bar.phy} Physique · ${p.bar.cun} Cunning · ${p.bar.spi} Spirit · ${p.bar.life} Health</span>`,
          p.skills.length ? `${p.skills.map(sk).join(", ")} <span class="muted">(${p.pts} points at full rank)</span>` : none)).join("")}</ul>`);
      out.push(`<h3>Pairings</h3>${RF.pairLead ? `<p class="dz-lead">${prose(RF.pairLead)}</p>` : ""}`);
      for (const p of RF.pairs) out.push(`<div class="dz-card"><div class="dz-card-h">${esc(p.name)} <span class="dz-tag">with ${esc(p.B)}</span></div>
        <p class="dz-sub">${esc(p.text)}</p>
        ${p.lanes.length ? `<dl class="dz-dl">${p.lanes.map((l) => `<dt>${esc(l.lane)}${l.strong ? "" : " (thin)"}</dt><dd>${
          `${esc(D.A)}: ${l.mine.length ? l.mine.map(sk).join(", ") : none}<br>${esc(p.B)}: ${l.theirs.length ? l.theirs.map(sk).join(", ") : none}`}</dd>`).join("")}</dl>`
          : `<p class="dz-sub">No shared lane: the pair works through debuffs, conversions or pets.</p>`}
        <div class="dz-actions"><button data-action="pair-guide" data-b="${esc(p.b)}">Read the ${esc(p.name)} guide</button></div></div>`);
    }
    // hotbar
    out.push(`<h3>Hotbar</h3>${lead("hotbar")}`);
    for (const h of D.hotbar) out.push(`<div class="dz-card"><div class="dz-card-h">${esc(h.lane)}</div><dl class="dz-dl">
      <dt>Main attack</dt><dd>${h.main.length ? h.main.map(fam).join("<br>") : `<span class="muted">none: a weapon or WPS carries it</span>`}</dd>
      ${h.cd.length ? `<dt>Cooldowns</dt><dd>${h.cd.map(fam).join("<br>")}</dd>` : ""}</dl></div>`);
    for (const g of D.buttons) out.push(`<div class="dz-card"><div class="dz-card-h">${esc(g.kind)}</div><ul class="dz-rows">${g.items.map((x) =>
      row(`${sk(x.n)} <span class="dz-tag">${T(x.t)} · ${secs(x.cd)}</span>`, esc(x.what))).join("")}</ul></div>`);
    // weapon pool skills: fire from the weapon attack, kept out of Always-on (user 2026-12-21)
    if (D.weapon?.length) out.push(`<h3>Weapon pool skills</h3>${lead("weapon")}<ul class="dz-rows">${D.weapon.map((x) =>
      row(`${sk(x.n)} <span class="dz-tag">${T(x.t)}</span>`,
        [x.deals.length && `deals ${x.deals.join(", ")}`, x.boosts.length && `boosts ${x.boosts.join(", ")}`, x.eff]
          .filter(Boolean).map(esc).join(" · "))).join("")}</ul>`);
    // always-on
    if (D.always.length) out.push(`<h3>Always-on</h3>${lead("always")}<ul class="dz-rows">${D.always.map((x) =>
      row(`${sk(x.n)} <span class="dz-tag">${T(x.t)} · ${esc(x.kind)}${x.on ? ` on ${esc(x.on)}` : ""}</span>${x.excl ? ` <span class="dz-excl">Exclusive</span>` : ""}`,
        [x.deals.length && `deals ${x.deals.join(", ")}`, x.boosts.length && `boosts ${x.boosts.join(", ")}`, x.eff]
          .filter(Boolean).map(esc).join(" · "))).join("")}</ul>`);
    // debuffs
    if (D.debuffs.length) {
      out.push(`<h3>Enemy debuffs</h3>${lead("debuffs")}<ul class="dz-rows">${D.debuffs.map((r) =>
        row(`<span class="dz-what">${esc(r.what)}</span> <span class="dz-val">${esc(r.val)}</span>`,
          `${ref(r.n)}${r.via ? ` via ${ref(r.via)}` : ""} · ${T(r.t)} · ${esc(r.how)}`)).join("")}</ul>`);
      if (D.rrBoth.length) out.push(`<p class="dz-sub">Both trees lower: ${D.rrBoth.map(esc).join(", ")}</p>`);
    }
    // conversions
    if (D.conv.length) out.push(`<h3>Conversions</h3>${lead("conv")}<ul class="dz-rows">${D.conv.map((x) =>
      row(`${sk(x.n)} <span class="dz-tag">${T(x.t)}</span>`,
        `${x.pct}% ${esc(x.from)} to ${esc(x.to)}, ${esc(x.scope)} · ${esc(x.eff)}`)).join("")}</ul>`);
    // pets
    if (D.petRows.length) {
      out.push(`<h3>Pets</h3>${lead("pets")}<ul class="dz-rows">${D.petRows.map((x) =>
        row(`${sk(x.n)} <span class="dz-tag">${T(x.t)}</span>`,
          [x.lanes.join(", "), x.eff, x.mods.length && `modifiers: ${x.mods.join(", ")}`].filter(Boolean).map(esc).join(" · "))).join("")}</ul>`);
      if (D.petShared) out.push(`<p class="dz-sub">Shared pet lanes: ${D.petShared.length ? D.petShared.map(esc).join(", ") : "none"}</p>`);
    }
    // weapons and gear
    const G = D.gear || {};
    const dd = (t, body) => `<dt>${t}</dt><dd>${body}</dd>`;
    const gear = D.weapons.map((x) => dd(`${T(x.t)} needs`, x.needs.length
      ? x.needs.map((n) => `${esc(n.k)}: ${refs(n.skills)}`).join("<br>") : "any weapon"));
    if (G.chase) {
      // hit and damage-over-time bonuses are separate in the engine: list the side(s) the build deals
      gear.push(dd("Stats to chase", G.chase.map((x) => [
        x.hit ? `+% ${esc(x.hit)}${x.elem ? " (+% Elemental counts)" : ""}` : "",
        x.dot ? `+% ${esc(x.dot)} and duration` : ""].filter(Boolean).join(", ") || `+% ${esc(x.lane)}`).join("<br>")));
      // "Item (slot, A to B 30%)" -> the item name is the reference
      const gconv = (s) => { const m = /^(.*?) (\(.*)$/.exec(s); return m ? `${ref(m[1])} ${esc(m[2])}` : ref(s); };
      if (single) gear.push(dd(`+skills to ${T(D.a)}`, G.plus.length ? refs(G.plus) : "none"));
      else gear.push(dd("Both masteries", G.dual.length ? G.dual.map((d) => `${esc(d.slot)}: ${refs(d.items)}`).join("<br>") : "none"));
      if (G.rr.length) gear.push(dd("RR on gear", G.rr.map((x) => `${esc(x.type)}: ${refs(x.items)}`).join("<br>")));
      // CRAFT-2: one component and one augment per item; the best for these lanes per item group
      const craft = (xs) => xs.map((x) => `${ref(x.n)} <span class="dz-tag">${esc(x.fits)}</span><div class="dz-sub">${esc(x.why.join(", "))}</div>`).join("");
      if ((G.components || []).length) gear.push(dd("Components", craft(G.components)));
      if ((G.augments || []).length) gear.push(dd("Augments", craft(G.augments)));
      if (G.into.length) gear.push(dd("Converts into a lane", G.into.map(gconv).join("<br>")));
      if (G.between.length) gear.push(dd("Converts between lanes", G.between.map(gconv).join("<br>")));
      if (G.out.length) gear.push(dd("Converts out of a lane", G.out.map(gconv).join("<br>")));
    }
    out.push(`<h3>Weapons and gear</h3>${lead("gear")}<dl class="dz-dl">${gear.join("")}</dl>`);
    // attributes (DAT-10): requirements of the signature gear, then the damage attribute
    const X = D.attrs;
    if (X) {
      const req = (x, k) => (x[k] ? `${x.approx ? "~" : ""}${x[k]}` : `<span class="muted">-</span>`);
      out.push(`<h3>Attributes</h3>${lead("attrs")}${X.items.length ? `<ul class="dz-rows">${X.items.map((x) =>
        row(`${ref(x.n)} <span class="dz-tag">${esc(x.slot)}</span>`,
          `Physique ${req(x, "phy")} · Cunning ${req(x, "cun")} · Spirit ${req(x, "spi")}`)).join("")}</ul>` : ""}`);
    }
    // devotions
    if (D.devotions.length) out.push(`<h3>Devotions</h3>${lead("devotions")}<ul class="dz-rows">${D.devotions.map((d) =>
      row(`${ref(d.n, "dz-what")}${d.needs ? ` <span class="dz-tag">needs ${esc(d.needs)}</span>` : ""}`,
        d.why.map(esc).join(", "))).join("")}</ul>`);
    // sources: every skill of the tree(s) with its game record
    const src = ids.flatMap((c) => (DOSS.records[c] || []).map(([n, role, rec]) =>
      row(`${esc(n)} <span class="dz-tag">${T(c)} · ${esc(role)}</span>`, `<span class="dz-rec">${esc(rec)}</span>`)));
    out.push(`<details class="dz-how"><summary>Sources</summary><ul class="dz-rows">${src.join("")}</ul></details>`);
    return `<div class="dossier">${out.join("")}</div>`;
  }
  // Route guide (DAT-13): one guide route walked through every section for that build, as the generator assessed it
  // (route_guide() in tools/combo_dossiers.py): a plain assessment, then what the build takes, what to add, what to avoid.
  function routeGuideHTML(D, i) {
    const { ref, sk, prose, row } = guideKit(D);
    const r = D.tc.routes[i], G = D.plans[i].guide, g = G.glance;
    const out = [`<ul class="dz-short">
      <li><b>Lanes:</b> ${g.lanes.map(esc).join(", ")}</li><li><b>Weapon:</b> ${esc(g.weapon)}</li>
      ${g.excl ? `<li><b>Exclusive:</b> ${sk(g.excl)}</li>` : ""}<li><b>Attribute:</b> ${esc(g.attr || "none (pets)")}</li>
      <li><b>Skill points:</b> ${esc(g.pts)}</li>${g.split ? `<li><b>Point split:</b> ${esc(g.split)}</li>` : ""}</ul>
      <div class="dz-card"><div class="dz-card-h">The plan <span class="dz-tag">${esc(r.lane)}</span></div>
      <div class="dz-sub">${r.core.map(sk).join(", ")}</div><p class="dz-lead">${prose(r.text)}</p></div>`];
    const list = (head, xs) => (xs.length ? `<div class="dz-card"><div class="dz-card-h">${head}</div><ul class="dz-rows">${xs.map((x) =>
      row(`${x.p ? `<span class="dz-ref" data-gskill="${esc(x.p)}" data-glv="${Number(x.lv) || 1}"${x.tt ? ` data-gtrig="${esc(x.tt)}"` : ""}>${esc(x.n)}</span>` : ref(x.n)}${(x.m || []).map((m) => ` · ${ref(m)}`).join("")}${x.g ? ` <span class="dz-tag">${esc(x.g)}</span>` : ""}`,
        esc(x.why) + (x.r ? `<p class="dz-why">${prose(x.r)}</p>` : ""))).join("")}</ul></div>` : "");
    for (const s of G.secs) out.push(`<h3>${esc(s.t)}</h3><p class="dz-lead">${prose(s.say)}</p>`
      + list((s.labels || {}).take || "In the build", s.take) + list((s.labels || {}).add || "Add", s.add) + list("Avoid", s.skip));
    return `<div class="dossier">${out.join("")}</div>`;
  }
  let guideScroll = 0;
  function openRouteGuide(i) {
    const D = curGuide; if (!D || !D.plans || !D.plans[i] || !D.plans[i].guide) return;
    const sc = document.querySelector("#detail-overlay-root .detail-main");
    guideScroll = sc ? sc.scrollTop : 0;
    renderDetail(`${esc(D.tc.routes[i].name)} build guide`, routeGuideHTML(D, i),
      `<button class="ghost" data-action="guide-back">Back</button><button data-action="route-preview" data-i="${i}">Preview build</button>`);
    const s = document.querySelector("#detail-overlay-root .detail-main");
    if (s) s.scrollTop = 0;
  }
  function backToGuide() {
    const D = curGuide; if (!D) return;
    renderDetail(`${esc(D.name)} guide`, dossierHTML(D), guidePickHTML(D.a, D.b || null));
    const s = document.querySelector("#detail-overlay-root .detail-main");
    if (s) s.scrollTop = guideScroll;
  }
  // Guide browser (DAT-7): any mastery or pair from two drop-downs in the guide's footer, without touching the build.
  // Opens on the build's own class (or the first mastery); switching keeps the scroll place, since every guide has
  // the same sections in the same order (A-no-scroll-reset).
  function guideKey(a, b) {
    return b ? DOSS.combos[[a, b].sort().join("")] : (DOSS.single || {})[a];
  }
  function guidePickHTML(a, b) {
    const ids = Object.keys(DOSS.single || {}).sort();
    const nm = (c) => esc(ST.classes[c]?.name || c);
    const opt = (v, label, on) => `<option value="${v}"${on ? " selected" : ""}>${label}</option>`;
    return `<div class="dz-pick">
      <select class="devo-jump" data-role="dz-a" aria-label="Mastery">${a ? "" : opt("", "Mastery", true)}${ids.map((c) => opt(c, nm(c), c === a)).join("")}</select>
      <select class="devo-jump" data-role="dz-b" aria-label="Second mastery"${a ? "" : " disabled"}>${opt("", "Single", !b)}${a ? ids.filter((c) => c !== a)
        .map((c) => opt(c, `${nm(c)} · ${esc(guideKey(a, c)?.name || "")}`, c === b)).join("") : ""}</select></div>`;
  }
  // UX-20: a build with no mastery opens a blank guide (the sections, empty) until a mastery is chosen in the footer
  const BLANK_GUIDE = ["Strategy", "How the trees connect", "Hotbar", "Always-on", "Enemy debuffs", "Conversions"];
  const blankGuideHTML = () => BLANK_GUIDE.map((h) => `<h3>${h}</h3><p class="muted">—</p>`).join("");
  function openDossier(a, b) {
    if (!a && !state.masteries.length && a !== "") a = "";
    if (a === "") { curGuide = null; renderDetail("Guide", blankGuideHTML(), guidePickHTML(null, null)); return; }
    if (!a) [a, b] = state.masteries;
    const D = guideKey(a, b || null);
    if (!D) return;
    curGuide = D;
    const scroller = document.querySelector("#detail-overlay-root .detail-main");
    const top = scroller ? scroller.scrollTop : 0;
    renderDetail(`${esc(D.name)} guide`, dossierHTML(D), guidePickHTML(a, b || null));
    const s = document.querySelector("#detail-overlay-root .detail-main");
    if (s) s.scrollTop = top;
  }
  document.addEventListener("change", (e) => {
    const r = e.target.dataset?.role;
    if (r !== "dz-a" && r !== "dz-b") return;
    const pick = e.target.closest(".dz-pick");
    const a = pick.querySelector('[data-role="dz-a"]').value, b = pick.querySelector('[data-role="dz-b"]').value;
    openDossier(a, b && b !== a ? b : null);
  });

  // ══ EVENT DELEGATION ══════════════════════════════════════════════════════════
  function onAppClick(e) {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    switch (el.dataset.action) {
      case "open-slot": openOverlay(el.dataset.slot); break;
      case "skills": openSkillTree(); break;
      case "devotion": openDevotion(); break;
      case "dossier": openDossier(); break;   // the build's class, or a blank guide (UX-20); the footer switches
      case "share": shareBuild(); break;
      case "builds": openBuilds(); break;
      case "preview-guide": {   // the previewed route's own guide; Back leads to its class guide
        const P = state.preview || state.guide, D = P && guideKey(P.a, P.b);
        const i = D ? (state.preview ? P.i : D.tc.routes.findIndex((r) => r.name === P.route)) : -1;
        if (i >= 0) { curGuide = D; openRouteGuide(i); } else if (P) toast("That guide is no longer in the guides");
        break;
      }
      case "keep-preview": keepPreview(); break;
      case "discard-preview": discardPreview(); break;
      case "clear":
        if (!confirm("Reset the entire build (gear, masteries, attributes, skills, devotion)?")) break;
        state.preview = null; state.guide = null;
        state.build = {}; for (const s of DATA.slots) state.build[s.id] = null;
        state.comp = {}; state.aug = {};
        state.masteries = []; state.bar = {}; state.attr = {}; state.skills = {}; state.devotion = {};
        persist(); renderApp(); break;
      case "nav-trait": openTraitDetail(el.dataset.trait); break;
      case "nav-item": openDetail(el.dataset.id); break;
      case "attr-inc": case "attr-dec": {
        const a = el.dataset.attr; if (!ATTR_KEYS.includes(a)) break;
        const up = el.dataset.action === "attr-inc";
        if (up && attrPointsUsed() >= attrPointsAvailable()) break;
        state.attr[a] = Math.max(0, (state.attr[a] || 0) + (up ? 1 : -1));
        persist(); renderApp(); break;
      }
    }
  }
  function onAppInput(e) {
    const diff = e.target.dataset.role === "difficulty";
    if (!diff && !e.target.classList.contains("cp-level-input")) return;
    if (diff) state.difficulty = e.target.value;            // fewer quest skill points on an easier difficulty
    else { state.level = clamp(parseInt(e.target.value, 10) || 1, 1, PROG.maxLevel); legalizeSkills(); }
    const refunded = trimToBudget(), attrRefunded = trimAttrToBudget();
    persist(); renderApp();
    const msg = [refunded && `${refunded} skill point${refunded > 1 ? "s" : ""}`,
                 attrRefunded && `${attrRefunded} attribute point${attrRefunded > 1 ? "s" : ""}`].filter(Boolean);
    if (msg.length) toast(`Refunded ${msg.join(" and ")}`);
  }
  function onOverlayClick(e) {
    const el = e.target.closest("[data-action]");
    if (!el) {
      if (e.target.id === "overlay-root") closeTop();
      return;
    }
    switch (el.dataset.action) {
      // item selector
      case "pick-sort": {                             // same heading again reverses; a new one starts high to low (A-Z for names)
        const k = el.dataset.key;
        if (pickerSort.key === k) pickerSort.dir *= -1; else Object.assign(pickerSort, { key: k, dir: k === "name" ? 1 : -1 });
        refreshOverlay(); break;
      }
      case "pick": {
        state.ovl.open = state.ovl.open === el.dataset.id ? null : el.dataset.id; refreshOverlay();
        // keep the opened row in view; closing a row leaves the list where it was (A-no-scroll-reset)
        const row = state.ovl.open && document.querySelector("#overlay-root .ovl-item.open");
        if (row) row.scrollIntoView({ block: "nearest" });
        break;
      }
      case "unequip": unequipSlot(); break;
      case "nav-trait": openTraitDetail(el.dataset.trait); break;
      case "cancel": closeTop(); break;
      case "confirm": if (el.dataset.id) equipPending(el.dataset.id); break;
      // skill tree
      case "st-class": state.skill.cid = el.dataset.cid; renderSkillTree(); break;
      case "st-pick": state.skill.cid = "__pick__" + el.dataset.slot; state.skill.pickSel = null; renderSkillTree(); break;
      case "st-preview": state.skill.pickSel = el.dataset.cid; renderSkillTree(); break;
      case "st-choose": if (el.dataset.cid) chooseMastery(el.dataset.cid); break;
      case "st-remove": removeMastery(el.dataset.cid); break;
      case "st-node":
        // touch: a tap opens the skill card (its − / + spend points); mouse: click +1, Shift/right-click −1
        if (!hoverCapable()) showTip(el);
        else allocSkill(el.dataset.skill, e.shiftKey ? -1 : +1);
        break;
      case "mb-inc": setMasteryBar(el.dataset.cid, masteryLevel(el.dataset.cid) + 1); break;
      case "mb-dec": setMasteryBar(el.dataset.cid, masteryLevel(el.dataset.cid) - 1); break;
      case "mb-set": setMasteryBar(el.dataset.cid, Number(el.dataset.lvl)); break;
      case "st-close": closeTop(); break;
      // devotion
      case "devo-star": toggleStar(el.dataset.cid, Number(el.dataset.i)); break;
      case "devo-zoom": devoZoom(Number(el.dataset.d)); break;
      case "devo-close": closeTop(); break;
    }
  }
  function onOverlayContext(e) {
    const el = e.target.closest('[data-action="st-node"]');
    if (el) { e.preventDefault(); allocSkill(el.dataset.skill, -1); }
  }
  function onOverlayInput(e) {
    const t = e.target;
    if (t.classList.contains("ovl-search")) { state.ovl.search = t.value; refreshOverlay(); }
    else if (t.dataset.filter) { pickerFilter[t.dataset.filter] = t.value; refreshOverlay(); }
    else if (t.dataset.role === "devo-jump" && t.value) devoJump(t.value);
    else if ((t.dataset.role === "craft-comp" || t.dataset.role === "craft-aug") && state.ovl) {
      const k = t.dataset.role === "craft-comp" ? "comp" : "aug", sid = state.ovl.slotId;
      state.ovl[k] = t.value;
      if (state.build[sid]) { state[k][sid] = t.value || undefined; persist(); }   // the equipped view changes the build live
      refreshOverlay();
    }
  }
  function onDetailClick(e) {
    const el = e.target.closest("[data-action]");
    if (!el) { if (e.target.id === "detail-overlay-root") closeTop(); return; }
    switch (el.dataset.action) {
      case "close-detail": closeTop(); break;
      case "equip-detail": equipPending(el.dataset.id); break;
      case "route-preview": previewRoute(Number(el.dataset.i)); break;
      case "route-guide": openRouteGuide(Number(el.dataset.i)); break;
      case "guide-back": backToGuide(); break;
      case "pair-guide": {   // DAT-22: a mastery reference's pairing opens that pair's guide at the top
        if (!curGuide) break;
        openDossier(curGuide.a, el.dataset.b);
        const s = document.querySelector("#detail-overlay-root .detail-main");
        if (s) s.scrollTop = 0;
        break;
      }
      case "sb-save": {
        const name = (document.querySelector('#detail-overlay-root [data-role="sb-name"]')?.value || "").trim();
        if (!name) { toast("Name the build first"); break; }
        toast(saveBuild(name, toSaved()) ? `Updated ${name}` : `Saved ${name}`); openBuilds(); break;
      }
      case "sb-load": loadBuild(el.dataset.id); break;
      case "sb-del":
        if (el.dataset.armed) { writeSaved(savedList().filter((x) => x.id !== el.dataset.id)); openBuilds(); }
        else { el.dataset.armed = "1"; el.textContent = "Confirm delete"; }
        break;
      case "nav-trait": openTraitDetail(el.dataset.trait); break;
      case "nav-item": openDetail(el.dataset.id); break;
    }
  }
  function onKeydown(e) { if (e.key === "Escape") closeTop(); }

  document.getElementById("app").addEventListener("click", onAppClick);
  document.getElementById("app").addEventListener("change", onAppInput);
  document.getElementById("overlay-root").addEventListener("click", onOverlayClick);
  document.getElementById("overlay-root").addEventListener("contextmenu", onOverlayContext);
  document.getElementById("overlay-root").addEventListener("input", onOverlayInput);
  document.getElementById("detail-overlay-root").addEventListener("click", onDetailClick);
  document.addEventListener("keydown", onKeydown);
  legalizeSkills(); legalizeDevotion(); trimAttrToBudget();     // sanitize any loaded state now that helpers exist
  renderApp();

  // opened from a share link: load it (asking first if this browser already holds a build), then drop the hash
  if (location.hash.startsWith("#b=")) {
    readShared(location.hash).then((v) => {
      history.replaceState(history.state, "", location.pathname + location.search);
      const hasBuild = state.masteries.length || Object.values(state.build).some(Boolean) || devoUsed();
      if (hasBuild && !confirm("Replace your current build with the shared one?")) return;
      state.preview = null;
      applySaved(v); persist(); renderApp();
      toast("Loaded the shared build");
    }).catch(() => toast("That build link is damaged"));
  }
})();
