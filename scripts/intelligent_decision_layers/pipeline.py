"""Pipeline orchestration: perception -> analysis -> decision."""
from __future__ import annotations

from typing import Any

from .analysis import analyze
from .perception import perceive
from .policy import _decide_canonical


def evaluate(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Run each deterministic stage once on the same in-memory observation."""
    observation = perceive(snapshot)
    analysis = analyze(observation)
    # These values are produced immediately above and have not crossed a caller
    # boundary, so repeating full normalization/analysis adds cost but no safety.
    decision = _decide_canonical(observation, analysis)
    return {"observation": observation, "analysis": analysis, "decision": decision}
