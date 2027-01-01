// Teddy's body in the browser: the lab's MuJoCo model, driven the way teddyd drives the real one. Nothing about the page
// is in here, so node can run it and build.py --check can compare it with the Python it was taken from:
//   the servo rule    lab/physics.py run()          the gait         motion/gait.py Walk
//   the keyframes     lab/moves.py eased()          the ankles       motion/balance.py Balanced
//   his balance sense teddyd/senses.py, lab/feel.py  the fall reflex  teddyd/body.py, teddyd/senses.py, motion/recovery.py

const RAD = Math.PI / 180;
const SAME = 0.12 * RAD;  // half a servo count: a joint whose target stays is not told again
const GUARD_TILT = 40, AHEAD = 6, HELD_OVER = 30, PENDULUM = 7;  // teddyd's fall guard, judged 100 times a second
const DOWN_TILT = 85;  // the guard on the way to his knees or his seat, over his hands
const UPRIGHT = 20, LYING = 60, STILL_S = 0.25, REST_S = 1.5, HOLDS_ON_S = 120, SMOOTH_MS = 60, SERVO_DPS = 300;
const ARM = /elbow|shoulder/, LEGS = 10;  // legs off by less than this many degrees are in a pose: his weight bends them

const clip = (x, limit) => Math.max(-limit, Math.min(limit, x));
const round = (x) => { const r = Math.round(x); return Math.abs(x % 1) === 0.5 && r % 2 ? r - 1 : r; };  // as Python rounds
const part = (x) => { const r = x % 1; return r < 0 ? r + 1 : r; };  // x % 1 in Python
const around = (deg) => 360 * part(deg / 360 + 0.5) - 180;  // -180 .. 180
const smooth = (x) => 0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, x)));

// The nearest pose (degrees) that his servos can be told: they take whole counts. counts: the angle of every joint at its
// servo's count 0, and what one count adds.
export const whole = (pose, counts) => pose.map((v, j) => counts[j][0] + counts[j][1] * round((v - counts[j][0]) / counts[j][1]));

// ---- keyframes ----------------------------------------------------------------------------------------------------

export function eased(from, to, ms, curve) {
  if (!curve || ms < 2 * SMOOTH_MS) return [[ms, to]];
  const n = Math.max(2, round(ms / SMOOTH_MS)), out = [];
  let used = 0;
  for (let i = 1; i <= n; i++) {
    const f = 0.5 - 0.5 * Math.cos(Math.PI * i / n), t = round(ms * i / n);
    out.push([t - used, to.map((b, j) => from[j] + (b - from[j]) * f)]);
    used = t;
  }
  return out;
}

const took = (list) => list.reduce((ms, [more]) => ms + more, 0);

// Servo frames [ms, 16 degrees] of a move's keyframes. A get-up gives every joint time to reach its first pose.
export function frames(keys, start, waits = false) {
  const out = [];
  let from = start;
  keys.forEach(([ms, curve, to], k) => {
    if (waits && !k) {
      const need = Math.max(...to.map((v, j) => Math.abs(v - start[j]))) / SERVO_DPS;
      ms = Math.max(ms, round(need / 0.8 * (curve ? 1.6 : 1) * 1000));
    }
    out.push(...eased(from, to, ms, curve));
    from = to;
  });
  return out;
}

// ---- balance ------------------------------------------------------------------------------------------------------

// What he feels while he balances: his senses (teddyd/senses.py) with all that is wrong with the real ones. The gyro's pitch
// comes in coarse steps, nobody knows its zero points exactly (zero, degrees/s), the board sits a little crooked (degrees
// forward and sideways), and the accelerometer feels every jolt. up: which way is up in his torso's frame.
export class Feel {
  constructor(f, up, { crooked = [0, 0], zero = [0, 0, 0] } = {}) {
    this.f = f; this.bent = crooked.map((d) => d * RAD);
    this.zero = f.GYRO_BIAS0.map((b, i) => b + zero[i]); this.bias = [...f.GYRO_BIAS0];
    this.up = unit(this.turn(up)); this.gyro = [0, 0, 0]; this.heading = this.stood = 0;
    this.slow = null; this.calm = f.SURE_S; this.begun = false;
  }

  turn([left, back, up]) {  // the torso's axes to the board's: down, right, back
    const [pitch, roll] = this.bent, x = -up, y = -left, z = back;
    return [x + roll * y + pitch * z, y - roll * x, z - pitch * x];
  }

  read(acc, gyro) {  // the next sample, as MuJoCo's sensors say it
    const f = this.f, a = this.turn(acc).map((x) => x / 9.81), dt = this.begun ? f.IMU_S : 0;
    const g = this.turn(gyro).map((w, i) => { const x = w / RAD + this.zero[i], s = f.GYRO_STEP[i]; return s ? s * round(x / s) : x; });
    const now = [...a, ...g], slow = this.slow || now;
    const calm = now.every((x, i) => Math.abs(x - slow[i]) < (i < 3 ? f.CALM_G : 1.5 * f.GYRO_STEP[i - 3] || f.CALM_DPS));
    this.begun = true;
    this.slow = slow.map((s, i) => s + 0.1 * (now[i] - s));
    this.calm = calm ? this.calm + dt : 0;
    const rest = this.calm >= f.REST_S && g.every((x, i) => Math.abs(x - this.bias[i]) - f.GYRO_STEP[i] / (this.up[0] > -0.5 ? 1 : 2) < 2);
    this.gyro = rest ? [0, 0, 0] : g.map((x, i) => x - this.bias[i]);
    this.fuse(a, dt, rest);
    this.face(dt);
  }

  // Which way he faces: as he would if he were stood up by the shortest way. His gyro carries along the way that is heading 0.
  face(dt) {
    const [x, y, z] = this.up, short = Math.max(1 - x, 0.01);
    if (!(dt && this.ahead)) {
      const left = Math.sin(this.heading * RAD), ahead = Math.cos(this.heading * RAD), lifts = (y * left - z * ahead) / short;
      this.ahead = [(1 - x) * lifts, left - y * lifts, -ahead - z * lifts];
      return;
    }
    const [a, b, c] = this.ahead, [p, q, r] = this.gyro.map((g) => g * RAD * dt);
    const to = [a + r * b - q * c, b + p * c - r * a, c + q * a - p * b], off = x * to[0] + y * to[1] + z * to[2];
    const way = this.ahead = unit(to.map((v, i) => v - off * this.up[i])), lifts = way[0] / short;
    this.heading = this.stood + around(Math.atan2(way[1] + y * lifts, -way[2] - z * lifts) / RAD - this.stood);
    if (x < this.f.STANDS) this.stood = this.heading;
  }

  fuse(acc, dt, rest) {
    const f = this.f, n = Math.hypot(...acc), a = unit(acc), v = this.up, w = this.gyro.map((x) => x * RAD);
    if (n < 0.2) return;
    if (!dt) { this.up = a; return; }
    const d = [w[2] * v[1] - w[1] * v[2], w[0] * v[2] - w[2] * v[0], w[1] * v[0] - w[0] * v[1]], steady = Math.abs(n - 1) < 0.15;
    const k = rest ? f.TILT_K_REST : steady ? f.TILT_K : f.TILT_K_JOLT, mix = v.map((x, i) => (1 - k) * (x + d[i] * dt) + k * a[i]);
    if (steady && !rest) {
      const off = clip((a[0] * v[2] - a[2] * v[0]) / RAD, f.OFF_MAX), turn = f.COARSE_K * off * RAD;  // against the accelerometer
      this.bias[1] = clip(this.bias[1] + f.ZERO_K * off, f.ZERO_MAX);
      mix[0] += turn * v[2]; mix[2] -= turn * v[0];
    }
    this.up = unit(mix);
  }
}

const unit = (v) => { const n = Math.hypot(...v); return v.map((x) => x / n); };

// How he leans forward and to the left (degrees), and how fast (degrees/s).
const felt = ({ up, gyro }) => [Math.atan2(up[2], -up[0]) / RAD, Math.atan2(up[1], -up[0]) / RAD, -gyro[1], gyro[2]];

// How far the torso leans forward and to the left while the sole of that leg is flat on the floor.
const lean = (pose, leg) => {
  const hip = pose[`${leg}_hip_roll`] * RAD, ankle = pose[`${leg}_ankle_roll`] * RAD;
  const bend = (pose[`${leg}_hip_pitch`] + pose[`${leg}_knee`] + pose[`${leg}_ankle_pitch`]) * RAD;
  const x = Math.sin(ankle), y = -Math.cos(ankle) * Math.sin(bend), z = Math.cos(ankle) * Math.cos(bend);
  const side = x * Math.cos(hip) + z * Math.sin(hip), up = z * Math.cos(hip) - x * Math.sin(hip);
  return [Math.atan2(y, up) / RAD, Math.atan2(-side, up) / RAD];
};

// How high his left foot and his right one are, seen from between his hips (mm): the lower one carries him (teddyd/legs.py).
const feet = (g, pose, up) => ["left", "right"].map((leg, i) => {
  const [roll, pitch, knee, foot] = ["hip_roll", "hip_pitch", "knee", "ankle_pitch"].map((part) => pose[`${leg}_${part}`] * RAD);
  const shank = pitch + knee, sole = shank + foot;
  const back = g.THIGH * Math.sin(pitch) + g.SHANK * Math.sin(shank) + g.FOOT_LINK * Math.sin(sole);
  const down = g.HIP_LINK + g.THIGH * Math.cos(pitch) + g.SHANK * Math.cos(shank) + g.FOOT_LINK * Math.cos(sole);
  return up[2] * back - up[1] * ((i ? -1 : 1) * g.HIP_OUT - down * Math.sin(roll)) + up[0] * down * Math.cos(roll);
});

// A pose on one leg, or the end of a get-up: the frames of a move, [ms, joint name -> degrees], the first with 0 ms, and on
// top of them the ankles he stands on take off what he leans away from the pose. leg: "left", "right" or "both".
export class Balanced {
  constructor(g, list, leg) {
    let t = 0;
    Object.assign(this, { g, legs: leg === "both" ? ["left", "right"] : [leg], poses: list.map(([, pose]) => pose),
      ends: list.map(([ms]) => t += ms / 1000) });
    this.start();
  }

  start() { this.time = 0; this.held = [0, 0]; this.fix = [0, 0]; this.done = false; return this.pose(); }

  pose() {  // what the move alone wants now
    const at = this.ends.findIndex((t) => t >= this.time), last = this.ends.length - 1, k = Math.min(Math.max(1, at < 0 ? last : at), last);
    const a = this.poses[k - 1], b = this.poses[k], t = this.ends[k] - this.ends[k - 1], out = {};
    const share = t ? Math.min(1, Math.max(0, (this.time - this.ends[k - 1]) / t)) : 1;
    for (const j in b) out[j] = a[j] + (b[j] - a[j]) * share;
    return out;
  }

  step(senses, dt) {
    const g = this.g, { legs } = this, [pitch, roll, ...rate] = felt(senses), wants = legs.map((leg) => lean(this.pose(), leg));
    const off = [pitch, roll].map((x, i) => x - wants.reduce((sum, w) => sum + w[i], 0) / legs.length);
    const near = Math.max(0, Math.min(1, (g.FAR - Math.hypot(...off)) / (g.FAR - g.NEAR)));  // too far off: he falls
    this.held = this.held.map((h, i) => clip(h + near * g.PER_DEG_S * off[i] * dt, g.MOST));
    const much = legs.length === 2 ? g.BOTH : 1;
    const fix = off.map((o, i) => near * clip(much * (g.PER_DEG * o + g.PER_DPS * rate[i]) + this.held[i], g.MOST));
    this.fix = this.fix.map((f, i) => f + clip(fix[i] - f, g.FASTEST * dt));
    this.time += dt;
    const end = this.ends[this.ends.length - 1], pose = this.pose();
    this.done = this.time > end - 1e-6;
    const ease = Math.max(0, Math.min(1, this.time / g.EASE_S, (end - this.time) / g.EASE_S));
    for (const leg of legs) {
      pose[`${leg}_ankle_pitch`] += ease * this.fix[0];
      if (legs.length === 1) pose[`${leg}_ankle_roll`] += ease * this.fix[1];
    }
    return pose;
  }
}

// ---- the gait -----------------------------------------------------------------------------------------------------

export class Walk {
  // gait, spin: other numbers for his steps and for his turns on the spot, or their name
  constructor(g, { forward = 0, side = 0, turn = null, heading = null, seconds = null, gait = "WALK", spin = "SPIN", arms = {},
                   ...own } = {}) {
    Object.assign(this, own);
    this.g = { ...g, WALK: g[gait] || gait, SPIN: g[spin] || spin };
    this.arms = arms;  // how he holds them while he walks, degrees, where that is not as in the stand
    this.want = [0, 0, 0]; this.now = [0, 0, 0];  // mm/s, mm/s, degrees/s
    this.heading = heading === null && turn === null ? 0 : heading;
    this.seconds = seconds;
    this.steer({ forward, side, turn });
    this.begin();
  }

  begin() {
    this.turned = this.before = null; this.faced = [];  // degrees since the start, his heading before, `turned` over a cycle
    this.now = [0, 0, 0]; this.time = 0;
    this.ending = this.done = this.arrived = false;
    this.tries = this.g.TURN_TRIES; this.rest = 0;
    this.closest = null;  // degrees still to turn when he last got on, and when that was
    this.best = Infinity;  // degrees still to turn when he was nearest, by the mean of a cycle
    this.further = 1;  // so many times as far do his feet slide
    this.roll = this.pitch = this.droll = this.dpitch = 0;
    this.offLevel = this.offSide = 0;  // degrees the ankles have to make up for, mm the body
    this.edge = this.missed = 0;  // degrees his soles tip, + = he turns to the left; what he was off, summed up
    const feet = (v) => ({ left: v(), right: v() });
    this.caught = feet(() => 0);  // mm each foot stands further ahead, to catch him
    this.placed = feet(() => [0, 0]);  // ... and further ahead and out, in a stance of its own (Firm)
    this.place = feet(() => [0, 0]);  // where the next step of each foot puts it
    this.from = feet(() => null);  // where a foot in the air comes from
    this.sunk = this.size = 0;  // mm he stands lower; 0 standing .. 1 the whole gait
    this.settling = this.g.SETTLE_S; this.still = this.lean = this.leanSide = 0;
    this.rock();
  }

  rock() {  // he shifts his weight to one side and swings back over the foot that stands first
    this.spin = this.spins();  // 0 the walk's numbers .. 1 the ones for turning on the spot
    this.first = this.firstStep;  // its phase, and later that of the last one
    this.phase = this.first - this.gait.rock; this.size = 0; this.last = Infinity;
  }

  // A turn to the left on the spot begins with the left foot, all else with the right one.
  get firstStep() { return this.spin && this.turning > 0 ? 0.5 : 0; }

  get turning() {  // how fast he wants to turn, degrees/s
    const g = this.g;
    if (this.heading === null) return this.want[2];
    if (this.onTheSpot) return clip(g.HEADING_GAIN * this.off, g.SPIN.max_turn);
    return this.want[0] ? 0 : clip(g.STRAIGHT_GAIN * (this.heading - this.facing), g.STRAIGHT_DPS);
  }

  // He turns until he faces `heading`. In everything else he only holds it, by the mean of a whole cycle.
  get onTheSpot() { return this.heading !== null && this.seconds === null && !(this.want[0] || this.want[1]); }

  steer({ forward = null, side = null, turn = null, heading = null }) {
    if (turn !== null) this.heading = null;
    if (heading !== null) { this.heading = heading; this.closest = null; }
    [forward, side, turn].forEach((v, i) => { if (v !== null) this.want[i] = clip(v, this.limits[i]); });
  }

  finish() { this.ending = true; }

  get limits() { const { WALK, SPIN } = this.g; return [WALK.max_forward, WALK.max_side, SPIN.max_turn]; }

  get gait() { return mix(this.g.WALK, this.g.SPIN, this.spin); }

  spins() {
    if (this.heading !== null && !this.onTheSpot) return 0;
    const [f, s, t] = [this.want[0], this.want[1], this.turning].map((n, i) => Math.abs(n) / this.limits[i]);
    return Math.min(1, 2 * t) * Math.max(0, 1 - 3 * (f + s));
  }

  get steps() { return this.first <= this.phase && this.phase < this.last; }  // he lifts his feet; before and after he rocks

  start(senses) { this.begin(); this.feel(senses); return this.pose(); }

  step(senses, dt) {
    this.feel(senses);
    this.faced = [...this.faced, this.turned].slice(-Math.round(this.gait.period / dt));
    if (this.settling > 0 && !this.settled(dt)) return this.pose();
    this.time += dt;
    this.level(dt);
    if (this.rest > 0) { this.rest -= dt; return this.pose(); }
    this.course();
    this.tip(dt);
    const g = this.gait, rate = 2 * dt / g.period;  // full speed after half a step
    if (this.onTheSpot && this.phase > this.first + 1 && !this.ending) {  // further while a cycle turns him too little
      const { ENOUGH, FURTHER, FURTHER_S } = this.g, got = (this.now[2] >= 0 ? 1 : -1) * (this.turned - this.faced[0]);
      const grows = FURTHER_S * dt * (got < ENOUGH * Math.abs(this.now[2]) * g.period ? 1 : -1);
      this.further = Math.min(FURTHER, Math.max(1, this.further + grows));
    }
    if (this.walked) this.ending = true;
    const stops = Math.max(1, Math.round(g.stops));
    if (this.ending && this.last === Infinity)  // one more step to put the feet side by side, or a few to slow down
      this.last = this.steps ? Math.max(this.first, (Math.ceil(2 * this.phase + 0.8) + stops - 1) / 2) : this.first;
    let speed = 1;
    if (this.heading !== null && !this.onTheSpot) {  // he walks slower while he steers
      speed -= this.g.STRAIGHT_SLOWS * Math.min(1, Math.abs(this.want[2]) / this.g.STRAIGHT_DPS);
    }
    const want = this.steps && !this.ending ? [speed * this.want[0] - g.creep, speed * this.want[1], this.want[2]] : [0, 0, 0];
    const change = rate / (this.ending ? stops : Math.max(1, g.starts));
    this.now = this.now.map((n, i) => n + clip(want[i] - n, this.limits[i] * change));
    if (!this.ending) this.spin += clip(this.spins() - this.spin, rate);
    this.phase += dt / g.period;
    this.put(g, dt);
    const rises = g.rises || g.rock;
    this.size = clip(1 + Math.min((this.phase - this.first) / Math.max(0.01, g.rock),
      (this.last - this.phase) / Math.max(0.01, rises)), 1);
    this.done = this.phase >= this.last + rises - 1e-6;
    if (this.done) {
      this.size = 0;
      if (this.arrived && this.tries && Math.abs(this.off) > this.g.TURN_AGAIN) {
        this.ending = this.done = this.arrived = false;  // stand still for a moment and turn the rest of the way
        this.tries--; this.rest = 0.4; this.closest = null;
        this.rock();
      }
    }
    return this.pose();
  }

  get walked() { return this.seconds !== null && this.phase - this.first >= this.seconds / this.gait.period; }

  // The foot in the air goes to where he would fall, and to its place in a stance. There it stays until its next step.
  put(g, dt) {
    const ahead = clip(g.step_p * (this.pitch - g.level_at) + g.step_d * this.dpitch, this.g.CATCH_MAX), stand = 1 - g.swing;
    for (const [name, shift] of [["left", 0], ["right", 0.5]]) {
      const q = part(this.phase + shift + stand / 2 - 0.25), place = this.place[name];
      if (this.steps && q >= stand) {
        this.caught[name] += (ahead - this.caught[name]) * dt / Math.max(dt, (1 - q) * g.period);
        const from = this.from[name] ||= this.placed[name], way = smooth((q - stand) / g.swing);
        this.placed[name] = from.map((x, i) => x + way * (place[i] - x));
      } else if (this.from[name]) { this.placed[name] = [...place]; this.from[name] = null; }
    }
  }

  settled(dt) {
    const g = this.g;
    this.settling -= dt;
    if (Math.abs(this.dpitch) + Math.abs(this.droll) < g.STILL_DPS) {
      this.still += dt; this.lean += this.pitch * dt; this.leanSide += this.roll * dt;
    } else this.still = this.lean = this.leanSide = 0;
    if (this.still < g.STILL_S - 1e-6 && this.settling > 0) return false;
    const [lean, side] = this.still ? [this.lean / this.still, this.leanSide / this.still] : [this.pitch, this.roll];
    this.offLevel = clip(this.gait.level_share * (lean - this.gait.level), g.LEVEL_MAX);
    this.offSide = this.over(side);
    this.settling = 0;
    return true;
  }

  level(dt) {  // what he leans away from the usual all the time is taken off by the ankles and by moving over
    const more = this.gait.level_rate * dt * (this.pitch - this.gait.level_at);
    this.offLevel = clip(this.offLevel + more, this.g.LEVEL_MAX);
    this.offSide += dt / this.g.SIDE_S * (this.over(this.roll) - this.offSide);
  }

  over(roll) { return clip(this.gait.side_level * roll, this.g.SIDE_MAX); }

  get off() { return (this.heading || 0) - (this.turned || 0); }

  course() {
    if (this.heading === null) return;
    this.want[2] = this.turned === null ? 0 : this.turning;
    if (this.ending || !this.onTheSpot) return;
    const off = Math.abs(this.off), mean = Math.abs(this.heading - this.facing);
    const { HEADING_OK, STUCK_DEG, STUCK_S, WRONG_DEG } = this.g;
    if (this.turned === null || off < HEADING_OK) this.ending = this.arrived = true;
    else if (this.closest === null) { this.closest = [off, this.time]; this.best = mean; }
    else if (off <= this.closest[0] - Math.min(STUCK_DEG, this.closest[0] / 2)) this.closest = [off, this.time];
    else if (this.time > this.closest[1] + STUCK_S || mean > this.best + WRONG_DEG) this.finish();
    this.best = Math.min(this.best, mean);
  }

  tip(dt) {  // walking ahead or back he tips his soles, until he faces where he should
    const { EDGE_GAIN, EDGE_SUMS } = this.g, off = this.heading - this.facing, most = this.gait.edge;
    if (this.heading === null || !this.want[0] || this.phase < this.first + 1) { this.edge = this.missed = 0; return; }
    if (Math.abs(this.edge) < most || off * this.edge < 0) this.missed += off * dt;
    this.edge = clip(EDGE_GAIN * off + EDGE_SUMS * this.missed, most);
  }

  // `turned` as the mean of a whole cycle: every step turns him to and fro.
  get facing() { return this.faced.length ? this.faced.reduce((sum, a) => sum + a, 0) / this.faced.length : 0; }

  feel(senses) {
    const { heading } = senses;
    [this.pitch, this.roll, this.dpitch, this.droll] = felt(senses);
    this.pitch -= this.size * this.g.WALK.bent;
    const step = this.before === null ? 0 : ((heading - this.before + 540) % 360 + 360) % 360 - 180;
    this.turned = (this.turned || 0) + step; this.before = heading;
  }

  pose() {
    const { STAND, STAND_ARMS } = this.g, k = this.size, p = part(this.phase), g = this.gait, s = mix(STAND, g, k);
    const wave = clip(g.dwell * Math.sin(2 * Math.PI * (p + g.sway_lead)), 1);  // + = over the left foot
    const body = k * (g.sway * wave - this.offSide - clip(g.roll_p * this.roll + g.roll_d * this.droll, 15));
    const fix = k * clip(g.pitch_p * (this.pitch - g.upright) + g.pitch_d * this.dpitch, 12);
    const lean = s.lean + k * (g.bent + g.lean_speed * this.now[0] / 100), tip = k * g.waddle * wave;
    const stand = 1 - g.swing, both = Math.max(0.02, 0.5 - g.swing), travel = stand * g.period;
    const forward = this.now[0], turn = clip(this.now[2], g.max_turn);
    const ahead = forward * travel / (forward > 0 ? g.slip : g.back_slip), sideways = this.now[1] * travel / g.side_slip;
    const out = s.out + k * (g.turn_wide * Math.abs(turn) / g.max_turn + g.side_wide * Math.abs(this.now[1]) / g.max_side);
    const slide = this.further * turn * g.period / 2 * RAD * out / g.turn_slip;
    const tips = this.want[0] > 0 ? this.edge : -this.edge;  // backwards the other edge does it
    const pose = { ...STAND_ARMS }, { HIP_OUT } = this.g;
    for (const [joint, deg] of Object.entries(this.arms)) pose[joint] += k * (deg - pose[joint]);
    let swung = p > 0.25 && p < 0.75 ? 1 : -1;  // the arms: 1 the left one ahead .. -1 the right one, against the legs
    for (const [side, name, shift] of [[1, "left", 0], [-1, "right", 0.5]]) {
      const q = part(p + shift + stand / 2 - 0.25);  // 0..stand on the floor, then in the air
      let at, up = 0, press = 0, spin;
      if (q < stand) {
        at = 0.5 - q / stand; press = Math.sin(Math.PI * q / stand);
        // slides only while both feet stand
        spin = Math.min(0, q / both / g.turn_by - 1) + Math.min(1, Math.max(0, 1 - (stand - q) / both) / g.turn_by);
      } else {
        const a = (q - stand) / g.swing;
        at = smooth(a) - 0.5; up = this.steps ? g.lift * Math.sin(Math.PI * a) : 0; spin = 1 - 2 * smooth(a);
        swung = side * spin;
      }
      const [further, wider] = this.placed[name];
      const j = this.leg(side, s.ahead + at * ahead + side * spin * slide + k * this.caught[name] + further,
        out + side * (at * sideways - body) + wider,
        s.height - this.sunk - side * HIP_OUT * Math.sin(tip * RAD) + k * (g.push * press - up));
      pose[`${name}_hip_roll`] = j.hip_roll - side * k * g.hip_out * press - tip;
      pose[`${name}_hip_pitch`] = j.hip_pitch + fix - lean;
      pose[`${name}_knee`] = j.knee;
      pose[`${name}_ankle_pitch`] = j.ankle_pitch + clip(fix * g.ankle_share + k * this.offLevel, this.g.ANKLE_MAX);
      pose[`${name}_ankle_roll`] = j.ankle_roll + k * (side * g.ankle_out - tips) * press;
    }
    const arm = k * g.arms * swung * (this.want[0] >= 0 ? 1 : -1);
    pose.left_shoulder_pitch -= arm; pose.right_shoulder_pitch += arm;
    pose.left_shoulder_roll += k * g.arms_out; pose.right_shoulder_roll -= k * g.arms_out;
    return pose;
  }

  leg(side, forward, out, height) {
    const { HIP_OUT, SOLE_OUT, SOLE_DOWN, SOLE_BACK, HIP_LINK, FOOT_LINK, THIGH, SHANK } = this.g;
    const x = side * (out - HIP_OUT - SOLE_OUT), down = height - SOLE_DOWN, length = Math.hypot(x, down);
    const roll = -Math.asin(clip(x / length, 1)), reach = length - HIP_LINK - FOOT_LINK, back = -(forward + SOLE_BACK);
    const c = (reach * reach + back * back - THIGH ** 2 - SHANK ** 2) / (2 * THIGH * SHANK);
    const knee = Math.acos(Math.max(-1, Math.min(0.9998, c)));
    const hip = Math.atan2(back, reach) - Math.atan2(SHANK * Math.sin(knee), THIGH + SHANK * Math.cos(knee));
    return { hip_roll: roll / RAD, hip_pitch: hip / RAD, knee: knee / RAD, ankle_pitch: (-hip - knee) / RAD, ankle_roll: -roll / RAD };
  }
}

// He steps into a stance in which nobody pushes him over easily, stands like that for so many seconds and steps back.
// firm: mm ahead and out for each foot; low: mm he bends his knees; count: left and right steps there and back.
export class Firm extends Walk {
  begin() { this.part = "out"; this.since = this.share = 0; super.begin(); }

  get walked() { return this.part === "out" && this.phase - this.first >= this.count; }

  get onTheSpot() { return this.part === "back"; }  // there he turns to where he faced before

  get firstStep() { return (this.firm.left[0] > 0) === (this.part === "out") ? 0.5 : 0; }  // ahead, there and back

  course() {
    super.course();
    if (this.part === "back" && Object.values(this.placed).some((at) => at.some(Boolean))) {
      this.ending = this.arrived = false;
      this.closest = null;
    }
  }

  step(senses, dt) {
    if (this.part === "stand") {
      this.feel(senses);
      this.since += dt;
      this.sunk = this.low * smooth(Math.min(this.since, this.seconds - this.since) / this.g.SINK_S);
      if (this.since >= this.seconds - 1e-6) { this.part = "back"; this.ending = false; this.rock(); }
      return this.pose();
    }
    if (this.steps) {  // so much of the way with every step
      const done = Math.min(1, (Math.floor(this.phase - this.first) + 1) / this.count);
      this.share = this.part === "out" ? done : Math.min(this.share, 1 - done);
      for (const name in this.firm) this.place[name] = this.firm[name].map((x) => this.share * x);
    }
    const pose = super.step(senses, dt);
    if (this.done && this.part === "out") { this.done = false; this.part = "stand"; }
    return pose;
  }

  pose() {
    const pose = super.pose(), out = Math.abs(this.placed.left[0] / this.firm.left[0]) * this.g.ARMS_OUT;
    pose.left_shoulder_roll += out; pose.right_shoulder_roll -= out;  // out of the way of his knees
    return pose;
  }
}

// A quick turn on the spot: a big twist on both feet, one long step, the next twist (motion/gait.py Pivot).
export class Pivot extends Walk {
  get gait() { return this.g.TWISTS; }

  get roundS() { const t = this.gait; return t.shift_s + t.swing_s + t.back_s; }

  rock() {
    const t = this.gait, off = Math.abs(this.heading) + this.g.FURTHER_DEG;
    this.rounds = Math.max(1, Math.ceil((off - t.first + t.most) / (2 * t.most) - 1e-6));
    this.mostRounds = this.rounds + this.g.MORE_ROUNDS; this.grip = t.grip;
    this.apart = [this.setApart(Math.min(t.first, off / (2 * this.rounds)), this.g.STAND.out)];
    this.ways = [];  // for every round: 1 when the foot behind steps ahead, -1 when the one ahead steps back
    this.clock = this.waited = 0;  // seconds without the ones he waited, and how long he waits now
  }

  setApart(half, out) {  // mm from the middle that his feet have to go to turn him by `half` degrees on the way there
    const t = this.gait;
    return out * Math.tan(Math.min(this.g.ONE_MORE * t.most / t.grip, Math.max(0, half) / this.grip) * RAD);
  }

  begins(n) { return this.gait.first_s + n * (this.roundS + this.gait.twist_s); }

  get round() {  // the round he is in, and since when; below 0 in the first twist
    const n = Math.floor((this.clock - this.gait.first_s) / (this.roundS + this.gait.twist_s));
    const now = Math.min(this.rounds - 1, Math.max(0, n));
    return [now, this.clock - this.begins(now)];
  }

  finish() {
    const [n, since] = this.round;
    this.rounds = Math.min(this.rounds, n + 1 + (since > this.roundS ? 1 : 0)); this.ending = true;
    const way = Math.sign(this.heading) || 1;
    this.heading = way * Math.min(Math.abs(this.heading), Math.max(1, way * (this.turned || 0)));
  }

  step(senses, dt) {
    const t = this.gait;
    this.feel(senses);
    if (this.settling > 0 && !this.settled(dt)) return this.pose();
    this.time += dt;
    this.level(dt);
    if (this.waits(dt)) return this.pose();
    this.clock += dt;
    this.plan();
    this.done = this.clock >= this.begins(this.rounds) - t.twist_s + Math.max(t.last_s, t.rise_at + t.rise_s) - 1e-6;
    return this.pose();
  }

  // How far he leans ahead (+) or back, or is about to.
  get tips() { return this.pitch - this.gait.level_at + this.g.TIPS_S * this.dpitch; }

  waits(dt) {  // he lifts no foot while he rocks
    const t = this.gait, since = this.round[1], lifts = since < t.shift_s && t.shift_s <= since + dt;
    this.waited = lifts && Math.abs(this.tips) > t.calm && this.waited < this.g.WAIT_S ? this.waited + dt : 0;
    return this.waited > 0;
  }

  plan() {
    const t = this.gait, n = this.apart.length, { TRUST_DEG, ONE_MORE, STAND } = this.g, steps = this.ways.length;
    if (steps < Math.min(n, this.rounds) && this.clock >= this.begins(steps)) {
      this.ways.push(Math.abs(this.tips) > t.choose ? (this.tips > 0 ? 1 : -1) : steps ? -this.ways[steps - 1] : -1);
    }
    if (n > this.rounds || this.clock < this.begins(n - 1) + t.shift_s - this.g.FRAME_S) return;
    const got = (this.heading < 0 ? -1 : 1) * (this.turned || 0);
    if (got < -this.g.WRONG_DEG) this.finish();
    const angle = (a, i) => (i ? 2 : 1) * Math.atan(a / (i ? t.out : STAND.out)) / RAD;
    const should = this.apart.reduce((sum, a, i) => sum + angle(a, i), 0);
    this.grip = Math.min(1, Math.max(0.35, (t.grip * TRUST_DEG + Math.max(0, got)) / (TRUST_DEG + should)));
    const left = Math.abs(this.heading) + this.g.FURTHER_DEG - got;
    if (n === this.rounds && this.rounds < this.mostRounds && !this.ending && left > ONE_MORE * t.most) this.rounds++;
    this.apart.push(this.setApart(left / (2 * (this.rounds - n) + 1), t.out));
  }

  // [ahead, out, up, carrying] of the foot on the side he turns to and of the other, his weight, the stance, the twist
  feet() {
    const t = this.gait, wide = this.g.STAND.out, [n, now] = this.round;
    if (now < 0) {
      const way = smooth(this.clock / t.first_s), a = way * this.apart[0];
      return [[a, wide, 0, 0], [-a, wide, 0, 0], 0, way, way];
    }
    const last = n === this.rounds - 1, a = this.apart[n], b = this.apart[n + 1] ?? a, ahead = this.ways[n] || 1;
    const down = t.shift_s + t.swing_s, air = Math.min(1, Math.max(0, 1 + (now - down) / t.swing_s));
    const up = Math.sin(Math.PI * air), went = smooth(air), was = n ? t.out : wide, will = last ? wide : t.out;
    const over = smooth((now - t.over_at) / t.over_s), home = smooth((now - down - t.home_at) / t.home_s);
    const body = ahead * (a * t.follow * over * (1 - home) + (a + b) * home), side = -ahead * over * (1 - home);
    const stands = [ahead * a - body, was + home * (will - was), 0, up];
    const steps = [ahead * (2 * (a + b) * went - a) - body, was + went * (will - was), up, 0];
    const [first, other] = ahead > 0 ? [stands, steps] : [steps, stands], since = now - this.roundS;
    if (since < 0) return [first, other, side, 1, 0];
    const way = smooth(since / (last ? t.last_s : t.twist_s)), turned = way * (last ? b : 2 * b);
    first[0] += turned; other[0] -= turned;
    return [first, other, side, last ? 1 - smooth((since - t.rise_at) / t.rise_s) : 1, way];
  }

  pose() {
    const t = this.gait, { STAND, STAND_ARMS } = this.g, [first, other, over, k, way] = this.feet();
    const begins = this.heading > 0 ? 1 : -1, between = (x) => (1 - k) * STAND[x] + k * t[x];
    const rises = this.clock - this.begins(this.rounds) + t.twist_s - t.rise_at;  // he balances until he stands
    const holds = rises < 0 ? k : smooth((t.rise_s - rises) / this.g.HOLDS_S);
    const fix = holds * clip(t.pitch_p * (this.pitch - t.upright) + t.pitch_d * this.dpitch, 12);
    const sway = -this.offSide - clip(t.roll_p * this.roll + t.roll_d * this.droll, 15);
    const body = k * sway - begins * over * t.sway * t.out;  // + = to the left
    const edge = t.edge * Math.sin(Math.PI * way), pose = { ...STAND_ARMS };
    for (const [side, name] of [[1, "left"], [-1, "right"]]) {
      const [at, out, up, press] = side === begins ? first : other;
      const height = between("height") + t.push * press - t.lift * up;
      const j = this.leg(side, between("ahead") + at, out - side * body, height);
      pose[`${name}_hip_roll`] = j.hip_roll - side * t.hip_out * press;
      pose[`${name}_hip_pitch`] = j.hip_pitch + fix - between("lean");
      pose[`${name}_knee`] = j.knee;
      pose[`${name}_ankle_pitch`] = j.ankle_pitch + clip(fix * t.ankle_share + k * this.offLevel, this.g.ANKLE_MAX);
      pose[`${name}_ankle_roll`] = j.ankle_roll + side * (t.ankle_out * press + edge);
    }
    const arm = t.arms * first[0] / 40;
    pose.left_shoulder_pitch += arm; pose.right_shoulder_pitch += arm;
    pose.left_shoulder_roll += k * t.arms_out; pose.right_shoulder_roll -= k * t.arms_out;
    return pose;
  }
}

function mix(a, b, share) {
  if (share <= 0) return a;
  const out = {};
  for (const k in a) out[k] = (1 - share) * a[k] + share * b[k];
  return out;
}

// ---- worlds -------------------------------------------------------------------------------------------------------

// A random one of the worlds the lab tries every move in (lab/worlds.py sample).
export function anyWorld(facts, random = Math.random) {
  const normal = () => Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(2 * Math.PI * random());
  const { fields, low, high, joint_error_deg: loose, slope_deg: slope } = facts.worlds, got = {};
  Object.entries(fields).forEach(([k, [typical, spread]], i) => { got[k] = Math.min(high[i], Math.max(low[i], typical + spread * normal())); });
  const offsets = facts.body.joints.map((name) => loose * normal() + (name.endsWith("ankle_pitch") ? got.lean : name.endsWith("ankle_roll") ? got.roll : 0));
  const crooked = [0, 0].map(() => facts.feel.CROOKED_DEG * normal()), zero = facts.feel.ZERO_DPS.map((most) => most * (2 * random() - 1));
  return { ...got, slope: [slope * normal(), slope * normal()], offsets, crooked, zero };
}

// ---- the body -----------------------------------------------------------------------------------------------------

export class Teddy {
  // moves: Map name -> row of moves.json. on(event, detail) hears what happens to him.
  constructor(mj, base, facts, moves, { on = () => {}, reflexes = true } = {}) {
    Object.assign(this, { mj, facts, moves, on, reflexes, body: facts.body });
    this.model = new mj.MjModel(base); this.data = new mj.MjData(this.model);
    const m = this.model, keep = (k) => Float64Array.from(m[k]);
    this.dt = m.opt.timestep;
    this.usual = Object.fromEntries(["geom_friction", "geom_solref", "geom_solimp", "pair_friction", "actuator_gainprm", "actuator_biasprm",
      "actuator_forcerange", "body_mass", "body_inertia", "body_ipos", "jnt_stiffness", "dof_frictionloss", "dof_solimp"].map((k) => [k, keep(k)]));
    this.g = Math.hypot(...m.opt.gravity);
    this.standing = facts.stand; this.offsets = new Array(16).fill(0);
    this.look = [0, 0];
    this.world(facts.worlds.typical);
    this.put("stand");
  }

  delete() { this.data.delete(); this.model.delete(); }

  // The world he lives in: friction, mass, strength, stiffness as shares of the model's; soft: how deep his soles sink into
  // the carpet when he stands, in millimetres, and so far his feet twist in it, too; damping: 1 = it only gives way, less = it swings back; ahead: how much further
  // in front his weight is, too; frame: how firm what bends beside his servos is; slope in degrees; gravity as a share of the
  // earth's; offsets: how far his joints really are from what he thinks, in degrees; crooked, zero: what is wrong with his
  // balance sensor (Feel).
  world(changes) {
    const v = this.v = { friction: 1, mass: 1, strength: 1, stiffness: 1, soft: 0, damping: 1, ahead: 0, frame: 1, slope: [0, 0], gravity: 1,
      crooked: [0, 0], zero: [0, 0, 0], ...this.v, ...changes };
    const m = this.model, u = this.usual, robot = this.body.balls[0].body, { springy, give, twist, board } = this.body.carpet;
    this.offsets = (v.offsets || new Array(16).fill(0)).map((x) => x * RAD);
    for (let i = 0; i < u.geom_friction.length; i += 3) m.geom_friction[i] = u.geom_friction[i] * v.friction;
    for (let i = 0; i < u.pair_friction.length; i += 5) for (const k of [i, i + 1]) m.pair_friction[k] = u.pair_friction[k] * v.friction;
    this.body.pads.forEach((foot, side) => foot.forEach((pad, i) => {
      for (const k of [5 * pad, 5 * pad + 1]) m.geom_solimp[k] = v.soft > board ? springy : u.geom_solimp[k];
      m.geom_solref[2 * pad] = v.soft > board ? give[side][i] * Math.sqrt(v.soft) / v.damping : u.geom_solref[2 * pad];
      m.geom_solref[2 * pad + 1] = v.soft > board ? v.damping : u.geom_solref[2 * pad + 1];
    }));
    for (const j of this.body.gives) m.jnt_stiffness[j] = u.jnt_stiffness[j] * v.frame;
    for (const j of this.body.twists) m.jnt_stiffness[j] = Math.min(u.jnt_stiffness[j], v.soft > board ? twist / v.soft : Infinity);
    const t = this.body.torso, weight = u.body_mass.slice(0, robot).reduce((a, b) => a + b);
    const front = u.body_ipos[3 * t + 1] - v.ahead / 1000 * weight / u.body_mass[t];  // he faces -y
    if (m.body_mass[1] !== u.body_mass[1] * v.mass || m.body_ipos[3 * t + 1] !== front) {
      m.body_ipos[3 * t + 1] = front;
      for (let i = 0; i < robot; i++) {
        m.body_mass[i] = u.body_mass[i] * v.mass;
        for (let k = 3 * i; k < 3 * i + 3; k++) m.body_inertia[k] = u.body_inertia[k] * v.mass;
      }
      const spare = new this.mj.MjData(m);
      this.mj.mj_setConst(m, spare);
      spare.delete();
    }
    const [x, y] = v.slope.map((d) => Math.sin(d * RAD)), g = this.g * v.gravity;
    m.opt.gravity.set([g * x, g * y, -g * Math.sqrt(1 - x * x - y * y)]);
    this.motors(!this.limp);
  }

  // Servos on or off. Off, the joints only rub: enough to stand in the stand, which the real Teddy does too.
  motors(on) {
    const m = this.model, u = this.usual, v = this.v, gain = m.actuator_gainprm, bias = m.actuator_biasprm;
    const wide = gain.length / m.nu;
    this.limp = !on;
    this.body.act.forEach((a, i) => {
      const at = a * wide, dof = this.body.dadr[i];
      gain[at] = on ? u.actuator_gainprm[at] * v.stiffness : 0;
      bias[at + 1] = on ? u.actuator_biasprm[at + 1] * v.stiffness : 0;
      bias[at + 2] = on ? u.actuator_biasprm[at + 2] * Math.sqrt(v.stiffness) : 0;
      for (const k of [2 * a, 2 * a + 1]) m.actuator_forcerange[k] = u.actuator_forcerange[k] * v.strength;
      m.dof_frictionloss[dof] = on ? u.dof_frictionloss[dof] : this.body.limp_friction;
      for (const k of [5 * dof, 5 * dof + 1]) m.dof_solimp[k] = on ? u.dof_solimp[k] : 0.9999;
    });
  }

  // Is at once as he was in the beginning: "stand", "on_back", "face_down", "kneeling" or "sitting". at: [x, y, heading in
  // degrees].
  put(how = "stand", at = [0, 0, 0]) {
    const d = this.data, q = this.body.starts[how], turn = at[2] * RAD / 2, [c, s] = [Math.cos(turn), Math.sin(turn)];
    const balls = this.body.balls.map((b) => [Array.from(d.qpos.subarray(b.q, b.q + 7)), Array.from(d.qvel.subarray(b.v, b.v + 6))]);
    this.mj.mj_resetData(this.model, d);
    d.qpos.set(q);
    const [w, x, y, z] = q.slice(3, 7);
    d.qpos.set([at[0], at[1], q[2], c * w - s * z, c * x - s * y, c * y + s * x, c * z + s * w]);
    this.body.qadr.forEach((k, i) => { d.qpos[k] += this.offsets[i]; });
    if (this.thrown) this.body.balls.forEach((b, i) => { d.qpos.set(balls[i][0], b.q); d.qvel.set(balls[i][1], b.v); });
    this.n = this.end = this.from = 0;
    this.told = null; this.goal = this.standing.map((x, i) => x * RAD + this.offsets[i]); this.begin = [...this.goal];
    this.queue = []; this.program = null; this.doing = null; this.state = "standing";
    this.idle = this.over = this.falling = this.stillFor = this.tries = 0; this.again = null; this.pulled = null; this.broken = false;
    this.motors(true);
    this.aim();
    this.mj.mj_forward(this.model, d);
  }

  // ---- what he feels ----------------------------------------------------------------------------------------------

  // As teddyd's senses say it, in the axes of the board: x down, y to his right, z backward.
  get senses() {
    const q = this.data.qpos, v = this.data.qvel, w = q[3], x = q[4], y = q[5], z = q[6];
    return { up: [-(1 - 2 * (x * x + y * y)), -2 * (x * z - w * y), 2 * (y * z + w * x)],
      gyro: [-v[5] / RAD, -v[3] / RAD, v[4] / RAD], heading: Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)) / RAD };
  }
  get tilt() { return Math.acos(clip(-this.senses.up[0], 1)) / RAD; }
  get overhead() {  // away from where gravity pulls, in his torso's frame
    const [w, x, y, z] = this.data.qpos.subarray(3, 7), [a, b, c] = unit(Array.from(this.model.opt.gravity, (g) => -g));
    return [(1 - 2 * (y * y + z * z)) * a + 2 * (x * y + w * z) * b + 2 * (x * z - w * y) * c,
      2 * (x * y - w * z) * a + (1 - 2 * (x * x + z * z)) * b + 2 * (y * z + w * x) * c,
      2 * (x * z + w * y) * a + 2 * (y * z - w * x) * b + (1 - 2 * (x * x + y * y)) * c];
  }
  get ahead() {  // where the lean will end up
    const { up: v, gyro } = this.senses, w = gyro.map((g) => g * RAD);
    if (v[0] >= 0) return this.tilt;
    const right = w[0] * v[2] - w[2] * v[0], back = w[1] * v[0] - w[0] * v[1];
    return Math.asin(Math.min(1, Math.hypot(v[1] + right / PENDULUM, v[2] + back / PENDULUM))) / RAD;
  }
  get place() { return [this.data.qpos[0], this.data.qpos[1]]; }
  get joints() { return this.body.qadr.map((k, i) => (this.data.qpos[k] - this.offsets[i]) / RAD); }
  get busy() { return this.state !== "standing" && this.state !== "resting"; }
  named(pose) { return Object.fromEntries(this.body.joints.map((j, i) => [j, pose[i]])); }
  get onHisFeet() {  // upright, or bent by nothing but his own pose, as in the middle of a bow
    if (this.tilt <= UPRIGHT) return this.posture === "standing";
    const [forward, left] = felt(this.senses), flat = ([a, b]) => Math.hypot(forward - a, left - b) <= UPRIGHT;
    return this.tilt <= GUARD_TILT && ["left", "right"].some((leg) => flat(lean(this.named(this.joints), leg)));
  }
  // "standing", "kneeling", "sitting" or "lying". On his knees his soles look backward, sitting they look forward.
  get posture() {
    const { upright_deg: upright, off_his_soles_deg: off } = this.facts.recovery;
    if (this.tilt > upright) return "lying";
    const [forward] = felt(this.senses), now = this.named(this.joints), soles = ["left", "right"].map((leg) => forward - lean(now, leg)[0]);
    return Math.min(...soles) > off ? "kneeling" : Math.max(...soles) < -off ? "sitting" : "standing";
  }

  // ---- what he is asked -------------------------------------------------------------------------------------------

  // The newest wish counts. From the floor he gets up first, but on his knees his hands are free; a move he falls out of is
  // tried once more.
  play(name, count = 1) {
    const row = this.moves.get(name), now = this.posture, wish = { name, count };
    const there = row.to === now && row.tags.includes("rest");  // push-ups end on the floor too, but he does them again
    this.again = this.wish = null;
    if (this.endsFirst) this.later(wish);
    else if (now === "kneeling" && !this.pulled && (there || this.handsOnly(row))) {
      this.start(wish, { queue: this.onHisKnees(row) });
      if (there) this.on("already", now);
    } else if (there && (!this.busy || this.state === "lying")) this.on("already", now);
    else if (this.pulled || !this.onHisFeet) this.upFirst(row.to === "up" ? null : wish);
    else this.start(wish);
  }

  // Broken off here he would tip over, so what comes next waits (Body.cancel in teddyd/body.py): in the twist of a quick turn,
  // and on his way down to the floor as soon as he leans, or is about to.
  get endsFirst() {
    if (this.state !== "moving") return false;
    return !!this.program?.twist || Math.max(this.tilt, this.ahead) > UPRIGHT && !!this.moves.get(this.doing?.name)?.tags.includes("rest");
  }
  later(wish) {
    this.wish = wish;
    if (!this.program?.twist) return this.on("later", this.doing);
    this.program.twist();
    this.queue = [];
  }

  upFirst(wish) {
    if (this.endsFirst) return this.later(wish);
    this.wish = wish;
    if (this.state === "standing" || this.state === "resting" || this.state === "moving") this.down();
  }

  // Now that he stands. A wish that needs more than its name brings what to do.
  grant(wish, again = false) {
    this.wish = null;
    if (wish.go) wish.go(); else this.start(wish, { again });
  }

  handsOnly(row) {
    if (row.parts) return row.parts.every((p) => this.handsOnly(this.moves.get(p.replace("*", ""))));
    return row.tags.includes("talk") || row.tags.includes("arms") && !row.tags.includes("legs");
  }

  // A gesture with his arms alone, his legs stay as they lie there. Asked to kneel once more he only takes his arms down.
  onHisKnees(row) {
    if (row.parts) return row.parts.flatMap((p) => this.onHisKnees(this.moves.get(p.replace("*", ""))));
    const here = this.joints, arms = (pose) => pose.map((v, i) => (ARM.test(this.body.joints[i]) ? v : here[i]));
    const start = arms(this.standing), keys = row.to ? [] : row.keys.map(([ms, curve, pose]) => [ms, curve, arms(pose)]);
    return [() => this.toStand(start), () => this.recorded(frames(keys, start))];
  }

  // queue: what to do when it is not a move from the list; tried once more if the wish says how. again: this is the second try.
  start(wish, { again = false, queue = null } = {}) {
    this.wish = null; this.again = again || (queue && !wish.go) ? null : wish;
    this.motors(true); this.broken = false; this.over = this.falling = this.idle = 0;
    this.begun = null;  // since when he is in the move itself
    this.doing = wish; this.state = "moving"; this.program = null; this.queue = queue || this.segments(wish.name, wish.count);
    if (this.onHisFeet && this.interrupted) this.queue.unshift(() => this.steadily());
    this.end = this.n;
    this.on("moves", wish);
  }

  segments(name, count) {
    const row = this.moves.get(name);
    if (row.parts) return row.parts.flatMap((p) => new Array(p[0] === "*" ? count : 1).fill(p.replace("*", "")).flatMap((n) => this.segments(n, 1)));
    if (row.gait) return [() => this.toStand(), () => this.steered(this.walk(row.gait, count))];
    const times = row.anywhere || row.raw || row.to ? 1 : count, guard = row.to ? { kneeling: DOWN_TILT, sitting: DOWN_TILT }[row.to] || 0 : GUARD_TILT;
    if (row.from) {  // a get-up: its frames as they are until his feet carry him, and he feels all the way
      let sense;
      return [() => ({ ...this.recorded(frames(row.keys.slice(0, row.from), this.joints, true), 0), stepped: (sense = this.feeling()).stepped }),
        () => ({ ...this.steered(this.balanced(row), undefined, sense), guard: 0 })];
    }
    if (row.balance) return new Array(times).fill([() => this.toStand(), () => this.steered(this.balanced(row))]).flat();
    let here = false;
    const first = () => (here = this.beginsHere(row)) || row.raw ? this.recorded([]) : this.toStand();
    const once = () => {
      this.begun = this.n;
      const own = frames(row.keys, here ? this.joints : this.standing, row.to === "up"), way = name === "stand" ? this.wayToStand() : [];
      return this.recorded(took(way) > took(own) ? way : own, guard);  // out of the squat his knees need longer
    };
    return new Array(times).fill([first, once]).flat();
  }

  // One count is a left and a right step (motion/gait.py MOVES).
  walk(name, count) {
    const { heading, seconds, ...asked } = this.facts.gaits[name], much = { ...asked, heading: heading * count, seconds: seconds && seconds * count };
    return new (asked.firm ? Firm : asked.twists ? Pivot : Walk)(this.facts.walk, much);
  }

  balanced(row) {
    const { from = 0 } = row;
    const start = from ? row.keys[from - 1][2] : this.standing, list = [[0, start], ...frames(row.keys.slice(from), start)];
    return new Balanced(this.facts.balance, list.map(([ms, pose]) => [ms, this.named(pose)]), row.balance);
  }

  // Whether a move may begin where his joints are: one that names them all, when his legs are in the stand or in its first
  // pose already. Out of the low squat of `rest` a punch would throw him over. A get-up begins on the floor, and `stand` is
  // the way into the stand.
  beginsHere(row) {
    if (!row.anywhere || row.to === "up") return !!row.anywhere;
    const now = this.joints, first = row.keys[0][2];
    return this.near(now, this.standing) || this.near(now, first) || row.keys.length === 1 && this.near(first, this.standing);
  }

  // His legs are in the same pose, wherever his arms are.
  near(a, b) { return a.every((v, i) => ARM.test(this.body.joints[i]) || Math.abs(v - b[i]) <= LEGS); }

  // On one leg or in the middle of a step: his two legs are not alike, and he has not come to rest like that.
  get interrupted() {
    const now = this.joints, names = this.body.joints;
    const other = names.map((j) => now[names.indexOf(j.replace(/left|right/, (side) => (side === "left" ? "right" : "left")))]
      * (j.endsWith("roll") ? -1 : 1));
    return !this.near(now, other) && !this.near(now, this.standing);
  }

  // From there into the stand: slower, and the ankles that carry him answer his lean on the way. [frames, which leg]
  steadyWay() {
    const { walk, steadily: { pace, lifted_mm: lifted } } = this.facts, way = this.wayToStand(this.standing, pace);
    const held = this.told ? this.told.map((v, i) => (v - this.offsets[i]) / RAD) : this.joints;
    const [left, right] = feet(walk, this.named(this.joints), this.senses.up);
    return [[[0, held], ...way], Math.abs(left - right) < lifted ? "both" : left < right ? "left" : "right"];
  }

  steadily() {
    const [way, legs] = this.steadyWay();
    return this.steered(new Balanced(this.facts.balance, way.map(([ms, pose]) => [ms, this.named(pose)]), legs));
  }

  // Into the pose every move begins in, unless he is in it but for what his weight bends (teddyd/movebook.py).
  wayToStand(stand = this.standing, [legs, arms] = this.facts.pace) {
    const now = this.joints;
    const ms = Math.max(...now.map((v, i) => Math.abs(v - stand[i]) * (ARM.test(this.body.joints[i]) ? arms : legs)));
    return ms > 100 ? eased(now, stand, round(ms), true) : [];
  }

  toStand(stand) { return this.recorded(this.wayToStand(stand)); }

  // guard: leaning further than this many degrees he gives it up as a fall. 0: he may lean as he likes.
  recorded(list, guard = GUARD_TILT) {
    let k = 0, ms = 0;
    const begun = this.n;
    return { guard, next: () => {
      if (k === list.length) return null;
      ms += list[k][0];
      return { end: Math.max(begun + round(ms / 1000 / this.dt), this.n + 1), pose: list[k++][1] };
    } };
  }

  // His balance sensor from now on (lab/feel.py). It says something about 102 times a second, and what it says is late by
  // half a sample, the filter, and half of the time in which 16 servos get their targets.
  feeling() {
    const { IMU_S, LATE_S } = this.facts.feel, late = round(LATE_S / this.dt), { acc, gyro } = this.body.sensors;
    const feel = new Feel(this.facts.feel, this.overhead, this.v), begun = this.n, coming = [];
    let taken = 0;
    return { stepped: () => {
      const at = this.n - begun, z = this.data.sensordata;
      if (at === round(taken * IMU_S / this.dt)) { taken++; coming.push([at, z.slice(acc, acc + 3), z.slice(gyro, gyro + 3)]); }
    }, now: () => {
      while (coming.length && coming[0][0] < this.n - begun - late) feel.read(...coming.shift().slice(1));
      return feel;
    } };
  }

  // Every frame of a walk or of a pose on one leg comes from what he feels by then (lab/physics.py steer).
  steered(walk, steer = () => {}, sense = this.feeling()) {
    const steps = round(this.facts.walk.FRAME_S / this.dt);
    walk.start(sense.now());
    const twist = walk instanceof Pivot && (() => walk.finish());
    return { guard: GUARD_TILT, stepped: sense.stepped, twist, next: () => {
      const feel = sense.now();
      if (walk.done) return null;
      steer(walk);
      const pose = walk.step(feel, steps * this.dt);
      return { end: this.n + steps, pose: whole(this.body.joints.map((j) => pose[j]), this.body.counts) };
    } };
  }

  // Walks to a point on the floor (metres): turns towards it, walks on, and turns once more when he has come off his way.
  goTo(x, y, again = false) {
    if (this.pulled) return;
    if (this.endsFirst || !this.onHisFeet) return this.upFirst({ name: "go", go: () => this.goTo(x, y) });
    const course = () => {
      const [px, py] = this.place, dx = x - px, dy = y - py, far = Math.hypot(dx, dy);
      const off = around(Math.atan2(dx, -dy) / RAD - this.senses.heading);
      return { off, there: far < 0.035 || (far < 0.12 && Math.abs(off) > 60) };
    };
    const steer = (walk) => {
      if (walk.ending) return;
      const { off, there } = course();
      if (there) return walk.finish();
      walk.steer({ heading: (walk.turned || 0) + off, forward: Math.abs(off) < (walk.want[0] ? 30 : 15) ? this.facts.gaits.walk_forward.forward : 0 });
    };
    let more = 8;
    const go = () => {
      const { off, there } = course();
      if (there || !more--) return null;
      this.queue.unshift(go);
      return this.steered(new Walk(this.facts.walk, { heading: off }), steer);
    };
    this.start({ name: "go", count: 1, go: () => this.goTo(x, y, true) }, { again, queue: [() => this.toStand(), go] });
  }

  // Steered from outside: wish() says { forward, side, turn } for now, or nothing to stop.
  drive(wish) {
    if (this.pulled) return;
    if (this.endsFirst || !this.onHisFeet) return this.upFirst({ name: "drive", go: () => this.drive(wish) });
    const { walk, gaits } = this.facts, { ahead } = gaits.walk_backward.gait;
    let back = 0;  // 1: his weight is as far back as `walk_backward` has it. Ahead it is too far in front for a step back
    const steer = (w) => {
      const to = wish(w);
      if (!to) return w.finish();
      back += clip((to.forward < 0) - back, 0.05);
      w.g.WALK = { ...walk.WALK, ahead: walk.WALK.ahead + back * (ahead - walk.WALK.ahead) };
      w.steer(to);
    };
    this.start({ name: "drive", count: 1 }, { queue: [() => this.toStand(), () => this.steered(new Walk(this.facts.walk, { turn: 0 }), steer)] });
  }

  // Led by a thumb: wish() says { way, size }, the direction to go in (degrees as `senses.heading`) and how quickly (0 to
  // 1), or nothing to stop. He walks there in a curve, and backwards to what is behind him.
  lead(wish) {
    const { walk_forward, walk_backward } = this.facts.gaits;
    let back = null;
    this.drive((walk) => {
      const w = wish();
      if (!w) return null;
      const off = around(w.way - this.senses.heading);
      back = Math.abs(off) > (back === null ? 100 : back ? 80 : 120);
      return { forward: w.size * (back ? walk_backward : walk_forward).forward, heading: (walk.turned || 0) + (back ? around(off + 180) : off) };
    });
  }

  // ---- what happens to him ----------------------------------------------------------------------------------------

  // Somebody pulls at a point of a body part (its own frame) towards a point in the world. null lets go.
  pull(part, point, to) {
    this.pulled = part === null ? null : { part, point, to };
    if (!this.pulled) this.data.xfrc_applied.fill(0);
  }

  push(part, at, force, seconds = 0.08) {
    this.shove = { part, at, force, until: this.n + round(seconds / this.dt) };
  }

  throwBall(at, speed) {
    const { model: m, data: d } = this, b = this.body.balls[this.thrown = ((this.thrown || 0) % this.body.balls.length) + 1, this.thrown - 1];
    m.geom_contype[b.geom] = m.geom_conaffinity[b.geom] = m.body_contype[b.body] = m.body_conaffinity[b.body] = 1;
    m.body_gravcomp[b.body] = 0;
    d.qpos.set([...at, 1, 0, 0, 0], b.q); d.qvel.set([...speed, 0, 0, 0], b.v);
    return b;
  }

  forces() {
    const { data: d, pulled, shove } = this, f = d.xfrc_applied;
    if (!pulled && !shove) return;
    f.fill(0);
    const add = (part, at, force) => {
      const k = 6 * part, r = at.map((a, i) => a - d.xipos[3 * part + i]);
      for (let i = 0; i < 3; i++) f[k + i] += force[i];
      f[k + 3] += r[1] * force[2] - r[2] * force[1]; f[k + 4] += r[2] * force[0] - r[0] * force[2]; f[k + 5] += r[0] * force[1] - r[1] * force[0];
    };
    if (pulled) {
      const { part, point, to } = pulled, k = 9 * part, R = d.xmat, at = [0, 1, 2].map((i) => d.xpos[3 * part + i]
        + R[k + 3 * i] * point[0] + R[k + 3 * i + 1] * point[1] + R[k + 3 * i + 2] * point[2]);
      const moved = pulled.last ? at.map((a, i) => (a - pulled.last[i]) / this.dt) : [0, 0, 0];
      let force = at.map((a, i) => 180 * (to[i] - a) - 6 * moved[i]);
      const size = Math.hypot(...force), most = 35;
      if (size > most) force = force.map((x) => x * most / size);
      pulled.last = at; pulled.at = at;
      add(part, at, force);
    }
    if (shove) {
      if (this.n >= shove.until) { this.shove = null; return; }
      add(shove.part, shove.at, shove.force);
    }
  }

  // ---- time -------------------------------------------------------------------------------------------------------

  step() {
    if (this.n >= this.end && !this.limp) this.nextFrame();
    const d = this.data;
    if (!this.limp) {
      const f = Math.min(1, (this.n + 1 - this.from) / Math.max(1, this.end - this.from)), { act } = this.body;
      for (let i = 0; i < 16; i++) d.ctrl[act[i]] = this.begin[i] + (this.goal[i] - this.begin[i]) * f;
    }
    this.turnHead();
    this.forces();
    this.mj.mj_step(this.model, d);
    this.program?.stepped?.();
    this.n++;
    if (this.reflexes === true && this.n % 3 === 0) this.watch();
  }

  nextFrame() {
    let got = null;
    while (this.state === "moving" || this.state === "rising") {
      if (!this.program) {
        const make = this.queue.shift();
        if (!make) { this.finished(); break; }
        this.program = make();
        if (!this.program) continue;  // nothing left to do there
      }
      got = this.program.next();
      if (got) break;
      this.program = null;
    }
    if (!got) return;
    const goal = got.pose.map((v, i) => v * RAD + this.offsets[i]), { qadr } = this.body, q = this.data.qpos;
    this.begin = goal.map((v, i) => (this.told && Math.abs(v - this.told[i]) < SAME ? v : q[qadr[i]]));
    this.goal = this.told = goal;
    this.from = this.n; this.end = got.end;
  }

  finished() {
    const was = this.doing, rising = this.state === "rising", { wish } = this;
    this.idle = 0;
    if (rising) { this.state = "checking"; return; }
    const lies = this.tilt > LYING;
    if (lies && this.reflexes === true && this.moves.get(was.name)?.to !== "lying") return this.fall();
    this.state = lies ? "lying" : "standing";
    this.doing = this.again = null;
    this.on("done", was);
    if (!wish) return;
    this.wish = null;  // it came while he went down
    if (wish.go) wish.go(); else this.play(wish.name, wish.count);
  }

  // Teddyd's reflexes, about 100 times a second.
  watch() {
    const tick = 3 * this.dt, tilt = this.tilt, v = this.data.qvel;
    if (!Number.isFinite(tilt)) { this.on("lost"); return this.put("stand"); }
    const still = !this.pulled && Math.hypot(v[0], v[1], v[2]) < 0.05 && Math.hypot(v[3], v[4], v[5]) < 0.25;
    this.stillFor = still ? this.stillFor + tick : 0;
    if (this.state === "moving") {
      const guard = this.program?.guard || Infinity;
      this.over = tilt > guard ? this.over + 1 : 0;
      this.falling = this.ahead > guard + AHEAD && tilt > 12 ? this.falling + 1 : 0;
      if (this.falling >= 3 || this.over >= HELD_OVER) this.fall();
    } else if (this.state === "standing" || this.state === "resting") {
      if (tilt > LYING) this.down();
      else if (tilt > UPRIGHT && this.stillFor > 1) this.down();
      else if (this.wish && this.onHisFeet && !this.pulled) this.grant(this.wish);
      else if (this.state === "standing" && (this.idle += tick) > REST_S && !this.holdsOn) {
        this.motors(false); this.told = null; this.state = "resting"; this.on("rests");
      }
    } else if (this.state === "lying") {
      if (this.wish) this.down();
      else if ((this.idle += tick) > REST_S && !this.limp) { this.motors(false); this.told = null; }
    } else if (this.state === "down") {
      if (this.stillFor > STILL_S && !this.pulled) this.rise();
    } else if (this.state === "checking" && (this.idle += tick) > 0.4) {
      if (tilt <= UPRIGHT && this.posture === "standing") this.up();
      else { this.tries++; this.down(); }
    }
  }

  fall() {
    this.motors(false); this.told = null;
    this.again = this.again || null;
    this.state = "down"; this.program = null; this.queue = []; this.tries = 0; this.stillFor = 0;
    this.on("falls", this.doing);
  }

  down() {  // he is on the floor, or leaning on something
    const meant = this.state === "lying" || this.moves.get(this.doing?.name)?.to === "lying" || this.tilt <= UPRIGHT;
    if (this.state !== "down" && this.state !== "checking") { this.tries = 0; if (!meant) this.on("falls", this.doing); }
    this.motors(false); this.told = null;
    this.state = "down"; this.program = null; this.queue = []; this.stillFor = 0;
  }

  rise() {
    const { up } = this.senses, tilt = this.tilt, now = this.posture, { side_lean: side, tries } = this.facts.recovery;
    if (tilt <= UPRIGHT && now === "standing") return this.up();
    if (this.tries >= tries) this.tries = 0;
    const flat = Math.abs(up[2]) >= side && Math.abs(up[2]) >= 0.5 * Math.abs(up[1]);
    const front = up[2] > 0 !== (!flat && this.tries % 2 === 1);
    const name = now === "kneeling" || now === "sitting" ? `get_up_${now}` : tilt <= LYING ? "stand" : front ? "get_up_front" : "get_up_back";
    this.motors(true); this.end = this.n;
    this.state = "rising"; this.program = null; this.queue = this.segments(name, 1);
    this.on("rises", { name, tries: this.tries });
  }

  up() {
    const wish = this.wish || this.again, again = wish === this.again;
    this.state = "standing"; this.idle = 0; this.tries = 0; this.doing = null;
    this.on("up", wish && { ...wish, again });
    if (wish) this.grant(wish, again);
  }

  // Everything stops where it is, and he lets go a moment later, unless he would tip over then.
  stop() {
    this.broken = this.state === "moving";
    this.begin = this.goal = this.told = this.body.qadr.map((k) => this.data.qpos[k]);
    this.state = "standing"; this.idle = 0; this.end = this.n;
    this.program = this.doing = this.again = this.wish = null; this.queue = [];
  }

  // Stopped in the middle of a step or on one leg he stays as he is with his motors on, until he is asked for something else
  // or somebody pulls at him (teddyd/server.py).
  get holdsOn() {
    return this.broken && this.idle < HOLDS_ON_S && !this.pulled && this.onHisFeet && !this.near(this.joints, this.standing);
  }

  // ---- his head ---------------------------------------------------------------------------------------------------

  aim() { this.head = [0, 0]; }

  // Turns his head to a point in the world, as far as it goes, or straight ahead when it is behind him.
  lookAt(point) {
    if (!point) { this.look = [0, 0]; return; }
    const d = this.data, k = 9 * this.body.torso, R = d.xmat, r = point.map((p, i) => p - d.xpos[3 * this.body.torso + i] - (i === 2 ? 0.07 : 0));
    const [x, y, z] = [0, 1, 2].map((c) => R[k + c] * r[0] + R[k + 3 + c] * r[1] + R[k + 6 + c] * r[2]);
    const pan = Math.atan2(x, -y);
    this.look = Math.abs(pan) > 1.9 ? [0, 0] : [clip(pan, 35 * RAD), Math.max(-25 * RAD, Math.min(40 * RAD, -Math.atan2(z, Math.hypot(x, y))))];
  }

  turnHead() {
    const most = 2.6 * this.dt, d = this.data;
    this.body.head.forEach((a, i) => { this.head[i] += clip(this.look[i] - this.head[i], most); d.ctrl[a] = this.head[i]; });
  }
}
