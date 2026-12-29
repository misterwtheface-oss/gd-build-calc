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
- 2026-12-29 [gd] Transmuter swap, D-055 (6). What changed and why: the user ruled that a conversion is a simple replacement of existing lanes; the packet now records what each transmuter drops and gains (Gravechill: Aether -> Cold, Vitality untouched; Volcanic Might: Physical + Internal Trauma -> Fire + Burn) and the page line shows only that.
- 2026-12-29 [gd] Effect ownership moved into the unit data, D-055 (5). What changed and why: the user asked to fix ownership at the source so future sessions are not confused; unit_packets.owners_of writes identity.owners (by lane and by damage type), single_page.py reads it, the unit brief gains an ownership mustCover line, lexicon term 'Effect ownership'. Data fixes found on the way: pet party auras, attack-local summon modifiers, Spectral Binding's lost cuts, Cadence's Internal Trauma. Write-ups unchanged and re-stamped; prose draft 3 by 18 agents.
- 2026-12-29 [gd] PLAN C7c draft 2, D-055. What changed and why: the user ruled on draft 1: class name opens each combo, a single page frames combos as this mastery leading, every-lane skills appear unless a stronger narrower one fills the role, and the data must credit each effect to the node that owns it (Field Command showed all damage that only Squad Tactics gives). single_page.py now reads ownership per node from the records (all_pct / pet_bonus / retal_of from unit_packets, rr per node from the packets; an attack's own modifier stays local) and shows 'with <node>' in lane presence, categories, combo backers; combo rows only this mastery's primaries; rr_compete notes which flat cut counts. Unit packets untouched (signed write-ups stay fresh). Second agent batch wrote draft 2; tools/prose_review.py collects a batch (journal -> review md, checks, --install).
- 2026-12-29 [gd] PLAN C7c single-page prose draft 1, D-054. What changed and why: the user, going on a flight, lifted the one-mastery-per-session rule for this pass and asked for agents, three each, with the deltas reviewed. A workflow ran 30 drafters and 10 reviewers (one per mastery); each reviewer compared the three drafts against the brief, listed unsupported claims (6-11 per mastery, mostly tree-wide claims read from a table's backer list, 'adds' for a boost, missing gear-focus lanes) and wrote the merged draft. Merged drafts installed, `check` green, singles.js built and pushed. `single_page.py check <M> --file <draft>` added for draft validation. Report: docs/single/REVIEW_prose_d1.md (open questions + suspected facts gaps, see PRD Status).
- 2026-12-26 [gd] PLAN C7g gear brief template, D-052 (logged 2026-12-28; the session ended unlogged). What changed and why: gear_packets.py now writes a .brief.json beside every gear packet (item and set briefs, skillTerms from the linked unit write-ups, set stepAdds = what each bonus step adds over the running total); new tools/gear_writeup.py checks drafts (lines per tier/step, length, banned wording) and writes write-ups + REVIEW.md. 8 sample sets drafted (docs/gear/set/drafts.json, draft 1). Open: user review of the 8 samples, then the remaining sets and items. Review started 2026-12-29, then paused by the user until the mastery dossiers are fixed: Bloodmane marked "needs changes" (no detail yet); the rest not yet answered. Errors found in the drafts against the packets: Korvan's 4-piece line leaves out the Blood of Dreeg modifier (Acid, -4 s cooldown, +5% heal), says Eye of Reckoning "adds Poison" when it adds Acid + Poison, and attaches the set-wide 30% Lightning to Acid to Eye; Gloom Knight leaves out Petrify (Markovian's, Avalanche), Avalanche's Pierce to Acid, Markovian's +1 target and the Shears' life leech. gear_writeup.py now prints "1 piece".
- 2026-12-25 [gd] PLAN C7b finished by agent batch (D-051), Ruling D-050. What changed and why: the user asked to run the last six masteries in agent batches with the main session adjudicating and Rulings raised to them; 6 agents drafted 92 units, every call was settled against D-027..D-049 and the signed-off precedents (docs/units/ADJUDICATION_2026-12-25.md); one Ruling: a link is core because it strengthens a base lane, not because it adds a type (D-050). The agents exposed ~25 packet bugs (forms' granted attacks missing, dualWieldOnly / shieldNoRanged, buff conversions, pet bonus links, misread classes, hard-cap values), all fixed in unit_packets.py plus ranked cooldowns; a recheck round updated 15 new units and one signed-off text (Ranged Expertise's flat Pierce list). All 148 write-ups current. Open after this session: 10 code traces in the log (Wrath of Agrivix retaliation multiplier, charge scaling, Onslaught stacks, sparkMaxNumber, Heart of Wrath ticks, Reap Spirit weapon damage, Ill Omen first targets, dualWieldOnly switch, Grasping Vines ticks, Mark of Torment reflect); next PLAN chunk C7c/C7d.
- 2026-12-24 [gd] Tree branch lines. What changed and why: the user saw Bloody Pox's line run into Focused Gaze and none reach Fevered Rage. An off-row transmuter's turn was drawn halfway between base and transmuter, which for a transmuter two columns out sits on the middle column's node; it now turns mid-gap just left of the transmuter's column, where the game's onbranch piece is (Occultist x3, Nightblade, Oathkeeper moved; adjacent ones unchanged). Same pass found Ring of Frost given to Phantasmal Blades: the extract's skill_bases stem rule missed numbered '_mod0' names; fixed, graph rebuilt (+487 Ring of Steel unit edges, nothing else moved).
- 2026-12-24 [gd] PLAN C7b Occultist walk finished. What changed and why: the user signed off the last 6 Occultist units (Blood of Dreeg's Aspect now says its bonuses reach pets and allies; Hellhound uses the game's 'Generate Additional Threat' and names Consecrated Blade's pet conversion) and the recheck of 8 units the tooltip work had changed: three gained 'Retaliation added to Attack' in their texts, five changed only in display. unit_writeup.py --stale now lists the moved table lines so a recheck needs no hand diff.
- 2026-12-24 [gd] PLAN C7g gear packets, D-048, DAT-53. What changed and why: user asked for the deterministic gear tables now, prose later, wired to the mastery unit briefs so they connect as units get written. Built tools/gear_packets.py (families with tier deltas, sets as units, modifier kinds, proc triggers, combo signals, stat profile with hit / over-time sides) and unit_packets.members() / unit_index() (one copy of unit boundaries; Berserker form abilities join their form's unit). Output unchanged for existing units (checked with a fixed hash seed). D-049: a + to a whole mastery names the item's main mastery and weighs level x the typical nodes a build invests there (median over the combo plans, ~4-5.5 of 30-33; node count kept as the ceiling); combos rank both boosted > main mastery + skills > skills from both. Open after this session: gear brief template and prose (after C7f); a small set of rare modifier fields still read 'other'.
- 2026-12-24 [gd.app] PLAN C7c single page, D-047. What changed and why: the user set the single-mastery page layout (Lane presence, Overview, Skill categories, Mastery combo briefs); written into DECISIONS (DQ-8 answered, DQ-9 partly), PRD, PLAN and the new spec docs/SINGLE_PAGE_SPEC.md, planning only.  Open after this session: the spec's open list (overlap measure, combo table columns, fate of the DAT-22 sections), then the combo page layout (DQ-4, DQ-5).
- 2026-12-23 [gd] PLAN C7b Occultist walk, D-046. What changed and why: 5 units signed off (Curse of Frailty, Bloody Pox, Dreeg's Evil Eye, Sigil, Doom Bolt draft 2). The user spotted that Consecrated Blade's text had no pet reference: the packets had not been rebuilt since the tooltip work and unit_packets.py read pet bonuses only on non-transmuter buffs. Now every node's 'Bonus to All Pets' sits in its table and a pet conversion / flat damage links to the pet units; --stale rebuilds packets in memory, which also flagged 8 signed Soldier / Demolitionist units for a recheck. Open: Witchfire draft 2 and the 5 remaining Occultist units, the 8 rechecks.
- 2026-12-23 [gd] Grim Dawn Lexicon built (_gd_extract/LEXICON.json, 1292 terms, now the gd glossary). What changed and why: user wanted every game term a session needs in one place; seeded from the old glossary + labels, 4 agents drafted the game layer (combat, character, items, world/tools), merged with new lexicon.py fold/import and _gd_extract/tools/build_lexicon.py; found and fixed in docs that "+% to All Damage" adds per type (only "Total Damage Modified by X%" is the separate multiplier, PROCEDURAL_MAP §1) and that the Shattered Realm is gdx2; unit_packets.py now reads the unit glossary from the lexicon (tag "units"). Open after this session: the calc still pools +% All Damage into the Total Damage stage (combo_dossiers.py:2663, unit_packets.py:651; gap 30b256cb).
- 2026-12-23 [gd] PLAN C7b Occultist drafted, then C8 tooltip parity; D-045. What changed and why: Occultist is the first tree with real pets and the packet tool read the raven's own +% passive as a boost to all your skills; user set pets as their own lane (pet bonuses, not your +%; enemy RR serves them), unit_packets models it, reads petBonusName, Bloody Pox's contagion (code trace, PROCEDURAL_MAP §22) and Sigil's once-per-second ground; enemy "reduced Physical / Elemental damage" was mis-read as RR (combo_dossiers RE_RR). User then pivoted to an in-game review: 321 screenshots transcribed by 10 agents, diffed against the app's own cards (tools/tip_dump.py, tip_compare.py): tree lines now follow skillConnectionOn (Ulzuin's Chosen line removed), cards gained Bonus to All Pets (extract tools/build_petbonus.py), pet Health / Energy, Summons, retaliation added to attack, game wording; 168 / 311 match. Deployed d07d4d3. Open after this session: game numbers beside raw (user chose both), one-off lines, Occultist walk from Curse of Frailty, the full guide rebuild (GD_build_all) to commit.
- 2026-12-23 [gd] PLAN C7b Demolitionist finished: last 4 units reviewed and signed off, Mortar Trap d5 re-signed; D-044. What changed and why: user set Temper's reach (its +% fits every Physical / Pierce / Internal Trauma / Retaliation skill of the tree), asked whether Blast Shield fires whole (code trace: one gated buff, timer from the trigger, PROCEDURAL_MAP §21), and moved the unit glossary into the general gd glossary so terms surface in any session (unit_packets.py reads terms flagged 'units'); OA/DA debuffs framed as the inverse stat in two new terms. Last session's uncommitted tool and guide changes committed with this one.  Open after this session: nothing for the Demolitionist; next is the next mastery's units (all nodes in one session); Menhir's Will heal split still open (gap a739bfd5).
- 2026-12-22 [gd] PLAN C7b Demolitionist: all 11 units drafted, 7 reviewed and signed off with the user; D-042, D-043. What changed and why: user walked Fire Strike through Blackwater Cocktail and set new rules: a transmuter re-types the chain and is viable only for a build wanting every kept lane plus the new one (D-042), 'no gear flat damage' sentences dropped everywhere as glossary knowledge (D-043); code traces settled fragments (each bursts for the full hit), Mortar Trap rate (about 1 shell/s, Big One every 7 s, 1/2/3 mortars at ranks 1/17/24), one debuff per source on a foe (mines, seals count once) and burning ground (one hit per second, grounds stack hits) in PROCEDURAL_MAP §17-20; packet tool reads shared multi-parent modifiers, removed effects, cooldown reset chance, blast radius; guide model reads pet-modifier +% and RR (guides rebuilt); unit_writeup.py gained --digest and a stale-packet warning; attack_anims.py --header reads FX.arc.  Open after this session: review Flame Touched (presented, Temper framing question open), Vindictive Flame, Blast Shield, Flashbang; Mortar Trap draft 4 not explicitly re-signed; gd-build-calc tool + guide changes uncommitted unless this wrap-up's push went through.
- 2026-12-22 [gd] PLAN C7b Soldier: all 19 units drafted and reviewed with the user; D-037..D-039, D-041. What changed and why: user walked every Soldier unit and set the framework (supported packages not build advice, Weapon and Retaliation lanes, one shared glossary incl. attributes / OA / DA / Armor / Constitution / Aura, per-node reach after a code trace showed auras reach pets, Defence lines and tank builds), then asked that +% to all damage count everywhere: unit packets and the guide model now read it as a boost (no lane weight where a tree deals nothing; guides rebuilt, route plans shifted toward these skills); new tools/unit_writeup.py; ctx router no longer switches on a two-letter typo.  Open after this session: the guide rebuild and tool changes are uncommitted in gd-build-calc and need the user's go-ahead to push (the auto-mode check blocked it); Menhir's Will heal split (gap a739bfd5, Ghidra round); Inquisitor Seal's +% all buff is still unread by the guide model (pet-skill record).
- 2026-12-22 [gd] OA/DA deep dive; D-040. What changed and why: user asked how much Offensive / Defensive Ability is worth; the game's hit formula (combatformulas.dbr + CalculateDamageModifier) was confirmed and both stats entered the unit-brief glossary as two-stage terms (OA: hit chance, then uncapped crit; DA: no crits taken, then avoidance to the 55% / 0.79x floor); PROCEDURAL_MAP §3 gained the PTH equation and the glancing-hit rule. Open after this session: the unit_packets.py glossary edit sits uncommitted alongside the Soldier pass's uncommitted work, to be committed with it.
- 2026-12-22 [gd] Skill card fix (app.js, styles.css). What changed and why: user's phone screenshot showed a locked skill's card with a live + (its refusal went to the hidden overlay footer) and a garbled − (tap left the generic button:disabled:hover 9-slice fill on it); one shared addBlock() check now disables + and prints the reason on the card (mastery level, prerequisite, no points), disabled steppers ignore pointer events; pushed live.  Open after this session: nothing.
- 2026-12-22 [gd] PLAN C7b: Inquisitor complete, all 15 unit write-ups signed off; D-035, D-036. What changed and why: user reviewed the last 8 Inquisitor units; code traces settled Arcane Empowerment (received buffs count like gear, reach Rebuke), Ranged Expertise (on/off switch, pooled like gear), Deadly Aim (no mid-buff refresh, next crit restarts it); the shared model now reads debuff auras, Elemental RR and modifier-of-debuff RR game-wide (gap 419427e3 closed, 14 guide notes corrected, guides rebuilt and live); briefs gained RR wording, boost units, weapon pool facts, damage-first and one-point-carrier stance.  Open after this session: next mastery's units, all nodes in one session (user); Storm Spread dual-pistol count still parked; Olexra's Flash Freeze reads as 125% Fire RR in the model (defensiveFire on its freeze debuff), worth a check.
- 2026-12-21 [gd] PLAN C7b: all 7 Inquisitor actives drafted. What changed and why: user asked to re-check the settled unit drafts against the patched data (only Artifact Handling changed: +1 rune charge, packet tool now counts charges) and finish the actives; Inquisitor Seal and Horn of Gandarr drafted; a code trace (CreateAndLoadSkill) showed a pet-side modifier attaches to the skill before it, so Arcane Empowerment buffs you inside the seal and the seal deals Fire only; fixed in the shared model (pet-side modifiers no longer count as the summon's own skills, pet-link debuffs carry values), guides rebuilt; watch_task.ps1 status format documented.  Open after this session: user review of Seal and Horn drafts, then the standalone passives and auras; Runic Seal's seal-side record (deflect) needs an in-game check; Overview's 'tree lowers no resistances' (gap 419427e3) after the unit briefs.
- 2026-12-21 [gd] changed 192 files (CONTEXT_MAP.md, GEAR_EDGES.md, MASTERY_EDGES.md, PROCEDURAL_MAP.md…)
  What changed and why: user's stripped-character screenshots showed lines and numbers the app lacked; the cause was the 2026-12-15 patch (records never re-extracted; new reextract_records.py / reextract_job.cmd) plus three line kinds the app never printed (pass-through, pet-modifier charges, refresh lines), all fixed game-wide and live (c29cb6e).  Open after this session: shot.py hover capture (gap 982ae9e0).
- 2026-12-21 [gd] HL-6 proposed, D-034 (PRD.md, DECISIONS.md; other changed files are earlier uncommitted work). What changed and why: user wants route highlights to show item fit at a glance (every line lit = 100% match), so HL-6 lists every stat the build wants (resistances, DoT, OA/DA, Physique + Spirit always, Cunning when used) and D-034 drops the keep-lists-short rule.  Open after this session: build HL-6 in tools/highlights.mjs; the other uncommitted app changes (tooltip_lines.mjs, build-data.mjs, css) were left as found.
- 2026-12-21 [gd.app] PLAN C7b in progress; D-029..D-033. What changed and why: user started the unit-brief deep dive on Inquisitor; built tools/unit_packets.py (facts packet, JSON brief, paired table per unit), settled the brief template with the user and drafted 5 of 7 actives, closing mechanics by code trace (PROCEDURAL_MAP §12-14; pets/monsters builders now read every skillNameN).  Open after this session: user comments on the rune drafts, then Inquisitor Seal + Horn of Gandarr after the parallel data rebuild (re-run unit_packets.py, refresh write-up hashes); dossier misses Death Sentence's resistance cuts (gap 419427e3, needs the full rebuild).
- 2026-12-21 [gd] changed 1 files (_gd_extract/CONTEXT_MAP.md). What changed and why: user confirmed in game (Word of Agony) that +% damage scope follows its source, not always global; the calc already modelled it (gd_roles.py, app.js onSheet), the extract note was wrong and is corrected, plus gd brief line + glossary term "Damage bonus scope". Open after this session: nothing.
- 2026-12-21 [gd] UX-28, DAT-40, DAT-42, DAT-43 built; D-025, D-026. What changed and why: user asked to split weapon pool skills out of the guides' Always-on section (UX-28) and bind celestial powers to the default attack and gear-granted skills (DAT-40, unbound 68 -> 2); in-game dual-pistol checks (1.41 / 1.44 APS, Bursting Round one fireball, Chilling Rounds two projectiles) set DUAL_WPS_PROJ and a pistol pair check in plan_gear (DAT-42); user ruled dual wield general, not pistol-only, and that a 1H + shield route with no shield skill may go dual when lanes stay (D-026): dual_variant() re-plans with Dual Blades / Implements of War and keeps a 2%+ win, 6 routes switched. New tool: tools/score_hands.py. Census: two-hander 55, shield 29, dual melee 22, caster off-hand 20, dual pistols 5; checks 0 / 0 / 0. Open after this session: Storm Spread dual-pistol projectile count (parked, counted as 1); Dervish Physical and Fire crusader review; user may exclude spell builds (Evoker Winter caster, Primalist Cold Berserker) from dual_variant.
- Older entries (before 2026-12-17): docs/progress_archive.md
- 2026-12-21 [gd.app] DAT-44..DAT-52 proposed, D-027, D-028, PLAN C7a..C7f. What changed and why: user walked through how dossiers are made (deterministic sections vs authored Strategy) and set a new direction: one section spec per page type (single / combo, own intent and briefs), template leads dropped for brief-fed agent prose, internal write-ups for every chain and standalone node with optionality and lane changes, one-guide rebuild, md sync check, evidence for every prose claim kept in the markdown; one session per guide, several drafts; IDs moved up one after a parallel session took DAT-43.  Open after this session: C7b on Inquisitor (unit facts packets, unit brief template DQ-10, unit drafts), smallest units first and working up.
