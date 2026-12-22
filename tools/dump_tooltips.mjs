// dump_tooltips.mjs - every skill tooltip as plain text, the way app.js renders it (tipNum / tipLineHTML / the summon
// block), for checking against in-game screenshots and for before/after diffs of a tooltip change.
//   node tools/dump_tooltips.mjs [--data <data.js>] [--class <name>] [--rank N] > out.txt
//   old copy: git show HEAD:data.js > old_data.js; dump both and diff
import fs from "node:fs";
import vm from "node:vm";

const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const ctx = { window: {} };
vm.runInNewContext(fs.readFileSync(arg("--data", "data.js"), "utf8"), ctx);
const T = ctx.window.GD_DATA.skilltree, only = arg("--class"), rank = +arg("--rank", 1);

// app.js tipNum: d integer, t one decimal at most, 0/1 fixed decimals without a trailing zero, + signed
function tipNum(v, spec) {
  const sign = spec[0] === "+" && v > 0 ? "+" : "", s = spec.replace("+", "");
  const txt = s === "d" ? String(Math.round(v)) : s === "t" ? String(Math.round(v * 10) / 10) : String(Number(v.toFixed(Number(s) || 0)));
  return sign + txt;
}
const line = (sc, r) => sc.tpl.replace(/\{(\d)\|([^}]*)\}/g, (m, i, spec) => tipNum(sc.args[i][Math.min(Math.max(r, 1), sc.args[i].length) - 1], spec))
  .replace(/(^|[^\d.])(1(?:\.0)?) Seconds/g, "$1$2 Second").replace(/(?<![\d.])(-?[\d.]+)( ?- ?)\1(?![\d.])/g, "$1");
const desc = (d) => String(d || "").replace(/\{%[^}]*\}/g, "").replace(/\{\^n\}|\^n/g, "\n").replace(/\{(\^[A-Za-z-])\}/g, "$1")
  .replace(/\^[oO]/g, "[note]").replace(/\^[A-Za-z-]/g, "").replace(/[{}]/g, "");

for (const cls of Object.values(T.classes)) {
  if (only && cls.name !== only) continue;
  for (const n of cls.nodes) {
    if (n.masteryBar) continue;
    console.log(`=== ${cls.name} · ${n.name} (${n.kind || "Skill"}, ${n.cls}) ===`);
    if (n.exclusive) console.log("[exclusive]");
    console.log(desc(n.desc));
    const ttl = (sc) => n.pet && sc.field === "spawnObjectsTimeToLive";
    for (const sc of n.lines || []) if (!ttl(sc)) console.log("  " + (sc.tpl ? line(sc, rank) : `${sc.name}: ${sc.values}`));
    if (!n.pet) continue;
    const at = (a) => a[Math.min(rank, a.length) - 1], nm = at(n.pet.names) || "";
    const t = (n.lines || []).filter(ttl);
    if (t.length) { console.log(`  ${nm} Attributes:`); for (const sc of t) console.log("  " + line(sc, rank)); }
    if (n.pet.abilities.some((a) => at(a.lv))) console.log(`  ${nm} Abilities:`);
    for (const a of n.pet.abilities) {
      const lv = at(a.lv);
      if (!lv) continue;
      console.log("  " + a.name);
      for (const sc of a.lines) console.log("    " + line(sc, lv));
    }
  }
}
