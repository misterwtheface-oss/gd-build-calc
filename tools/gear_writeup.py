#!/usr/bin/env python
"""gear_writeup.py - assemble gear write-ups from drafted texts (DAT-53, D-052, PLAN C7g).

Drafts live in docs/gear/<group>/drafts.json: {file: {draft, main: {text, evidence}, tiers: [{tier, text, evidence}]
(items) or steps: [{pieces, text, evidence}] (sets)}}, keyed by the packet's file (e.g. "set/absolution"). Each becomes
<slug>.writeup.json beside its brief: the texts and the packet hash they were written against. Checks before writing:
the unit exists, every tier with a delta / every set bonus step has a text, the brief's length limits, and the
mastery write-ups' wording rules (unit_writeup.BANNED). A REVIEW.md is written for the user's phone review.

  python tools/gear_writeup.py set            # check, write write-ups + REVIEW.md
  python tools/gear_writeup.py set --check    # check only
  python tools/gear_writeup.py set --stale    # write-ups whose packet changed since they were written
  python tools/gear_writeup.py set --todo     # units with no draft yet
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from unit_writeup import BANNED          # one wording rule set for mastery and gear write-ups (G-consolidate)
import gear_packets as gp

def jl(p):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("group", help="armor, weapon, medal, relic, component, augment or set")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--stale", action="store_true")
    ap.add_argument("--todo", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    d = os.path.join(gp.OUT, a.group)
    briefs = {f"{a.group}/{f[:-11]}": jl(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith(".brief.json")}
    drafts = jl(os.path.join(d, "drafts.json")) or {}
    if a.todo:
        todo = [k for k in briefs if k not in drafts]
        print(f"{len(todo)} of {len(briefs)} without a draft"); print("\n".join(todo)); return
    if a.stale:
        for k, b in briefs.items():
            w = jl(os.path.join(gp.OUT, k + ".writeup.json"))
            if w and w["packet"] != b["packet"]:
                print(f"{k}: stale (written on {w['packet']}, packet now {b['packet']})")
        return
    errs, out, rev = [], {}, [f"# {a.group} gear write-ups - review", ""]
    for k, D in drafts.items():
        b = briefs.get(k)
        if not b: errs.append(f"{k}: no such unit"); continue
        lim, t = b["limits"], b["table"]
        if b["brief"] == "set":
            want = [x["pieces"] for x in t["bonuses"]]
            parts = [(f"{s['pieces']} pieces", s["text"], lim["stepChars"]) for s in D.get("steps", [])]
            have = [s["pieces"] for s in D.get("steps", [])]
        else:
            want = [x["tier"] for x in t["tiers"] if x.get("delta")]
            parts = [(s["tier"], s["text"], lim["tierChars"]) for s in D.get("tiers", [])]
            have = [s["tier"] for s in D.get("tiers", [])]
        if sorted(map(str, want)) != sorted(map(str, have)):
            errs.append(f"{k}: lines for {have}, brief wants {want}")
        for name, txt, mx in [("main", D["main"]["text"], lim["mainChars"])] + parts:
            if len(txt) > mx: errs.append(f"{k} / {name}: {len(txt)} chars > {mx}")
            m = BANNED.search(txt)
            if m: errs.append(f"{k} / {name}: wording {m.group(0)!r} (brief mustNot / style)")
        w = dict(unit=b["unit"], group=b["group"], packet=b["packet"], draft=D["draft"], main=D["main"])
        w["steps" if b["brief"] == "set" else "tiers"] = D.get("steps") or D.get("tiers") or []
        out[k] = w
        rev += [f"## {b['unit']} (draft {D['draft']})", "", D["main"]["text"], ""]
        for name, txt, _ in parts: rev.append(f"- **{name}**: {txt}")
        rev.append("")
    if errs:
        print("\n".join(errs)); sys.exit(1)
    if a.check:
        print(f"{len(out)} write-ups pass"); return
    for k, w in out.items():
        with open(os.path.join(gp.OUT, k + ".writeup.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(w, f, indent=1, ensure_ascii=False)
    with open(os.path.join(d, "REVIEW.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rev))
    print(f"wrote {len(out)} write-up(s) + REVIEW.md to {d}")

if __name__ == "__main__":
    main()
