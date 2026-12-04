"""Analysis: rank evidence-backed root-cause hypotheses."""
from __future__ import annotations
from collections import defaultdict
from typing import Any
from .contracts import SCHEMA_VERSION, SEVERITY_WEIGHT, require as _require
def analyze(observation: dict[str, Any]) -> dict[str, Any]:
    """Rank evidence-backed hypotheses; confidence is a heuristic, not probability."""
    _require(isinstance(observation, dict) and observation.get("schema_version") == SCHEMA_VERSION,
             "unsupported observation; call perceive first")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for signal in observation["signals"]:
        grouped[signal["category"]].append(signal)

    hypotheses = []
    for category, signals in grouped.items():
        source_evidence: dict[str, set[str]] = defaultdict(set)
        for item in signals:
            source_evidence[item["source"]].update(item["evidence"])
        sources = sorted(source for source, refs in source_evidence.items() if refs)
        unverified_sources = sorted(source for source, refs in source_evidence.items() if not refs)
        severity = max(SEVERITY_WEIGHT[item["severity"]] for item in signals)
        evidence_refs = sorted({ref for item in signals for ref in item["evidence"]})
        # A source is independent only when it contributes at least one artifact
        # not also attributed to another source in this hypothesis. Merely attaching
        # the same log/screenshot to several labels must not inflate confidence.
        evidence_owners: dict[str, set[str]] = defaultdict(set)
        for source, refs in source_evidence.items():
            for ref in refs:
                evidence_owners[ref].add(source)
        independent_sources = {
            source for source, refs in source_evidence.items()
            if any(evidence_owners[ref] == {source} for ref in refs)
        }
        source_factor = min(1.0, 0.45 + 0.2 * max(0, len(independent_sources) - 1))
        evidence_factor = min(1.0, 0.55 + 0.15 * bool(evidence_refs))
        confidence = round(min(0.95, severity * source_factor * evidence_factor), 2)
        hypotheses.append({
            "category": category, "confidence": confidence,
            "evidence_sources": sources,
            "independent_evidence_sources": sorted(independent_sources),
            "unverified_sources": unverified_sources,
            "signals": [item["detail"] for item in signals],
            "evidence": evidence_refs,
        })
    hypotheses.sort(key=lambda item: (-item["confidence"], item["category"]))

    evidence_gaps = [
        f"{category} 假设缺少直接关联的证据引用"
        for category, signals in grouped.items()
        if not any(signal["evidence"] for signal in signals)
    ]
    if not hypotheses:
        diagnosis = "insufficient_evidence"
    elif len(hypotheses) > 1 and hypotheses[0]["confidence"] - hypotheses[1]["confidence"] < 0.15:
        diagnosis = "multiple_competing_hypotheses"
    else:
        diagnosis = hypotheses[0]["category"]

    return {
        "schema_version": SCHEMA_VERSION,
        "diagnosis": diagnosis,
        "confidence_is_probability": False,
        "hypotheses": hypotheses,
        "evidence_gaps": evidence_gaps if hypotheses else
                          ["需要补充可追溯证据，不能仅凭错误描述确定根因"],
    }
