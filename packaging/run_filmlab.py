"""What PyInstaller freezes: filmlab's own entry point, window or command line.

`filmlab` is the console script the wheel installs (`filmlab = "filmlab.cli:main"`), and
PyInstaller wants a script rather than a module, so this is that one line as a file.

    py -3.10 -m PyInstaller --noconfirm --windowed --name filmlab ^
        --collect-all filmlab packaging\\run_filmlab.py

`--collect-all filmlab` is the flag that matters: without it the frozen app starts and
then cannot find its own fonts or its 68 film tables. See WINDOWS.md for the rest, and for
why a `--windowed` build that fails looks like a hang rather than an error.
"""
from filmlab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
