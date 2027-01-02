"""Teacher-side Karel runner for build.py (pre-rendered GIFs) and grade.py.

Never used inside notebooks (students use csc138_helpers.notebook). Adds what grading
needs on top of the library: a step limit, a time limit, and error capture.
World checking (_state, _differences) is shared with the notebooks.
"""

import io as _io
import signal as _signal
import threading as _threading
import traceback as _traceback

from stanfordkarel import *  # noqa: F403  (students call move(), turn_left(), ...)
from stanfordkarel.karel_image_renderer import KarelImageRenderer as _Renderer
from stanfordkarel.karel_program import KarelException, KarelProgram as _Program

from csc138_helpers.notebook import differences as _differences  # noqa: F401
from csc138_helpers.notebook import state as _state  # noqa: F401

_API = [
    "move", "turn_left", "put_beeper", "pick_beeper", "paint_corner",
    "front_is_clear", "front_is_blocked", "left_is_clear", "left_is_blocked",
    "right_is_clear", "right_is_blocked", "beepers_present", "no_beepers_present",
    "beepers_in_bag", "no_beepers_in_bag", "facing_north", "not_facing_north",
    "facing_east", "not_facing_east", "facing_west", "not_facing_west",
    "facing_south", "not_facing_south", "corner_color_is",
]
_STEP_LIMIT = 20000   # Karel commands + questions before we call it an endless loop
_FRAME_LIMIT = 400    # animation frames kept (the final frame is always added)
_TIME_LIMIT = 30      # seconds before a run is stopped (catches loops with no Karel calls)
_ASPECTS = ("beepers", "position", "direction", "colors")

class _TooLong(BaseException):
    pass


def _execute(main, world_text, record=False, cell_size=40):
    """Run main() on a world. Returns (karel, frames, error_text_or_None)."""
    karel = _Program(world_text=world_text)
    frames = []
    renderer = _Renderer(karel.world, karel, cell_size=cell_size) if record else None
    steps = [0]

    def wrap(name):
        real = getattr(karel, name)

        def call(*args):
            steps[0] += 1
            if steps[0] > _STEP_LIMIT:
                raise _TooLong()
            return real(*args)

        return call

    namespace = main.__globals__
    for name in _API:
        namespace[name] = wrap(name)
    if renderer is not None:
        frames.append(renderer.render_frame())

        def snap(_action):
            if len(frames) < _FRAME_LIMIT:
                frames.append(renderer.render_frame())

        karel.add_action_callback(snap)

    alarm = hasattr(_signal, "SIGALRM") and _threading.current_thread() is _threading.main_thread()
    if alarm:
        def on_alarm(_sig, _frame):
            raise _TooLong()
        previous = _signal.signal(_signal.SIGALRM, on_alarm)
        _signal.alarm(_TIME_LIMIT)
    error = None
    try:
        main()
    except KarelException as exc:
        error = str(exc)
    except _TooLong:
        error = ("Karel ran more than %d steps (or %d seconds) without finishing. "
                 "You probably have an endless loop." % (_STEP_LIMIT, _TIME_LIMIT))
    except RecursionError:
        error = "A function kept calling itself and never stopped (RecursionError)."
    except Exception:  # noqa: BLE001  (show the student their own error)
        error = _traceback.format_exc(limit=-3)
    finally:
        if alarm:
            _signal.alarm(0)
            _signal.signal(_signal.SIGALRM, previous)
    if renderer is not None:
        frames.append(renderer.render_frame())
    return karel, frames, error


def _gif(frames):
    """Encode frames as an animated GIF (bytes): about 8 s total, final frame held."""
    if not frames:
        return b""
    step = max(60, min(400, 8000 // max(1, len(frames))))
    durations = [step] * (len(frames) - 1) + [1500]
    buffer = _io.BytesIO()
    frames[0].save(buffer, "GIF", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0)
    return buffer.getvalue()
