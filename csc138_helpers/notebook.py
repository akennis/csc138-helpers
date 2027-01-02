"""Notebook helpers: load_notebook(...), show_goal(key) and run(main, key).

Everything Karel-related comes from the stanfordkarel-notebooks library:
animations from run_karel_program(), and goals from a *sealed* reference solution
(stanfordkarel.sealed_program) embedded in the notebook, so the solution's
source is not visible. run() runs a student's program once, animates that run,
and compares its final world with the sealed solution's (run headlessly).
"""
import contextlib as _contextlib
import io as _io

from stanfordkarel import run_karel_program
from stanfordkarel.karel_executor import execute_student_program as _execute
from stanfordkarel.karel_program import KarelProgram as _KarelProgram
from stanfordkarel.sealed_program import load_sealed_main as _load_sealed_main
from stanfordkarel.student_code import StudentCode as _StudentCode

_WORLDS, _CHECK, _GOALS = {}, {}, {}
_EXPECTED = {}  # key -> final states of the sealed solution, computed on first use


def load_notebook(worlds, check=None, goals=None):
    """Called once by the notebook's setup cell with that notebook's data.

    worlds: {key: [world text, ...]}; check: {key: [aspects]};
    goals: {key: sealed solution} (omitted on exams: no goals, no checking).
    """
    for table, value in ((_WORLDS, worlds), (_CHECK, check), (_GOALS, goals), (_EXPECTED, None)):
        table.clear()
        table.update(value or {})
    print("Karel is ready.")


def _cell_size(worlds):
    return 40 if len(worlds) == 1 else 32


def _animate(main, world, cell_size):
    """Run main() once on a world, showing the animation: its final state, or None if it crashed."""
    karel = run_karel_program(world_text=world, main_func=main, cell_size=cell_size, speed=70)
    return state(karel) if karel.finished else None


def _final_state(main, world):
    """Run main() headlessly on a world: its final state, or None if it crashed."""
    karel = _KarelProgram(world_text=world)
    quiet = _io.StringIO()
    with _contextlib.redirect_stdout(quiet), _contextlib.redirect_stderr(quiet):
        finished = _execute(_StudentCode(main_func=main), karel)
    return state(karel) if finished else None


def state(karel):
    """The parts of a finished world that are checked, as plain data."""
    return {
        "beepers": sorted([a, s, n] for (a, s), n in karel.world.beepers.items() if n),
        "position": [karel.avenue, karel.street],
        "direction": karel.direction.value,
        "colors": sorted([a, s, c] for (a, s), c in karel.world.corner_colors.items() if c),
    }


def differences(expected, actual, aspects):
    """Plain-English list of the ways `actual` misses `expected` (empty = match)."""
    out = []
    if "position" in aspects and expected["position"] != actual["position"]:
        out.append("Karel should finish on corner (%d, %d), not (%d, %d)."
                   % tuple(expected["position"] + actual["position"]))
    if "direction" in aspects and expected["direction"] != actual["direction"]:
        out.append("Karel should finish facing %s, not %s."
                   % (expected["direction"], actual["direction"]))
    for aspect, noun in (("beepers", "beeper(s)"), ("colors", "color")):
        if aspect not in aspects:
            continue
        want = {(a, s): v for a, s, v in expected[aspect]}
        have = {(a, s): v for a, s, v in actual[aspect]}
        empty = 0 if aspect == "beepers" else "unpainted"
        bad = sorted(c for c in set(want) | set(have) if want.get(c, empty) != have.get(c, empty))
        for a, s in bad[:3]:
            if aspect == "beepers":
                out.append("Corner (%d, %d) should hold %d beeper(s), but holds %d."
                           % (a, s, want.get((a, s), 0), have.get((a, s), 0)))
            else:
                out.append("Corner (%d, %d) should be %s, but is %s."
                           % (a, s, want.get((a, s), empty), have.get((a, s), empty)))
        if len(bad) > 3:
            out.append("...and %d more corner(s) with the wrong %s." % (len(bad) - 3, noun))
    return out


def show_goal(key):
    """Animate the goal for a try-it or problem: the reference solution, running."""
    worlds = _WORLDS[key]
    for i, world in enumerate(worlds):
        if len(worlds) > 1:
            print("Goal, world %d of %d" % (i + 1, len(worlds)))
        _animate(_load_sealed_main(_GOALS[key]), world, _cell_size(worlds))


def run(main, key):
    """Run your main() on this cell's world(s), and check it when there is a goal.

    If the cell keeps running and never finishes, your program has an endless
    loop: click the stop button to the left of the cell.
    """
    worlds = _WORLDS[key]
    checking = key in _GOALS
    if checking and key not in _EXPECTED:
        goal = _load_sealed_main(_GOALS[key])
        _EXPECTED[key] = [_final_state(goal, w) for w in worlds]
    passed = 0
    for i, world in enumerate(worlds):
        if len(worlds) > 1:
            print("World %d of %d" % (i + 1, len(worlds)))
        final = _animate(main, world, _cell_size(worlds))  # the run that is checked
        if not checking:
            continue
        if final is None:
            print("\u274c Karel stopped with an error (see the message above).")
            continue
        problems = differences(_EXPECTED[key][i], final, _CHECK[key])
        if problems:
            print("\u274c Not quite:")
            for p in problems:
                print("   - " + p)
        else:
            passed += 1
            print("\u2705 Goal reached!")
    if checking and len(worlds) > 1:
        print("Passed %d of %d worlds." % (passed, len(worlds)))
