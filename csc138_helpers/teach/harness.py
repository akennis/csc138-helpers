"""Shared helpers for build.py and grade.py: code analysis, ASCII worlds, sandboxed runs.

CLI (csc138-karel):
  csc138-karel ascii "<world text with \\n>"     -> whiteboard sketch
  csc138-karel ascii -f world.w
  csc138-karel try -w "<world>" -c code.py     -> run a program, print its end state
  python -m csc138_helpers.teach.harness _child -> JSON in/out sandbox (internal)
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import types
from pathlib import Path


# ─────────────────────────── construct detection ────────────────────────────
# Names used by course.json "new" lists, spec require/forbid dicts, and the
# vocabulary check. Keep this table and course.json in step.
CONSTRUCTS = {
    "def": "defines a helper function (other than main)",
    "if": "an if statement",
    "not": "the not operator",
    "for": "a for loop",
    "range": "range(...)",
    "while": "a while loop",
    "else": "an else branch",
    "elif": "an elif branch",
    "and_or": "and / or",
    "params": "a function with parameters",
    "assign": "a variable assignment",
    "augassign": "+= / -= style update",
    "compare": "a comparison (==, <, >= ...)",
    "arith_basic": "+ or - arithmetic",
    "arith": "*, /, //, % or ** arithmetic",
    "print": "print(...)",
    "return": "a return statement",
    "fstring": "an f-string",
    "subscript": "indexing with [ ]",
    "slice": "slicing with [a:b]",
    "method": "a method call such as text.upper()",
    "len": "len(...)",
    "in": "the in operator",
    "str_conv": "str(...) / int(...) conversion",
    "list": "a list",
    "tuple": "a tuple or tuple unpacking",
    "dict": "a dictionary",
    "global": "the global statement",
    "try": "try / except",
    "raise": "raise",
    "break": "break / continue",
    "lambda": "lambda",
    "class": "a class",
    "import": "an import",
    "comprehension": "a comprehension",
    "with": "a with statement",
    "nested_loop": "a loop inside a loop",
    "nested_def": "a function defined inside another function",
}

KAREL_API = {
    "move", "turn_left", "put_beeper", "pick_beeper", "paint_corner",
    "front_is_clear", "front_is_blocked", "left_is_clear", "left_is_blocked",
    "right_is_clear", "right_is_blocked", "beepers_present", "no_beepers_present",
    "beepers_in_bag", "no_beepers_in_bag", "facing_north", "not_facing_north",
    "facing_east", "not_facing_east", "facing_west", "not_facing_west",
    "facing_south", "not_facing_south", "corner_color_is",
}


def clean_source(src: str) -> str:
    """Drop notebook magics/shell lines (%pip, !ls) so the code parses as Python."""
    return "\n".join(
        "" if line.lstrip().startswith(("%", "!")) else line for line in src.splitlines()
    )


def _function_defs(tree: ast.AST) -> dict[str, ast.FunctionDef]:
    defs: dict[str, ast.FunctionDef] = {}
    for node in getattr(tree, "body", []):  # top-level only; later wins
        if isinstance(node, ast.FunctionDef):
            defs[node.name] = node
    return defs


def reachable_defs(tree: ast.AST, root: str) -> list[ast.FunctionDef]:
    """Top-level functions reachable from `root` by calls (root included)."""
    defs = _function_defs(tree)
    seen, todo = [], [root]
    while todo:
        name = todo.pop()
        if name in seen or name not in defs:
            continue
        seen.append(name)
        for node in ast.walk(defs[name]):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                todo.append(node.func.id)
    return [defs[n] for n in seen]


def constructs_in(nodes: list[ast.AST], root: str = "main") -> set[str]:
    """Construct names (see CONSTRUCTS) used anywhere in the given nodes."""
    found: set[str] = set()

    def loops_inside(node: ast.AST) -> bool:
        return any(isinstance(n, (ast.For, ast.While)) for n in ast.walk(node) if n is not node)

    for top in nodes:
        for node in ast.walk(top):
            if isinstance(node, ast.FunctionDef):
                if node is not top:
                    found.add("nested_def")
                if node.name != root:
                    found.add("def")
                if node.args.args or node.args.kwonlyargs or node.args.vararg:
                    found.add("params")
            elif isinstance(node, ast.If):
                found.add("if")
                if node.orelse:
                    if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                        found.add("elif")
                    else:
                        found.add("else")
            elif isinstance(node, ast.IfExp):
                found.update({"if", "else"})
            elif isinstance(node, (ast.For, ast.While)):
                found.add("for" if isinstance(node, ast.For) else "while")
                if node.orelse:
                    found.add("else")
                if loops_inside(node):
                    found.add("nested_loop")
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                found.add("not")
            elif isinstance(node, ast.BoolOp):
                found.add("and_or")
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                found.add("assign")
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(isinstance(t, (ast.Tuple, ast.List)) for t in targets):
                    found.add("tuple")
            elif isinstance(node, ast.AugAssign):
                found.update({"assign", "augassign"})
                found.add("arith_basic" if isinstance(node.op, (ast.Add, ast.Sub)) else "arith")
            elif isinstance(node, ast.Compare):
                if any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                    found.add("in")
                if any(not isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                    found.add("compare")
            elif isinstance(node, ast.BinOp):
                found.add("arith_basic" if isinstance(node.op, (ast.Add, ast.Sub)) else "arith")
            elif isinstance(node, ast.Return):
                found.add("return")
            elif isinstance(node, ast.JoinedStr):
                found.add("fstring")
            elif isinstance(node, ast.Subscript):
                found.add("slice" if isinstance(node.slice, ast.Slice) else "subscript")
            elif isinstance(node, (ast.List, ast.ListComp)) and not isinstance(
                getattr(node, "ctx", None), ast.Store
            ):
                found.add("list")
            elif isinstance(node, ast.Tuple) and isinstance(node.ctx, ast.Load):
                found.add("tuple")
            elif isinstance(node, (ast.Dict, ast.DictComp)):
                found.add("dict")
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                found.add("global")
            elif isinstance(node, ast.Try):
                found.add("try")
            elif isinstance(node, ast.Raise):
                found.add("raise")
            elif isinstance(node, (ast.Break, ast.Continue)):
                found.add("break")
            elif isinstance(node, ast.Lambda):
                found.add("lambda")
            elif isinstance(node, ast.ClassDef):
                found.add("class")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                found.add("import")
            elif isinstance(node, ast.With):
                found.add("with")
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                found.add("comprehension")
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name):
                    if fn.id in ("range", "print", "len"):
                        found.add(fn.id)
                    elif fn.id in ("str", "int", "float"):
                        found.add("str_conv")
                    elif fn.id == "list":
                        found.add("list")
                    elif fn.id == "dict":
                        found.add("dict")
                    elif fn.id == "tuple":
                        found.add("tuple")
                elif isinstance(fn, ast.Attribute):
                    found.add("method")
    return found


def calls_in(nodes: list[ast.AST]) -> list[str]:
    return [
        n.func.id
        for top in nodes
        for n in ast.walk(top)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    ]


def _loop_calls_looper(nodes: list[ast.FunctionDef]) -> bool:
    """True when a loop calls (directly or through helpers) a function with a loop."""
    defs = {d.name: d for d in nodes}

    def has_loop(name: str, seen: set[str]) -> bool:
        if name not in defs or name in seen:
            return False
        seen.add(name)
        body = defs[name]
        if any(isinstance(n, (ast.For, ast.While)) for n in ast.walk(body)):
            return True
        return any(has_loop(c, seen) for c in calls_in([body]))

    for d in nodes:
        for loop in (n for n in ast.walk(d) if isinstance(n, (ast.For, ast.While))):
            if any(has_loop(c, set()) for c in calls_in([loop])):
                return True
    return False


def analyze(source: str, root: str = "main") -> dict:
    """Constructs/defs/calls used by `root` and everything it calls."""
    tree = ast.parse(clean_source(source))
    nodes = reachable_defs(tree, root)
    constructs = constructs_in(nodes, root)
    if "nested_loop" not in constructs and _loop_calls_looper(nodes):
        constructs.add("nested_loop")
    return {
        "constructs": constructs,
        "defs": [d.name for d in nodes],
        "all_defs": list(_function_defs(tree)),
        "calls": calls_in(nodes),
    }


def rule_holds(rule: str, info: dict) -> bool:
    """A require/forbid rule: a construct name, 'def:NAME', 'call:NAME', or
    'max_calls:NAME:N' (NAME appears in the code at most N times)."""
    if rule.startswith("def:"):
        return rule[4:] in info["defs"]
    if rule.startswith("call:"):
        return rule[5:] in info["calls"]
    if rule.startswith("max_calls:"):
        _, name, limit = rule.split(":")
        return info["calls"].count(name) <= int(limit)
    if rule not in CONSTRUCTS:
        raise ValueError(f"unknown rule {rule!r}")
    return rule in info["constructs"]


def describe_rule(rule: str, forbid: bool = False) -> str:
    """Completes the sentence 'Your solution ...'."""
    must = "must not" if forbid else "must"
    if rule.startswith("def:"):
        return f"{must} define a function named {rule[4:]}()"
    if rule.startswith("call:"):
        return f"{must} call {rule[5:]}()"
    if rule.startswith("max_calls:"):
        _, name, limit = rule.split(":")
        return f"{must} write {name}() more than {limit} time(s)" if forbid else \
            f"must write {name}() at most {limit} time(s) (let a loop or function repeat it)"
    return f"{must} use {CONSTRUCTS[rule]}"


# ─────────────────────────────── ASCII worlds ───────────────────────────────
def ascii_world(world_text: str) -> str:
    """Whiteboard sketch. Corners are 4 chars wide: Karel arrow, beeper count,
    color initial (lower case). '|' and '---' are walls; '+' marks the outer wall."""
    from stanfordkarel.karel_world import KarelWorld  # noqa: PLC0415

    w = KarelWorld(world_text=world_text)
    arrow = {"east": ">", "west": "<", "north": "^", "south": "v"}
    walls = {(x.avenue, x.street, x.direction.value) for x in w.walls}
    for a, s, d in list(walls):
        alt = {"north": (a, s + 1, "south"), "south": (a, s - 1, "north"),
               "east": (a + 1, s, "west"), "west": (a - 1, s, "east")}[d]
        walls.add(alt)
    ka, ks = w.karel_start_location
    border = "     +" + "-" * (4 * w.num_avenues - 1) + "+"
    lines = [border]
    for s in range(w.num_streets, 0, -1):
        row = f"{s:>3}  |"
        for a in range(1, w.num_avenues + 1):
            k = arrow[w.karel_start_direction.value] if (a, s) == (ka, ks) else " "
            n = w.beepers.get((a, s), 0)
            b = str(n) if n else ("." if k == " " else " ")
            c = (w.corner_colors.get((a, s)) or " ")[0].lower()
            cell = f"{k}{b}{c}"
            cell = cell.center(3) if cell.strip() == "." else cell
            row += cell + ("|" if (a, s, "east") in walls or a == w.num_avenues else " ")
        lines.append(row)
        if s > 1:
            sep = "     |"
            for a in range(1, w.num_avenues + 1):
                sep += ("---" if (a, s, "south") in walls else "   ") + (
                    "|" if a == w.num_avenues else " ")
            lines.append(sep)
    lines.append(border)
    lines.append("      " + "".join(f"{a:<4}" for a in range(1, w.num_avenues + 1)).rstrip())
    bag = w.karel_start_beeper_count
    lines.append(f"   Karel at ({ka}, {ks}) facing {w.karel_start_direction.value}; "
                 f"bag: {'infinite' if bag < 0 else bag}")
    return "\n".join(lines)


# ─────────────────────────────── sandboxed runs ─────────────────────────────
# Student (and reference) code runs in a child process with a wall-clock
# timeout, because a loop with no Karel calls never trips the step limit.

def _child() -> None:
    """Read one job (JSON) on stdin, run it, print JSON results."""
    from csc138_helpers.teach import runner as rt  # noqa: PLC0415

    job = json.load(sys.stdin)
    mod = types.ModuleType("submission")
    sys.modules["submission"] = mod
    ns = mod.__dict__
    for name in KAREL_API:  # harmless stand-ins for stray top-level calls
        ns[name] = (lambda *a: False)
    ns["run"] = lambda *a, **k: None
    ns["load_notebook"] = lambda *a, **k: None
    ns["show_goal"] = lambda *a, **k: None
    ns["run_karel_program"] = lambda *a, **k: None
    ns["KarelException"] = rt.KarelException
    for color in ("RED", "BLACK", "CYAN", "DARK_GRAY", "GRAY", "GREEN", "LIGHT_GRAY",
                  "MAGENTA", "ORANGE", "PINK", "WHITE", "BLUE", "YELLOW", "BLANK"):
        ns[color] = getattr(rt, color)
    rt._TIME_LIMIT = job.get("time_limit", rt._TIME_LIMIT)
    out = {"results": []}
    try:
        for src in job["cells"]:
            exec(compile(clean_source(src), "<cell>", "exec"), ns)  # noqa: S102
        func = ns[job["func"]]
    except Exception as exc:  # noqa: BLE001  (no "results" key on a load error)
        print(json.dumps({"load_error": f"{type(exc).__name__}: {exc}"}))
        return
    for world in job["worlds"]:
        karel, frames, error = rt._execute(func, world, record=job.get("gif", False))
        result = {"error": error, "state": rt._state(karel)}
        if job.get("gif"):
            import base64  # noqa: PLC0415

            result["gif"] = base64.b64encode(rt._gif(frames)).decode()
        out["results"].append(result)
    print(json.dumps(out))


def run_sandboxed(cells: list[str], func: str, worlds: list[str],
                  gif: bool = False, time_limit: int = 10) -> dict:
    """Run `func` (defined by executing `cells` in order) on each world.

    Returns {"results": [{"error", "state", ["gif"]}...]} or {"load_error"} /
    {"timeout": True}.
    """
    job = json.dumps({"cells": cells, "func": func, "worlds": worlds, "gif": gif,
                      "time_limit": time_limit})
    timeout = 20 + time_limit * (len(worlds) + 1)  # backstop: loading the cells hung
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-m", "csc138_helpers.teach.harness", "_child"],
            input=job, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"timeout": True}
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    if not lines:
        return {"load_error": (proc.stderr or proc.stdout or "no output").strip()[-800:]}
    return json.loads(lines[-1])


def _main(argv: list[str]) -> None:
    if argv[:1] == ["_child"]:
        _child()
        return
    if argv[:1] == ["ascii"]:
        text = Path(argv[2]).read_text() if argv[1:2] == ["-f"] else argv[1]
        print(ascii_world(text.replace("\\n", "\n")))
        return
    if argv[:1] == ["try"]:
        world = argv[argv.index("-w") + 1].replace("\\n", "\n")
        code = Path(argv[argv.index("-c") + 1]).read_text()
        res = run_sandboxed([code], "main", [world])
        print(json.dumps(res, indent=1))
        return
    print(__doc__)


def cli() -> None:
    _main(sys.argv[1:])


if __name__ == "__main__":
    cli()
