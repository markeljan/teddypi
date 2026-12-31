"""teddypi-lab: the Motion Lab from the shell.

    teddypi-lab serve [--host 127.0.0.1] [--port 8770] [--no-robot]   dashboard (+ Claude chat)
    teddypi-lab link                                                  the address of the live page, for this home network
    teddypi-lab joints                                                joints, directions, calibrated limits
    teddypi-lab sim FILE.json|NAME [--start home|auto|POSE]           simulate + gate report (no body)
    teddypi-lab run FILE.json|NAME                                    simulate from the measured pose; run if it passes
    teddypi-lab moves | save FILE.json | mirror NAME NEW              library
    teddypi-lab calibration                                           calibration summary
    teddypi-lab check [--write] FILE.json ...                         everyday moves, each in 64 worlds (check.py)
    teddypi-lab check --his [FILE.json ...]                           which of them are shaky on his own body as he knows it
    teddypi-lab convert RECORDING [--travels]                         one in servo counts as a move file, for `check`
    teddypi-lab dream [--seconds 60] [--about crouch]                 daydream (dream.py); without --seconds as a service
    teddypi-lab dream --pass-on                                       what was dreamed here, for every Teddy (data/dreams.json)
    teddypi-lab practise [--minutes 5] [--keep-on]                    his body does what it has never done (practice.py)
    teddypi-lab refine FILE.json|NAME --objective '{"type": "stability"}'
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

from teddypi.core import overlay


def _move_arg(lab, value: str) -> dict:
    p = Path(value)
    if p.suffix == ".json" and p.exists():
        return {"move": json.loads(p.read_text())}
    return {"name": value}


def build(no_robot: bool = False, sock: str | None = None, live: bool = False):
    from .robot import NoRobot, RobotLink
    from .service import Lab
    from .sim import World

    robot = NoRobot()
    if not no_robot:
        link = RobotLink(sock)
        if link.ping():
            robot = link
        else:
            print("teddyd not reachable: simulator-only mode", file=sys.stderr)
    return Lab(World(), robot, live=live)


def meets_his_body(lab, link) -> None:
    """His body belongs to the lab as soon as his body program answers. Both start at the same moment, and it may need
    longer."""
    from teddypi.core.paths import user_dir

    from .recorder import Recorder
    from .twin import Twin

    def meet() -> None:
        while not link.ping():
            time.sleep(0.5)
        lab.meet(link)
        Twin(lab)
        Recorder(lab.feed, user_dir() / "recordings", lambda: lab.emit("recorded"))
        print("Motion Lab: his body program answers", flush=True)

    if link.ping():
        meet()
    else:
        threading.Thread(target=meet, name="lab-body", daemon=True).start()


def practise(minutes: float | None, keep_on: bool) -> None:
    """Begin and tell how it goes. It belongs to the lab, so it goes on without this program."""
    from teddypi.core import bus
    from teddypi.core.client import BodyError, LabClient

    told = bus.subscribe("practising", "practised")
    try:
        todo = LabClient().practise(minutes, keep_on)["moves"]
    except BodyError as e:
        sys.exit(str(e))
    if not todo:
        print("His body has done all he can and all he dreamed up.")
    while (todo or keep_on) and (ev := told.get()):
        d = ev.data
        if ev.topic == "practised":
            how = "worked" if d["worked"] else d["why"] + (", so he gives it up" if d["gone"] else "")
            what = d["name"].replace("_", " ") if d.get("first") else d["says"]
            print(f"{d['n']:3} of {d['of']}  {what}: {how}", flush=True)
        elif d["state"] == "over":
            left = f" {d['left']} are left." if d.get("left") else ""
            print(f"{d['worked']} of {d['tried']} worked. {d['why']}.{left}")
            break
        elif d["state"] == "waits":
            print(f"{d['worked']} of {d['tried']} worked. {d['why']}. He waits for new dreams.", flush=True)
        elif d["state"] == "rests":
            print(f"He rests: {d['why']}.", flush=True)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="teddypi-lab", description=__doc__.splitlines()[0])
    ap.add_argument("--no-robot", action="store_true", help="simulator only, never connect to teddyd")
    ap.add_argument("--teddyd", help="teddyd socket path (default /run/teddypi/teddyd.sock)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8770)
    s.add_argument("--model", default=None, help="claude-opus-5-6 (default) or claude-fable-5-2")
    s.add_argument("--effort", default="medium")
    sub.add_parser("link", help="the address of the live page, with its key, and a code for a phone to scan")
    sub.add_parser("joints")
    for name in ("sim", "run"):
        p = sub.add_parser(name)
        p.add_argument("move")
        p.add_argument("--start", default="auto")
    sub.add_parser("moves")
    p = sub.add_parser("save")
    p.add_argument("file")
    p = sub.add_parser("mirror")
    p.add_argument("name")
    p.add_argument("new_name")
    sub.add_parser("calibration")
    p = sub.add_parser("check")
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--write", action="store_true", help='store the result in the files that pass, as "verified"')
    p.add_argument("--his", action="store_true", help="in the worlds he takes for his own by now; without files all everyday moves")
    p.add_argument("--worlds", type=int, default=64)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--idle", action="store_true", help="only with the time that nobody else on this computer wants")
    p = sub.add_parser("convert", help="a recording in servo counts as a move file, for `check`")
    p.add_argument("recording", help="its name: one that save_motion kept, or one of Hiwonder's")
    p.add_argument("--travels", action="store_true", help="a walk or a turn: his feet may leave their place")
    p = sub.add_parser("dream")
    p.add_argument("--seconds", type=float, help="think for this long whatever the body does, then stop")
    p.add_argument("--about", help="crouch, left_foot_up ... (dream.py, EFFECTS), or for better steps walk, turn ... "
                                   "(steps.py, KINDS)")
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--pass-on", action="store_true", help="no new dreams: put the best of the old ones into data/dreams.json")
    p = sub.add_parser("practise", help="the running lab does it: `serve`, or teddypi-lab.service")
    p.add_argument("--minutes", type=float, help="at most. 5, or with --keep-on 8 hours, but not after ten in the evening")
    p.add_argument("--keep-on", action="store_true", help="and every ten minutes what he has dreamed since, until a stop")
    p = sub.add_parser("refine")
    p.add_argument("move")
    p.add_argument("--objective", default='{"type": "stability"}')
    p.add_argument("--iterations", type=int, default=10)
    args = ap.parse_args(argv)

    from .sim import ensure_gl

    ensure_gl()
    if args.cmd == "check":
        from .calibration import LAB_DIR
        from .check import check, on_his_body
        from .dream import lowest_priority
        from .library import BASIC
        from .sim import World

        if not (args.files or args.his) or args.his and args.write:
            ap.error("check needs files, and --his writes nothing")
        if args.idle:
            lowest_priority()
        try:
            if args.his:
                out = on_his_body(World(), LAB_DIR, args.files or sorted(BASIC.glob("*.json")), args.worlds, args.seed)
            else:
                out = check(World(), args.files, n=args.worlds, seed=args.seed, write=args.write)
        except (ValueError, OSError) as e:  # MoveError: which step he cannot follow, or no such file
            sys.exit(str(e))
        if args.his:
            shaky = {k: r for k, r in out.items() if r["passed"] < 0.95 * r["worlds"]}
            for name, r in shaky.items():
                print(f"{r['passed']}/{r['worlds']} {name}: {', '.join(list(r.get('why_not', {}))[:3])}")
            print(f"{len(out) - len(shaky)} of {len(out)} moves hold up in 95 % of them")
        else:
            print(json.dumps(out, indent=1))
        sys.exit(0 if all(r["ok"] for r in out.values()) else 1)
    if args.cmd == "convert":
        from teddypi.teddyd.studio import Studio

        from .check import from_recording

        try:
            print(from_recording(args.recording, Studio(), args.travels))
        except (ValueError, OSError) as e:  # no such recording, or there is a move of that name already
            sys.exit(str(e))
        return
    if args.cmd == "dream":
        import logging

        from teddypi.core.paths import user_dir

        from .dream import Dreamer, lowest_priority, pass_on

        logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
        lowest_priority()
        if args.pass_on:
            print(pass_on(user_dir() / "lab", threads=args.threads), "moves for every Teddy")
            return
        dreamer = Dreamer(user_dir() / "lab", args.threads)
        dreamer.about = args.about
        overlay.follow("dream")
        dreamer.run(args.seconds)
        return
    if args.cmd == "practise":
        practise(args.minutes, args.keep_on)
        return
    if args.cmd == "link":
        import segno

        from .calibration import LAB_DIR
        from .server import lab_token

        url = f"http://{socket.gethostname()}.local:8770/live?token={lab_token(LAB_DIR)}"
        print(url)
        segno.make(url, error="m").terminal(compact=True)
        return
    if args.cmd == "serve":
        from .agent import MODEL, LabAgent
        from .robot import RobotLink
        from .server import lab_token, serve

        lab = build(no_robot=True, live=True)
        if not args.no_robot:
            meets_his_body(lab, RobotLink(args.teddyd))
        agent = LabAgent(lab, model=args.model or MODEL, effort=args.effort)
        loopback = args.host in ("127.0.0.1", "localhost", "::1")
        token = os.environ.get("TEDDYPI_LAB_TOKEN") or (None if loopback else lab_token(lab.library.root))
        where = f"http://{'127.0.0.1' if loopback else args.host}:{args.port}/"
        key = "; the address with its key: teddypi-lab link" if token else ""  # never here: this goes into the system's log
        print(f"Motion Lab: {where}  (robot: {'connected' if lab.robot.available else 'not there yet'}{key})", flush=True)
        overlay.follow("lab")
        serve(lab, agent, args.host, args.port, token)
        return
    lab = build(args.no_robot or args.cmd in ("joints", "moves", "calibration", "mirror", "save", "refine"),
                args.teddyd)
    out = None
    if args.cmd == "joints":
        out = lab.joints()
    elif args.cmd == "sim":
        out = lab.simulate(**_move_arg(lab, args.move), start=args.start, show=False)
    elif args.cmd == "run":
        out = lab.try_move(**_move_arg(lab, args.move), execute=True)
    elif args.cmd == "moves":
        out = lab.library.list()
    elif args.cmd == "save":
        out = lab.save_move(json.loads(Path(args.file).read_text()), note="cli")
    elif args.cmd == "mirror":
        out = lab.mirror(args.name, args.new_name)
    elif args.cmd == "calibration":
        out = lab.cal.summary()
    elif args.cmd == "refine":
        from .learn import Refiner

        src = _move_arg(lab, args.move)
        move = src.get("move") or lab.library.get(src["name"])["move"]
        out = Refiner(lab, move, json.loads(args.objective), iterations=args.iterations,
                      on_progress=lambda p: print(json.dumps(p), file=sys.stderr)).run()
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
