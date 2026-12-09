#!/usr/bin/env python3
"""Repeatable workload matrix for the deterministic decision pipeline.

Measures Python-only latency and serialized-input proxies. It cannot observe
host-model calls or actual model tokens; those require host-runtime usage data.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intelligent_decision import evaluate


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def make_snapshot(signal_count: int, detail_chars: int, clean_pass: bool = False) -> dict:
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
        "event_status": "PASS" if clean_pass else "FAIL",
        "signals": signals,
        "evidence": evidence,
        "operation_effect": "not_applicable" if clean_pass else "not_applied",
        "retry_count": 0,
        "authorization_valid": True,
        "dependencies_ready": True,
        "original_case_unchanged": True,
    }


def run_case(iterations: int, warmup: int, signal_count: int, detail_chars: int, clean_pass: bool = False) -> dict:
    snapshot = make_snapshot(signal_count, detail_chars, clean_pass)
    serialized = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    for _ in range(warmup):
        evaluate(snapshot)
    samples_ms = []
    for _ in range(iterations):
        started = time.perf_counter()
        evaluate(snapshot)
        samples_ms.append((time.perf_counter() - started) * 1000)
    return {
        "iterations": iterations,
        "warmup_iterations": warmup,
        "scenario": "clean_pass_fast_path" if clean_pass else "diagnostic_failure",
        "signal_count": signal_count,
        "detail_chars_per_signal": detail_chars,
        "input_chars": len(serialized),
        "input_bytes_utf8": len(serialized.encode("utf-8")),
        "input_tokens_estimate": (len(serialized) + 3) // 4,
        "token_estimate_note": "rough chars/4 proxy; not actual tokenizer or host-model usage",
        "pipeline_stage_calls_per_iteration": {"perceive": 1, "analyze": 0 if clean_pass else 1, "decide": 1},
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
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--signal-sizes", default="1,8,32,128",
                        help="comma-separated workload sizes, e.g. 1,8,32,128")
    parser.add_argument("--detail-chars", type=int, default=160)
    parser.add_argument("--output", type=Path,
                        help="optional path to persist the complete JSON result")
    args = parser.parse_args()
    try:
        sizes = [int(value.strip()) for value in args.signal_sizes.split(",")]
    except ValueError:
        parser.error("signal-sizes must be comma-separated positive integers")
    if (args.iterations < 1 or args.warmup < 0 or args.detail_chars < 1
            or not sizes or any(size < 1 for size in sizes)):
        parser.error("iterations/detail-chars/signal sizes must be positive; warmup cannot be negative")

    result = {
        "schema_version": 1,
        "benchmark": "deterministic_decision_pipeline",
        "runtime": {
            "python": sys.version.split()[0],
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "workload_count": len(sizes) + 1,
        "workloads": [
            run_case(args.iterations, args.warmup, 0, args.detail_chars, clean_pass=True),
            *[run_case(args.iterations, args.warmup, size, args.detail_chars)
              for size in sizes],
        ],
        "limitations": [
            "Python pipeline latency excludes browser, network, and model inference",
            "chars/4 is only a rough input-size proxy, not actual tokenization",
            "actual model calls/tokens require host-runtime usage metadata",
            "compare only like-for-like runner, Python, and workload configurations",
            "CI timing is informational; hosted-runner variance prevents a hard latency gate",
        ],
    }
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
