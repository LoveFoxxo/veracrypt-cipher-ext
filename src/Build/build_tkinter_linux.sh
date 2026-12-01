#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
# Native backend is always headless. wxBase supplies data/types only, no GUI library.
# Link only the system wxBase library; no wx GUI or static wxbuild is used.
make NOGUI=1
make NOGUI=1 install-tkinter DESTDIR="${DESTDIR:-$(pwd)/stage}"
python3 -m unittest discover -s Tkinter/tests -v
