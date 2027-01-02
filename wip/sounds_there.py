"""May his key make sounds, how long does one take, and what does it cost? On Teddy, without a sound:

    cd /tmp/whom5 && set -a && . /home/pi/teddypi/.env && set +a
    TEDDYPI_USER_DIR=/tmp/whom5/user PYTHONPATH=/tmp/whom5/src /home/pi/teddypi/.venv/bin/python sounds_there.py"""
import time

import numpy as np

from teddypi.abilities import AbilityError, sounds

post, cost = sounds.httpx2.post, []


def noted(*a, **k):
    r = post(*a, **k)
    cost.append((r.status_code, r.headers.get("character-cost"), len(r.content), r.text[:200] if r.is_error else ""))
    return r


sounds.httpx2.post = noted
for of, seconds in (("a door bell", 1), ("a lion roaring close by", 0), ("a mouse squeaking", 0), ("steady rain on a window", 600),
                    ("a lion roaring close by", 0)):
    t0 = time.monotonic()
    try:
        x = sounds.made(of, seconds)
    except AbilityError as e:
        print(of, "->", e, cost[-1:])
        break
    bits = np.array([np.sqrt((b ** 2).mean()) for b in np.array_split(x[:22 * 24000], max(1, min(len(x), 22 * 24000) // 6000))])
    print(f"{of!r}: {time.monotonic() - t0:.2f} s, lasts {len(x) / sounds.RATE:.1f} s, loudness in quarters of a second "
          f"{np.percentile(bits, (5, 50, 95)).round(3).tolist()}, peak {np.abs(x).max():.2f}, asked {cost[-1:]}")
    cost.clear()
