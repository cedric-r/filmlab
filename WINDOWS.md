# Running filmlab on Windows

The wheel is the application: the same code the command line and the window use
everywhere else. There is also a built, tested Windows executable — see the last section.

## Install from the wheel

Install Python 3.11 or newer from python.org (the Microsoft Store build works too), then
in the folder you saved the wheel in:

    py -3.11 -m pip install filmlab-0.1.0-py3-none-any.whl

Every dependency has a Windows wheel, `rawpy` included, so nothing has to be compiled.

## Run

    py -3.11 -m filmlab
    py -3.11 -m filmlab --source C:\path\to\DCIM\100CANON

The first opens the window on the Connect screen; the second opens straight onto a folder
of RAW files, which is the quickest way to see it on your own photographs. A card's
`ROLL_*.TXT` records say which film was in the camera and which frame is which, so there
is nothing to type in.

    py -3.11 -m filmlab --films
    py -3.11 -m filmlab --develop FRAME.CR2 --film portra400 --print full --out picture.jpg

The first lists the 68 films with their speeds; the second develops one frame without
opening a window at all.

In the window, the Develop panel is what starts a run: tick the rolls, choose any film
that differs from the record, choose a size, and press Start developing. What it prints
lands where SAVE IN points, and Lights on shows the contact sheet of what it made.

**A folder or a photograph can be handed to it as an argument.** `--source FOLDER` and a
bare `FOLDER` do the same thing; a bare *file* opens the folder that file is in, so
dropping a photograph on the executable opens its roll. That is how the Windows build is
meant to be started, and the reason it accepts one.

## What to expect

- **Full size** is 1:1 with the sensor, and is what the reference prints are matched to.
  It is about 19 seconds and 2.5 GB of memory a frame, so filmlab develops four frames at
  once on a 24 GB machine and eight below Full.
- **The 68 tables the card ships are inside the package**, so a folder with no card of its
  own still develops in the colour the camera and Darkrooms use, rather than a colour
  mixed from the film's look. A card's own `ML/DARKROOM` is preferred when it is there.
- Nothing is sent anywhere and no account is needed.

## The Windows executable

Built and checked on an office PC: Windows 10, Python 3.10.6, x64. The result is
`dist\filmlab\`, about 200 MB, with `filmlab.exe` in it — no Python needed on the machine
that runs it.

    py -3.10 -m venv C:\path\to\build\venv
    C:\path\to\build\venv\Scripts\python -m pip install pyinstaller filmlab-0.1.0-py3-none-any.whl
    C:\path\to\build\venv\Scripts\python -m PyInstaller --noconfirm --windowed ^
        --name filmlab --icon filmlab.ico --collect-all filmlab packaging\run_filmlab.py

Then put the release note inside the folder before zipping it:

      copy /y packaging\READ-ME.txt dist\filmlab\READ-ME.txt
      tar -a -c -f dist\filmlab-windows-x64.zip -C dist filmlab

A person who unzips the release gets the READ-ME beside `filmlab.exe`, so the app explains
  itself on the first screen.

`packaging\run_filmlab.py` is the one line `filmlab`'s own console script runs, because
PyInstaller freezes a script rather than a module. `--collect-all filmlab` is the flag
that matters: without it the app starts and then cannot find its fonts or its 68 film
tables.

PyInstaller builds for the platform it runs on, so this wants a Windows machine or a
`windows-latest` CI job. Two things that cost time getting there, both worth knowing:

- **A `--windowed` build has no stdout.** There is no console, so `sys.stdout` and
  `sys.stderr` are `None` and the first thing that tries to print — argparse's usage, a
  traceback — raises `'NoneType' object has no attribute 'write'` instead, which buries
  the real complaint under a dialog about writing to nothing. filmlab now points both at
  `%TEMP%\filmlab.log` when there is no console, writes the arguments it was given on the
  first line, and puts any traceback out of the window there too. **That file is the first
  place to look when the exe misbehaves**, and the failure it was built for is that the
  exe had been *handed an argument it did not know* — a dropped folder or photograph —
  and died describing its inability to complain about it.
- **In `cmd.exe`, `set VAR=value && cmd` puts the space into the value.** Qt was handed
  `"offscreen "` and refused to start. Quote the assignment:
  `set "QT_QPA_PLATFORM=offscreen" && …`.
- **A frozen build's workers re-run the executable; they are not forked.** Windows starts
  a worker as `filmlab.exe --multiprocessing-fork parent_pid=… pipe_handle=…`, so the
  entry script is entered a *second* time, and `multiprocessing.freeze_support()` is the
  call that turns that entrant into a worker. Without it the worker walks into filmlab's
  own argument parser, is told the flag is unrecognised, and exits — and the run that
  spawned it waits for frames that will never be written. This is what "I started
  processing and nothing is happening" was, and the whole of the evidence was:

      --- argv ['--multiprocessing-fork', 'parent_pid=4624', 'pipe_handle=5268'], win32, frozen True ---
      filmlab: error: unrecognized arguments: --multiprocessing-fork pipe_handle=5268

  It is a quiet trap in the worst way: with a *single* frame the pool is not used at all
  (`if jobs > 1 and len(todo) > 1`), so a one-frame check passes while every folder of two
  or more frames is broken. Check with at least two frames.

### Where the built one lives

On the office PC, `C:\Software\filmlab-build\`:

    dist\filmlab\filmlab.exe           about 200 MB of program, nothing else needed
    test\                             one frame and its roll record, as a card has them
    venv\, build\, filmlab.spec, run_filmlab.py
                                       the build, so it can be rebuilt there in place
    READ-ME.txt                        the same, written for whoever opens the folder

The venv was copied rather than made afresh, which works because it is only ever entered
through `venv\Scripts\python.exe -m …`; the `pip.exe`/`pyinstaller.exe` shims next to it
still hold the old absolute path and are not used.

What was checked on the build: `--films` lists 68 films; four frames of roll 096
developed through the exe, four at a time on the pool, are all byte for byte what Linux
writes of the same frames (`471ab41ea7edd4c7`, `a56549b6524c7b75`, `c04b745d99eaa81e`,
`0e60832d3b93bf8a`) — the contact sheet beside them differs and should, since it has
`ROLL 096` and a frame number drawn on it; `--demo --shot --screen rolls`
writes a PNG, so the interface, the fonts and the assets are in the bundle; and
`--develop IMG_7794.CR2 --film cinestill800t --print small --out one.jpg` writes a JPEG
whose SHA256 is `471ab41ea7edd4c77749f2ef006b5a489781e1bb74edee6f7d0931335a8b8d3d` —
**byte for byte the same as a Linux machine makes** of the same frame with the same
tables, on a rawpy one version older. Re-checked from `C:\Software\filmlab-build\`, same
hash. A *screen* is not held to that standard and should not be: a render is Qt's
rasteriser and the platform's font stack, so the same folder comes back the same size and
the same picture but not the same bytes. Only the print can be exact, because only the
print is arithmetic.
