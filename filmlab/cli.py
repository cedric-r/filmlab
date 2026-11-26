"""filmlab's entry point: the command line, or the window.

The command line is asked for first, and by name, so that developing a RAW does
not drag Qt in with it — a machine with no display can still develop.
"""

from __future__ import annotations

import sys

# the flags that mean "the command line, not the window"
COMMAND_LINE = ("--films", "--develop", "--tables", "--print", "--out", "--film",
                "--key", "--jobs")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        from .command import main as command
        return command(argv)
    if any(a.split("=", 1)[0] in COMMAND_LINE for a in argv):
        from .command import main as command
        return command(argv)
    from .app import main as gui
    return gui(argv)
