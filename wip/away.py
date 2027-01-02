"""Somebody has switched him off three days ago and on again ten minutes ago, with a newer version of him. For trials."""
import time

from teddypi.core.files import keep
from teddypi.core.paths import user_dir
from teddypi.mind import since
from teddypi.mind.memory import memory


def days_off() -> None:
    m, now = memory(), time.time()
    off = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) - 3 * 86400 + 18.25 * 3600
    for ago, kind, text in ((400, "heard", "Turn around, Teddy."), (380, "moved", "quick left: done (3.1 s, turned 178 degrees)"),
                            (300, "heard", "Well done. I switch you off now, Teddy."), (297, "said", "Goodnight. I will be here.")):
        m.event(kind, text, t=off - ago)
    m.event("felt", f"I lost my power at 6:15 PM on {time.strftime('%A', time.localtime(off))}, most likely because somebody switched "
            "me off, and I have just woken up again.", t=now - 600)
    since.look(m, now - 300)
    (path := user_dir() / "pulse.csv").parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(time.strftime("%Y-%m-%dT%H:%M:%S%z,12.4\n", time.localtime(t)) for t in (off - 60, off, now - 540)))
    since.UPTIME = path.with_name("uptime")
    since.UPTIME.write_text("600 2400")


def has_built() -> None:
    """Yesterday his workshop has built something into him, and no update has come."""
    keep(user_dir() / "workshop" / "whistle.json", {
        "name": "whistle", "wish": "learn to whistle", "title": "my whistle", "says": "I can whistle a short tune now.", "state": "kept",
        "t": (at := time.time() - 20 * 3600), "live": [["a", "b"]], "live_at": at + 900})
