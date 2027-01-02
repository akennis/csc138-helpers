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

from stanfordkarel import *  # noqa: F403  (Karel's commands and color constants)
from stanfordkarel.karel_program import KarelException

from .notebook import load_notebook, run, show_goal

__version__ = "0.1.0"

KAREL_NAMES = [
    "move", "turn_left", "put_beeper", "pick_beeper", "paint_corner",
    "front_is_clear", "front_is_blocked", "left_is_clear", "left_is_blocked",
    "right_is_clear", "right_is_blocked", "beepers_present", "no_beepers_present",
    "beepers_in_bag", "no_beepers_in_bag", "facing_north", "not_facing_north",
    "facing_east", "not_facing_east", "facing_west", "not_facing_west",
    "facing_south", "not_facing_south", "corner_color_is", "run_karel_program",
    "BLACK", "BLANK", "BLUE", "CYAN", "DARK_GRAY", "GRAY", "GREEN", "LIGHT_GRAY",
    "MAGENTA", "ORANGE", "PINK", "RED", "WHITE", "YELLOW",
]
__all__ = KAREL_NAMES + ["KarelException", "load_notebook", "run", "show_goal"]
