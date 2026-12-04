#!/usr/bin/env python3
"""Reproducible local benchmark for the deterministic decision pipeline.

Measures Python latency and input-size proxies only, not host-model calls or actual
model tokens. Those require usage metadata from the host runtime.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intelligent_decision import evaluate


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction))))
    return ordered[index]


def make_snapshot(signal_count: int, detail_chars: int) -> dict:
    evidence = [f"evidence/item-{index}.log" for index in range(signal_count)]
    signals = [
        {
            "category": "network",
            "severity": "medium",
            "source": f"source-{index}",
            "detail": ("diagnostic " * ((detail_chars + 10) // 11))[:detail_chars],
            "evidence": [evidence[index]],
        }
        for index in range(signal_count)
    ]
    return {
        "run_id": "benchmark-run",
        "case_id": "BENCH-001",
        "step": 1,
        "attempt": 1,
        "lifecycle_state": "OBSERVATION_RECORDED",
        "event_status": "FAIL",
        "signals": signals,
        "evidence": evidence,
        "operation_effect": "not_applied",
        "retry_count": 0,
        "authorization_valid": True,
        "dependencies_ready": True,
        "original_case_unchanged": True,
    }


def run(iterations: int, signal_count: int, detail_chars: int) -> dict:
    snapshot = make_snapshot(signal_count, detail_chars)
    serialized = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    samples_ms = []
    for _ in range(iterations):
        started = time.perf_counter()
        evaluate(snapshot)
        samples_ms.append((time.perf_counter() - started) * 1000)
    return {
        "iterations": iterations,
        "signal_count": signal_count,
        "detail_chars_per_signal": detail_chars,
        "input_chars": len(serialized),
        "input_bytes_utf8": len(serialized.encode("utf-8")),
        "input_tokens_estimate": (len(serialized) + 3) // 4,
        "token_estimate_note": "rough chars/4 proxy; not actual tokenizer or host-model usage",
        "pipeline_stage_calls_per_iteration": {"perceive": 1, "analyze": 1, "decide": 1},
        "latency_ms": {
            "p50": round(statistics.median(samples_ms), 3),
            "p95": round(percentile(samples_ms, 0.95), 3),
            "mean": round(statistics.mean(samples_ms), 3),
            "min": round(min(samples_ms), 3),
            "max": round(max(samples_ms), 3),
        },
        "model_calls": None,
        "actual_model_tokens": None,
        "model_usage_note": "not observable from this Python-only benchmark; inject host runtime usage metadata",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=500)
    parser.add_argument("--signals", type=int, default=8)
    parser.add_argument("--detail-chars", type=int, default=160)
    args = parser.parse_args()
    if args.iterations < 1 or args.signals < 1 or args.detail_chars < 1:
        parser.error("iterations, signals and detail-chars must be positive")
    print(json.dumps(run(args.iterations, args.signals, args.detail_chars),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
