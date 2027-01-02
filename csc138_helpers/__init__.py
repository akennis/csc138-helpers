"""CSC 138 notebook helpers.

Every course notebook's setup cell does:

    !pip install git+https://github.com/akennis/stanfordkarel-notebooks.git git+https://github.com/akennis/csc138-helpers.git
    from csc138_helpers import *
    load_notebook(worlds={...}, check={...}, goals={...})

after which students call Karel's commands (move(), turn_left(), ...) and
run(main, "p1") to animate (and, where the notebook has a goal, check) a program;
show_goal("p1") animates the goal from a sealed reference solution.
Karel itself always comes from the stanfordkarel-notebooks library.
"""

import stanfordkarel as _stanfordkarel
from stanfordkarel import *  # noqa: F403  (Karel's commands and color constants)
from stanfordkarel.karel_program import KarelException

from .notebook import load_notebook, run, show_goal

__version__ = "0.1.0"

# What `from csc138_helpers import *` gives a notebook: the Karel library's public
# names (its __all__) plus these. Nothing else, so no submodules leak in.
__all__ = [*_stanfordkarel.__all__, "KarelException", "load_notebook", "run", "show_goal"]
