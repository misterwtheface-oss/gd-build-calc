"""Collect an agent prose batch (D-054, D-055): reviewer reports from a workflow journal -> a review markdown, checks
on every merged draft (lengths + facts hash via single_page.py check --file, bold names present in the brief), and
optionally installs the merged drafts as docs/single/<mastery>.prose.json.

usage:
  python tools/prose_review.py <journal.jsonl> <scratch dir with briefs/ and drafts/> <out.md> [--install] [--briefs briefs2 --drafts drafts2]
The scratch dir holds briefs/<Mastery>.json and drafts/<Mastery>.merged.json (the batch's layout).
"""
import argparse, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def reviews(journal):
    """Reviewer reports, one per mastery: a merge batch (mergedFile, deltas, errorsFound) or a revise-and-verify batch
    (file, changes, problems; the verifier's report comes after the reviser's in the journal, so the last one wins)."""
    out = {}
    for line in open(journal, encoding="utf-8"):
        o = json.loads(line)
        v = o.get("result") if o.get("type") == "result" else None
        if isinstance(v, dict) and ("mergedFile" in v or ("file" in v and "changes" in v)) and v.get("mastery"):
            out[v["mastery"]] = dict(agreement=v.get("agreement", ""), deltas=v.get("deltas", []),
                                     errorsFound=v.get("errorsFound") or v.get("problems") or [],
                                     changes=v.get("changes", []), openQuestions=v.get("openQuestions", []),
                                     mastery=v["mastery"])
    return list(out.values())


def verify(m, scr, bd="briefs", dd="drafts"):
    brief = open(os.path.join(scr, bd, f"{m}.json"), encoding="utf-8").read()
    f = os.path.join(scr, dd, f"{m}.merged.json")
    txt = open(f, encoding="utf-8").read()
    miss = sorted({b for b in re.findall(r"\*\*(.+?)\*\*", txt) if b not in brief})
    r = subprocess.run([sys.executable, os.path.join(HERE, "single_page.py"), "check", m, "--file", f],
                       capture_output=True, text=True, cwd=APP)
    return f, r.stdout.strip(), miss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("journal"); ap.add_argument("scratch"); ap.add_argument("out")
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--briefs", default="briefs"); ap.add_argument("--drafts", default="drafts")
    a = ap.parse_args()
    R = reviews(a.journal)
    md = [f"# Single-mastery prose: agent review ({len(R)} masteries)", "",
          "Three independent drafts per mastery, one reviewer comparing them against the brief; the merged text is "
          "the installed draft (unsigned).", ""]
    bad = 0
    for r in R:
        m = r["mastery"]
        f, chk, miss = verify(m, a.scratch, a.briefs, a.drafts)
        ok = chk.endswith(")") and "ok" in chk and not miss
        bad |= not ok
        print(f"{m}: {chk} | deltas {len(r['deltas'])} errors {len(r['errorsFound'])} open {len(r['openQuestions'])}"
              + (f" | bold not in brief: {miss}" if miss else ""))
        if a.install and ok:
            shutil.copyfile(f, os.path.join(APP, "docs", "single", f"{m.lower()}.prose.json"))
        md += [f"## {m}", ""]
        if r["agreement"]: md += [f"**Agreement:** {r['agreement']}", ""]
        if r["deltas"]:
            md += ["**Where the drafts differed:**"]
            md += [f"- *{d['section']}*: {d['difference']} **Verdict:** {d['verdict']}" for d in r["deltas"]]
        if r["changes"]: md += ["**Changes:**"] + [f"- {c}" for c in r["changes"]]
        md += ["", "**Errors caught (fixed in the merge):**"] + [f"- {e}" for e in r["errorsFound"]]
        md += ["", "**Open questions:**"] + [f"- {q}" for q in r["openQuestions"]] + [""]
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(md))
    sys.exit(bad)


if __name__ == "__main__":
    main()
