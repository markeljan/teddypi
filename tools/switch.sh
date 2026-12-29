#!/bin/bash
# Switch Teddy's brain: tools/switch.sh live | local | status   (src/teddypi/switch.py does the same by voice:
# "switch to local" / "switch to live"). live = teddypi-voice (GPT-Live + Codex brain, the default at boot);
# local = teddypi-agent (offline LFM3 fallback). The units conflict, so starting one stops the other.
set -u
target=${1:-status}
running() { systemctl is-active -q teddypi-voice && echo live; systemctl is-active -q teddypi-agent && echo local; }
case $target in
  status) cur=$(running); echo "running: ${cur:-none}"; exit 0 ;;
  live|own|codex) unit=teddypi-voice; target=live ;;
  local|off|default) unit=teddypi-agent; target=local ;;
  *) echo "usage: $0 live|local|status"; exit 2 ;;
esac
[[ $(running) == "$target" ]] && { echo "$target is already running"; exit 0; }
sudo systemctl start "$unit"
echo "running: $target (journal: journalctl -fu $unit)"
