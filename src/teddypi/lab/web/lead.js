// Somebody leads Teddy through the room with a thumb, and sees through his eyes meanwhile. Where the stick is goes to him ten
// times a second for as long as they push it (lab/lead.py). When he hears nothing any more he stops by himself.
import { $, watch } from "./viewer.js";

const EVERY_MS = 100, WAIT_MS = 1000;  // to the next word, and before the line is tried again
const REACH = 0.6;  // so far does the knob go, as a part of the way to the rim
const KEYS = { ArrowUp: [1, 0], ArrowDown: [-1, 0], ArrowLeft: [0, 1], ArrowRight: [0, -1] }, EASY = 0.6;  // all the way with Shift
const ACROSS_DEG = 66, DOWN_DEG = 50, LEAST_PX = 12;  // his picture in its middle; what is pulled less far was no pull
const HINT = "Push the stick where he should go, all the way and he hurries. Let go and he stops. Pull his picture, and he turns his head.";
const BY_KEY = "The arrow keys lead him too, with Shift he hurries.";
const DOWN = "The line to Teddy is down, so he stops. Trying again.";

// onOpen and onClose: what else the page does meanwhile. Returns what tells the line under his picture what is new with him, and
// what keeps him from moving at all.
export function leading({ onOpen, onClose }) {
  const box = $("lead"), stick = $("stick"), knob = stick.firstElementChild, keys = new Set();
  const sees = $("sees"), [picture, not] = sees.children, img = picture.querySelector("img");
  let ws = null, stopEyes = null, at = [0, 0], told = true, why = "", news = "", held = "";
  const say = () => {
    $("leadSays").textContent = held || why || news || (matchMedia("(pointer:coarse)").matches ? HINT : `${HINT} ${BY_KEY}`);
  };

  const send = () => {  // a line that is behind gets no more words, only the one that ends it
    const pushed = at[0] || at[1];
    if (ws?.readyState !== 1 || !pushed && told || pushed && ws.bufferedAmount) return;
    ws.send(JSON.stringify({ ahead: at[0], left: at[1] }));
    told = !pushed;
  };
  function push(ahead, left) {
    const far = Math.max(1, Math.hypot(ahead, left)), r = stick.clientWidth / 2 * REACH, rests = !at[0] && !at[1];
    at = [ahead / far, left / far];
    knob.style.translate = `${-at[1] * r}px ${-at[0] * r}px`;
    if (rests && (ahead || left)) { why = ""; say(); }
    if (rests || !ahead && !left) send();
  }
  const letGo = () => { keys.clear(); stick.classList.remove("held"); push(0, 0); };

  const leads = (e) => {
    if (!stick.classList.contains("held")) return;
    const r = stick.getBoundingClientRect(), part = (x, from, size) => ((x - from) / size * 2 - 1) / REACH;
    push(-part(e.clientY, r.top, r.height), -part(e.clientX, r.left, r.width));
  };
  stick.addEventListener("pointerdown", (e) => { stick.setPointerCapture(e.pointerId); stick.classList.add("held"); leads(e); });
  stick.addEventListener("pointermove", leads);
  for (const gone of ["pointerup", "pointercancel", "lostpointercapture"]) stick.addEventListener(gone, letGo);
  const byKeys = (e) => {
    if (keys.size || !stick.classList.contains("held")) {
      const [ahead, left] = [0, 1].map((i) => [...keys].reduce((sum, key) => sum + KEYS[key][i], 0));
      const by = (e.shiftKey ? 1 : EASY) / (Math.hypot(ahead, left) || 1);
      push(ahead * by, left * by);
    }
  };
  box.addEventListener("keydown", (e) => {
    if (KEYS[e.key] && !e.altKey && !e.ctrlKey && !e.metaKey) { e.preventDefault(); keys.add(e.key); }
    if (keys.size) byKeys(e);
  });
  box.addEventListener("keyup", (e) => { if (keys.delete(e.key) || keys.size) byKeys(e); });
  addEventListener("blur", letGo);
  document.addEventListener("visibilitychange", () => document.hidden && letGo());

  // Where he goes when he walks straight ahead: as wide as he is, with how far that is.
  function draw({ lines, marks }) {
    picture.querySelector("path").setAttribute("d", lines.map((row) => `M${row.join(" ")}`).join(""));
    picture.querySelectorAll("span").forEach((old) => old.remove());
    for (const [x, y, says] of marks) {
      const mark = document.createElement("span");
      mark.textContent = says; mark.style.left = `${x / 6.4}%`; mark.style.top = `${y / 4.8}%`; picture.append(mark);
    }
  }

  // What somebody pulls to one side in his picture he then looks at there: his head turns the other way.
  let from = null, by = [0, 0];
  sees.addEventListener("pointerdown", (e) => { sees.setPointerCapture(e.pointerId); from = [e.clientX, e.clientY]; by = [0, 0]; sees.classList.add("held"); });
  sees.addEventListener("pointermove", (e) => {
    if (!from) return;
    by = [e.clientX - from[0], e.clientY - from[1]]; picture.style.translate = `${by[0]}px ${by[1]}px`;
  });
  sees.addEventListener("lostpointercapture", () => {
    from = null; sees.classList.remove("held"); picture.style.translate = "";
    if (Math.hypot(...by) > LEAST_PX && ws?.readyState === 1)
      ws.send(JSON.stringify({ look_left: by[0] / picture.clientWidth * ACROSS_DEG, look_up: by[1] / picture.clientHeight * DOWN_DEG }));
  });

  function open() {
    ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/lead`);
    ws.onopen = () => { if (why === DOWN) why = ""; say(); };
    ws.onmessage = (m) => {
      const news = JSON.parse(m.data);
      if (news.way) draw(news.way);
      if (news.why) { why = `"${news.why}"`; say(); }
    };
    ws.onclose = (e) => {
      if (!box.open || e.code === 1000) return;  // closed on purpose: he has no body here
      why = DOWN; say(); setTimeout(() => box.open && open(), WAIT_MS);
    };
  }
  let beat = null;
  $("steer").onclick = () => {
    box.showModal(); onOpen(); why = ""; say(); open();
    beat = setInterval(send, EVERY_MS);
    stopEyes = watch(img, "head", { every: 30, onState: (e) => { not.hidden = !e; if (e) img.removeAttribute("src"); } });
  };
  box.addEventListener("close", () => { letGo(); clearInterval(beat); stopEyes(); ws.close(1000); onClose(); });
  return (text, holds = "") => { if (held && !holds) why = ""; news = text; held = holds; say(); };
}
