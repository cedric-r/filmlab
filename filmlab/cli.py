"""filmlab's entry point: the command line, or the window.

The command line is asked for first, and by name, so that developing a RAW does
not drag Qt in with it — a machine with no display can still develop.
"""

from __future__ import annotations

import sys
from pathlib import Path

# the flags that mean "the command line, not the window"
COMMAND_LINE = ("--films", "--develop", "--tables", "--print", "--out", "--film",
                "--key", "--jobs", "--calibrate", "--bodies", "--version")


def _a_place_to_print(argv) -> None:
    """Give a run with no console somewhere to write, and say what it was asked for.

    A `--windowed` PyInstaller build has no console: `sys.stdout` and `sys.stderr` are
    None. The first thing that prints -- argparse's usage, a warning, a traceback -- then
    raises `AttributeError: 'NoneType' object has no attribute 'write'` and the real
    complaint is hidden behind a dialog about writing to nothing. Everything that would
    have gone to the console goes to a log file instead, beginning with the arguments,
    which is the first thing worth knowing on a machine nobody can reach.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return

    import os
    import tempfile

    try:
        stream = open(Path(tempfile.gettempdir()) / "filmlab.log", "a",
                      encoding="utf-8", errors="replace")
    except OSError:                                  # a log we cannot write beats none
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
    print(f"--- argv {list(argv)!r}, {sys.platform}, frozen {getattr(sys, 'frozen', False)}"
          f" ---")


def main(argv=None) -> int:
    # A spawned worker re-runs the executable with `--multiprocessing-fork`, and on a
    # frozen build that lands here. This must come before the arguments are read: it is
    # what turns that entrant into a worker rather than a run that rejects the flag.
    # Registro-free in a normal run, and in run_filmlab.py as well, which is the entry
    # point PyInstaller actually freezes.
    import multiprocessing

    multiprocessing.freeze_support()

    argv = list(sys.argv[1:] if argv is None else argv)
    _a_place_to_print(argv)
    if argv[:1] in (["-h"], ["--help"]):
        from .command import main as command
        return command(argv)
    if any(a.split("=", 1)[0] in COMMAND_LINE for a in argv):
        from .command import main as command
        return command(argv)
    from .app import main as gui
    try:
        return gui(argv)
    except Exception:
        # a console, or the log a windowed build opened: somewhere the reason survives
        import traceback

        traceback.print_exc()
        raise
