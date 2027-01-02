"""Autograde CSC 138 lab / exam notebooks.

  csc138-grade SESSION KIND SUBMISSIONS... [--out DIR] [--timeout SECONDS_PER_WORLD (default 10)]

  SESSION      session number (e.g. 3)
  KIND         lab | practice_exam | exam
  SUBMISSIONS  .ipynb files, folders of them, and/or a Brightspace download .zip

Reads the spec csc138-teach/sNN/KIND.py (the reference solutions), re-runs each
student's code for every problem on the visible and hidden worlds, applies the
require/forbid rules, and writes to --out (default csc138-teach/sNN/grades-KIND/):
  scores.csv            one row per student
  feedback/<name>.md    per-student feedback, ready to paste into Brightspace

Points per problem = points x (worlds passed / worlds), minus rule penalties,
never below 0. A program that crashes, loops forever, or never defines the
function named in its run(...) line gets 0 for that problem. Exams also carry a
manual partial-credit rubric in exam-key.md: autograde scores are a floor.
"""

from __future__ import annotations

import csv
import json
import re
import sys
import zipfile
from pathlib import Path

from csc138_helpers.teach import build
from csc138_helpers.teach import harness as kh
from csc138_helpers.teach import runner as rt


def collect(paths: list[str]) -> list[tuple[str, str, dict | None]]:
    """(student name, file name, notebook json or None) for every submission."""
    found = []
    for p in map(Path, paths):
        if p.is_dir():
            found += [(f.name, f.read_text(encoding="utf-8")) for f in sorted(p.rglob("*.ipynb"))]
        elif p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                found += [(Path(n).name, z.read(n).decode("utf-8")) for n in sorted(z.namelist())
                          if n.endswith(".ipynb")]
        elif p.suffix == ".ipynb":
            found.append((p.name, p.read_text(encoding="utf-8")))
    out = []
    for fname, text in found:
        try:
            nb = json.loads(text)
        except json.JSONDecodeError:
            nb = None
        out.append((student_name(fname), fname, nb))
    return out


def student_name(fname: str) -> str:
    """Brightspace names files 'ID-ID - First Last - Mon D, YYYY HMM AM - file'."""
    parts = [x.strip() for x in fname.split(" - ")]
    return parts[1] if len(parts) >= 3 else Path(fname).stem


def code_cells(nb: dict) -> list[str]:
    cells = []
    for c in nb.get("cells", []):
        if c.get("cell_type") != "code":
            continue
        src = c.get("source", "")
        src = "".join(src) if isinstance(src, list) else src
        if "# CSC138-SETUP" in src or "load_notebook(" in src:
            continue
        cells.append(src)
    return cells


def grade_problem(cells: list[str], p: dict, expect: list[dict], timeout: float) -> dict:
    pattern = re.compile(r"""^\s*run\(\s*(\w+)\s*,\s*["']%s["']\s*\)""" % p["key"], re.M)
    idx = next((i for i, s in enumerate(cells) if pattern.search(s)), None)
    total = len(expect)
    base = {"score": 0.0, "passed": 0, "total": total, "notes": []}
    if idx is None:
        base["notes"].append(f'Could not find the cell ending with run(main, "{p["key"]}").')
        return base
    func = pattern.search(cells[idx]).group(1)
    worlds = p["worlds"] + p["hidden"]
    res = kh.run_sandboxed(cells[: idx + 1], func, worlds, time_limit=timeout)
    if res.get("timeout"):
        base["notes"].append("The program never finished (endless loop?).")
        return base
    if "load_error" in res:
        base["notes"].append(f"The code could not run: {res['load_error']}")
        return base
    for i, (r, e) in enumerate(zip(res["results"], expect), 1):
        tag = "hidden world" if i > len(p["worlds"]) else "world"
        if r["error"]:
            base["notes"].append(f"{tag.capitalize()} {i}: Karel stopped with an error: "
                                 f"{r['error'].strip().splitlines()[-1]}")
            continue
        diffs = rt._differences(e, r["state"], p["check"])
        if diffs:
            base["notes"].append(f"{tag.capitalize()} {i}: " + " ".join(diffs))
        else:
            base["passed"] += 1
    score = p["points"] * base["passed"] / total
    try:
        info = kh.analyze("\n\n".join(cells[: idx + 1]), func)
    except SyntaxError:
        info = None
    if info and base["passed"]:
        for rule, pts in p["require"].items():
            if not kh.rule_holds(rule, info):
                score -= pts
                base["notes"].append(f"−{pts}: your solution {kh.describe_rule(rule)}.")
        for rule, pts in p["forbid"].items():
            if kh.rule_holds(rule, info):
                score -= pts
                base["notes"].append(f"−{pts}: your solution {kh.describe_rule(rule, forbid=True)}.")
    base["score"] = max(0.0, round(score * 2) / 2)
    return base


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    n, kind = int(argv[0]), argv[1]
    out_dir = None
    timeout = 10
    rest = []
    it = iter(argv[2:])
    for a in it:
        if a == "--out":
            out_dir = Path(next(it))
        elif a == "--timeout":
            timeout = int(next(it))
        else:
            rest.append(a)
    build.set_roots(Path.cwd())
    spec = build.load_spec(build.spec_path(n, kind))
    problems = [c for c in spec["CELLS"] if c["type"] == "problem"]
    print(f"Computing reference end states for {len(problems)} problems...", file=sys.stderr)
    expects = {}
    for p in problems:
        res = kh.run_sandboxed([p["solution"]], "main", p["worlds"] + p["hidden"])
        if "results" not in res or any(r["error"] for r in res["results"]):
            print(f"Reference solution for {p['key']} fails: {res}", file=sys.stderr)
            return 1
        expects[p["key"]] = [r["state"] for r in res["results"]]

    out_dir = out_dir or (build.TEACH / build.sdir(n) / f"grades-{kind.replace('_', '-')}")
    (out_dir / "feedback").mkdir(parents=True, exist_ok=True)
    max_pts = sum(p["points"] for p in problems)
    rows = []
    for name, fname, nb in collect(rest):
        print(f"grading {name} ...", file=sys.stderr)
        fb = [f"# {spec['TITLE']}: {name}", ""]
        row = {"student": name, "file": fname}
        if nb is None:
            row.update({p["key"]: 0 for p in problems}, total=0)
            fb.append("This file is not a readable notebook (.ipynb). Score: 0.")
        else:
            cells = code_cells(nb)
            total = 0.0
            for p in problems:
                g = grade_problem(cells, p, expects[p["key"]], timeout)
                row[p["key"]] = g["score"]
                total += g["score"]
                fb.append(f"**Problem {p['key'][1:]} · {p['title']}: {g['score']:g} / "
                          f"{p['points']}** ({g['passed']} of {g['total']} worlds correct)")
                fb += [f"- {x}" for x in g["notes"]] + [""]
            row["total"] = total
            fb.append(f"**Total: {total:g} / {max_pts}**")
        safe = re.sub(r"[^\w.-]+", "_", name)
        (out_dir / "feedback" / f"{safe}.md").write_text("\n".join(fb) + "\n")
        rows.append(row)
    with open(out_dir / "scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["student", "file"] + [p["key"] for p in problems] + ["total"])
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['student']:30} {r['total']:>6g} / {max_pts}")
    print(f"wrote {out_dir / 'scores.csv'} and {len(rows)} feedback file(s)")
    return 0


def cli() -> None:
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    cli()
