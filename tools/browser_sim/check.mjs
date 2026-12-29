// Plays every move of a built page in node, in the typical world and without a page: node check.mjs FOLDER > results.json
import fs from "node:fs";
import { pathToFileURL } from "node:url";

const folder = process.argv[2], only = process.argv.slice(3);
const read = (name) => JSON.parse(fs.readFileSync(`${folder}/${name}`, "utf8"));
const load = (await import(pathToFileURL(`${folder}/mujoco.js`))).default;
const { Teddy } = await import(pathToFileURL(`${folder}/teddy.js`));
const mj = await load(), files = new mj.MjVFS();
files.addBuffer("teddy.mjb", new Uint8Array(Buffer.from(read("body.json").mjb, "base64")));
const model = mj.MjModel.from_binary_path("teddy.mjb", files), facts = read("facts.json");
const rows = [...read("moves.json"), ...read("originals.json").map((r) => ({ ...r, raw: 1, name: `original/${r.name}` }))];
const moves = new Map(rows.map((r) => [r.name, r])), out = {};
const teddy = new Teddy(mj, model, facts, moves, { reflexes: false });
for (const { name, begins } of rows) {
  if (only.length && !only.includes(name)) continue;
  teddy.put(begins || "stand");
  if (begins) teddy.start({ name, count: 1 }); else teddy.play(name, moves.get(name).gait ? 2 : 1);
  let tilt = 0;
  const [x, y] = teddy.place, heading = teddy.senses.heading, t = performance.now();
  while (teddy.state === "moving" && teddy.n < 30000) { teddy.step(); tilt = Math.max(tilt, teddy.tilt); }
  for (let i = 0; i < 250; i++) { teddy.step(); tilt = Math.max(tilt, teddy.tilt); }
  out[name] = { seconds: teddy.n * teddy.dt, tilt, end: teddy.tilt, forward: -(teddy.place[1] - y), left: teddy.place[0] - x,
    turn: teddy.senses.heading - heading, joints: teddy.joints, us: (performance.now() - t) / teddy.n * 1000 };
}
console.log(JSON.stringify(out));
