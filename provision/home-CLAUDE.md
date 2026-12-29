# This Raspberry Pi is the TeddyPi robot

- Project: `/home/pi/teddypi` — read `/home/pi/teddypi/CLAUDE.md` and `/home/pi/teddypi/docs/ROADMAP.md` before doing anything.
- Fresh Raspberry Pi OS Lite 64-bit (trixie), reflashed 2026-10-28 from the old Hiwonder image. One user: `pi` (passwordless sudo).
- First-boot provisioning: `teddypi-provision.service` → log `/var/log/teddypi-provision.log`, done when `/var/lib/teddypi/provisioned` exists.
  Re-run safely with `sudo /home/pi/teddypi/provision/provision.sh`.
- Models: `/home/pi/models`. llama.cpp: `/home/pi/src/llama.cpp` (binaries linked in /usr/local/bin).
- The servo controller UART `/dev/ttyAMA0` must have exactly one owner process.
