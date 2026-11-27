# Running filmlab on Windows

There is no `.exe` yet: PyInstaller builds for the platform it runs on, and this machine
is Linux, so a Windows executable needs a Windows box or a CI runner. The last section
says how, and either is quick.

What there is, is a wheel: the whole application, the same one the command line and the
window use everywhere else.

## Install

Install Python 3.11 or newer from python.org (the Microsoft Store build works too), then
in the folder you saved the wheel in:

    py -3.11 -m pip install filmlab-0.0.1-py3-none-any.whl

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

## What to expect

- **Full size** is 1:1 with the sensor, and is what the reference prints are matched to.
  It is about 19 seconds and 2.5 GB of memory a frame, so filmlab develops four frames at
  once on a 24 GB machine and eight below Full.
- **The 68 tables the card ships are inside the wheel**, so a folder with no card of its
  own still develops in the colour the camera and Darkrooms use, rather than a colour
  mixed from the film's look. A card's own `ML/DARKROOM` is preferred when it is there.
- Nothing is sent anywhere and no account is needed.

## A Windows executable

Two routes, both small:

- **On a Windows machine**:
  `py -3.11 -m pip install pyinstaller filmlab-0.0.1-py3-none-any.whl` then
  `py -3.11 -m PyInstaller --windowed --name filmlab --collect-all filmlab -m filmlab`.
  `--collect-all` is what carries the fonts and the 68 tables into the bundle; without it
  the app starts and then cannot find its own films.
- **GitHub Actions**: a `windows-latest` job that installs the wheel, runs the same
  PyInstaller line and uploads the result as an artifact, so every push produces one.

Say the word and either can be set up.
