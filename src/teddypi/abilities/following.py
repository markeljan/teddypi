"""Following: he walks after somebody through the room. How: motion/following.py."""

from threading import Event, Lock

from teddypi.abilities import AbilityError, ability, stopped
from teddypi.core.client import BodyClient, BodyError

_at_it, _again = Lock(), Event()


@ability
def follow_human() -> str:
    """Walk after the person who asks, wherever they go in the room: up to them, and on as soon as they go on. For "follow
    me", "come with me", "walk with me", "come along", "let's go for a walk". A metre takes him 20 seconds, so ask them to go
    slowly and to wait for him. It goes on until they say stop or stand still with him for a minute. When they only want him
    to come to them, "come here", that is `walk_to_human`.
    """
    if not _at_it.acquire(blocking=False):
        _again.set()  # perhaps he stands there and has not seen that they have gone on
        return "I am following you already."
    try:
        went = BodyClient().follow(stopped, _called_again)
    except BodyError as e:
        raise AbilityError(str(e)) from e
    finally:
        _at_it.release()
    far = f"I have followed you for {went['walked_cm'] / 100:.1f} metres."
    if stopped():
        return far
    if went["there"]:
        return f"{far} You have stood still for a minute, so I stay here now."
    if went["walked_cm"] < 10:
        raise AbilityError(went["why"])
    return f"{far} Then I had to stop: {went['why']}."


def _called_again() -> bool:
    asked = _again.is_set()
    _again.clear()
    return asked
