"""Build one CSC 138 notebook from its spec (command: csc138-build SPEC.py).

A spec is a Python file in csc138-teach/sNN/: reading.py, lab.py,
practice_exam.py, exam.py or lecture.py. Student notebooks go to csc138/sNN/
(the public repo); the lecture notebook stays in csc138-teach/sNN/ (private).
A lecture is built like a reading, for the teacher.

The builder runs the notebook in a local kernel and saves the animations of its
example and goal cells. That run is the only check: each of those cells must
draw something, and none may crash unless it is marked expect_error. A cell that runs too long (an endless loop) fails the build.
Exam solutions are run the same way, then left out of the saved notebook.
"""

from __future__ import annotations

import json
import re
import sys
import textwrap
from pathlib import Path

PIP = ("!pip install git+https://github.com/akennis/stanfordkarel-notebooks.git "
       "git+https://github.com/akennis/csc138-helpers.git")
COLAB = "https://colab.research.google.com/github/akennis/{repo}/blob/main/{path}"
KINDS = ("reading", "lab", "practice_exam", "exam", "lecture")
ASPECTS = ["beepers", "position", "direction", "colors"]
DEFAULT_STARTER = "def main():\n    pass  # replace this line with your code\n"
CRASH = "An error occurred during program execution"
CELL_TIMEOUT = 60  # seconds
DEF_SESSION = 2  # helper functions are taught from this session on
LOOP_SESSION = 5  # while (the only loop that can run forever) is taught from this session on
EXAM_RULES = [
    "You have 100 minutes. Work alone.",
    "No AI tools of any kind. Before you start, turn off Colab's AI code completion: "
    "Tools → Settings → AI Assistance → uncheck every AI option.",
    "Use only this notebook. Do not open other notebooks, websites or notes unless your "
    "instructor says otherwise.",
    "Partial credit is possible: a program that gets part of the way is worth more than "
    "an empty cell, so always leave your best attempt in place.",
]


class BuildError(Exception):
    pass


# ─────────────────────────────── spec ───────────────────────────────────────
def _code(text: str) -> str:
    return textwrap.dedent(text).strip("\n") + "\n"


def _text(text: str) -> str:
    return textwrap.dedent(text).strip()


def _check(check) -> list[str]:
    """The aspects run() compares. Colors are always among them: a solution that
    never paints leaves no colors, so this only catches a program that paints."""
    check = list(check or ASPECTS)
    if set(check) - set(ASPECTS):
        raise BuildError(f"check may only name {ASPECTS}, got {check}")
    return check if "colors" in check else [*check, "colors"]


def md(text):
    return {"type": "md", "text": _text(text)}


def example(key, world, code, expect_error=False):
    return {"type": "example", "key": key, "worlds": [world], "code": _code(code),
            "expect_error": expect_error}


def tryit(key, prompt, worlds, solution, starter=None, check=None):
    return {"type": "tryit", "key": key, "prompt": _text(prompt),
            "worlds": [worlds] if isinstance(worlds, str) else list(worlds),
            "solution": _code(solution), "check": _check(check),
            "starter": DEFAULT_STARTER if starter is None else _code(starter)}


def problem(key, title, points, prompt, worlds, solution, starter=None, check=None):
    cell = tryit(key, prompt, worlds, solution, starter, check)
    cell.update(type="problem", title=title, points=points)
    return cell


def load_spec(path: Path) -> dict:
    names = {f.__name__: f for f in (md, example, tryit, problem)}
    try:
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), names)  # noqa: S102
    except BuildError:
        raise
    except SyntaxError as exc:
        raise BuildError(f"{path.name} line {exc.lineno}: {exc.msg}") from exc
    except Exception as exc:
        raise BuildError(f"{path.name}: {type(exc).__name__}: {exc}") from exc
    spec = {k: names.get(k) for k in ("KIND", "SESSION", "TITLE", "INTRO", "CELLS")}
    if spec["KIND"] not in KINDS:
        raise BuildError(f"KIND must be one of {KINDS}")
    if spec["SESSION"] not in range(1, 19):
        raise BuildError("SESSION must be 1..18")
    spec["INTRO"] = _text(spec["INTRO"] or "")
    spec["CELLS"] = spec["CELLS"] or []
    keys = [c["key"] for c in spec["CELLS"] if "key" in c]
    if len(keys) != len(set(keys)):
        raise BuildError("cell keys must be unique")
    return spec


# ─────────────────────────────── notebook ───────────────────────────────────
def _student_text(kind: str, n: int) -> str:
    if kind in ("practice_exam", "exam"):
        rules = "\n".join(f"- {r}" for r in EXAM_RULES)
        return (f"**Exam rules**\n\n{rules}\n\n**How to work:** run the setup cell below "
                "first (▶, then wait for *Karel is ready*). Solve each problem in its own code "
                "cell, keeping the `run(main, ...)` line at the bottom, and run it to watch "
                "Karel. The notebook does not tell you whether you are right: read each goal "
                "carefully. When you finish, choose **File → Download → Download .ipynb** "
                "and upload that one file to Brightspace.")
    if kind == "reading":
        return ("**How to use this notebook.** Choose **File → Save a copy in Drive** so your "
                "changes are kept. Then run the setup cell below (click ▶ to its left and wait "
                "for *Karel is ready*). After that, run each code cell from top to bottom, "
                "read the code, and watch Karel. You can change any example and run it again. "
                "**Try it** cells check your work: ✅ means Karel reached the goal."
                + (" If a cell keeps running and never finishes, click the ■ stop button at "
                   "its left: your program has an endless loop." if n >= LOOP_SESSION else ""))
    helpers = "Write any helper functions in the same cell, above `main()`. " if n >= DEF_SESSION else ""
    return ("**Lab instructions**\n\n"
            "1. Choose **File → Save a copy in Drive** and work in your copy.\n"
            "2. Run the setup cell below (▶, then wait for *Karel is ready*). Run it again "
            "whenever you reopen the notebook.\n"
            "3. Solve each problem in its code cell and run the cell. The animation shows "
            "your program; ✅ means Karel matched the goal on every world."
            + (" If a cell never finishes, click its ■ stop button: the program has an "
               "endless loop." if n >= LOOP_SESSION else "") + "\n"
            f"4. {helpers}Leave the `run(main, ...)` line at the bottom of each cell as it is.\n"
            "5. To submit, choose **File → Download → Download .ipynb** and upload that "
            "one file to the lab assignment in Brightspace.\n\n"
            "Try each problem on your own first, without AI help.")


def _checked(cell: dict, verb: str = "Checked") -> str:
    """The line under a prompt saying what is checked.

    Colors are always checked, but they are named only when the solution paints:
    otherwise the check can only catch a program that paints, and naming colors
    would mention something the prompt never does.
    """
    check = cell["check"]
    if "paint_corner" not in cell["solution"]:
        check = [a for a in check if a != "colors"]
    if set(check) == set(ASPECTS):
        return f"{verb}: beepers, Karel's final corner and direction, and corner colors."
    if set(check) == {"beepers", "position", "direction"}:
        return f"{verb}: beepers, and Karel's final corner and direction."
    words = {"beepers": "beepers", "position": "Karel's final corner",
             "direction": "Karel's final direction", "colors": "corner colors"}
    return f"{verb}: " + ", ".join(words[a] for a in check) + " (nothing else matters)."


def _setup_source(spec: dict, goals: bool) -> str:
    from stanfordkarel.sealed_program import seal_program  # noqa: PLC0415

    worlds = {c["key"]: c["worlds"] for c in spec["CELLS"] if "worlds" in c}
    tasks = [c for c in spec["CELLS"] if c["type"] in ("tryit", "problem")]
    lines = ["#@title ▶ Run this cell first. It sets up Karel. (No need to read or edit it.)",
             PIP, "from csc138_helpers import *", "", "load_notebook(",
             f"    worlds={json.dumps(worlds, indent=1)},"]
    if goals and tasks:
        check = {c["key"]: c["check"] for c in tasks}
        sealed = {c["key"]: seal_program(c["solution"]) for c in tasks}
        lines += [f"    check={json.dumps(check)},", f"    goals={json.dumps(sealed, indent=1)},"]
    return "\n".join([*lines, ")"])


def build_notebook(spec: dict, goals: bool):
    """The notebook, without outputs. goals=False leaves out goals and checking (exams)."""
    import nbformat  # noqa: PLC0415
    from nbformat.v4 import new_code_cell, new_markdown_cell  # noqa: PLC0415

    kind, n = spec["KIND"], spec["SESSION"]
    label = {"reading": "Reading", "lab": "Lab", "practice_exam": "Practice Exam",
             "exam": "Exam", "lecture": "Lecture"}[kind]
    top = [f"# CSC 138 · Week {(n + 1) // 2}, Session {n} · {label}: {spec['TITLE']}"]
    if kind == "practice_exam":
        top.append("*This is a practice exam: same format, length and rules as the real one. "
                   "Time yourself.*")
    if kind == "lecture":
        top.append("*Teacher notes. Not for students.*")
    if spec["INTRO"]:
        top.append(spec["INTRO"])
    if kind != "lecture":
        top.append(_student_text(kind, n))
    setup = new_code_cell(_setup_source(spec, goals))
    setup.metadata = {"cellView": "form"}
    cells = [new_markdown_cell("\n\n".join(top)), setup]

    def shown(source: str, expect_error: bool = False):
        cell = new_code_cell(source)
        # the builder runs this cell and keeps its output
        cell.metadata["csc138"] = {"expect_error": expect_error}
        return cell

    for c in spec["CELLS"]:
        t, key = c["type"], c.get("key")
        if t == "md":
            cells.append(new_markdown_cell(c["text"]))
        elif t == "example":
            cells.append(shown(f'{c["code"].rstrip()}\n\n\nrun(main, "{key}")', c["expect_error"]))
        else:
            if t == "tryit":
                text = f"### ✏️ Try it\n\n{c['prompt']}\n\n*{_checked(c)}*"
                head = "# Try it: write your code below, then run this cell."
            else:
                text = (f"## Problem {key[1:]} · {c['title']} ({c['points']} points)\n\n"
                        f"{c['prompt']}\n\n*{_checked(c, 'Checked' if goals else 'Graded on')}*")
                head = (f"# Problem {key[1:]}: write your code below"
                        + (" (helper functions go above main)" if n >= DEF_SESSION else "")
                        + ", then run this cell.")
            if goals:
                many = len(c["worlds"]) > 1
                text += (f"\n\n**Goal** (your program must work on all {len(c['worlds'])} "
                         "worlds):" if many else "\n\n**Goal:**")
            cells.append(new_markdown_cell(text))
            if goals:
                cells.append(shown(f'show_goal("{key}")'))
            cells.append(new_code_cell(f"{head}\n\n{c['starter'].rstrip()}\n\n\nrun(main, \"{key}\")"))
    if kind == "lab":
        cells.append(new_markdown_cell(
            "## Submit\n\nRun every problem cell one last time, then choose **File → "
            "Download → Download .ipynb** and upload that single file to Brightspace."))
    nb = nbformat.v4.new_notebook(cells=cells)
    nb.metadata = {"colab": {"provenance": [], "toc_visible": True},
                   "kernelspec": {"name": "python3", "display_name": "Python 3"},
                   "language_info": {"name": "python"}}
    nbformat.validate(nb)
    return nb


def _neutral_paths(text: str) -> str:
    """Rewrite local file paths in a saved traceback to what Colab would show."""
    text = re.sub(r'File "[^"]*?/(stanfordkarel|csc138_helpers)/',
                  r'File "/usr/local/lib/python3/dist-packages/\1/', text)
    return re.sub(r'File "/tmp/ipykernel_\d+/\d+\.py"', 'File "<cell>"', text)


def run_notebook(nb, folder: Path) -> list[str]:
    """Run the setup cell and every tagged cell; keep only their outputs.

    The pip line is skipped, so the locally installed libraries are used. The
    kernel starts in `folder`, so a stray `stanfordkarel` folder in the current
    directory can't hide the installed library.
    Returns the problems found (empty = fine).
    """
    from nbclient import NotebookClient  # noqa: PLC0415
    from nbclient.exceptions import CellTimeoutError  # noqa: PLC0415

    setup = nb.cells[1]
    original = setup.source
    setup.source = original.replace(PIP, "# " + PIP)
    tagged = [i for i, c in enumerate(nb.cells) if c.metadata.get("csc138")]
    client = NotebookClient(nb, timeout=CELL_TIMEOUT, kernel_name="python3", allow_errors=True,
                            resources={"metadata": {"path": str(folder)}})
    with client.setup_kernel():
        for i in [1, *tagged]:
            try:
                client.execute_cell(nb.cells[i], i)
            except CellTimeoutError:
                return [f"{nb.cells[i].source.splitlines()[-1]}: still running after "
                        f"{CELL_TIMEOUT} s (endless loop?)"]
    setup.source = original
    problems = []
    if any(o.output_type == "error" for o in setup.outputs):
        problems.append("the setup cell failed: " + " ".join(
            o.get("evalue", "") for o in setup.outputs if o.output_type == "error"))
    for cell in nb.cells:
        if cell.cell_type != "code":
            continue
        tag = cell.metadata.pop("csc138", None)
        cell.metadata.pop("execution", None)
        cell.execution_count = None
        if not tag:
            cell.outputs = []
            continue
        name = cell.source.splitlines()[-1]
        text = "".join(o.get("text", "") for o in cell.outputs if o.output_type == "stream")
        for o in cell.outputs:
            if o.output_type == "stream":
                o.text = _neutral_paths(o.text)
        if any(o.output_type == "error" for o in cell.outputs):
            err = next(o for o in cell.outputs if o.output_type == "error")
            problems.append(f"{name}: raised {err.ename}: {err.evalue}")
        elif not any(m.startswith("image/") for o in cell.outputs for m in o.get("data", {})):
            problems.append(f"{name}: drew nothing")
        wanted = tag["expect_error"]
        if CRASH in text and not wanted:
            why = [line for line in text.splitlines() if line.strip() and "Warning" not in line]
            problems.append(f"{name}: Karel crashed: {why[-1]}")
        elif wanted and CRASH not in text:
            problems.append(f"{name}: marked expect_error, but Karel did not crash")
    return problems


# ─────────────────────────────── main ───────────────────────────────────────
def _repeated_worlds(spec: dict, path: Path) -> list[str]:
    """Worlds this spec shares with the session's other specs or the previous
    session's (they should differ)."""
    def worlds(s: dict) -> dict[str, str]:
        return {" ".join(w.split()): c["key"] for c in s["CELLS"] for w in c.get("worlds", [])}

    previous = path.parent.parent / f"s{spec['SESSION'] - 1:02d}"
    others = sorted(path.parent.glob("*.py")) + sorted(previous.glob("*.py"))
    mine, found = worlds(spec), []
    for other in others:
        if other == path or other.stem not in KINDS:
            continue
        try:
            theirs = worlds(load_spec(other))
        except Exception as exc:  # noqa: BLE001  (a half-written spec mustn't block this build)
            found.append(f"couldn't read {other.name} to compare worlds: {exc}")
            continue
        where = other.name if other.parent == path.parent else f"{other.parent.name}/{other.name}"
        found += [f"{mine[w]} uses the same world as {where} {theirs[w]}"
                  for w in mine.keys() & theirs.keys()]
    return found


def build(path: Path) -> Path:
    import nbformat  # noqa: PLC0415

    spec = load_spec(path)
    for warning in _repeated_worlds(spec, path):
        print(f"warning: {warning}")
    kind, n = spec["KIND"], spec["SESSION"]
    folder = f"s{n:02d}"
    if path.parent.name != folder or path.parent.parent.name != "csc138-teach":
        raise BuildError(f"put the spec in csc138-teach/{folder}/ (SESSION = {n})")
    name = f"csc138-{folder}-{kind.replace('_', '-')}.ipynb"
    if kind == "lecture":
        repo, out = "csc138-teach", path.parent / name
    else:
        repo, out = "csc138", path.parent.parent.parent / "csc138" / folder / name
    is_exam = kind in ("practice_exam", "exam")
    nb = build_notebook(spec, goals=True)  # exams too: this run checks their solutions
    problems = run_notebook(nb, path.parent)
    if problems:
        raise BuildError("\n".join(problems))
    if is_exam:
        nb = build_notebook(spec, goals=False)
    out.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(nb, str(out))
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
    print(f"  Colab link (after pushing {repo}): "
          + COLAB.format(repo=repo, path=f"{folder}/{name}"))
    return out


def cli() -> None:
    args = sys.argv[1:]
    if len(args) != 1:
        print(__doc__)
        sys.exit(2)
    try:
        build(Path(args[0]).resolve())
    except BuildError as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    cli()
