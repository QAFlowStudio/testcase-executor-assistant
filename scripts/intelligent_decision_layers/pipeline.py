"""Pipeline orchestration: perception -> analysis -> decision."""
from __future__ import annotations

from typing import Any

from .analysis import analyze
from .perception import perceive
from .policy import _decide_canonical


def evaluate(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Validate perception, then skip root-cause analysis only for clean PASS."""
    observation = perceive(snapshot)
    # A clean, recorded PASS has no root-cause question to answer. Keep
    # perception and safety checks, but skip unnecessary hypothesis ranking.
    # Any diagnostic signal falls through to full analysis before policy.
    if (
        observation["event_status"] == "PASS"
        and observation["lifecycle_state"] == "OBSERVATION_RECORDED"
        and not observation["signals"]
        and observation["authorization_valid"]
        and observation["dependencies_ready"]
        and observation["original_case_unchanged"]
        and observation["operation_effect"] != "unknown"
    ):
        analysis = {
            "schema_version": observation["schema_version"],
            "diagnosis": "not_required_for_clean_pass",
            "confidence_is_probability": False,
            "hypotheses": [],
            "evidence_gaps": [],
            "skipped": True,
            "skip_reason": "validated PASS with no diagnostic signals",
        }
    else:
        analysis = analyze(observation)
    # Perception validation is retained; only root-cause analysis is bypassed
    # on the narrow, unambiguous clean-PASS path.
    decision = _decide_canonical(observation, analysis)
    return {"observation": observation, "analysis": analysis, "decision": decision}
