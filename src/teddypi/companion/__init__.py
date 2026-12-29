"""Teddy's always-on companion engine: passive senses (mic, head camera, body sensors) 24/7, attention that decides
when he is being talked to or handled, and reflexes (stop, orienting) that live in the engine instead of keyword
overrides. docs/COMPANION.md has the design."""

from teddypi.companion.attention import STOP_WORDS, Social, Verdict, judge
from teddypi.companion.engine import CompanionEngine
from teddypi.companion.hearing import Hearing
from teddypi.companion.sight import MotionDetector, Percept

__all__ = ["CompanionEngine", "Hearing", "MotionDetector", "Percept", "STOP_WORDS", "Social",
           "Verdict", "judge"]
