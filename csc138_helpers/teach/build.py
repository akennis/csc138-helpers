"""Build and verify CSC 138 session material (command: csc138-build).

  csc138-build SPEC.py [--check]   spec -> student .ipynb + goal GIFs + teacher key .md
  csc138-build LECTURE.md          verify every world/python block pair in a lecture
  csc138-build --paths N           print where session N's files go

Folders: the projects folder holding both csc138/ (student notebooks, public repo;
students open them from GitHub in Colab) and csc138-teach/ (private: specs, keys,
lectures).

Notebooks are written *with outputs*: the builder executes the setup, example and
goal cells in a local kernel and keeps the example and goal animations. Goals come
from the reference solution, embedded sealed (stanfordkarel.sealed_program) so
its source isn't visible. Exams carry no solutions.
It is found from the spec's location or the current folder, or set CSC138_PROJECTS.

A spec is a Python file in csc138-teach/sNN/ (reading.py, lab.py,
practice_exam.py, exam.py). See references/spec-format.md. Every solution,
example and lecture snippet is run headlessly; the build fails (and writes
nothing) if anything is wrong. --check verifies without writing.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import textwrap
from pathlib import Path

from csc138_helpers.teach import harness as kh

HERE = Path(__file__).resolve().parent
COURSE = json.loads((HERE / "course.json").read_text())


def find_projects(start: Path) -> Path:
    """The folder that contains both csc138/ and csc138-teach/."""
    if os.environ.get("CSC138_PROJECTS"):
        return Path(os.environ["CSC138_PROJECTS"]).resolve()
    for d in [start, *start.parents]:
        if (d / "csc138").is_dir() and (d / "csc138-teach").is_dir():
            return d
    raise SystemExit("Can't find the folder holding csc138/ and csc138-teach/; "
                     "run from inside it or set CSC138_PROJECTS.")


PROJECT = TEACH = Path()


def set_roots(start: Path) -> None:
    global PROJECT, TEACH
    root = find_projects(start.resolve())
    PROJECT, TEACH = root / "csc138", root / "csc138-teach"

SESSIONS = {s["n"]: s for s in COURSE["sessions"]}
KINDS = ("reading", "lab", "practice_exam", "exam")
ASPECTS = ["beepers", "position", "direction", "colors"]
DEFAULT_STARTER = "def main():\n    pass  # replace this line with your code\n"


class BuildError(Exception):
    pass


# ─────────────────────────────── paths ──────────────────────────────────────
def sdir(n: int) -> str:
    return f"s{n:02d}"


def student_path(n: int, kind: str) -> Path:
    return PROJECT / sdir(n) / f"csc138-{sdir(n)}-{kind.replace('_', '-')}.ipynb"


def key_path(n: int, kind: str) -> Path:
    return TEACH / sdir(n) / f"{kind.replace('_', '-')}-key.md"


def spec_path(n: int, kind: str) -> Path:
    return TEACH / sdir(n) / f"{kind}.py"


def allowed_constructs(n: int) -> set[str]:
    allowed: set[str] = set()
    for s in COURSE["sessions"]:
        if s["n"] <= n:
            allowed.update(s.get("new", []))
    return allowed


# ─────────────────────────────── spec loading ───────────────────────────────
def _as_list(worlds) -> list[str]:
    return [worlds] if isinstance(worlds, str) else list(worlds)


def _dedent(text: str) -> str:
    return textwrap.dedent(text).strip("\n") + "\n" if text else ""


def md(text):
    return {"type": "md", "text": textwrap.dedent(text).strip()}


def example(key, world, code, expect_error=False, allow=()):
    return {"type": "example", "key": key, "worlds": [world], "code": _dedent(code),
            "expect_error": expect_error, "allow": list(allow)}


def tryit(key, prompt, worlds, solution, starter=None, check=None, allow=()):
    return {"type": "tryit", "key": key, "prompt": textwrap.dedent(prompt).strip(),
            "worlds": _as_list(worlds), "solution": _dedent(solution),
            "starter": _dedent(starter) if starter is not None else DEFAULT_STARTER,
            "check": list(check or ASPECTS), "allow": list(allow)}


def problem(key, title, points, prompt, worlds, solution, starter=None, check=None,
            require=None, forbid=None, hidden_worlds=(), rubric=None, notes=None, allow=()):
    return {"type": "problem", "key": key, "title": title, "points": points,
            "prompt": textwrap.dedent(prompt).strip(), "worlds": _as_list(worlds),
            "hidden": list(hidden_worlds), "solution": _dedent(solution),
            "starter": _dedent(starter) if starter is not None else DEFAULT_STARTER,
            "check": list(check or ASPECTS), "require": dict(require or {}),
            "forbid": dict(forbid or {}), "rubric": textwrap.dedent(rubric or "").strip(),
            "notes": textwrap.dedent(notes or "").strip(), "allow": list(allow)}


def load_spec(path: Path) -> dict:
    ns = {"md": md, "example": example, "tryit": tryit, "problem": problem}
    exec(compile(path.read_text(), str(path), "exec"), ns)  # noqa: S102
    spec = {k: ns.get(k) for k in ("KIND", "SESSION", "TITLE", "INTRO", "CELLS")}
    if spec["KIND"] not in KINDS:
        raise BuildError(f"KIND must be one of {KINDS}")
    if spec["SESSION"] not in SESSIONS:
        raise BuildError("SESSION must be 1..18")
    spec["INTRO"] = textwrap.dedent(spec["INTRO"] or "").strip()
    spec["CELLS"] = spec["CELLS"] or []
    spec["path"] = path
    return spec


# ─────────────────────────────── verification ───────────────────────────────
def _vocab_errors(label: str, code: str, n: int, extra=()) -> list[str]:
    try:
        info = kh.analyze(code)
    except SyntaxError as exc:
        return [f"{label}: syntax error: {exc}"]
    if "main" not in info["all_defs"]:
        return [f"{label}: no main() defined"]
    banned = info["constructs"] - allowed_constructs(n) - set(extra)
    if banned:
        names = ", ".join(f"{b} ({kh.CONSTRUCTS[b]})" for b in sorted(banned))
        return [f"{label}: uses constructs not taught by session {n}: {names}"]
    return []


def verify(spec: dict) -> list[str]:
    """Run everything; returns a list of errors. Fills cell['expect']."""
    from csc138_helpers.teach import runner as rt  # noqa: PLC0415

    n, kind, errors = spec["SESSION"], spec["KIND"], []
    session = SESSIONS[n]
    if kind == "exam" and session["kind"] != "exam":
        errors.append(f"session {n} is not an exam session")
    if kind in ("reading", "lab") and session["kind"] != "teach":
        errors.append(f"session {n} is an exam session: only KIND='exam' belongs there")
    if kind == "practice_exam" and not session.get("practice_exam"):
        errors.append(f"session {n} has no practice exam in course.json")
    vocab_n = session["covers"][1] if kind == "exam" else n

    keys = [c["key"] for c in spec["CELLS"] if "key" in c]
    if len(keys) != len(set(keys)):
        errors.append("cell keys must be unique")
    problems = [c for c in spec["CELLS"] if c["type"] == "problem"]
    others = [c["type"] for c in spec["CELLS"] if c["type"] not in ("md",)]
    if kind == "reading" and problems:
        errors.append("a reading uses example()/tryit(), not problem()")
    if kind != "reading":
        if any(t != "problem" for t in others):
            errors.append(f"a {kind} uses only md() and problem() cells")
        want = COURSE["lab_points"] if kind == "lab" else COURSE["exam_points"]
        got = [p["points"] for p in problems]
        if got != want:
            errors.append(f"{kind} problem points must be {want} (got {got})")
        for i, p in enumerate(problems, 1):
            if p["key"] != f"p{i}":
                errors.append(f"problem {i} must have key 'p{i}' (got {p['key']!r})")
    for c in spec["CELLS"]:
        for w in c.get("worlds", []) + c.get("hidden", []):
            try:
                from stanfordkarel.karel_world import KarelWorld  # noqa: PLC0415

                kw = KarelWorld(world_text=w)
                if kw.num_avenues > 12 or kw.num_streets > 12:
                    errors.append(f"{c['key']}: world larger than 12x12 is hard to read")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{c.get('key')}: bad world ({exc}):\n{w}")
        bad = set(c.get("check", [])) - set(ASPECTS)
        if bad:
            errors.append(f"{c['key']}: unknown check aspect(s) {bad}")
    if errors:
        return errors

    for c in spec["CELLS"]:
        t, key = c["type"], c.get("key")
        if t == "md":
            continue
        code = c["code"] if t == "example" else c["solution"]
        errors += _vocab_errors(f"{key} {'code' if t == 'example' else 'solution'}",
                                code, vocab_n, c["allow"])
        worlds = c["worlds"] + c.get("hidden", [])
        res = kh.run_sandboxed([code], "main", worlds)
        if "results" not in res:
            errors.append(f"{key}: reference code failed: {res}")
            continue
        runs = res["results"]
        if t == "example":
            failed = [r["error"] for r in runs if r["error"]]
            if failed and not c["expect_error"]:
                errors.append(f"{key}: example crashed: {failed[0]}")
            if c["expect_error"] and not failed:
                errors.append(f"{key}: expect_error=True but the example ran cleanly")
            continue
        failed = [r["error"] for r in runs if r["error"]]
        if failed:
            errors.append(f"{key}: solution crashed: {failed[0]}")
            continue
        c["expect"] = [r["state"] for r in runs]
        # the starter must not already solve every world
        start = kh.run_sandboxed([c["starter"]], "main", worlds)
        if start.get("results") and all(
            not r["error"] and not rt._differences(e, r["state"], c["check"])
            for r, e in zip(start["results"], c["expect"])
        ):
            errors.append(f"{key}: the starter code already solves the problem; "
                          "tighten the check or change the world")
        if t == "problem":
            if any(r.startswith("max_calls:") for r in c["forbid"]):
                errors.append(f"{key}: max_calls rules belong in require, not forbid")
            info = kh.analyze(c["solution"])
            for rule in c["require"]:
                if not kh.rule_holds(rule, info):
                    errors.append(f"{key}: solution breaks its own require rule {rule!r}")
            for rule in c["forbid"]:
                if kh.rule_holds(rule, info):
                    errors.append(f"{key}: solution breaks its own forbid rule {rule!r}")
    return errors


# ─────────────────────────────── notebook output ────────────────────────────
def _header(spec: dict) -> str:
    n = spec["SESSION"]
    s = SESSIONS[n]
    label = {"reading": "Reading", "lab": "Lab", "practice_exam": "Practice Exam",
             "exam": "Exam"}[spec["KIND"]]
    return f"# CSC 138 · Week {s['week']}, Session {n} · {label}: {spec['TITLE']}"


SETUP_TEXT = {
    "reading": (
        "**How to use this notebook.** Choose **File → Save a copy in Drive** so your "
        "changes are kept. Then run the setup cell below (click ▶ to its left and wait "
        "for *Karel is ready*). After that, run each code cell from top to bottom, "
        "read the code, and watch Karel. You can change any example and run it again. "
        "**Try it** cells check your work: ✅ means Karel reached the goal. If a cell "
        "keeps running and never finishes, click the ■ stop button at its left: your "
        "program has an endless loop."),
    "lab": (
        "**Lab instructions**\n\n"
        "1. Choose **File → Save a copy in Drive** and work in your copy.\n"
        "2. Run the setup cell below (▶, then wait for *Karel is ready*). Run it again "
        "whenever you reopen the notebook.\n"
        "3. Solve each problem in its code cell and run the cell. The animation shows "
        "your program; ✅ means Karel matched the goal on every world. If a cell "
        "never finishes, click its ■ stop button: the program has an endless loop.\n"
        "4. Write any helper functions in the same cell, above `main()`. Leave the "
        "`run(main, ...)` line at the bottom of each cell as it is.\n"
        "5. To submit, choose **File → Download → Download .ipynb** and upload that "
        "one file to the lab assignment in Brightspace.\n\n"
        "Try each problem on your own first, without AI help. Your code is graded on "
        "the final world and on the requirements listed for each problem."),
}


def _exam_text() -> str:
    rules = "\n".join(f"- {r}" for r in COURSE["exam_rules"])
    return (f"**Exam rules**\n\n{rules}\n\n**How to work:** run the setup cell below "
            "first (▶, then wait for *Karel is ready*). Solve each problem in its own code "
            "cell, keeping the `run(main, ...)` line at the bottom, and run it to watch "
            "Karel. The notebook does not tell you whether you are right: read each goal "
            "carefully. When you finish, choose **File → Download → Download .ipynb** "
            "and upload that one file to Brightspace.")


def _setup_source(spec: dict) -> str:
    from stanfordkarel.sealed_program import seal_program  # noqa: PLC0415

    worlds, check, goals = {}, {}, {}
    graded_here = spec["KIND"] in ("reading", "lab")   # exams: no goals, no checking
    for c in spec["CELLS"]:
        if c["type"] == "md":
            continue
        worlds[c["key"]] = c["worlds"]
        if c["type"] != "example" and graded_here:
            check[c["key"]] = c["check"]
            goals[c["key"]] = seal_program(c["solution"])
    lines = [
        "#@title ▶ Run this cell first. It sets up Karel. (No need to read or edit it.)",
        "# CSC138-SETUP",
        "!pip install " + " ".join(COURSE["pip"]),
        "from csc138_helpers import *",
        "",
        "load_notebook(",
        f"    worlds={json.dumps(worlds, indent=1)},",
    ]
    if graded_here:
        lines += [f"    check={json.dumps(check)},", f"    goals={json.dumps(goals, indent=1)},"]
    return "\n".join(lines + [")"])


def _neutral_paths(text: str) -> str:
    """Rewrite local file paths in a saved traceback to what Colab would show."""
    text = re.sub(r'File "[^"]*?/(stanfordkarel|csc138_helpers)/',
                  r'File "/usr/local/lib/python3/dist-packages/\1/', text)
    return re.sub(r'File "/tmp/ipykernel_\d+/\d+\.py"', 'File "<cell>"', text)


def execute_outputs(nb) -> list[str]:
    """Run setup + example + goal cells in a local kernel; keep only their animations.

    The setup cell's pip line is skipped so the locally installed (editable)
    libraries are used. Returns a list of problems (empty = fine)."""
    from nbclient import NotebookClient  # noqa: PLC0415

    keep = [i for i, c in enumerate(nb.cells) if c.metadata.get("csc138") in ("example", "goal")]
    if not keep:
        return []
    setup = nb.cells[1]
    original = setup.source
    setup.source = original.replace("!pip install", "# !pip install")
    client = NotebookClient(nb, timeout=180, kernel_name="python3", allow_errors=True)
    problems = []
    with client.setup_kernel():
        for i in [1, *keep]:
            client.execute_cell(nb.cells[i], i)
    setup.source = original
    for i, cell in enumerate(nb.cells):
        if cell.cell_type != "code":
            continue
        if i in keep:
            cell.execution_count = None
            for o in cell.outputs:  # saved tracebacks: hide this machine's paths
                if o.output_type == "stream":
                    o.text = _neutral_paths(o.text)
            if not any("image/gif" in o.get("data", {}) for o in cell.outputs):
                problems.append(f"cell {i} ({cell.source.splitlines()[-1]}) produced no animation")
            if any(o.output_type == "error" for o in cell.outputs):
                problems.append(f"cell {i} raised: {cell.source.splitlines()[-1]}")
        else:
            cell.outputs, cell.execution_count = [], None
        cell.metadata.pop("csc138", None)
        cell.metadata.pop("execution", None)
    return problems


def _rules_md(p: dict) -> str:
    lines = []
    for rule, pts in p["require"].items():
        lines.append(f"- Your solution {kh.describe_rule(rule)} (−{pts} if not).")
    for rule, pts in p["forbid"].items():
        lines.append(f"- Your solution {kh.describe_rule(rule, forbid=True)} (−{pts} if it does).")
    return ("\n\n**Requirements**\n" + "\n".join(lines)) if lines else ""


def _check_md(check: list[str], verb: str = "Graded on") -> str:
    if set(check) == set(ASPECTS):
        return f"{verb}: beepers, Karel's final corner and direction, and corner colors."
    words = {"beepers": "beepers", "position": "Karel's final corner",
             "direction": "Karel's final direction", "colors": "corner colors"}
    return f"{verb}: " + ", ".join(words[a] for a in check) + " (nothing else matters)."


def build_notebook(spec: dict):
    import nbformat  # noqa: PLC0415

    nb = nbformat.v4.new_notebook()
    nb.metadata = {
        "colab": {"provenance": [], "toc_visible": True},
        "kernelspec": {"name": "python3", "display_name": "Python 3"},
        "language_info": {"name": "python"},
        "csc138": {"session": spec["SESSION"], "kind": spec["KIND"]},
    }
    kind = spec["KIND"]
    n = spec["SESSION"]
    helpers = "def" in allowed_constructs(SESSIONS[n].get("covers", [0, n])[1])
    top = [_header(spec)]
    if spec["INTRO"]:
        top.append(spec["INTRO"])
    intro = _exam_text() if kind in ("exam", "practice_exam") else SETUP_TEXT[kind]
    if not helpers:
        intro = intro.replace("Write any helper functions in the same cell, above `main()`. ", "")
    top.append(intro)
    if kind == "practice_exam":
        top.insert(1, "*This is a practice exam: same format, length and rules as the real "
                      "one. Time yourself.*")
    cells = [nbformat.v4.new_markdown_cell("\n\n".join(top))]
    setup = nbformat.v4.new_code_cell(_setup_source(spec))
    setup.metadata = {"cellView": "form"}
    cells.append(setup)
    for c in spec["CELLS"]:
        t = c["type"]
        if t == "md":
            cells.append(nbformat.v4.new_markdown_cell(c["text"]))
        elif t == "example":
            cell = nbformat.v4.new_code_cell(c["code"].rstrip() + f'\n\n\nrun(main, "{c["key"]}")')
            cell.metadata["csc138"] = "example"
            cells.append(cell)
        else:
            if t == "tryit":
                text = f"### ✏️ Try it\n\n{c['prompt']}\n\n*{_check_md(c['check'], 'Checked')}*"
                head = "# Try it: write your code below, then run this cell."
            else:
                text = (f"## Problem {c['key'][1:]} · {c['title']} ({c['points']} points)\n\n"
                        f"{c['prompt']}\n\n*{_check_md(c['check'])}*{_rules_md(c)}")
                head = (f"# Problem {c['key'][1:]}: write your code below"
                        + (" (helper functions go above main)" if helpers else "")
                        + ", then run this cell.")
            show = kind in ("reading", "lab")
            if show:
                many = len(c["worlds"]) > 1
                text += ("\n\n**Goal** (your program must work on all "
                         f"{len(c['worlds'])} worlds):" if many else "\n\n**Goal:**")
            cells.append(nbformat.v4.new_markdown_cell(text))
            if show:
                goal = nbformat.v4.new_code_cell(f'show_goal("{c["key"]}")')
                goal.metadata["csc138"] = "goal"
                cells.append(goal)
            cells.append(nbformat.v4.new_code_cell(
                f"{head}\n\n{c['starter'].rstrip()}\n\n\nrun(main, \"{c['key']}\")"))
    if kind == "lab":
        cells.append(nbformat.v4.new_markdown_cell(
            "## Submit\n\nRun every problem cell one last time, then choose **File → "
            "Download → Download .ipynb** and upload that single file to Brightspace."))
    nb.cells = cells
    nbformat.validate(nb)
    return nb


# ─────────────────────────────── teacher key ────────────────────────────────
def build_key(spec: dict) -> str:
    n, kind = spec["SESSION"], spec["KIND"]
    out = [f"# KEY · Session {n} · {kind.replace('_', ' ').title()}: {spec['TITLE']}",
           "", f"Student notebook: `{student_path(n, kind).relative_to(PROJECT.parent)}`  ",
           f"Spec (source of truth): `{spec['path'].relative_to(TEACH.parent)}`", ""]
    if kind != "reading":
        out += [f"Grade: `~/.venvs/csc138/bin/csc138-grade {n} {kind} "
                "<submissions folder or Brightspace zip>`", ""]
    for c in spec["CELLS"]:
        if c["type"] not in ("tryit", "problem"):
            continue
        if c["type"] == "tryit":
            out.append(f"## Try it `{c['key']}`")
        else:
            out.append(f"## Problem {c['key'][1:]} · {c['title']} ({c['points']} pts)")
        out += ["", c["prompt"], "", f"- Checked: {', '.join(c['check'])}"]
        if c["type"] == "problem":
            for rule, pts in c["require"].items():
                out.append(f"- Require `{rule}`: {kh.describe_rule(rule)} (−{pts})")
            for rule, pts in c["forbid"].items():
                out.append(f"- Forbid `{rule}`: {kh.describe_rule(rule, forbid=True)} (−{pts})")
        out += ["", "```python", c["solution"].rstrip(), "```", ""]
        for i, w in enumerate(c["worlds"] + c.get("hidden", []), 1):
            tag = " (hidden)" if i > len(c["worlds"]) else ""
            out += [f"World {i}{tag}:", "```text", kh.ascii_world(w), "```", ""]
        if c.get("rubric"):
            out += ["**Partial-credit rubric**", "", c["rubric"], ""]
        if c.get("notes"):
            out += ["**Grading notes**", "", c["notes"], ""]
    return "\n".join(out).rstrip() + "\n"


# ─────────────────────────────── lecture check ──────────────────────────────
FENCE = re.compile(r"```(\w+)[^\n]*\n(.*?)```", re.S)


def check_lecture(path: Path) -> list[str]:
    m = re.match(r"s(\d\d)", path.parent.name)
    n = int(m.group(1)) if m else 18
    text = path.read_text()
    blocks = FENCE.findall(text)
    errors, count = [], 0
    if len(re.findall(r"^\s*```", text, re.M)) % 2:
        errors.append("unbalanced ``` code fences")
    if text.count("<details") != text.count("</details>"):
        errors.append("unbalanced <details> / </details>")
    for lang, body in blocks:
        if "</details>" in body or "<details" in body:
            errors.append(f"a <details> tag is inside a ```{lang} block")
    for i, (lang, body) in enumerate(blocks):
        if lang != "world":
            continue
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if not nxt or nxt[0] != "python":
            continue  # a world with no solution: just drawn, not run
        count += 1
        label = f"world block #{count}"
        try:
            kh.ascii_world(body)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: bad world: {exc}")
            continue
        errors += _vocab_errors(label, nxt[1], n)
        res = kh.run_sandboxed([nxt[1]], "main", [body])
        if "results" not in res:
            errors.append(f"{label}: {res}")
        elif res["results"][0]["error"]:
            errors.append(f"{label}: crashed: {res['results'][0]['error']}")
        else:
            st = res["results"][0]["state"]
            print(f"  {label}: ok, Karel ends at {tuple(st['position'])} facing "
                  f"{st['direction']}, beepers {st['beepers']}")
    print(f"{path.name}: {count} world/solution pair(s) checked")
    return errors


# ─────────────────────────────── main ───────────────────────────────────────
def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "--paths":
        set_roots(Path.cwd())
        n = int(argv[1])
        print(f"student dir : {PROJECT / sdir(n)}")
        print(f"teacher dir : {TEACH / sdir(n)}")
        for k in KINDS:
            print(f"{k:14}: spec {spec_path(n, k)}\n{'':14}  out  {student_path(n, k)}")
        return 0
    path = Path(argv[0]).resolve()
    set_roots(path.parent)
    if path.suffix == ".md":
        errs = check_lecture(path)
    else:
        spec = load_spec(path)
        errs = verify(spec)
        if not errs and "--check" not in argv:
            import nbformat  # noqa: PLC0415

            nb = build_notebook(spec)
            errs = execute_outputs(nb)
        if not errs and "--check" not in argv:
            out = student_path(spec["SESSION"], spec["KIND"])
            out.parent.mkdir(parents=True, exist_ok=True)
            nbformat.write(nb, str(out))
            print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
            print(f"  Colab link (after pushing csc138): {COURSE['colab_base']}/"
                  f"{out.relative_to(PROJECT).as_posix()}")
            kp = key_path(spec["SESSION"], spec["KIND"])
            kp.write_text(build_key(spec))
            print(f"wrote {kp}")
        elif not errs:
            print("verified OK (nothing written)")
    for e in errs:
        print("ERROR:", e)
    return 1 if errs else 0


def cli() -> None:
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    cli()
