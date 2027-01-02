# csc138-helpers

Notebook helpers and course tools for **CSC 138 · Intro to Scripting with Python**
(SUNY Orange). Built on [stanfordkarel-notebooks](https://github.com/akennis/stanfordkarel-notebooks).

## In a course notebook (students)

Every notebook's setup cell does this for you:

```python
!pip install git+https://github.com/akennis/stanfordkarel-notebooks.git git+https://github.com/akennis/csc138-helpers.git
from csc138_helpers import *
load_notebook(worlds={...}, check={...}, goals={...})
```

After that, write a `main()` function with Karel's commands (`move()`, `turn_left()`,
`put_beeper()`, …) and run it with:

```python
run(main, "p1")
```

`run` shows Karel's animation for each of the cell's worlds. When the notebook has a goal,
it also says ✅ or explains what's different. `show_goal("p1")` animates the goal. Goals are
reference solutions embedded *sealed* (see `stanfordkarel.sealed_program`), so their source
isn't readable in the notebook. If a cell never finishes, the program has an
endless loop: press the cell's stop button.

## Course tools (instructor)

```bash
pip install -e ".[teach]"
csc138-build ../csc138-teach/s03/lab.py      # spec -> verified, executed notebook + key
csc138-build ../csc138-teach/s03/lecture.md  # check a lecture's whiteboard solutions
csc138-grade 3 lab submissions.zip           # autograde lab notebooks
csc138-karel ascii "Dimension: (5, 3)\nKarel: (1, 1); east"   # sketch a world
```

Run them from inside the folder that holds both `csc138/` and `csc138-teach/`, or set
`CSC138_PROJECTS`.

| Module | Purpose |
|---|---|
| `csc138_helpers/notebook.py` | `load_notebook`, `run`, `show_goal`, and the shared world comparison (`state`, `differences`) |
| `csc138_helpers/teach/build.py` | spec → notebook builder and verifier, lecture checker |
| `csc138_helpers/teach/grade.py` | autograder (folder / Brightspace zip of `.ipynb`) |
| `csc138_helpers/teach/harness.py` | sandboxed runs, code-construct analysis, ASCII worlds |
| `csc138_helpers/teach/runner.py` | headless runner with step and time limits |
| `csc138_helpers/teach/course.json` | schedule, constructs per session, points, pip lines, exam rules |

## License

MIT
