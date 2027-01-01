#!/usr/bin/env bash
# On the robot, as pi: give Teddy back what he remembered and had learned, out of a copy that his page at home makes
# ("Save a copy of him"). For a new SD card, or when something went wrong.
#
#   tools/put_back.sh teddy-2027-01-01.zip
#
# His programs stop for it and start again. Whatever it takes the place of is kept beside his folder. Passwords, keys and
# sign-ins are in no copy: a new card needs them as the first one did (README.md, "Getting started").
set -euo pipefail

file=$(realpath -e "${1:?which file? tools/put_back.sh FILE}")
cd "${TEDDYPI_REPO:-/home/pi/teddypi}"
.venv/bin/python - << 'PY'
import sys

from teddypi.teddyd.client import TeddydClient, TeddydError

try:
    s = TeddydClient().state()
except TeddydError:
    sys.exit()  # his body program is not running, so there is nothing to interrupt
if s["busy"] or s["torque_on"]:
    sys.exit("Not now: he is moving or his motors are on.")
PY
mapfile -t parts < <(systemctl list-units 'teddypi-*.service' --state=running --plain --no-legend | cut -d' ' -f1)
his() { ((${#parts[@]} == 0)) || sudo systemctl "$1" "${parts[@]}"; }
trap 'his start' EXIT # also when it goes wrong
his stop
.venv/bin/python -m teddypi.core.backup "$file"
trap - EXIT
his start
.venv/bin/python tools/health.py --wait 90
