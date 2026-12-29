# Grim Dawn Build Calculator

A single-page build calculator for **Grim Dawn**, hosted on GitHub Pages.
Vanilla HTML/CSS/JS — no framework, no build server. Game data is compiled from the
`_gd_extract` datamine into `data.js` (a `window.GD_DATA` global) by `build-data.mjs`.

## Develop
```bash
git config core.hooksPath .githooks   # once per clone: pre-commit re-stamps ?v= cache tokens (never --no-verify)
node build-data.mjs --strict          # compile the datamine -> data.js, copy used art, stamp ?v=, write precache-list.json
python ../_gd_extract/tools/build_graph.py   # synergy links (DAT-3) the build packs; run first when the extract changes
tools/build_job.cmd                   # both, as a Task Scheduler job (~20 min with the guides; see the file's header)
node tools/serve.mjs                  # preview at http://localhost:8080 (stop it when done)
```
Checks (workspace kit, `../tools/app/`): `shot.py` phone screenshots, `flow.py` Back-button traces,
`overflow_check.py` text bleed, `pwa_check.mjs . --no-install` offline.

## Data pipeline
The calculator does **not** vendor raw game files. `build-data.mjs` reads the sibling
datamine `../_gd_extract/` at build time and ships only the subset the SPA uses:

- **Source:** `../_gd_extract/data/tables/*.json` (items, relics, masteries, game_formulas),
  `../_gd_extract/assets/asset_manifest.json` + PNG icons, and `../_gd_extract/labels.json`
  (the display-name boundary — every stat name in the UI comes from here).
- **Shipped subset (P0):** Epic + Legendary equippable gear + relics (~2,950 items), 9 masteries,
  the 13 damage-type/archetype traits, and only the icons those items use (copied into `assets/`).
- **Output:** `data.js` (`window.GD_DATA = { masteries, items, traits, slots, statMeta, difficulty }`).
- Guardrails resolve every trait reference and assert every icon exists on disk; the build
  **refuses to write `data.js`** on any error. Run `node build-data.mjs --strict` before a release.

- **Combo guides (DAT-4):** after `data.js`, the build runs `tools/combo_dossiers.py`, which writes
  `dossiers.js` (`window.GD_DOSSIERS`: one dossier per mastery pair + each tree's skill records) for the in-app
  guide, and a markdown copy per combo to `docs/dossiers/<combo>.md` (private, git-ignored). `--only <Combo>` writes
  one; `--dump <mastery id>` prints how each skill of a tree is classified.
- **Tooltips (DAT-9):** `tools/tooltip_lines.mjs` builds every skill, item and devotion-star line from the game's own
  rules (`data/model/tooltip_attributes.json` in the datamine, made by its `tools/tooltip_attrs.py` from the Game.dll
  decompile) and the game's format strings; raw `scaling` / `stats` stay for the totals.
  Skill lines follow the game's print order (`skillSections` / `skillStoreOrder` in that file); a summon adds its
  pet's "Attributes:" / "Abilities:" block (`petBlock()` in build-data). `node tools/dump_tooltips.mjs [--data <data.js>]
  [--class <name>] [--rank N]` prints every skill tooltip as text: check it against in-game screenshots, or dump the
  committed copy (`git show HEAD:data.js`) and diff to review a tooltip change game-wide.
- **Hotbar split:** main attack = cooldown <= 2s after modifiers (a child's `skillCooldownTime` is added) and no
  `skillActiveDuration` (traps, pools, fields are cast and left: cooldown). A child that crosses the line gets its own
  listing (`cdOnly` / `cdWithout`); a 100% conversion child takes the skill out of the lane it drains (`without`).
- **Single-mastery guides (DAT-6):** the same run builds one guide per mastery (`build(a)`: same sections over one
  tree) into `dossiers.js` `single` and `docs/dossiers/mastery_<name>.md`; `--only Soldier` writes one. Their gear
  merges every pair edge holding the mastery; their devotions are scored on the tree's own top lanes.
- **Dossier prose (DAT-5):** each section's lead paragraph is generated from the same data (`leads()`), so it never
  drifts from the tables. The Strategy block (overview, build routes, watch-outs) is authored per combo in
  `tools/dossier_notes.json`; only exact skill / devotion / item names may be **bold**, and `--strict` fails on any
  bold or core name the game data does not carry.
- **Route build guides (DAT-13):** `route_guide()` walks each authored route through every section (damage, hotbar,
  always-on, debuffs, conversions, pets, weapons and gear, attributes, devotions, skill points): a generated
  assessment plus what the build takes, what to add and what to avoid, from the route's own skills, its named lanes
  and the loadouts its skills accept (`loadouts()`: a Shield / Offhand flag = any one-hander with it). Stored as
  `plans[i].guide` in `dossiers.js` (the app's "Open build guide") and as `## Build guides` in each markdown dossier.
- **Rationale, units, split, gear floor (DAT-18..21, UX-19):** route guide entries carry `m` (the picked modifiers shown with
  their base: War Cry · Terrify) and `r` (a rationale from the records: role, values, modifier, resistance-reduction stacking per
  the Game.dll trace in `rr_stack()`, activation order, uptime, what it was chosen over). `point_split()` mirrors the app's
  `routeBuild()` for the per-mastery totals. `plan_gear` takes max-level gear (`LEVEL_FLOOR`: 94, relics 90); a lower item only when
  no copy reaches it and it modifies a build skill, or as a fallback when nothing at the floor fits the attribute points.
- **Gear floor check (DAT-23):** `python tools/check_gear_floor.py [--list] [--max N] [--only <combo>]` counts guide loadout
  items below max level (94, relics 90): kept on purpose (no higher copy, changes a route skill) vs fallbacks, by slot.
- **Hand census (DAT-32 / DAT-35):** `python tools/check_hand_census.py [--ref <git rev>] [--list]` counts the guide
  loadouts' hand setups (two-hander, + shield, + caster off-hand, dual melee, dual pistols) and, with `--ref`, lists every
  route whose setup or weapons changed against dossiers.js at that revision.
- **Slot scorer:** `python tools/score_slot.py <combo> <route #> <slot> "<item|item>"` plans one combo live and prints
  each candidate's damage gain on that route's finished loadout (with and without its speed) and its non-damage score.
- **Hand setups (DAT-42):** `python tools/score_hands.py <combo> [<route #> [top]]` swaps a route's finished hands for the best two-handers, pistol pairs and one-hander + shield and prints each damage gain (the pair check plan_gear runs where the skills allow two pistols).
- **Route point check (DAT-26):** `python tools/check_route_points.py` sums every route's point split (bars + skill ranks,
  as Preview build spends them) against the level-100 Ultimate budget (248); lists any route off it, exit 1.
- **Gear pick comparison (DAT-29 / DAT-31):** `python tools/compare_gear_picks.py <old dossiers.js> [<new>]` lists every route whose main hand / off-hand changed, with rarity, one- vs two-hander counts and mean attacks per second (old copy: `git show HEAD~1:dossiers.js > old.js`).
- **Main-attack comparison (DAT-30):** `python tools/compare_main.py <from> <to> "<mod>|<mod>" [--only <combo>]` plans each route whose main attack is <from> twice (as is, and with <to> plus the modifiers as the main attack, gear limited to their weapons) and prints both damage figures.
- **Devotion check (DAT-24 / UX-26):** `python tools/check_devotions.py [<dossiers.js>] [--ref <old dossiers.js>] [--list]` checks every route's devotion path against the affinity rule and the 55-point budget (exit 1 on a break) and counts routes under budget, powers with no skill to bind and affinity-only entries; `--ref` lists changed paths. Pass 2 of the guides' devotions is `plan_devotions_model()` (damage model, power binding by `power_targets()`, resistance gaps, D-022).
- **Item route census (DAT-38):** `python tools/item_routes.py "<item>" [<dossiers.js>]` lists the guide routes that equip an item, with slot and damage types.
- **Gear score explainer (DAT-29 / DAT-31):** `python tools/explain_gear.py <id a> <id b> [--top N] [--items "Name" ...]` shows, per route of a pair, the attacks the damage model sees (main / cooldown / weapon pool / proc), the picked main hand and the top candidates with their damage gain; `--items` breaks a weapon's damage per second down per attack.
- **Route weapon check (UX-11):** `python tools/check_route_weapons.py` applies the app's weapon rule to every route's
  skills and suggested fill against its gear loadout and lists switched-off skills, weapon clashes, more than one main
  attack and weapon pool skills beside a main attack that does not trigger them (DAT-28; exit 1 on any); run it after
  editing `dossier_notes.json` routes, the fill or the gear planner.
- **Unit packets and write-ups (DAT-51 / DAT-52):** `python tools/unit_packets.py <Mastery> [--unit "<name>"]` writes
  each chain / standalone node's facts packet, brief and served table to `docs/units/<mastery>/` (plus the shared
  `docs/units/GLOSSARY.json`); `python tools/unit_writeup.py <Mastery> [--check | --stale]` turns
  `docs/units/<mastery>/drafts.json` into the write-ups and a phone `REVIEW.md`, checking length limits, wording and
  coverage, or lists write-ups whose packet changed (with each table line that moved). Both folders stay private (`docs/` is ignored).
- **Single-mastery pages (DAT-49 / DAT-50, D-053):** `python tools/single_page.py build [--only <Mastery>]` builds each
  page's facts sections from the unit packets (lane presence, skill categories by rotation cost, combo tables) and
  merges the prose in `docs/single/<mastery>.prose.json` into `docs/single/<mastery>.md` and `singles.js` (the app
  shows it in place of the DAT-22 reference; run by build-data.mjs after the combo guides). `brief <Mastery>` prints a
  prose session's input (facts + every unit write-up); `check` flags missing, over-length or stale prose.
- **Effect ownership (D-055):** every unit packet carries `identity.owners` (`unit_packets.owners_of`): lane and damage type dealt, lanes boosted (plus All, All (pets), Retaliation) and resistances lowered, each mapped to the nodes that give it. Consumers say "with <node>" when the base is not in the list and read the list as alternatives ("with X or Y"); fix ownership there, never downstream.
- **Prose agent batches (D-054, D-055):** `single_page.py check <Mastery> --file <draft>` validates a draft outside `docs/single`; `python tools/prose_review.py <workflow journal.jsonl> <scratch dir> <out.md> [--install] [--briefs B --drafts D]` collects the reviewers' reports into a review markdown, checks each merged draft (lengths, facts hash, bold names in the brief) and installs the passing ones.
- **Gear packets (DAT-53, D-048):** `python tools/gear_packets.py [--item "<name>"]` writes one facts packet per gear
  unit (item family: level bands + Empowered / Mythical / Awakened tiers with what each tier adds or drops; medals,
  relics, components, augments; each set its own unit) to `docs/gear/<group>/<slug>.json`, plus `index.json` and
  `by_unit.json` (mastery unit -> gear touching it). Every + skill and skill modifier links to its mastery unit file
  (`unit_packets.unit_index()`, form abilities included) whether written yet or not; `python tools/gear_packets.py pull
  "<name>"` prints the packet, its set and whatever unit write-up / brief / packet exists now, so units written later
  connect without a rebuild. ~9 s for all 3,505 units.
- **Tooltip parity (C8):** `python tools/tip_dump.py <out.json> [--rank 0]` renders every skill node's card with the
  app's own `buildTooltipHTML` in headless Chrome (in-memory page, nothing written into the app) as plain text lines;
  `python tools/tip_compare.py <out.json> <dir> [--out report.md]` diffs it against in-game transcripts
  (`<dir>/game_<Mastery>.json`, one entry per rank-1 screenshot), factoring out the character's own damage bonuses,
  and lists game-only / app-only / sign / value lines per skill.

The datamine (`_gd_extract`) is a **sibling** and is never committed here.

## What it does (P0)
- Pick up to **2 masteries** (the class combo).
- Fill the **paperdoll** (14 gear slots) — click a slot to open a slot-filtered item selector.
- **Live totals**: gear stats aggregate into a Base…Total stat table; a difficulty selector
  applies GD's real per-type resist penalties; resistances cap at 80% (Total turns gold).
- **Damage-type cross-reference matrix**: which equipped pieces share each damage type.

## Conventions
Build-first + overlay-driven UI; scroll never resets on re-render; phone first. Back / Escape / close / backdrop close
one layer at a time (one history entry per open layer). `sw.js` (bs-build-calc scheme): network-first HTML,
cache-first art, background precache from `precache-list.json`. A build is shared as a `#b=` link.
`FEATURES` in app.js hides unfinished features (synergy highlights are off until rebuilt from game data).

## Deploy
Static; push to `main` and GitHub Pages serves it. The Cloudflare Web Analytics beacon is live.

*Item sprites and skill icons © Crate Entertainment, extracted for this fan tool.*
