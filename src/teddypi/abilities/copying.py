"""Copying: he does with his arms what somebody in front of him does with theirs, like a mirror. How: motion/copying.py."""

from teddypi.abilities import AbilityError, ability, stopped
from teddypi.core.client import BodyClient, BodyError
from teddypi.motion.around import Ended
from teddypi.motion.copying import Nobody, mirror

GAME = 20  # poses


@ability
def copy_pose(game: bool = False) -> str:
    """Do with his arms what the person in front of him does with theirs, like a mirror: he looks up at them, takes their pose
    and holds it. For "copy me", "copy my pose", "do what I do", "can you do this?", "let's play mirror". game: false for one
    pose, which he has after about 7 seconds, so ask them to hold it until then; true to go on with each new pose they take,
    until somebody says stop or they take none for 12 seconds. Only the arms, no steps. They have to stand a big step or two
    away from him, or he does not see both arms.
    """
    body = BodyClient()
    try:
        try:
            done = mirror(body, GAME if game else 1, stopped)
        except Nobody:
            if not body.face()["found"]:  # they may stand beside him
                raise
            done = mirror(body, GAME if game else 1, stopped)
    except (BodyError, Ended) as e:
        raise AbilityError(str(e)) from e
    return f"I have taken {done} of your poses." if game else "That was your pose, as far as my arms go."
