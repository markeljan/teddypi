"""Self-made moves, simulation reports and body trials, as plain JSON under ~/.local/share/teddypi/lab/.

    moves/<name>.json    {"move": {...}, "created", "updated", "trials": {"ok": n, "failed": n}, "last_sim"}; with
                         "verified" his body program plays it like an everyday move (by_heart.py), and with "holds" he
                         need not try it in other worlds before he does it
    reports/<id>.json    one gate evaluation: compiled frames, physics, checks, verdict (images beside it)
    trials.jsonl         every body run with its sim-to-real comparison
    poses.json           named start poses besides stand and home (every joint at zero)

The basic moves (data/moves/) can be read and simulated here too, but not changed.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import json
import threading
import time
import uuid
from pathlib import Path

from teddypi.core.files import add, jot, keep, kept, stamp
from teddypi.motion import usual
from teddypi.motion.library import REPO_DATA_DIR

from .moves import NAME_RE, MoveError, read_file, standing, validate

BASIC = REPO_DATA_DIR / "moves"


@functools.lru_cache(maxsize=1024)
def _own_row(path: Path, _stamp: tuple) -> dict | None:
    """Read once: whoever talks with him waits for all of them."""
    return Library._row(row) if (row := kept(path)) else None


class Library:
    def __init__(self, root: Path, basic: Path = BASIC) -> None:
        self.root, self.basic = Path(root), basic
        self.moves_dir = self.root / "moves"
        self.reports_dir = self.root / "reports"
        for d in (self.moves_dir, self.reports_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # ---- moves ------------------------------------------------------------------------------------------------------

    def _path(self, name: str) -> Path | None:
        if NAME_RE.match(name):
            for folder in (self.moves_dir, self.basic):
                if read_file(p := folder / f"{name}.json"):
                    return p
        return None

    def has(self, name: str) -> bool:
        return self._path(name) is not None

    def own(self) -> list[dict]:
        """The moves he or a brain made up."""
        return [dict(row) for p in sorted(self.moves_dir.glob("*.json")) if (row := _own_row(p, stamp(p)))]

    def list(self) -> list[dict]:
        """Those, and the basic ones (walks are not moves: they are steered while they run)."""
        own = self.own()
        basic = {p.stem: read_file(p) for p in sorted(self.basic.glob("*.json"))}
        return own + [self._row(row | {"basic": True}) for name, row in basic.items()
                      if "move" in row and name not in {r["name"] for r in own}]

    @staticmethod
    def _row(row: dict) -> dict:
        m = row["move"]
        ms = sum(k["ms"] + k.get("hold_ms", 0) for k in m["keyframes"]) + m.get("return_ms", 900) * bool(m.get("return_to_start"))
        return {"name": m["name"], "description": m.get("description", ""), "tags": m.get("tags", []),
                "keyframes": len(m["keyframes"]), "author": "basic" if row.get("basic") else m.get("author"), "duration_ms": ms,
                "updated": row.get("updated"), "like": m.get("like"),
                "trials": row.get("trials", {"ok": 0, "failed": 0}), "last_sim": row.get("last_sim")}

    def get(self, name: str) -> dict:
        p = self._path(name)
        row = read_file(p) if p else {}
        if "move" not in row:
            raise MoveError(f"no saved move {name!r}")
        return row

    def save(self, move: dict, overwrite: bool = True, note: str = "") -> dict:
        m = validate(move)
        p = self.moves_dir / f"{m['name']}.json"
        if (self.basic / p.name).exists():
            raise MoveError(f"{m['name']} is a basic move; choose another name")
        with self._lock:
            old = kept(p)
            if old and not overwrite:
                raise MoveError(f"a move named {m['name']} exists; pass overwrite or choose another name")
            now, known = time.strftime("%Y-%m-%dT%H:%M:%S"), old if old and old["move"] == m else {}
            row = {"move": m, "created": old["created"] if old else now, "updated": now,
                   "trials": known.get("trials") or self._tried(m), "last_sim": known.get("last_sim"),
                   **{k: known[k] for k in ("tested", "verified", "holds") if k in known},
                   "history": ((old or {}).get("history", []) + [{"t": now, "note": note[:200]}])[-50:]}
            keep(p, row)
        return {"saved": m["name"], "overwrote": bool(old)}

    def _tried(self, move: dict) -> dict:
        """How his body has done exactly this before it was kept: whoever makes up a move tries it first."""
        count = {"ok": 0, "failed": 0}
        for trial in self.trials(move["name"]):
            with contextlib.suppress(MoveError, KeyError):  # it has forgotten that report
                if not trial["broken_off"] and self.report(trial["report"])["compiled"]["move"] == move:
                    count["ok" if trial["ok"] else "failed"] += 1
        return count

    def delete(self, name: str) -> dict:
        p = self._path(name)
        if p is None or p.parent != self.moves_dir:
            raise MoveError(f"no self-made move {name!r}")
        trash = self.root / "deleted"
        trash.mkdir(exist_ok=True)
        p.replace(trash / f"{name}-{int(time.time())}.json")  # kept, never silently destroyed
        return {"deleted": name}

    def rename(self, name: str, new: str) -> dict:
        """One of his own moves gets another name, and what was made out of it knows it by that. The move."""
        was, path = self.moves_dir / f"{name}.json", self.moves_dir / f"{new}.json"
        with self._lock:
            if not (row := kept(was)):
                raise MoveError(f"no self-made move {name!r}")
            tags = row["move"]["tags"]
            row["move"] = validate(row["move"] | {"name": new, "tags": [*(k for k in usual.kinds(new) if k not in tags), *tags]})
            if self.has(new):
                raise MoveError(f"there is a move named {new} already; choose another name")
            keep(path, row)
            was.unlink()
            for p in self.moves_dir.glob("*.json"):
                if (other := kept(p)) and (like := other["move"].get("like")) and like["move"] == name:
                    like["move"] = new
                    keep(p, other)
        return row["move"]

    def note_sim(self, name: str, report: dict) -> None:
        p = self.moves_dir / f"{name}.json"
        with self._lock:
            if (row := kept(p)) and row["move"] == report["compiled"]["move"]:
                row["last_sim"] = {"report": report["id"], "passed": report["verdict"]["passed"], "t": report["t"],
                                   "calibration": report["compiled"]["calibration"]}
                keep(p, row)

    def note_test(self, move: dict, tested: dict, verified: dict | None) -> None:
        """What the check of an everyday move said about it. Nothing when it has become another one meanwhile."""
        p = self.moves_dir / f"{move['name']}.json"
        with self._lock:
            if (row := kept(p)) and row["move"] == move:
                keep(p, {k: v for k, v in row.items() if k != "verified"} | {"tested": tested}
                     | ({"verified": verified} if verified else {}))

    def note_holds(self, move: dict, counts_on: dict, worlds: str) -> None:
        """From his stand it holds up in so many likely worlds ("61 of 64"). counts_on: `check.holds_for`."""
        p = self.moves_dir / f"{move['name']}.json"
        with self._lock:
            if (row := kept(p)) and row["move"] == move:
                jot(p, row | {"holds": {"in": worlds, "as": counts_on}})

    def holds(self, move: dict, counts_on: dict) -> str | None:
        """In how many it does, if that is known and still counts."""
        row = kept(self.moves_dir / f"{move['name']}.json") or {}
        known = row.get("holds", {}) if row.get("move") == move else {}
        return known.get("in") if known.get("as") == counts_on else None

    def note_trial(self, move: dict, trial: dict) -> None:
        """How it went on the body. It counts for the saved move if that is exactly this one, and if nothing else ended it."""
        with self._lock:
            add(self.root / "trials.jsonl", trial)
            p = self.moves_dir / f"{move['name']}.json"
            if not trial["broken_off"] and (row := kept(p)) and row["move"] == move:
                t = row.setdefault("trials", {"ok": 0, "failed": 0})
                t["ok" if trial["ok"] else "failed"] += 1
                if not trial["ok"]:
                    row.pop("holds", None)  # so it seemed
                keep(p, row)

    def trials(self, name: str | None = None, limit: int = 20) -> list[dict]:
        p = self.root / "trials.jsonl"
        if not p.exists():
            return []
        rows = []
        for line in p.read_text(errors="replace").splitlines():
            with contextlib.suppress(ValueError):  # half a line: he was switched off
                rows.append(json.loads(line))
        if name:
            rows = [r for r in rows if r.get("move") == name]
        return rows[-limit:]

    # ---- reports ----------------------------------------------------------------------------------------------------

    def save_report(self, report: dict) -> dict:
        rid = report.get("id") or uuid.uuid4().hex[:12]
        report["id"] = rid
        images = report["physics"].pop("images", []) or []
        paths = []
        for n, img in enumerate(images):
            path = self.reports_dir / f"{rid}-{n}.jpg"
            path.write_bytes(base64.b64decode(img))
            paths.append(path.name)
        report["images"] = paths
        keep(self.reports_dir / f"{rid}.json", report, wait=False)  # his body does not wait for the disk
        self._prune()
        return report

    def report(self, rid: str) -> dict:
        if not rid.isalnum():
            raise MoveError("bad report id")
        if (report := kept(self.reports_dir / f"{rid}.json")) is None:
            raise MoveError(f"no simulation report {rid}")
        c = report["compiled"]  # JSON turned the servo-id keys into strings
        c["start_raw"] = {int(k): v for k, v in c["start_raw"].items()}
        c["start_deg"] = {int(k): v for k, v in c["start_deg"].items()}
        c["raw_frames"] = [{"ms": f["ms"], "pos": {int(k): v for k, v in f["pos"].items()}} for f in c["raw_frames"]]
        c["frames_deg"] = [f | {"pose": {int(k): v for k, v in f["pose"].items()}} for f in c["frames_deg"]]
        if report.get("physics", {}).get("end_joints_deg"):
            report["physics"]["end_joints_deg"] = {int(k): v for k, v in report["physics"]["end_joints_deg"].items()}
        return report

    def recent_reports(self, limit: int = 30) -> list[dict]:
        rows = []
        for p in sorted(self.reports_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
            if (r := kept(p)) is None:
                continue
            rows.append({"id": r["id"], "t": r["t"], "move": r["compiled"]["move"]["name"],
                         "passed": r["verdict"]["passed"], "summary": r["verdict"]["summary"],
                         "executed": bool(r.get("trial"))})
        return rows

    def attach_trial(self, rid: str, trial: dict) -> None:
        r = self.report(rid)
        r["trial"] = trial
        keep(self.reports_dir / f"{rid}.json", r)

    def _prune(self, newest: int = 500) -> None:
        files = sorted(self.reports_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for p in files[:-newest]:
            for img in self.reports_dir.glob(f"{p.stem}-*.jpg"):
                img.unlink(missing_ok=True)
            p.unlink(missing_ok=True)

    # ---- named poses ------------------------------------------------------------------------------------------------

    def poses(self) -> dict:
        data = kept(self.root / "poses.json", {})
        return {"home": {str(s): 0.0 for s in range(1, 17)}, "stand": {str(s): v for s, v in standing().items()}} | data

    def save_pose(self, name: str, pose_deg: dict) -> dict:
        if not NAME_RE.match(name) or name in ("home", "stand"):
            raise MoveError("pose name: lowercase letters/digits/_ (home and stand are built in)")
        p = self.root / "poses.json"
        with self._lock:
            data = kept(p, {})
            data[name] = {str(k): round(float(v), 2) for k, v in pose_deg.items()}
            keep(p, data)
        return {"saved_pose": name}
