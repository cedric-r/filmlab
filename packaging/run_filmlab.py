"""What PyInstaller freezes: filmlab's own entry point, window or command line.

`filmlab` is the console script the wheel installs (`filmlab = "filmlab.cli:main"`), and
PyInstaller wants a script rather than a module, so this is that one line as a file.

    py -3.10 -m PyInstaller --noconfirm --windowed --name filmlab ^
        --collect-all filmlab packaging\\run_filmlab.py

`--collect-all filmlab` is the flag that matters: without it the frozen app starts and
then cannot find its own fonts or its 68 film tables. See WINDOWS.md for the rest, and for
why a `--windowed` build that fails looks like a hang rather than an error.
"""
import multiprocessing

if __name__ == "__main__":
    # THE LINE THIS FILE EXISTS FOR. A spawned worker arrives here as
    # `filmlab.exe --multiprocessing-fork parent_pid=... pipe_handle=...`, so this file
    # is entered a second time; freeze_support() sends that entrant into the worker's
    # own machinery instead of into filmlab's argument parser, which would reject the
    # flag and exit, leaving the run that spawned it waiting forever.
    multiprocessing.freeze_support()

    from filmlab.cli import main

    raise SystemExit(main())
