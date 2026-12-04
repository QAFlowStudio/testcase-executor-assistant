"""Pipeline orchestration: perception -> analysis -> decision."""
from __future__ import annotations
from typing import Any
from .analysis import analyze
from .perception import perceive
from .policy import decide
def evaluate(snapshot: dict[str, Any]) -> dict[str, Any]:
    """End-to-end pure pipeline: perception -> analysis -> decision."""
    observation = perceive(snapshot)
    analysis = analyze(observation)
    decision = decide(observation, analysis)
    return {"observation": observation, "analysis": analysis, "decision": decision}
