# csc138-helpers

Notebook helpers and the notebook builder for **CSC 138 · Intro to Scripting with Python**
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
isn't readable in the notebook. Karel stops after 1000 steps (the library's cap), which
ends most endless loops. If a cell still never finishes, press its stop button.

## Building notebooks (instructor)

```bash
pip install -e ".[build]"
csc138-build csc138-teach/s03/lab.py
```

A spec is a Python file in `csc138-teach/sNN/`: `reading.py`, `lab.py`,
`practice_exam.py`, `exam.py` or `lecture.py`. The builder writes student notebooks to
`csc138/sNN/` and the lecture notebook (teacher-only) next to its spec. It runs each
notebook's example and goal cells in a local kernel and saves their animations as outputs.
That run is the check: a crash, a missing animation or an endless loop fails the build.
Exams are checked the same way, then saved without goals.

| Module | Purpose |
|---|---|
| `csc138_helpers/notebook.py` | what notebooks call: `load_notebook`, `run`, `show_goal` |
| `csc138_helpers/build.py` | spec → executed notebook (`csc138-build`) |

## License

MIT
