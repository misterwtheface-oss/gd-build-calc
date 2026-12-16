#!/usr/bin/env python
"""merge_dossier_notes.py - fold drafted theorycraft parts (tools/_notes/*.json) into tools/dossier_notes.json.

A part may hold any combos; a key already in dossier_notes.json is replaced by the part's version. Checks the
shape (2 overview paragraphs, 2-3 routes with name/lane/core/text, a watch list) and prints what it merged.

  python tools/merge_dossier_notes.py            # merge every part, keep the parts
  python tools/merge_dossier_notes.py --clean    # merge, then delete the parts
"""
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "dossier_notes.json")

def shape(k, v):
    errs = []
    if not (isinstance(v.get("overview"), list) and len(v["overview"]) == 2): errs.append("overview != 2 paragraphs")
    rs = v.get("routes") or []
    if not 2 <= len(rs) <= 3: errs.append(f"{len(rs)} routes")
    for r in rs:
        miss = [f for f in ("name", "lane", "core", "text") if not r.get(f)]
        if miss: errs.append(f"route {r.get('name')!r} missing {miss}")
    if not v.get("watch"): errs.append("no watch list")
    return [f"{k}: {e}" for e in errs]

notes = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
parts = sorted(glob.glob(os.path.join(HERE, "_notes", "*.json")))
errs = []
for p in parts:
    d = json.load(open(p, encoding="utf-8"))
    for k, v in d.items():
        errs += shape(k, v)
        notes[k] = v
    print(f"{os.path.basename(p)}: {', '.join(sorted(d))}")
with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    json.dump(dict(sorted(notes.items())), f, ensure_ascii=False, indent=1)
    f.write("\n")
print(f"{len(notes)} combos in {OUT}")
for e in errs: print("  shape:", e)
if "--clean" in sys.argv:
    for p in parts: os.remove(p)
sys.exit(1 if errs else 0)
