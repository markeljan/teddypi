"""teddyd: the body daemon (single owner of the controller board and camera). See server.py."""

import os

from teddypi.core.paths import run_dir


def sock_path() -> str:
    return os.environ.get("TEDDYD_SOCK") or str(run_dir() / "teddyd.sock")
