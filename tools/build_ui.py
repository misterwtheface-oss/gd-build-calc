#!/usr/bin/env python3
"""Game-UI kit for the app (rule A-game-ui; DESIGN.md is the survey this implements).

Ships the game's own UI pieces from ../_gd_extract with provenance (tools/app/assets.py Shipper) and generates
gd-ui.css: @font-face for the game's UI faces, colour tokens read from the game's text-style records (by the role
gameengine.dbr gives them), and texture variables carrying ?v= hashes. Nothing here is hand-picked: a colour or a
texture that cannot be resolved is a build error.

  python tools/build_ui.py          (build-data.mjs runs it first)

Sources (all under ../_gd_extract):
  data/tables/ui_styles.json        tools/build_ui_styles.py: text styles, roles, rollover (tooltip) style
  assets/ui/generic/*.png           ui/generic textures (UI.arc), converted by tex.py
  vendor/fonts/                     Linux Biolinum O (the game's linbiolinum_sansserif) + Jura, both OFL
"""
import json, os, sys
from PIL import Image

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(APP)
EXTRACT = os.path.join(WS, "_gd_extract")
sys.path.insert(0, os.path.join(WS, "tools", "app"))
from assets import Shipper  # noqa: E402

S = Shipper(APP, EXTRACT)
styles = json.load(open(os.path.join(EXTRACT, "data", "tables", "ui_styles.json"), encoding="utf-8"))
TEXT, ROLES, ROLL = styles["text"], styles["roles"], styles["rollover"]
errors = S.errors


def role(name):
    r = ROLES.get(name)
    if not r or r["style"] not in TEXT or "color" not in TEXT[r["style"]]:
        errors.append(f"role {name} has no colour")
        return "#ff00ff"
    return TEXT[r["style"]]["color"]


def style(name):
    e = TEXT.get(name)
    if not e or "color" not in e:
        errors.append(f"text style {name} missing")
        return "#ff00ff"
    return e["color"]


# ── colour tokens: role (gameengine.dbr) or named style (records/ui/styles/text) ─────────────────────────────
TOKENS = {
    "item-common": role("ItemNameCommon"), "item-magical": role("ItemNameMagical"), "item-rare": role("ItemNameRare"),
    "item-epic": role("ItemNameEpic"), "item-legendary": role("ItemNameLegendary"), "item-relic": role("ItemNameRelic"),
    "text": role("ItemBaseStats"), "text-bonus": role("ItemBonuses"), "text-desc": role("ItemDescription"),
    "text-req": role("ItemRequirements"), "text-bad": role("SkillRequirementsNotMet"),
    "skill-name": role("SkillName"), "skill-desc": role("SkillDescription"), "skill-stats": role("SkillStatsCurrent"),
    "skill-next": role("SkillStatsNext"), "skill-level": role("SkillLevelTitles"), "effect-heading": role("EffectHeading"),
    "item-skill": role("ItemSkillName"),
    "set-name": role("ItemSetName"), "set-on": role("ItemSetBonuses"), "set-off": role("ItemSetBonusesNotAvailable"),
    "set-piece-on": role("ItemSetComponentAvailable"), "set-piece-off": role("ItemSetComponentNotAvailable"),
    "title": style("style_windowtitle01"), "subtitle": style("style_windowsubtitle01"),
    "button": style("style_button_gold_med01"), "button-dim": style("style_button_graygold_med01"),
    "gold": style("style_nooutline_textgold_sizen"), "number": style("style_numbergold_sizen"),
    "tip-title": style("style_rollover_title"),
}
# devotion affinities: style_nooutline_devotionaffinity0N; N -> name via tagDevotionAffinity0N (text_en)
tags = json.load(open(os.path.join(EXTRACT, "data", "text_en.json"), encoding="utf-8"))
tags = tags.get("tags", tags)
AFFINITY = {}
for n in range(1, 6):
    name = tags.get(f"tagDevotionAffinity0{n}")
    if not name:
        errors.append(f"tagDevotionAffinity0{n} missing")
        continue
    AFFINITY[name] = {"color": style(f"style_nooutline_devotionaffinity0{n}_sizel"),
                      "icon": S.ship(f"assets/ui/skills/devotion/devotion_affinity0{n}.png", "ui/kit", f"affinity0{n}")}
tip = ROLL["style_default"]
TIP_BG = "rgba({},{},{},{})".format(*[round(float(tip[f"backgroundColor{c}"]) * 255) for c in ("Red", "Green", "Blue")],
                                    tip["backgroundColorAlpha"])

# ── textures ─────────────────────────────────────────────────────────────────────────────────────────────────
G = os.path.join(EXTRACT, "assets", "ui", "generic")


def nine(prefix, names, corner, out_name, filler=None):
    """Composite the game's 8-piece border (flexibleborders.tpl: corners + 1-px edges) into one 9-slice PNG
    (3*corner square), pieces copied unchanged; the centre is the filler tile or transparent."""
    k = corner
    im = Image.new("RGBA", (3 * k, 3 * k), (0, 0, 0, 0))
    P = {key: Image.open(os.path.join(G, prefix + n + ".png")).convert("RGBA") for key, n in names.items()}
    if filler:
        f = Image.open(os.path.join(G, filler + ".png")).convert("RGBA")
        for x in range(k, 2 * k, f.width):
            for y in range(k, 2 * k, f.height):
                im.alpha_composite(f.crop((0, 0, min(f.width, 2 * k - x), min(f.height, 2 * k - y))), (x, y))
    for x in range(k, 2 * k):
        im.alpha_composite(P["t"].crop((0, 0, 1, P["t"].height)), (x, 0))
        im.alpha_composite(P["b"].crop((0, 0, 1, P["b"].height)), (x, 3 * k - P["b"].height))
    for y in range(k, 2 * k):
        im.alpha_composite(P["l"].crop((0, 0, P["l"].width, 1)), (0, y))
        im.alpha_composite(P["r"].crop((0, 0, P["r"].width, 1)), (3 * k - P["r"].width, y))
    im.alpha_composite(P["tl"], (0, 0)); im.alpha_composite(P["tr"], (3 * k - P["tr"].width, 0))
    im.alpha_composite(P["bl"], (0, 3 * k - P["bl"].height)); im.alpha_composite(P["br"], (3 * k - P["br"].width, 3 * k - P["br"].height))
    out = os.path.join(G, "_derived", out_name + ".png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    im.save(out)
    return f"assets/ui/generic/_derived/{out_name}.png"


# records/ui/generic/dialogwindow/dialogwindow_borders.dbr + rollover/style_default.dbr: the genericbox set
box = nine("genericbox_", {"tl": "cornerlefttop", "tr": "cornerrighttop", "bl": "cornerleftbottom", "br": "cornerrightbottom",
                           "t": "bordertop", "b": "borderbottom", "l": "borderleft", "r": "borderright"}, 8, "genericbox9")
# thin gold frame (genericrolloverbox_*): selection / focus outline
gold = nine("genericrolloverbox_", {"tl": "cornertopleft", "tr": "cornertopright", "bl": "cornerbottomleft", "br": "cornerbottomright",
                                    "t": "edgetop", "b": "edgebottom", "l": "edgeleft", "r": "edgeright"}, 4, "rolloverbox9")
# bronze background border (background_border*): section panels
bronze = nine("background_border", {"tl": "cornerupperleft", "tr": "cornerupperright", "bl": "cornerbottomleft", "br": "cornerbottomright",
                                    "t": "edgetop", "b": "edgebottom", "l": "edgeleft", "r": "edgeright"}, 8, "background9", filler="background_borderfiller")

TEX = {
    "box": S.ship(box, "ui/kit", "genericbox9"),
    "gold": S.ship(gold, "ui/kit", "rolloverbox9"),
    "bronze": S.ship(bronze, "ui/kit", "background9"),
    "btn": S.ship("assets/ui/generic/buttonthin01_up.png", "ui/kit", "btn_up"),
    "btn-over": S.ship("assets/ui/generic/buttonthin01_over.png", "ui/kit", "btn_over"),
    "btn-down": S.ship("assets/ui/generic/buttonthin01_down.png", "ui/kit", "btn_down"),
    "btn-off": S.ship("assets/ui/generic/buttonthin01_disabled.png", "ui/kit", "btn_disabled"),
    "close": S.ship("assets/ui/buttonwindowcloseup.png", "ui/kit", "close_up"),
    "close-over": S.ship("assets/ui/buttonwindowcloseover.png", "ui/kit", "close_over"),
    "close-down": S.ship("assets/ui/buttonwindowclosedown.png", "ui/kit", "close_down"),
    "dec": S.ship("assets/ui/generic/buttonnumberdecrementup.png", "ui/kit", "dec_up"),
    "dec-over": S.ship("assets/ui/generic/buttonnumberdecrementover.png", "ui/kit", "dec_over"),
    "dec-down": S.ship("assets/ui/generic/buttonnumberdecrementdown.png", "ui/kit", "dec_down"),
    "inc": S.ship("assets/ui/generic/buttonnumberincrementup.png", "ui/kit", "inc_up"),
    "inc-over": S.ship("assets/ui/generic/buttonnumberincrementover.png", "ui/kit", "inc_over"),
    "inc-down": S.ship("assets/ui/generic/buttonnumberincrementdown.png", "ui/kit", "inc_down"),
    "arrow": S.ship("assets/ui/generic/buttoncarrowlg_downup.png", "ui/kit", "arrow_down"),
    "select-row": S.ship("assets/ui/generic/shadow_scrollboxselection01.png", "ui/kit", "row_selected"),
    "hover-row": S.ship("assets/ui/generic/shadow_textglowfaderight01_goldsoft.png", "ui/kit", "row_hover"),
    "divider": S.ship("assets/ui/generic/listboxdivider.png", "ui/kit", "divider"),
}

# ── fonts: the game's UI face (fonts/linbiolinum_sansserif.fnt is a bitmap atlas of Linux Biolinum) and its
# number face (fonts/jura.fnt), shipped as the OFL vector originals, subset to what the app prints ─────────────
data_js = open(os.path.join(APP, "data.js"), encoding="utf-8").read()
KEEP = "".join(sorted(set(data_js) | set(map(chr, range(0x20, 0x7f))) | set("\u2013\u2014\u2026\u00b7\u00d7\u2212\uff0b\u2192\u2190\u2713\u2715\u2726\u26a1\u2019\u2018\u201c\u201d\u00b0\u00b1%")))
NUMS = "0123456789+-\u2212%.,/:x\u00d7()[] \u2192"
FONTS = {
    "biolinum": S.font("vendor/fonts/LinBiolinum_R.otf", "biolinum-r", KEEP),
    "biolinum-b": S.font("vendor/fonts/LinBiolinum_RB.otf", "biolinum-b", KEEP),
    "biolinum-i": S.font("vendor/fonts/LinBiolinum_RI.otf", "biolinum-i", KEEP),
    "jura": S.font("vendor/fonts/Jura-wght.ttf", "jura", NUMS),
}
S.copy("vendor/fonts/OFL-Biolinum.txt", "fonts")
S.copy("vendor/fonts/OFL-Jura.txt", "fonts")

# ── painted art: full-colour illustrations and backdrops (not pixel UI), shipped as lossy WebP. The data build swaps
# each source path for its WebP via data/painted.json (rule A-cache-bust stamps it there).
PAINTED = ["ui/character/paperdoll_bg.png", "ui/skills/skills_classbackgroundimage.png",
           "ui/skills/skills_classwindowbackgroundimage.png",
           "ui/skills/classselection/skills_classselectionbackgroundimage.png"]
PAINTED += [f"ui/skills/classselection/skills_classselectedimage{n:02d}.png" for n in range(1, 11)]
PAINTED += [f"ui/skills/skillallocation/skills_classimage{n:02d}.png" for n in range(1, 11)]
painted = {}
for rel in PAINTED:
    out = S.ship("assets/" + rel, "ui/art", os.path.splitext(os.path.basename(rel))[0], quality=86)
    if out:
        painted[rel] = out[len("assets/"):]

if errors:
    print("build_ui FAILED:\n  " + "\n  ".join(errors))
    sys.exit(1)

v = S.ver
css = ["/* GENERATED by tools/build_ui.py from the game's UI records and textures. Do not edit; see DESIGN.md. */"]
css += [
    f"@font-face {{ font-family: 'GD Biolinum'; src: url('{v(FONTS['biolinum'])}') format('woff2'); font-weight: 400; font-style: normal; font-display: swap; }}",
    f"@font-face {{ font-family: 'GD Biolinum'; src: url('{v(FONTS['biolinum-b'])}') format('woff2'); font-weight: 700; font-style: normal; font-display: swap; }}",
    f"@font-face {{ font-family: 'GD Biolinum'; src: url('{v(FONTS['biolinum-i'])}') format('woff2'); font-weight: 400; font-style: italic; font-display: swap; }}",
    f"@font-face {{ font-family: 'GD Jura'; src: url('{v(FONTS['jura'])}') format('woff2'); font-weight: 300 700; font-display: swap; }}",
    ":root {",
]
css += [f"  --gd-{k}: {c};" for k, c in TOKENS.items()]
css += [f"  --gd-tip-bg: {TIP_BG};"]
css += [f"  --gd-aff-{name.lower()}: {a['color']};" for name, a in AFFINITY.items()]
css += [f"  --t-{k}: url('{v(p)}');" for k, p in TEX.items()]
css += [f"  --t-aff-{name.lower()}: url('{v(a['icon'])}');" for name, a in AFFINITY.items()]
css += ["}"]
with open(os.path.join(APP, "gd-ui.css"), "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(css) + "\n")
# affinity table for the data build (name -> game colour + icon path)
with open(os.path.join(APP, "data", "affinities.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump({n: {"color": a["color"], "icon": a["icon"]} for n, a in AFFINITY.items()}, f, indent=1)
with open(os.path.join(APP, "data", "painted.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(painted, f, indent=1)
# install icons (OPS-4): the game's own program icon (extract tools/extract_exe_icon.py) on the app background
from pwa import write_install  # noqa: E402
ICON = "assets/ui/app/gd_icon.png"
for fn in write_install(APP, os.path.join(EXTRACT, ICON), {
        "name": "Grim Dawn Build Calculator", "short_name": "GD Build Calc",
        "description": "Plan a Grim Dawn build: masteries, skills, devotion and gear, with live totals.",
        "background_color": "#08080a", "theme_color": "#08080a"}, field=(8, 8, 10)):
    S.prov["assets/app/" + fn] = ICON
S.write_provenance()
print(f"gd-ui.css: {len(TOKENS)} colour tokens, {len(TEX)} textures, {len(FONTS)} fonts, {len(AFFINITY)} affinities, {len(painted)} painted")
