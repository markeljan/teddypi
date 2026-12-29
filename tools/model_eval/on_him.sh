#!/bin/bash
# Asks Google's models on Teddy, because their key is on him and stays there. The questions (run.py draw) go into
# /tmp/model-eval/q on him first, then from another computer:
#     ssh pi@teddypi.local bash -s -- [--branch NAME] ask ROUTE... [--first 60] [--most 4] < tools/model_eval/on_him.sh
#     ssh pi@teddypi.local bash -s -- errands ROUTE... [--only come,face]                  < tools/model_eval/on_him.sh
#     ssh pi@teddypi.local bash -s -- wishes ROUTE... [--at-once 2]                        < tools/model_eval/on_him.sh
# It runs from a clone of its own, gently, beside everything he does, and waits while somebody talks with him. This
# returns at once: /tmp/model-eval/ask.log (errands.log, wishes.log) says how far it is; /tmp/model-eval/q/answers.jsonl has
# the answers, /tmp/model-eval/q/jobs.jsonl how the whole jobs went. What it costs is counted for him at the end. The same
# command again goes on where it was broken off.
H=/tmp/model-eval; D=$H/repo; R=/home/pi/teddypi; PY=$R/.venv/bin/python; BRANCH=main
[ "$1" = --branch ] && { BRANCH=$2; shift 2; }
WHAT=$1; shift; mkdir -p $H/q
case $WHAT in
    ask) [ -s $H/q/questions.jsonl ] || { echo "no questions in $H/q"; exit 1; } ;;
    errands|wishes) ;;
    *) echo "ask, errands or wishes?"; exit 1 ;;
esac
pgrep -f "$H/$WHAT.py" > /dev/null && { echo "$WHAT is still going on"; exit 1; }
free=$(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
[ "$free" -ge 1500 ] || { echo "only $free MB of memory are free"; exit 1; }
if [ -d $D ]; then git -C $D fetch -q --depth 1 origin "$BRANCH" && git -C $D reset -q --hard FETCH_HEAD
else git clone -q --depth 1 --branch "$BRANCH" https://github.com/markeljan/teddypi $D; fi || exit 1
set -a; for f in $R/.env /etc/teddypi/*.env; do [ -r "$f" ] && . "$f"; done; set +a
export PYTHONPATH=$D/src
cat > $H/$WHAT.py <<'EOF_ASK'
"""Does it, and then counts for him what it has cost: in his own books, not in those that were kept meanwhile."""
import os
import subprocess
import sys

from teddypi.mind import accounts

what, *more = sys.argv[1:]
tools = "/tmp/model-eval/repo/tools/model_eval"
own = os.environ | {"TEDDYPI_BRAIN_DIR": f"/tmp/model-eval/brain-{what}"}  # what goes wrong here must not count for him
left = "from teddypi.mind import accounts; print(accounts.left('gemini'))"
most = min(5.0, accounts.left("gemini"))  # dollars
subprocess.run([sys.executable, "-c", f"from teddypi.mind import accounts; accounts.allow('gemini', {most})"], env=own, check=True)
before = float(subprocess.check_output([sys.executable, "-c", left], env=own))
subprocess.run([sys.executable, f"{tools}/{'run' if what == 'ask' else 'jobs'}.py", what, "/tmp/model-eval/q", *more], env=own)
spent = before - float(subprocess.check_output([sys.executable, "-c", left], env=own))
if spent > 0:
    accounts.spend("gemini", "gemini-robotics", 0, 0, usd=spent)
print(f"through: ${spent:.3f}", flush=True)
EOF_ASK
setsid nohup nice -n 10 $PY $H/$WHAT.py $WHAT "$@" >> $H/$WHAT.log 2>&1 < /dev/null &
sleep 5; echo "$free MB free, version $(git -C $D log --oneline -1)"; tail -20 $H/$WHAT.log
