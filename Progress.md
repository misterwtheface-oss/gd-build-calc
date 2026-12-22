# Grim Dawn Build Calculator — Progress

## Current state
**LIVE (2026-09-14):** https://misterwtheface-oss.github.io/gd-build-calc/ — repo
`misterwtheface-oss/gd-build-calc` (public, `main`, GitHub Pages from root). Cloudflare Web
Analytics beacon active (shared github.io token). Verified serving 200 (html/js/css/icons).

**Picker searches bonuses (2026-12-21, LIVE, user ask).** The item picker search matches item names or any bonus / skill line (`searchHit` in app.js): query words in order within one line ("elemental chaos" = Elemental→Chaos conversion, not the reverse), filler words ("into", "to", "the"…) dropped, "convert…" matches anywhere; the matched line shows under the name.

**Mastery tabs one size (2026-12-16, LIVE, user ask).** Every skill-tree mastery tab is one fixed 11rem button (`.st-tab` in the game-UI block of styles.css): name (`.st-tab-name`) and x pulled 10px into the button end caps (clear of the ornament at mid-height), x pinned right. Widest rendered name is Necromancer (80px), not Demolitionist (76px); "Necromancer 50 x" fits at 390px.

**C3 close-out (2026-12-15, LIVE).** Installable: icons from the game's own program icon (`_gd_extract/tools/
extract_exe_icon.py` → `build_ui.py` → `tools/app/pwa.py`), manifest + theme colour; pwa_check pass. Painted art (24
class/skill/paperdoll images) ships as lossy WebP via Shipper (`data/painted.json` maps source → WebP for the data
build): 14.4 MB → 2.3 MB. Class-select sheet now fills the window at 600–900 px. DQ-3: no per-type damage colours in
the game.

**Game-UI pass (2026-12-15, LIVE).** `tools/build_ui.py` ships the game's ui/generic frames and buttons, close /
stepper / arrow bitmaps, Linux Biolinum + Jura (OFL originals of the game's UI and number faces) and generates
`gd-ui.css`: colour tokens from the game's text-style records by gameengine.dbr role (extract
`tools/build_ui_styles.py` → `data/tables/ui_styles.json`), affinity colours + icons (3 were wrong before). Survey and
deviations in DESIGN.md (private). Difficulty is now a drop-down.

**House-rules refactor (2026-12-15, LIVE).** Review vs the house app rules; plan and requirement IDs now in the
private PRD/PLAN/DECISIONS (git-ignored, `.localhist/`). Built: `?v=` stamps on every script/style/image (data build +
pre-commit hook), `sw.js` offline (pwa_check pass), layer-aware Back, verb labels, explainer text removed, item picker
as a named list with rarity / level / damage-type filters + Equip from detail, touch skill card with - / +, level
drop refunds points, `#b=` share link, devotion jump list + cascade warning, synergy hidden (`FEATURES.synergy`).
Next: game-UI pass (C3) after the Grim Dawn reinstall.

**Authentic game-UI reproduction (2026-09-14):** all three GD windows are now rendered from the
game's own layout data (extracted into `_gd_extract/data/tables/ui_layout.json` by
`build_ui_layout.py` + `build_devotion_map.py`):
- [x] **Revisit: game-UI pass (user 2026-11-23) — done 2026-12-15 (see Game-UI pass above, DESIGN.md).** Rework this app with the same directive as the best first-pass builds (Batomon Showdown `bs-build-calc`, HMD Codex `hmd-build-calc`, Minecraft Dungeons `mcd2-companion`): reuse the game's own UI at high fidelity: its panels and 9-slice frames with the game's margins, buttons, fonts, tooltip layout, icons and colours, copied unchanged and scaled pixel-sharp (no upscaler). Start from how those apps do it.
- **Paperdoll centerpiece** — real character-window geometry (14 slots at their true pixel
  coords + silhouettes + model-viewport, over the cropped panel art), positioned as % so it scales.
- **Skill trees** (Skills button) — per-mastery class panel: shared background + every skill node
  at its true `bitmapPositionX/Y`, icon resolved per node (buff-chain fallback), circular transmuters.
- **Devotion** (Devotion button) — the celestial galaxy: 5 nebulae + 110 constellation figures +
  ~558 stars pre-composited from real galaxy coords into one pannable/zoomable JPEG (~0.8MB).

**P0 (2026-09-14).** Mastery combo picker, item selector overlay (Epic + Legendary, ~2,951 items),
difficulty-aware totals (resist penalties + 80% cap), damage-type cross-reference matrix. Data
compiled from `_gd_extract` by `build-data.mjs` (1,762 icons copied) with hygiene passing clean.

**P1 — TALENT + DEVOTION POINT CALCULATORS (2026-09-15).** Both trees are now real point calculators:
- **Skill tree = the class picker** (replaced the old mastery chips). Header shows a Class & Points
  panel: character-level input (drives budgets), combo class name (36 dual-class names), and
  Skill/Devotion budget buttons. The overlay: two mastery SLOTS (pick a mastery from a 9-class grid →
  costs 1 pt, mastery level 1), a **50-segment mastery-bar control** with tier markers (invest points
  → raises mastery level → unlocks tier-gated skills), and the authentic node canvas where each node
  shows a **rank badge (x/max)**, dims+locks when its tier or base-skill prereq isn't met, and glows
  gold/green when allocated/maxed. Click = +1, right-click / Shift-click = −1, double-click = detail
  (per-rank scaling table + description). Budget counter turns red on overspend.
- **Devotion = a real star calculator.** Every star is a clickable hit-target on the galaxy image at
  its true pixel centre. Clicking allocates (gated by affinity thresholds + link order), clicking an
  allocated star removes it and **cascades** (dependents + affinity-loss). Affinity bar (5 colours)
  tracks accrual; a side panel shows the selected constellation's requirement/grant/stars/celestial
  powers. 55-point budget. Crossroads seed affinity exactly as in-game (verified: only the 6
  no-requirement constellations are reachable at 0 affinity; Bat etc. correctly lock).
- **Totals integration.** New **Talents** column folds in mastery-bar attributes + allocated skill
  (flat scaling at current rank) + devotion (flat grants) for any field in the totals whitelist.
- **Authentic class-selection screen + per-class art (2026-09-15, LIVE).** Picking a mastery now opens
  the real GD class-selection screen: the `skills_classselectionbackgroundimage` backdrop, a column of
  nameplate buttons (the game ships only TWO plate skins — `skills_buttonclassselectionup01/02` — reused
  alternately, NOT one per class; matched that), and a preview pane with the per-class **644×460
  illustration** (`skills_classselectedimage0N`, index N = mastery id, verified Soldier=01…Oathkeeper=09)
  + mastery description + Choose button. Each class's skill tree gets **its own art** as a darkened
  backdrop behind the (still shared, pixel-calibrated) stone node canvas + a rail hero image, so trees
  read as per-class. KEY finding: GD uses ONE shared node-grid backdrop for all classes
  (`classpanelbackgroundimage` all point to `skills_classbackgroundimage.tex`) — per-class identity is
  the selection art, not the grid. `build-data.mjs` emits `skilltree.classSelectBg`, `bannerArt[2]`,
  and per-class `art`/`desc`; 12 new PNGs ship under `assets/ui/skills/classselection/`.
- **Extract-side additions** (`_gd_extract`): `build_progression.py` → `progression.json` (max level
  100, 55 devotion, per-level skill points [Σ=238], `skillMasteryTierLevel=[1,5,10,15,20,25,32,40,50]`,
  mastery-bar max 50, 36 dual-class combo names). `build_devotion_map.py` now also emits per-star
  pixel centres (`ui_layout.devotion.starPos`, 558/559 joined). `build-data.mjs` joins ui_layout →
  `skills.json` (maxLevel/ultimateLevel/tier/desc + label-driven per-rank `scaling`) and derives
  modifier→base prereqs (stem + spatial fallback, **124/124 resolved**); joins `devotion.json`
  (affinity req/given, links, star grants) → starPos. Verified end-to-end via a jsdom smoke harness
  (29 checks: allocation, tier gating, budgets, cascade, totals, persistence).
- **DEPLOYED (2026-09-15).** All of P1 (calculators + class-selection screen) is pushed to `main` and
  LIVE at the GitHub Pages URL; verified the CDN serves the new `data.js` (2,082,479 B), `app.js`, and
  class art. data.js grew 1.37→2.08 MB. Not yet reviewed on a real phone (LAN preview was blocked by a
  phone-side filter / router client-isolation — PC firewall was confirmed open, so we shipped instead).

**UI POLISH — mastery selector + skill tree (2026-09-19, NOT yet deployed).** `app.js` + `styles.css`
only (no data/pipeline change):
- **Centered home layout (web).** `.class-panel`, `.totals`, `.xref-section`, `.app-foot` now use
  `margin: … auto` so every home block centers in a column (paperdoll already was).
- **Mastery selector reworked.** Dropped the "Choose a Mastery" rail instructions and the
  "Pick a mastery to view…" footer hint; moved the **Choose/Confirm button into the header next to the
  ×** (new `.st-header-right` + `.st-header-confirm`, injected per-render, hidden in allocation mode).
  Selection is **tinted red** (inset red wash + `--accent-hi` outline, was gold glow) and the hover
  **brightness pop is gone**. Banner list sits left of an explicit divider (`border-right`), preview
  fills the container width independent of prose. **Mobile (`≤900`):** rail/hero hidden (`.mode-pick`),
  banners become a **centered vertical list**, and the info panel only appears once a mastery is tapped
  (`.st-select.has-sel`).
- **Fixed-size preview (task 1).** Preview is now a stable region — class art pinned at top (`height:58%`,
  `flex:0 0 auto`) with prose scrolling below (`flex:1 1 auto; min-height:0; overflow-y:auto`), panel
  `overflow:hidden` + `justify-content:flex-start`. Art no longer shifts/resizes with description length.
- **Unique per-mastery tree backdrops (task 2).** The per-class art was hidden behind the opaque shared
  grid; moved `--class-art`/`has-art` onto `.skilltree-canvas` and added
  `.skilltree-canvas.has-art::before` (`cover`, `opacity:.32`, behind nodes). All 9 masteries now show a
  distinct backdrop over the shared stone grid.
- **Skill connectors (task 3).** `renderTreeCanvas` emits an SVG overlay (`.st-links`,
  `preserveAspectRatio="none"`, non-scaling strokes) drawing a line from each modifier skill to the base
  skill it `requires` (**124 links**, all resolve). Dim by default, lights **gold** when the prerequisite
  point is invested AND the tier is unlocked. Z-order: backdrop(0) → connectors(1) → nodes(2/alloc3/hover4).
- **Allocation enforcement (task 4).** Confirmed already-correct: `allocSkill`/`legalizeSkills`/
  `tierUnlocked` gate by mastery-bar level (tiers→`[1,5,10,15,20,25,32,40,50]`), require ≥1 pt in a
  modifier's base skill, enforce the shared point budget, and cascade un-allocation on downgrade — the
  new connectors just make the gating legible. Locked nodes stay 🔒/greyed and flash the reason on click.
- **Status:** `node --check` clean; data joins re-verified (124/124 links, 9/9 backdrops). Visual-only,
  **needs a browser look on desktop + phone width** before pushing. Not deployed.

## Backlog
### In progress
- (none — P1 talent + devotion calculators complete; pick the top "Next up" item)

### Next up (P1)
- [x] UX-16 set bonuses, UX-17 gear attributes in requirement checks, DAT-16 Chaos convert routes, UX-18 picker columns,
      DAT-17 skill point budget: built 2026-12-18 (PRD rows).
- [x] Done earlier, listed here before the PRD took over (2026-12-18 cleanup): 2026-09-19 UI polish and mobile review
      (game-UI pass, real-phone pass done), iconless modifier nodes (311/311 iconed), attribute allocation + requirement
      checks (DAT-1, DAT-10, UX-17), % totals (DAT-1), components / augments (CRAFT-1), sets (UX-16), save / load / share
      (UX-5, UX-8).
- [x] DAT-18 guides pick gear in the top levels: built 2026-12-18 (PRD row).
- [x] DAT-3 synergy links through the synergy-graph skill: built 2026-12-18 (D-023).
- [x] Celestial-power names and details on devotion stars: built 2026-12-18 (UX-26, DAT-24).
- [ ] Random affixes on items (`affixes.json`): not modelled.
- [ ] Expand shipped item set beyond Epic + Legendary (config in `build-data.mjs`: `SHIP_RARITY`).

### Later (P2)
- [ ] DPS / EHP simulation vs a target (`_gd_extract/code/PROCEDURAL_MAP.md` + `monsters.json`).
- [ ] Pets panel (`pets.json`).
- [ ] Conversion / flat→% damage interplay; skill modifier interactions.
- [ ] Appendix / detail pages; component & augment suggestions by damage type.

### Parked (big / gated)
- [ ] **3D character wearing equipped gear** (fill the model viewport with the actual character).
      PARKED — data exists (each item's `armorMale/FemaleMesh` `.msh` + `baseTexture`/`bumpTexture` +
      `hideFeet/Legs/Shoulders/Hands` layering flags; base player body `creatures/pc/*.msh` + anims),
      but GD's `.msh` is a **custom format (`MSH\x03`) with NO exporter** — `ModelCompiler.exe` only
      compiles *to* .msh. Rendering (live OR pre-rendered static PNGs) requires reverse-engineering
      MSH v3 + a render rig (skeleton/pose/camera/textures) + per-item worn-render batch — a dedicated
      multi-session effort. Static-PNG approach does NOT dodge the cost (mesh RE + render rig is the
      hard part). Note: the inventory icons we already ship ARE static renders of each item *in
      isolation*; GD ships no *worn-on-body* renders. Viable first step if revisited: attempt to parse
      MSH v3 (community Blender importers exist) and render base body + one chest piece as a PoC.

## Known issues / warnings
- Data is an **unverified extract** — numbers are provisional until checked against in-game values.
- Totals surface a curated stat whitelist only (resists, armor, health, OA/DA, attributes); many
  offensive %-damage / speed fields exist on items but aren't in the totals table yet (they DO feed
  the trait derivation). Expand `STAT_META` in `build-data.mjs` as the totals view grows.
- Off-hand slot accepts caster off-hands + shields but does not yet enforce main-hand compatibility
  (2H should disable off-hand; dual-wield rules). Deferred to P1.
- `ring2` shares the `ring` pool with `ring1` (correct); no per-slot uniqueness rule yet.
- Analytics beacon in `index.html` is ACTIVE (enabled at public release; shared github.io token).

## Session log
- 2026-12-22 [gd] Skill card fix (app.js, styles.css). What changed and why: user's phone screenshot showed a locked skill's card with a live + (its refusal went to the hidden overlay footer) and a garbled − (tap left the generic button:disabled:hover 9-slice fill on it); one shared addBlock() check now disables + and prints the reason on the card (mastery level, prerequisite, no points), disabled steppers ignore pointer events; pushed live.  Open after this session: nothing.
- 2026-12-22 [gd] PLAN C7b: Inquisitor complete, all 15 unit write-ups signed off; D-035, D-036. What changed and why: user reviewed the last 8 Inquisitor units; code traces settled Arcane Empowerment (received buffs count like gear, reach Rebuke), Ranged Expertise (on/off switch, pooled like gear), Deadly Aim (no mid-buff refresh, next crit restarts it); the shared model now reads debuff auras, Elemental RR and modifier-of-debuff RR game-wide (gap 419427e3 closed, 14 guide notes corrected, guides rebuilt and live); briefs gained RR wording, boost units, weapon pool facts, damage-first and one-point-carrier stance.  Open after this session: next mastery's units, all nodes in one session (user); Storm Spread dual-pistol count still parked; Olexra's Flash Freeze reads as 125% Fire RR in the model (defensiveFire on its freeze debuff), worth a check.
- 2026-12-21 [gd] PLAN C7b: all 7 Inquisitor actives drafted. What changed and why: user asked to re-check the settled unit drafts against the patched data (only Artifact Handling changed: +1 rune charge, packet tool now counts charges) and finish the actives; Inquisitor Seal and Horn of Gandarr drafted; a code trace (CreateAndLoadSkill) showed a pet-side modifier attaches to the skill before it, so Arcane Empowerment buffs you inside the seal and the seal deals Fire only; fixed in the shared model (pet-side modifiers no longer count as the summon's own skills, pet-link debuffs carry values), guides rebuilt; watch_task.ps1 status format documented.  Open after this session: user review of Seal and Horn drafts, then the standalone passives and auras; Runic Seal's seal-side record (deflect) needs an in-game check; Overview's 'tree lowers no resistances' (gap 419427e3) after the unit briefs.
- 2026-12-21 [gd] changed 192 files (CONTEXT_MAP.md, GEAR_EDGES.md, MASTERY_EDGES.md, PROCEDURAL_MAP.md…)
  What changed and why: user's stripped-character screenshots showed lines and numbers the app lacked; the cause was the 2026-12-15 patch (records never re-extracted; new reextract_records.py / reextract_job.cmd) plus three line kinds the app never printed (pass-through, pet-modifier charges, refresh lines), all fixed game-wide and live (c29cb6e).  Open after this session: shot.py hover capture (gap 982ae9e0).
- 2026-12-21 [gd] HL-6 proposed, D-034 (PRD.md, DECISIONS.md; other changed files are earlier uncommitted work). What changed and why: user wants route highlights to show item fit at a glance (every line lit = 100% match), so HL-6 lists every stat the build wants (resistances, DoT, OA/DA, Physique + Spirit always, Cunning when used) and D-034 drops the keep-lists-short rule.  Open after this session: build HL-6 in tools/highlights.mjs; the other uncommitted app changes (tooltip_lines.mjs, build-data.mjs, css) were left as found.
- 2026-12-21 [gd.app] PLAN C7b in progress; D-029..D-033. What changed and why: user started the unit-brief deep dive on Inquisitor; built tools/unit_packets.py (facts packet, JSON brief, paired table per unit), settled the brief template with the user and drafted 5 of 7 actives, closing mechanics by code trace (PROCEDURAL_MAP §12-14; pets/monsters builders now read every skillNameN).  Open after this session: user comments on the rune drafts, then Inquisitor Seal + Horn of Gandarr after the parallel data rebuild (re-run unit_packets.py, refresh write-up hashes); dossier misses Death Sentence's resistance cuts (gap 419427e3, needs the full rebuild).
- 2026-12-21 [gd] changed 1 files (_gd_extract/CONTEXT_MAP.md). What changed and why: user confirmed in game (Word of Agony) that +% damage scope follows its source, not always global; the calc already modelled it (gd_roles.py, app.js onSheet), the extract note was wrong and is corrected, plus gd brief line + glossary term "Damage bonus scope". Open after this session: nothing.
- 2026-12-21 [gd] UX-28, DAT-40, DAT-42, DAT-43 built; D-025, D-026. What changed and why: user asked to split weapon pool skills out of the guides' Always-on section (UX-28) and bind celestial powers to the default attack and gear-granted skills (DAT-40, unbound 68 -> 2); in-game dual-pistol checks (1.41 / 1.44 APS, Bursting Round one fireball, Chilling Rounds two projectiles) set DUAL_WPS_PROJ and a pistol pair check in plan_gear (DAT-42); user ruled dual wield general, not pistol-only, and that a 1H + shield route with no shield skill may go dual when lanes stay (D-026): dual_variant() re-plans with Dual Blades / Implements of War and keeps a 2%+ win, 6 routes switched. New tool: tools/score_hands.py. Census: two-hander 55, shield 29, dual melee 22, caster off-hand 20, dual pistols 5; checks 0 / 0 / 0. Open after this session: Storm Spread dual-pistol projectile count (parked, counted as 1); Dervish Physical and Fire crusader review; user may exclude spell builds (Evoker Winter caster, Primalist Cold Berserker) from dual_variant.
- 2026-12-19 [gd.app] UX-27, DAT-41 built. What changed and why: user asked that weapon pool skills leave Always-on and sit with the default-attack replacers (single-class Abilities by role now has a Weapon attacks group), and that each pairing open with what the partner gives this class per lane (hitters, boosts, resistance reduction, lanes left bare, then one bar-attribute line). Open after this session: the guides' lower Always-on section still lists weapon pool skills (offered to split).
- 2026-12-19 [gd] DAT-3 finished, DAT-4 on the links; D-024. What changed and why: user asked to give the synergy-graph skill a git history and finish the graph's open items, then chose item links on the item card (1A) and guides rebuilt from the links (2A). skill_vault/synergy-graph is a local-history repo (localgit.py init; init now tracks a skill folder's scripts / references / assets / evals). Extract: graph_rows.py Spirit rows (combatformulas.dbr magical equations, ConvertCombatAttributes @ 0x100ddda0), Elemental + DoT conversion (ConvertDamage @ 0x100de100), item_effects() (3,4xx Epic / Legendary items + relics); graph_rules.py cuts item-item and item-devotion; synergy-graph sg_link indexes producers by leaf (same counts, seconds instead of minutes) and takes `direct_only` (no chains through items). Graph: 548,567 links, 4,308 chains, 0 open. App: build-data writes itemlinks.js (window.GD_IL); app.js worksWithHTML on the item card and picker row; edgeFor() shared by the Synergy drop-down and the pair guides' "How the trees connect" / "Joined by"; combo_dossiers.py pair_links() for the markdown. Open after this session: stacking of same-type resistance reduction (untraced); +skill ranks are not graph rows (the card's +N lines cover them).
- 2026-12-18 [gd] DAT-3 built; D-023. What changed and why: user asked to work on synergy links after closing the power-names item. Extract: tools/skill_bases.py (modifier base, moved from build-data), gd_roles.py (role_of, moved from combo_dossiers), graph_rows.py + graph_rules.py, build_graph.py (--expect graph_expected.json). skill_vault synergy-graph: sg_link `solo` flag (contract + linking rules). App: build-data packs skilltree.links from graph_links.json (old skillEdge / masteryProfile / edges removed); app.js currentEdge / node roles / synergyHTML on the links; FEATURES.synergy on. Decoded: AttackingEnemy @ 0x104329e0 bound-skill check; Cunning slots +0x538 / +0x544 / +0x548 and damage type ids FUN_100e5680. Open after this session: Spirit's damage types (32 open rows), items as graph units, guides on the links (DAT-4), synergy-graph skill folder has no git history (user call).
- 2026-12-18 [gd] UX-26, DAT-24 built; D-022. What changed and why: user paired the two devotion items and chose the full rework with devotions before crafts; build-data powerOf() finds all 63 celestial powers (templateAutoCast, binds by skillTemplates class / skillBlackList), nodes ship cls, app shows the power row + card; combo_dossiers plan_devotions_model() re-picks devotions on the damage model after a pass-1 gear pick (power binding, lane RR, resist gaps incl. set bonuses), gear re-planned, crafts last; new tools/check_devotions.py; full rebuild ~10 min via Task Scheduler (GD_build_all, .jobs/build_all.cmd). Open after this session: DAT-40 (powers on default attack / gear skills, 68 unbound), W_RES 0.2 tuning, partial constellations for the last 1-2 points.
- 2026-12-18 [gd.app] UX-25, UX-20 built; DAT-25 closed. What changed and why: user approved every open item and asked for related / small ones in logical order. build-data.mjs ships characterLevelReqReduction (STAT_META group misc); app.js effLevelReq (Item::AreRequirementsMet 0x1029ba10: rounded percent) feeds the gearState fixed point, itemReqs and the picker's level filters (pickLv). combo_dossiers.py LVL_BUNDLES (Grips + 101 items of the same rarity), plan_once(val, bundles) with solve(pin, floor): a bundle must fit whole and beat the plain key; 2 routes changed. Rebuild ~4.5 min (bundles add ~15-25%). openDossier with no mastery renders blankGuideHTML. Checks 0 / 0 / 0, headless tests (Grips on / off, route preview, blank guide). Open after this session: UX-26 + DAT-24, DAT-3, OPS-3, UX-21; in-game checks (highlights file, dual-melee off-hand hits, WPS from both pistols).
- 2026-12-18 [gd.app] HL-1..HL-5 built (chunk C6, D-019). What changed and why: user asked for tooltip stat highlighting in the app instead of Rainbow Filter. Engine.dll decompiled (_gd_extract code/engine, run_engine.bat via Task Scheduler): GraphicsFont2::ProcessCharacter reads {^X} case-insensitively into a 22-colour table -> _gd_extract tools/text_colors.py (text_colors.json, light / dark pairs, route roles). tools/highlight_stats.py: 314 picks from the attribute classes + skill cost / cooldown + armour, keyed like tooltip_lines.mjs; tools/refresh_text.py re-extracts Text_EN.arc from the install (17 lines had drifted). App: tools/highlights.mjs -> highlights.js (stats, colours, one list per route from guide.glance.lanes); app.js STAT HIGHLIGHTS section (Manage highlights, Download file, save / share / route keep, tipLineHTML colours); header 2x2 on phones. The work went live inside the peer commit 6e8ac49 (swept by git add -A); ae35e01 set the route colours and dropped a stray _shot page. Then in-game tests proved Grim Dawn 1.3 reads no loose text files (log: none of 6 folders loaded; LoadTags reads Text_EN.arc archives newest first, the first copy of a tag wins), so D-021: apply_highlights.cmd (Download installer) patches the list into gdx3 Text_EN.arc with one backup; verified in game (ec7f343). Kit: _serve.serve(app_dir, pages) serves the shot / flow / overflow harness from memory. Open after this session: nothing for HL; re-run the installer after game patches.
- 2026-12-18 [gd.app] CRAFT-3, DAT-39 built; D-020. What changed and why: user chose resistance-gap filling and DAT-39 now. combo_dossiers.py fill_crafts() runs after plan_gear's damage crafts (resist_of / resist_gaps / craft_general, RESIST_PEN from DATA difficulty Ultimate); craft_for ranks defensive crafts below lane ones; guide prose says every item but a relic takes crafts. fx_of counts offensiveDamageMultModifier into tot (x chance), build_profile adds kids' weaponDamagePct to the base. Results: 0 empty craft slots but relics; 15 weapon picks changed; Mindwarp 25 routes; checks 0 / 0 / 0. Open after this session: set-bonus resistances in the tally (with DAT-24), UX-25, UX-26, UX-20, DAT-25, OPS-3, UX-21.
- 2026-12-18 [gd.app] DAT-30, DAT-38 built; DAT-39 proposed. What changed and why: user approved the top open items. combo_dossiers.py fam_cooldown() applies a modifier's unconditional skillCooldownReduction (hotbar_forms, main_cd, fam_cd, build_profile), the 'only with' listing names the modifier's weapon; tooltip_lines.mjs SKILL_ATTR prints SkillAttributeVal/Mod cooldown, energy-cost and Onslaught lines with their chance; app.js TIP_HIDE no longer hides them. Item skills: controller() reads itemSkillAutoController from the raw extract; granted_buffs() folds on-attack self buffs into fx_item at their uptime (A_NOM = 2 attacks/s); granted_attacks() gives on-attack procs ('onatk', chance, cd) which build_damage fires at all attack uses x chance capped by 1/cd; other triggers 0.1 proc, never a button. 62 weapon picks changed (33 main hand, 29 off-hand). New tools: compare_main.py, item_routes.py. Open after this session: CRAFT-3 (user question: defensive fallback by resist gaps), DAT-39, then UX-25, UX-26, DAT-24, UX-20, DAT-25.
- 2026-12-18 [gd.app] UX-23, UX-24 built; D-018; UX-26 proposed. What changed and why: user picked UX-23/24 and ruled the open questions (D-018); preview row moved into the class panel with a saved guide link; every Grants / +N line links by record (data.js grants table + autoText from tagAutoSkillCondition, short skill paths), role tags and gear-blue / over-cap marks; guides place the loadout's granted skills after gear (place_grants, loadout_grants shared with gear_ranks); +N matched by record fixed Olexra's Flash Freeze ranks on 32 items; dossier 'via' order made deterministic. Open after this session: DAT-38 (score grants by trigger), DAT-30, CRAFT-3, UX-26; the +N over-cap dim is untested in a live case.
- 2026-12-18 [gd.app] DAT-35, DAT-36, DAT-37, DAT-32 built; D-017. What changed and why: user asked to close everything speed related. build_damage follows D-016 (summed base speeds, x0.5 dual melee, 200% cap on attack and cast speed, dual animation sets, per-hand hits, one weapon pool roll capped at 100%) and D-017 (each skill plays its own animation from anm_malepc.dbr; cooldown skills take that time from the main attack; CD_CAP gone). _gd_extract tools/attack_anims.py now records every skill animation (314) with rate and hit events. Two pistols in 7 routes (was 0), shields 53 -> 42, 68 of 131 routes changed a weapon; Mindwarp main hand 15 -> 33 (flagged for review). Checks 0 / 0 / 0. New tool: tools/check_hand_census.py. Open after this session: DAT-38 (item-granted skills by trigger: Mindwarp scored as a small attack, its always-on Physical/Pierce-to-Aether buff missed), then the rest of the open list (DAT-30, CRAFT-3, UX-24, UX-23, UX-25).
- 2026-12-18 [gd.app] DAT-29, DAT-31 built; DAT-35..37 proposed; D-015. What changed and why: user saw guides pick a lower-rarity weapon for no visible reason; gear is now scored by the damage per second it adds to the finished build (weapon and gear flat damage through % weapon damage, elemental base damage and full ranges, gear conversions build-wide as Game.dll does, attacks per second from the game's own formula verified on an in-game Howdah tooltip, weapon pool procs by chance per attack, item skill modifiers and granted skills), and weapon cards show real Attacks per Second, base damage ranges and Armor Piercing in the game's order. Open after this session: DAT-35 dual-wield factors, DAT-36 speed cap, DAT-37 cooldown time cost; my level-100 cap on items (CHAR_LEVEL) predates UX-25 (Fewmet Grips make level-101 items wearable), so UX-25 should revisit it.
- 2026-12-18 [gd.app] Open-item research, no code changed. What changed and why: user listed open items to document for a head start; researched and recorded DAT-30 (Tremor cooldown), UX-23 (preview buttons), UX-24 (granted / +skill links), CRAFT-3 (empty component / augment slots), UX-25 (level 101 = Fewmet Grips requirement reduction, approved), DAT-32 (off-hand scored, not a hand rule, approved), D-016 dual wield / weapon pool rule with DAT-35 / DAT-36 approved; game code in _gd_extract PROCEDURAL_MAP §9 addendum and §10.  Open after this session: user answers for DAT-30, UX-23, UX-24, CRAFT-3 (docs/OPEN_ITEMS_2026-12-18.md); in-game checks for dual-melee off-hand hits and one weapon pool skill from both guns; Dervish crusader review after the build.
- 2026-12-18 [gd.app] DAT-27 + DAT-28. What changed and why: user asked that single-class references drop prose about intent (term definitions, what a good pairing is, the helps / hurts bar verdict, the whole-tree cost) and that guide builds honour weapon slots and one main attack. leads() / bar_lead / pair_lead / pair_attr_text trim for single only; app.js drops the verdict tag. route_guide: lock() reads hand-state flags (skill_loadouts), narrows() keeps optional points on the build's own weapon, the fill and ranked rest hold one main attack (cooldown counted with modifiers), WPS locked beside a non-replacer main attack; one_each drops route-text WPS or the attack, whichever the route names second. check_route_weapons.py now checks the suggested fill, main attacks and WPS: 29 -> 0.
- 2026-12-18 [gd.app] UX-22 + DAT-26. What changed and why: user asked that the app default to Ultimate and the most skill points, and that builds use the extra points. state.difficulty defaults to Ultimate; SAVE_VERSION 4 (older saves load on Ultimate, since Normal was only ever the default). point_split (combo_dossiers.py) and routeBuild (app.js) now spend the remainder in the same order: bars to 50, prerequisites to full rank, plan.more (the ranked optional paths the fill left out, then passives / auras / buffs / curses and their plain modifiers). Verified: check_route_points.py 131/131, weapon + gear-floor checks clean, flow.py previews 248 / 248.
- 2026-12-18 [gd.app] DAT-22 mastery references. What changed and why: user asked that single-class guides stop being route lists (one class alone is a weak build) and become references for the mastery. combo_dossiers.py mastery_reference() adds D.ref (roles, abilities across lanes, bar path from the bar record's per-level arrays, nine pairings with the partner bar's help or hurt on the gear's main attribute, measured on the pair's route loadouts); main() builds a single's pairings on demand for --only. floor_items() is the one rule for max-level gear, shared with check_gear_floor.py. app.js renders the sections and a per-pairing button to the pair's guide. Single routes retired from dossier_notes.json; checks read routes with .get. Open after this session: DAT-26 (20 pair routes leave points unspent), DAT-24, UX-20, the gunslinger's 3 armour pieces.
- 2026-12-18 [gd.app] UX-17 + UX-16 + DAT-16 + UX-18 + DAT-17. What changed and why: user flagged that gear thought unreachable may be reachable through other items' attributes (stat sticks). Game code (AreRequirementsMet @ 0x10215c10, AttributesHaveChanged @ 0x102162f0) checks the live attribute, so requirements now count gear, set bonuses, mastery bars, skills and devotions (the last three were also missing), never an item's own bonus (D-013); worn gear that falls short is Inactive. Sets: shipped per tier from sets.json (ItemSet::SkillAugmentInstall @ 0x102bb5a0 indexes by worn count), counted in totals and skill ranks, shown on every set item's card in the game's set colours (ItemSet* roles via build_ui.py). Picker: sortable columns, level range opens on L-6..L. Skill points: table read one level early (238) fixed to 237 (level-up FUN_1021a110 reads newLevel-2) + quest points per difficulty (wiki, user) = 248. Guides: bars + earlier picks pay requirements, attribute points for gear fell 98.1 -> 93.4 on average and loadouts moved to level-94 legendaries; Chaos convert routes one main attack; hotbar no longer adds a no-main-attack sentence after a main attack. Kit: pe_dis.py reads 32-bit PE. Open after this session: DAT-18.
- 2026-12-18 [gd.app] UX-14 revised: build first, gear second. What changed and why: user chose maxing skills with points and taking gear ranks as a bonus past full rank, with gear picked after the skill allocation and skill ranks only one factor in item choice. Point savings removed (Commando Physical core back to 137); item scoring ignores ranks past a skill's gear cap; the guide shows ranks that count and how many go unused. Open after this session: nothing.
- 2026-12-18 [gd.app] UX-15 item requirements + armour class. What changed and why: user pointed out attributes are prerequisites, not spent (the guide loadout already models them as thresholds: the highest requirement per attribute sets the points; the belt gaps came from routes deep in Cunning and Spirit with ~1 point left for Physique), and asked for requirements and armour classes in the picker and item view. Level requirement now reads levelRequirement. Open after this session: requirement checks ignore +attribute gear.
- 2026-12-18 [gd.app] DAT-15 + UX-14 whole, single-minded guide builds with gear skill ranks. What changed and why: user asked that every guide build fill every gear slot, not carry competing main attacks it only means to use one of, and count gear +skill ranks in the point sum and on the nodes. `combo_dossiers.py`: relics.json loaded (relic slot was always empty), filler items by build-wide stats, an attribute look-ahead so late slots (belts) still fit; `one_each()` keeps one main attack and one Exclusive (route text alternatives were being picked); the loadout is planned before the point fill and `gear_ranks()` lowers full-rank cost. `app.js`: `gearRanks()` / `effRank()` feed tree badges, Skills list, tooltips, totals, the points line and Preview build. Open after this session: set bonuses with +skills are not counted (no set data in the app); the +skill rules (needs a point, no mastery bar) are the game's known behaviour, the applying code in Game.dll is not traced.
- 2026-12-18 [gd.app] UX-12 preview-bar guide button + UX-13 item picker. What changed and why: user asked to reach a previewed route's guide from the preview bar ("Read the <route> guide") and for a phone-friendly picker (filters pinned, rows expand in place, equipped view with live component/augment, Unequip back to search, no View details).  Open after this session: nothing.
- Older entries (before 2026-12-17): docs/progress_archive.md
- 2026-12-18 [gd.app] DAT-23 build priority Masteries > Gear > attribute dump. What changed and why: user asked that guides fill every slot at max level before attributes go to damage. `plan_gear` (combo_dossiers.py) wraps its per-slot pick in run(cap) and searches attribute splits (bound() estimate, top 60 run) with key: slots filled, main hand at 94, slots at 94, level shortfall, score, spare points; `gear_why` names a fallback's cost. Fallbacks 45 -> 3; full rebuild ~67 s (was ~60 s). check_gear_floor.py added; its first draft read only route skills and so misread kept medals as fallbacks (route extras count too). tools/__pycache__ untracked. Open after this session: DAT-25 (e) single-class point spend, DAT-22, DAT-24, UX-20, the gunslinger's 3 armour pieces.
- 2026-12-18 [gd] DAT-25 (e) check. What changed and why: answered (e), a single mastery holds 389-402 points so 248 always fit; recorded in PRD Status a side finding that 44 of 161 guide routes leave points unspent (point_split stops at the route's wanted skills), no code change.  Open after this session: user restarts the DAT-25 topic; DAT-22, DAT-24, UX-20, the gunslinger's 3 armour pieces.
- 2026-12-21 [gd.app] DAT-44..DAT-52 proposed, D-027, D-028, PLAN C7a..C7f. What changed and why: user walked through how dossiers are made (deterministic sections vs authored Strategy) and set a new direction: one section spec per page type (single / combo, own intent and briefs), template leads dropped for brief-fed agent prose, internal write-ups for every chain and standalone node with optionality and lane changes, one-guide rebuild, md sync check, evidence for every prose claim kept in the markdown; one session per guide, several drafts; IDs moved up one after a parallel session took DAT-43.  Open after this session: C7b on Inquisitor (unit facts packets, unit brief template DQ-10, unit drafts), smallest units first and working up.
