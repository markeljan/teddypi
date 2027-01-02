"""The judge of simulated moves, and the only way they reach the body.

Nothing goes to the servos unless exactly these frames were simulated from (within a few counts of) the body's pose
right now, with the calibration in use, and passed every blocking check. `run_on_body` then looks at the real body
once more (stop latch, battery, heat, posture, tether, pose) and plays them through teddyd, whose own guards, stop latch
and heat limits stay in front of the move.
"""

from __future__ import annotations

import time

from teddypi.motion.beat import Beat
from teddypi.teddyd.senses import FALL_AHEAD_DEG

from .joints import JOINTS
from .moves import steering
from .robot import RobotError, robot_lock

MAX_SATURATION_S = 0.25
MAX_END_TRACKING_DEG = 8.0
END_TILT_DEG = 12.0
STILL_M_S = 0.05
LYING_DEG = (70, 110)
DROP_M_S = 0.4  # lying down: faster than that he lets himself fall (Hiwonder's lie_down: 0.7)
LOCOMOTION_M = 0.03
LOCOMOTION_YAW_DEG = 8.0
POSE_DRIFT_COUNTS = 25
UPRIGHT_DEG = 15
FALL_DEG = 45  # leaning this far, he is gone
# His reflex (teddyd/body.py, `_check`) goes by where his lean is heading, and lets go of his joints when that is too far past
# the guard angle. While he bends quickly his sense of balance is up to so many degrees off (1,500 runs of moves that lean,
# 2027-01-01), so a move may be heading only so far past it.
SENSED_DEG = 5
HEADS_DEG = FALL_AHEAD_DEG - SENSED_DEG
MIN_BATTERY_MV = 10900
MAX_TEMP_C = 70
BEGINS_S = 0.125  # so long after `play` he is where he would be if his joints did at once what they are told
SETTLES_S = 1.0  # so long after its last keyframe a move still counts, in the simulator (World.evaluate) and on the body


ELSE = "I am asked for something else by now"


class Overtaken(RobotError):
    """He was told to stop, or asked for something else, before his own move began."""


class Moved(RobotError):
    """He does not stand any more as he did when the move was simulated."""


def guard_deg(limits: dict) -> float | None:
    """Leaning further than this in a move of the lab, his reflex lets go of his joints. None: to or from the floor he tilts."""
    return None if limits.get("objective") else min(float(FALL_DEG), limits["max_tilt_deg"] + 10)


def checks(compiled: dict, physics: dict, guard: float | None = None) -> list[dict]:
    """Every rule with its value and limit. `physics`: a row of World.judged, or World.evaluate. guard: where his reflex lets
    go, when it is not where it does in a move of the lab."""
    lim, rows = compiled["move"]["limits"], []

    def add(name, ok, value, limit, block=True, why=""):
        rows.append({"check": name, "ok": bool(ok), "value": value, "limit": limit,
                     "severity": "block" if block else "warn", "why": why})

    add("compiles", not compiled["errors"], len(compiled["errors"]), 0, why="; ".join(compiled["errors"][:4]))
    add("finite physics", physics["finite"], physics["finite"], True)
    tilt = physics["max_tilt_deg"], physics["end_tilt_deg"]
    if lim.get("objective") == "recover":  # from the floor to his feet, whatever it takes in between
        add("ends standing", tilt[1] <= END_TILT_DEG, tilt[1], END_TILT_DEG)
        add("stands on both feet", physics["feet_on_ground_at_end"] == 2, physics["feet_on_ground_at_end"], 2)
        add("nothing else on the floor at the end", not physics["end_ground_contacts"], physics["end_ground_contacts"], False)
        add("stands still at the end", physics["end_speed_m_s"] <= STILL_M_S, physics["end_speed_m_s"], STILL_M_S)
        return rows
    if lim.get("objective") == "lie_down":  # from his feet to the floor
        add("ends lying", LYING_DEG[0] <= tilt[1] <= LYING_DEG[1], tilt[1], LYING_DEG)
        add("goes down gently", physics["drop_m_s"] <= DROP_M_S, physics["drop_m_s"], DROP_M_S,
            why="he falls part of the way; get the hands or the seat to the floor first")
        add("lies still at the end", physics["end_speed_m_s"] <= STILL_M_S, physics["end_speed_m_s"], STILL_M_S)
        return rows
    if lim.get("objective") == "posture":  # from his feet to his knees or his seat, over his hands
        add("ends upright", tilt[1] <= END_TILT_DEG, tilt[1], END_TILT_DEG)
        add("rests on more than his feet", physics["end_ground_contacts"], physics["end_ground_contacts"], True)
        add("goes down gently", physics["drop_m_s"] <= DROP_M_S, physics["drop_m_s"], DROP_M_S,
            why="he falls part of the way; get the hands to the floor first")
        add("stays still at the end", physics["end_speed_m_s"] <= STILL_M_S, physics["end_speed_m_s"], STILL_M_S)
        return rows
    add("peak torso tilt", tilt[0] <= lim["max_tilt_deg"], tilt[0], lim["max_tilt_deg"],
        why="leaned further than the move allows (raise limits.max_tilt_deg only if intended)")
    tips, most = physics["leans_to_deg"], (guard or guard_deg(lim)) + HEADS_DEG
    add("his reflex lets him", tips <= most, tips, most,
        why="he tips so fast that he takes it for a fall and lets go of his joints; lean less far, or more slowly")
    if not lim["allow_ground_contact"]:
        add("ends upright", tilt[1] <= END_TILT_DEG, tilt[1], END_TILT_DEG)
        add("only feet touch the floor", not physics["ground_contacts"], physics["ground_contacts"], [],
            why="a fall or a knee/hand down; set limits.allow_ground_contact for kneeling/sitting moves")
        add("feet on the floor at the end", physics["feet_on_ground_at_end"] >= 1, physics["feet_on_ground_at_end"], ">=1")
    add("no self-collision", not physics["self_collisions"], physics["self_collisions"], [],
        why="body parts pass through each other (arm into torso, legs crossing)")
    add("servo torque headroom", physics["torque_saturation_s"] <= MAX_SATURATION_S, physics["torque_saturation_s"],
        MAX_SATURATION_S, why=f"{physics.get('saturated_joint') or 'a joint'} at its torque limit; slower or smaller motion")
    add("reaches its final pose", physics["end_tracking_error_deg"] <= MAX_END_TRACKING_DEG,
        physics["end_tracking_error_deg"], MAX_END_TRACKING_DEG, why="a joint is blocked or overloaded at the end")
    add("no jumping", physics["airborne_s"] <= 0.05, physics["airborne_s"], 0.05)
    went = physics["displacement_m"] > LOCOMOTION_M or abs(physics["yaw_deg"]) > LOCOMOTION_YAW_DEG
    add("stays in place (or declares locomotion)", lim["locomotion"] or not went,
        {"m": physics["displacement_m"], "yaw_deg": physics["yaw_deg"]}, {"m": LOCOMOTION_M, "yaw_deg": LOCOMOTION_YAW_DEG},
        why="the feet moved; set limits.locomotion (refused while tethered)")
    overlaps = physics.get("start_overlaps") or []
    add("start pose clear of itself", not overlaps, overlaps, [], block=False,
        why="the start pose already overlaps in the model (measured pose under a rough calibration?); "
            "tolerated unless the move presses deeper")
    margin, lag = physics["min_support_margin_mm"], physics["keyframe_lag_deg"] or 0
    add("support margin", margin is None or margin >= 5, margin, 5, block=False,
        why="the centre of mass came close to or past the edge of the feet")
    add("simulated lag", lag <= 25, lag, 25, block=False,
        why="the simulated servos fell behind the keyframes; the real body may lag too")
    return rows


def verdict(rows: list[dict]) -> dict:
    blocked = [r for r in rows if not r["ok"] and r["severity"] == "block"]
    return {"passed": not blocked, "blocked_by": [r["check"] for r in blocked],
            "warnings": [r["check"] for r in rows if not r["ok"] and r["severity"] == "warn"],
            "summary": "PASS" if not blocked else "FAIL: " + "; ".join(
                f"{r['check']} ({r['value']} vs {r['limit']}){' - ' + r['why'] if r['why'] else ''}" for r in blocked)}


def passes(compiled: dict, physics: dict) -> bool:
    return verdict(checks(compiled, physics))["passed"]


def able(robot) -> dict:
    """His state, when nothing speaks against body work. Raises RobotError with what does."""
    st = robot.state()
    if st.get("stop_latched"):
        raise RobotError("stop latch is on; the owner clears it (the lab never does)")
    if st.get("battery_mv") is None or st["battery_mv"] < MIN_BATTERY_MV:
        raise RobotError(f"battery {st.get('battery_mv')} mV; body work needs >= {MIN_BATTERY_MV}")
    if st.get("numb"):
        raise RobotError(f"{st['numb']}, and without that I don't move")
    hottest = st.get("hottest")
    if hottest and hottest[2] is not None and hottest[2] >= MAX_TEMP_C:
        raise RobotError(f"his {hottest[1]} (servo {hottest[0]}) is at {hottest[2]} C; body work goes on below {MAX_TEMP_C} C")
    return st


def preflight(robot, compiled: dict) -> dict:
    """Everything the body must satisfy right now. Raises RobotError with the reason."""
    st, lim = able(robot), compiled["move"]["limits"]
    if st.get("busy"):
        raise Overtaken(ELSE)
    if not lim["allow_ground_contact"] and (st.get("lying") or (st.get("tilt_deg") or 0) > UPRIGHT_DEG):
        raise RobotError(f"Teddy is not upright (tilt {st.get('tilt_deg')}); get_up first")
    if not lim["allow_ground_contact"] and (now := st.get("posture")) in ("kneeling", "sitting"):
        raise RobotError(f"Teddy is {now}; get_up first, or allow_ground_contact for a move that stays down there")
    if lim["locomotion"] and st.get("tether", {}).get("on", True):
        raise RobotError("this move travels, and nobody counts how far: not while his cables hold him (tether)")
    raw = robot.joints_held()
    drift = {s: (None if raw.get(s) is None else raw[s] - compiled["start_raw"][s]) for s in JOINTS}
    bad = {JOINTS[s].name: d for s, d in drift.items() if d is None or abs(d) > POSE_DRIFT_COUNTS}
    if bad:
        raise Moved(f"the body moved since the simulation (counts off: {bad}); simulate again from the current pose")
    return st


def run_on_body(robot, compiled: dict, report: dict, cal, beat: Beat | None = None) -> dict:
    """Play a passed simulation on the body. `cal` is the live Calibration (its digest must match the report). beat: he
    begins on the next beat of this music."""
    if not report.get("verdict", {}).get("passed"):
        raise RobotError("this simulation did not pass; the body only runs passed simulations")
    if report.get("digest") != compiled["digest"] or compiled["calibration"] != cal.digest():
        raise RobotError("move, start pose or calibration changed since the simulation; simulate again")
    lim, (plain, steered) = compiled["move"]["limits"], steering(compiled)
    balance = {"balance": compiled["move"]["balance"], "balance_from": plain} if steered else {}
    with robot_lock():
        before = preflight(robot, compiled)
        if beat:
            time.sleep(beat.after(time.monotonic() + BEGINS_S) - BEGINS_S - time.monotonic())
        t0 = time.time()
        job = robot.play(compiled["raw_frames"], hold_s=0.2 if beat else 0.6, guard_tilt_deg=guard_deg(lim),
                         label=f"lab:{compiled['move']['name']}", trace=True,
                         timeout=compiled["duration_ms"] / 1000 + 30, **balance)
        try:
            after_raw = robot.joints_raw()
        except Exception:
            after_raw = {}
    final = compiled["frames_deg"][-1]["pose"]
    end_err = {JOINTS[s].name: round(cal.to_deg(s, after_raw[s]) - final[s], 1)
               for s in JOINTS if after_raw.get(s) is not None}
    sim = report["physics"]
    real_tilt, to_floor = job.get("max_tilt_deg"), lim.get("objective") == "lie_down"
    tipped = job.get("state") == "failed" and (job.get("params") or {}).get("guard") == "tilt"
    ok = job.get("state") == "done" and bool(job.get("lying_after")) == to_floor
    if ok and not to_floor and not beat:  # he may still be tipping over, slowly. When he dances on, that shows by itself
        time.sleep(SETTLES_S)
        after = robot.state()
        ok = bool(after["busy"]) or (after["tilt_deg"] or 0) <= UPRIGHT_DEG
    return {"job": {k: job.get(k) for k in ("id", "state", "seconds", "max_tilt_deg", "end_tilt_deg", "yaw_deg",
                                              "said", "lying_after", "error", "trace")},
            "ok": ok,
            "broken_off": job.get("state") != "done" and not tipped,  # by somebody, heat ...: that says nothing about the move
            "t": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
            "battery_mv": before.get("battery_mv"),
            "sim_to_real": {"sim_max_tilt_deg": sim["max_tilt_deg"], "real_max_tilt_deg": real_tilt,
                            "tilt_gap_deg": None if real_tilt is None else round(real_tilt - sim["max_tilt_deg"], 1),
                            "end_pose_error_deg": end_err,
                            "worst_end_joint": max(end_err.items(), key=lambda kv: abs(kv[1]), default=None)}}
