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

def digest(b):
    """One unit's brief facts without the per-rank spreads and full relation lists (drafting aid)."""
    t, j = b["table"], lambda x: json.dumps(x, ensure_ascii=False)
    idt = t["identity"]
    print(f"=== {b['unit']}  points {t['pointsAll']}  ML {t['masteryLevelAll']}  packet {b['packet']}")
    print(" identity:", j({k: v for k, v in idt.items() if k not in ("sides", "withTransmuter", "note")}))
    for k, s in (idt.get("sides") or {}).items(): print(f"  side {k}:", j(s))
    for k, s in (idt.get("withTransmuter") or {}).items(): print(f"  transmuter {k}:", j(s))
    for k in ("buildFor", "baseAlone"):
        if t.get(k): print(f" {k}:", j(t[k]))
    for lane, c in (t.get("ifConverted") or {}).items():
        print(f" ifConverted {lane}: cut {c['cut']} joins {[x['unit'] for x in c['joins']]} gear {c['gearSources']}")
    # the whole chain without a transmuter (the last spread may hold one: Ring of Steel, adjudication N8)
    tm = {n["node"] for n in t["nodes"] if (n.get("stance") or {}).get("kind") == "transmuter"}
    chain = sorted(n["node"] for n in t["nodes"][1:] if n["node"] not in tm)
    full = next((x for x in t["spreads"] or [] if sorted(x["nodes"]) == chain), None)
    if full: print(" spread all nodes", full["nodes"], "soft:", j(full["soft"].get("ratio")), full["soft"].get("total"),
                   "dot:", j(full["soft"].get("dotPerApplication")))
    rel = {}
    for r in t["relations"]: rel.setdefault((r["kind"], r["unit"]), []).append(r["lane"] + ("*" if r.get("needs") or r.get("notWith") else ""))
    print(" relations:", "; ".join(f"{k[0]} {k[1]}: {','.join(v)}" for k, v in rel.items()))
    if b["open"]: print(" open:", j(b["open"]))
    for n in t["nodes"]:
        p = {k: v for k, v in n["paired"].items() if k not in ("perHitOwn", "spread")}
        print(f" - {n['node']} [{n['optionality']}{'/' + n['stance']['kind'] if n.get('stance') else ''}"
              f"{' reach ' + n['reach'] if n.get('reach') else ''}] {j(p)}")
        if n.get("stance"): print("    stance:", j(n["stance"]))
        if n.get("laneDelta"): print("    laneDelta:", j(n["laneDelta"]))
        hd = n.get("hitDamage", {}).get("soft")
        if hd: print("    soft hit:", j(hd))
        for m in n.get("mechanics", []): print("    mech:", m[:200])
    print()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mastery")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--stale", action="store_true")
    ap.add_argument("--digest", action="store_true", help="print each brief's facts compactly, for drafting")
    a = ap.parse_args()
    d = os.path.join(up.OUT, up.cd.slug(a.mastery))
    briefs = {b["unit"]: b for b in (json.load(open(os.path.join(d, f), encoding="utf-8"))
                                      for f in sorted(os.listdir(d)) if f.endswith(".brief.json"))}
    if a.digest:
        for u, b in briefs.items(): digest(b)
        return
    if a.stale:
        # packets rebuilt in memory from today's data, not read from disk: a data.js rebuild (tooltip work) changes
        # them without anyone re-running unit_packets.py (user 2026-12-23)
        cid = next(c for c in up.cd.MASTERY_IDS if up.cd.mname(c).lower() == a.mastery.lower())
        packets = {P["unit"]: P for P in up.units(cid)}
        fresh = {u: P["hash"] for u, P in packets.items()}
        old = [u for u, b in briefs.items() if fresh.get(u) != b["packet"]]
        if old: print(f"packets on disk out of date for {old}: run python tools/unit_packets.py {a.mastery}")
        for u in fresh:
            w = load(d, up.cd.slug(u), ".writeup.json")
            print(f"{u}: " + ("no write-up" if not w else "current" if w["packet"] == fresh[u] else
                              f"stale (written on {w['packet']}, packet now {fresh[u]})"))
            if w and w["packet"] != fresh[u]:
                # what moved in each node's paired table since the text was written; a stale unit with no
                # line here changed only outside the tables (relations, spreads, mechanics)
                P = packets[u]
                now = {n["name"]: up.paired(P, n) for n in P["nodes"]}
                was = {P["nodes"][0]["name"]: w["primary"]["table"], **{s["node"]: s["table"] for s in w["supports"]}}
                for node in now:
                    o, n = was.get(node) or {}, now[node]
                    for k in sorted(set(o) | set(n)):
                        if o.get(k) != n.get(k):
                            print(f"    {node} / {k}: {json.dumps(o.get(k), ensure_ascii=False)} -> "
                                  f"{json.dumps(n.get(k), ensure_ascii=False)}")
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
    # a packet that changed under an unchanged draft is not current: say so before the re-stamp hides it
    for u, w in out.items():
        old = load(d, up.cd.slug(u), ".writeup.json")
        if old and old["packet"] != w["packet"] and old.get("draft") == w["draft"]:
            print(f"warning: {u}: packet changed ({old['packet']} -> {w['packet']}) under draft {w['draft']}; "
                  f"review the texts and bump the draft")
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
