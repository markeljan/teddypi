#!/usr/bin/env bash
# On the robot, as pi: bring Teddy to the newest version and start him again. It restarts his body program, so his human
# has said yes, and whatever he is doing is over: nobody catches him meanwhile.
#
#   tools/update.sh [branch or commit]      default: main. It ends with a check of every part and how to go back.
#
# What he has changed himself comes on top of the new version. What does not fit it waits on a branch own/..., and he brings
# both together himself. A commit of main that is newer than all he has is main as far as that one, any other is exactly that
# commit, as on the way back.
#
# New packages from apt and Homebridge are a matter for provision/provision.sh. From another computer, also when he does
# not have this file yet:  ssh pi@teddypi.local bash -s < tools/update.sh
set -euo pipefail

told= # he will say how it went
running() { systemctl is-active -q "$1"; }
# whether commit $1 is GitHub's main and what he has changed himself (also when it is on its way there on a branch teddy/...),
# and nothing of another branch that he tries out
his_own() { [[ $(git rev-list "$1" --not origin/main) == $(git rev-list "$1" --not --exclude='origin/teddy/*' --remotes) ]]; }

main() {
  local want=${1:-main} branch= goal= before own loose= there leaves mine=() waits=() unit script to voice= parts=() well=0 files=provision/files
  local repo=${TEDDYPI_REPO:-/home/pi/teddypi}
  local was=${repo/teddypi/tonypi}
  if [[ $was != "$repo" && ! -L $was && -d $was ]]; then # he still has his old name
    if [[ ! -f $was/tools/to_teddy.py ]]; then # his own script brings the new version, and that one moves him over
      cd "$was"
      exec tools/update.sh "$want"
    fi
    sudo python3 "$was/tools/to_teddy.py" him || true # he was switched off in the middle of it
  fi
  cd "$repo"
  # he was switched off while Git was at work: its locks from before that hold for nobody any more
  find .git -name '*.lock' ! -newermt "@$(($(date +%s) - $(cut -d. -f1 /proc/uptime)))" -delete
  before=$(git rev-parse --short HEAD)

  if grep -qs teddypi-voice /proc/self/cgroup; then # his own brain runs this, and it would end with the voice below
    exec sudo systemd-run --collect --unit=teddypi-update --uid=pi --setenv=TEDDYPI_TELL=1 "$PWD/tools/update.sh" "$want"
  fi
  if [[ ${TEDDYPI_TELL:-} ]]; then # his human asked him for it, so he says how it went
    trap '[[ $told ]] || .venv/bin/python -m teddypi.core.bus warn "My update broke off, and I go on as I was." update' EXIT
  fi
  if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
    echo "Somebody changed files here. Commit them on a branch first:"
    git status --short --untracked-files=no
    exit 1
  fi
  .venv/bin/python - <<'PY'
import sys

from teddypi.teddyd.client import TeddydClient, TeddydError

try:
    s = TeddydClient().state()
except TeddydError:
    sys.exit()  # his body program is not running, so there is nothing to interrupt
if s["busy"] or s["torque_on"]:
    sys.exit("Not now: he is moving or his motors are on.")
PY

  if [[ -z ${TEDDYPI_LIVE:-} && -d /run/teddypi/workshop ]]; then # his workshop puts something new into him just now
    exec 8>> /run/teddypi/workshop/live.lock
    flock -w 120 8 || echo "his workshop is at it for two minutes already, going on"
  fi
  git config --local user.name Teddy # what he commits becomes public, and his human's name and address do not belong there
  git config --local user.email teddy@robot.invalid
  git fetch -q origin
  if [[ ! $(git branch --show-current) ]]; then # on no branch, since he was told a commit
    if his_own HEAD && git merge-base --is-ancestor main HEAD; then
      git switch -q -C main # it is his main all the same
    elif [[ $(git rev-list -n 1 HEAD --not --exclude='own/*' --exclude='teddy/*' --branches --exclude='origin/teddy/*' --remotes) ]]; then
      loose=$before # he has changed his own code there
      git branch -f "own/$loose"
    fi
  fi
  if git show-ref -q --verify "refs/remotes/origin/$want"; then
    branch=$want goal=origin/$want
  elif git merge-base --is-ancestor "$want" origin/main 2> /dev/null && [[ $(git rev-list -n 1 "$want" --not HEAD main) ]]; then
    branch=main goal=$want
  fi
  if [[ $branch ]]; then
    git switch -q "$branch"
    if ! git merge -q --ff-only "$goal" 2> /dev/null; then # he has changed his own code (skill self-upgrade)
      own=$(git rev-parse --short HEAD)
      git branch -f "own/$own"
      mine=("$own")
      git reset -q --hard "$goal"
    fi
  else
    git switch -q --detach "$want"
  fi
  if [[ $loose && $branch == main ]] && his_own "$loose"; then
    mine+=("$loose")
  elif [[ $loose ]]; then
    echo "His own changes wait on the branch own/$loose:"
    git log --oneline "$loose" --not --remotes
  fi
  for own in "${mine[@]}"; do
    # What his workshop has put on GitHub is in the new version. Git knows it again only while the lines around it are the same,
    # and otherwise he would have it twice, or has had since the last update: when he wrote it and what he called it stay the same
    there=$(git log --format='%at %s' "$goal")
    leaves=$(git log --format='%H %at %s' "$goal..$own" | while read -r commit name; do
      if grep -qxFe "$name" <<< "$there"; then echo "/^pick $commit/d"; fi
    done)
    if GIT_SEQUENCE_EDITOR="sed -i -e '1i noop' -e '$leaves'" \
        git -c core.abbrev=40 rebase -q -i --empty=drop "$branch" "$own" &> /dev/null; then
      loose=$(git log --oneline "$branch..HEAD")
      git switch -q -C "$branch"
      git branch -q -D "own/$own"
      if [[ $loose ]]; then echo "His own changes, on top of the new version:"; fi
    else
      git rebase --abort
      git switch -q "$branch"
      waits+=("own/$own")
      echo "His own changes do not fit the new version. They wait on the branch own/$own:"
      loose=$(git log --oneline "$own" --not "$goal")
    fi
    if [[ $loose ]]; then echo "$loose"; fi
  done
  uv sync -q --all-extras
  if [[ ! -f src/teddypi/__init__.py ]]; then # a version from before December 28, 2026, when all of him had another name
    local old
    old=$(mktemp -d)
    git show "$before:tools/to_teddy.py" > "$old/to_teddy.py"
    sudo python3 "$old/to_teddy.py" him --back
    cd "$(pwd -P)" # the folder has its old name again
    TONYPI_TELL=${TEDDYPI_TELL:-} TONYPI_LIVE=${TEDDYPI_LIVE:-} exec tools/update.sh "$want"
  fi
  .venv/bin/teddypi-sim install > /dev/null || echo "the simulator's model was not updated (network?)"

  for unit in provision/systemd/teddypi-*.service; do
    to=${TEDDYPI_UNITS:-/etc/systemd/system}/${unit##*/}
    if [[ -L $to ]]; then
      echo "stays masked: ${unit##*/}"
    elif ! cmp -s "$unit" "$to"; then
      sudo install -m 0644 "$unit" "$to"
      echo "new: ${unit##*/}"
    fi
  done
  sudo systemctl daemon-reload
  for script in bootcheck net-check; do # the ones he has; a new one is installed by hand or by provision.sh
    to=${TEDDYPI_LIB:-/usr/local/lib/teddypi}/$script
    if [[ -f $to && -f $files/teddypi-$script ]] && ! cmp -s "$files/teddypi-$script" "$to"; then
      sudo install -m 0755 "$files/teddypi-$script" "$to"
      echo "new: $to"
    fi
  done
  sudo systemctl try-restart teddypi-net # the keeper of his network port, where the owner has allowed it
  for unit in teddypi-teddyd teddypi-lab teddypi-dream teddypi-mcp teddypi-abilities; do
    if [[ -f provision/systemd/$unit.service ]]; then
      parts+=("$unit")
    elif running "$unit"; then # on the way back to a version that is older than this part of him
      sudo systemctl disable -q --now "$unit"
      echo "off: $unit, which this version does not have"
    fi
  done
  sudo systemctl enable -q "${parts[@]}"
  sync # he may be switched off at any moment, and the new files are only in memory until now
  if ! git diff --quiet "$before" HEAD -- provision ":!provision/systemd" ":!$files/codex-live.config.toml" \
      ":!$files/teddypi-bootcheck" ":!$files/teddypi-net-check"; then
    echo "provision/ has more news than this script installs: git diff $before HEAD -- provision"
  fi

  if running teddypi-voice; then # when he was muted on purpose he stays muted
    voice=on
    sudo systemctl stop teddypi-voice
  fi
  to=~/.config/teddypi/codex-live/config.toml # the settings of his deep mind, which it reads when the voice starts
  if [[ -f $to ]] && ! cmp -s "$files/codex-live.config.toml" "$to"; then
    install -b -m 0600 "$files/codex-live.config.toml" "$to"
    echo "new: $to (the old one: $to~)"
  fi
  sudo systemctl reset-failed "${parts[@]}" || true # one that failed again and again and gave up gets a new chance
  sudo systemctl restart teddypi-teddyd
  sudo systemctl restart "${parts[@]:1}"
  if running teddypi-home; then sudo systemctl restart teddypi-home; fi
  if [[ $voice ]]; then sudo systemctl start teddypi-voice; fi

  echo "$before -> $(git rev-parse --short HEAD). To go back: tools/update.sh $before"
  told=1
  if [[ -f tools/health.py ]]; then
    .venv/bin/python tools/health.py --wait 90 ${TEDDYPI_TELL:+--tell} || well=1
    .venv/bin/teddy models || true # which model does which job, and what each one lacks
  fi
  if [[ $branch == main ]]; then
    for own in "${waits[@]}"; do .venv/bin/python -m teddypi.workshop bring_back "$own" || true; done
  fi
  sync # what Python compiled when he started
  return $well
}

main "$@" < /dev/null
