"""DAT-24 / UX-26 devotion check: every guide route's devotion path against the budget, its celestial powers and their
binding, and (with --ref) the routes whose path changed against an older dossiers.js.

usage: python tools/check_devotions.py [<dossiers.js>] [--ref <old dossiers.js>] [--list]
Prints routes under the 55-point budget, powers with no build skill to bind to, and entries kept only for affinity.
Exit 1 when a route spends more than the budget or opens a constellation the affinity rule does not allow."""
import json, os, sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load(p):
    s = open(p, encoding="utf-8").read()
    return json.loads(s[s.index("{"):s.rindex("}") + 1])

def data():
    s = open(os.path.join(APP, "data.js"), encoding="utf-8").read()
    return json.loads(s[s.index("{"):s.rindex("}") + 1])

def routes(D):
    for k, c in sorted(D["combos"].items()):
        for i, p in enumerate(c.get("plans") or []):
            yield f"{c['name']} #{i + 1}", p
    for k, c in sorted(D["single"].items()):
        for i, p in enumerate(c.get("plans") or []):
            yield f"{c['name']} #{i + 1}", p

def opens(path, cons, budget):
    """True when each constellation opens, in order, on the affinity the ones before it give (the app's rule)."""
    aff, n = {}, 0
    for cid in path:
        c = cons[cid]
        if any(aff.get(r["name"], 0) < r["amount"] for r in c["affinityRequired"]): return False
        for g in c["affinityGiven"]: aff[g["name"]] = aff.get(g["name"], 0) + g["amount"]
        n += c["starCount"]
    return n <= budget

def main():
    args = sys.argv[1:]
    ref = args[args.index("--ref") + 1] if "--ref" in args else None
    pos = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--ref")]
    D = load(pos[0] if pos else os.path.join(APP, "dossiers.js"))
    G = data()
    cons = {c["id"]: c for c in G["devotion"]["constellations"]}
    budget = G["devotion"]["maxPoints"]
    old = {n: p.get("devo") for n, p in routes(load(ref))} if ref else {}
    bad, under, unbound, aff_only, changed, total = [], [], 0, 0, [], 0
    for name, p in routes(D):
        path = p.get("devo") or []
        if not path: continue
        total += 1
        pts = sum(cons[c]["starCount"] for c in path)
        if not opens(path, cons, budget): bad.append(f"{name}: path breaks the affinity rule or the budget ({pts})")
        if pts < budget: under.append(f"{name}: {pts} of {budget}")
        sec = next((s for s in p["guide"]["secs"] if s["k"] == "devotions"), {})
        for e in sec.get("take") or []:
            w = e.get("w") or e.get("why") or ""
            unbound += w.count("has no build skill to bind to")
            aff_only += "for its affinity" in w
        if ref and old.get(name) is not None and old[name] != path: changed.append(name)
    print(f"{total} routes; {len(under)} under {budget} points; {unbound} powers with no skill to bind; "
          f"{aff_only} entries for affinity only" + (f"; {len(changed)} paths changed vs {ref}" if ref else ""))
    if "--list" in args:
        for x in under: print("  under:", x)
        for x in changed: print("  changed:", x)
    for x in bad: print("  BAD", x)
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    main()
