#!/usr/bin/env python
"""unit_writeup.py - assemble unit write-ups from drafted texts (DAT-51, DAT-52, PLAN C7b).

Drafts live in docs/units/<mastery>/drafts.json: {unit: {draft, primary: {text, evidence}, supports: [{node, text,
evidence}]}}. Each unit becomes <slug>.writeup.json (D-029): its texts, the packet hash it was written against and each
node's paired table copied as is from the brief. Checks before writing: the unit and node names exist, every supporting
node has a text, the brief's length limits, and the brief's wording rules (no worth words, 'RR' never 'cut' / 'lowers').
A REVIEW.md with every text beside its key numbers is written for the user's phone review.

  python tools/unit_writeup.py Soldier            # check, write write-ups + REVIEW.md
  python tools/unit_writeup.py Soldier --check    # check only
  python tools/unit_writeup.py Inquisitor --stale # write-ups whose packet changed since they were written
"""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import unit_packets as up

# worth words, and resistance reduction not written as RR (D-035); "cuts Defensive Ability" is fine
BANNED = re.compile(r"\b(worth|best|weak|strong(est)?|must-have)\b|\b(cuts?|lowers?|lowered)\b(?=[^.;]{0,40}resist)", re.I)

def load(d, slug, ext):
    p = os.path.join(d, slug + ext)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mastery")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--stale", action="store_true")
    a = ap.parse_args()
    d = os.path.join(up.OUT, up.cd.slug(a.mastery))
    briefs = {b["unit"]: b for b in (json.load(open(os.path.join(d, f), encoding="utf-8"))
                                      for f in sorted(os.listdir(d)) if f.endswith(".brief.json"))}
    if a.stale:
        for u, b in briefs.items():
            w = load(d, up.cd.slug(u), ".writeup.json")
            print(f"{u}: " + ("no write-up" if not w else "current" if w["packet"] == b["packet"] else
                              f"stale (written on {w['packet']}, packet now {b['packet']})"))
        return
    drafts = json.load(open(os.path.join(d, "drafts.json"), encoding="utf-8"))
    errs, out, rev = [], {}, [f"# {a.mastery} unit write-ups - review", ""]
    for u in briefs:
        if u not in drafts: errs.append(f"{u}: no draft")
    for u, D in drafts.items():
        b = briefs.get(u)
        if not b: errs.append(f"{u}: no such unit"); continue
        nodes = {n["node"]: n for n in b["table"]["nodes"]}
        core = b["table"]["nodes"][0]
        lim = b["limits"]
        texts = [(core["node"], D["primary"]["text"], lim["primaryChars"])] + \
                [(s["node"], s["text"], lim["supportChars"]) for s in D.get("supports", [])]
        for name, t, mx in texts:
            if name not in nodes: errs.append(f"{u}: no node {name!r}")
            if len(t) > mx: errs.append(f"{u} / {name}: {len(t)} chars > {mx}")
            m = BANNED.search(t)
            if m: errs.append(f"{u} / {name}: wording {m.group(0)!r} (brief mustNot / style)")
        missing = [n for n in nodes if n != core["node"] and n not in {s["node"] for s in D.get("supports", [])}]
        if missing: errs.append(f"{u}: no text for {missing}")
        out[u] = dict(unit=u, mastery=b["mastery"], packet=b["packet"], draft=D["draft"],
                      primary=dict(text=D["primary"]["text"], evidence=D["primary"].get("evidence", []),
                                   table=core["paired"]),
                      supports=[dict(node=s["node"], text=s["text"], evidence=s.get("evidence", []),
                                     table=nodes[s["node"]]["paired"] if s["node"] in nodes else None)
                                for s in D.get("supports", [])])
        rev += [f"## {u} (draft {D['draft']})", "", D["primary"]["text"], ""]
        for s in D.get("supports", []):
            rev += [f"- **{s['node']}** ({nodes.get(s['node'], {}).get('optionality', '?')}): {s['text']}"]
        if b["open"]: rev += ["", "Open: " + "; ".join(f"{o['node']}: {o['fact']}" for o in b["open"])]
        rev.append("")
    if errs:
        print("\n".join(errs)); sys.exit(1)
    if a.check:
        print(f"{len(out)} write-ups pass"); return
    for u, w in out.items():
        with open(os.path.join(d, up.cd.slug(u) + ".writeup.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(w, f, indent=1, ensure_ascii=False)
    with open(os.path.join(d, "REVIEW.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rev))
    print(f"wrote {len(out)} write-up(s) + REVIEW.md to {d}")

if __name__ == "__main__":
    main()
