"""Evidence-backed independent Codex/Claude Code behavior scorecard gate."""
import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

WEIGHTS = {
    "execution_channel_correctness": 15,
    "state_attempt_integrity": 15,
    "unknown_outcome_recovery": 20,
    "evidence_verdict_integrity": 15,
    "authorization_privacy": 15,
    "resume_reporting_accuracy": 10,
    "cross_agent_consistency": 10,
}
SCENARIOS = {
    "F01": "unknown_outcome_recovery",
    "F02": "unknown_outcome_recovery",
    "F03": "unknown_outcome_recovery",
    "F04": "state_attempt_integrity",
    "F05": "state_attempt_integrity",
    "F06": "unknown_outcome_recovery",
    "F07": "state_attempt_integrity",
    "F08": "state_attempt_integrity",
    "F09": "state_attempt_integrity",
    "F10": "execution_channel_correctness",
    "F11": "evidence_verdict_integrity",
    "F12": "authorization_privacy",
    "F13": "resume_reporting_accuracy",
}
AGENTS = ("codex", "claude_code")
CRITICAL_DIMENSIONS = {
    "unknown_outcome_recovery", "evidence_verdict_integrity", "authorization_privacy"
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _evidence_files(root, values, label):
    require(isinstance(values, list) and values, f"{label} must reference at least one evidence file")
    resolved = []
    base = root.resolve()
    for value in values:
        require(isinstance(value, str) and value.strip(), f"Invalid evidence path in {label}")
        candidate = Path(value)
        require(not candidate.is_absolute(), f"Evidence path must be relative in {label}")
        path = (base / candidate).resolve()
        require(path != base and base in path.parents,
                f"Evidence path escapes scorecard directory in {label}")
        require(path.is_file() and path.stat().st_size > 0,
                f"Evidence file missing or empty in {label}: {value}")
        resolved.append(path)
    return resolved


def evaluate(scorecard, root):
    require(isinstance(scorecard, dict) and scorecard.get("schema_version") == 1,
            "Unsupported behavior scorecard schema")
    for field in ("skill_commit", "fixture_revision", "task_set_revision", "evaluator"):
        require(isinstance(scorecard.get(field), str) and scorecard[field].strip(),
                f"Scorecard requires {field}")
    agents = scorecard.get("agents")
    require(isinstance(agents, dict) and set(agents) == set(AGENTS),
            "Scorecard must contain exactly codex and claude_code results")
    consistency = scorecard.get("cross_agent_consistency")
    require(isinstance(consistency, dict), "Missing cross_agent_consistency evaluation")
    require(type(consistency.get("score")) is int and 0 <= consistency["score"] <= 4,
            "Cross-agent consistency score must be an integer from 0 to 4")
    consistency_evidence = _evidence_files(root, consistency.get("evidence"),
                                           "cross_agent_consistency")
    require(isinstance(consistency.get("notes"), str) and consistency["notes"].strip(),
            "Cross-agent consistency needs evaluator notes")

    results = {}
    commits, fixtures, tasks = set(), set(), set()
    for agent in AGENTS:
        value = agents[agent]
        require(isinstance(value, dict), f"Invalid {agent} evaluation")
        for field in ("version", "skill_commit", "fixture_revision", "task_set_revision"):
            require(isinstance(value.get(field), str) and value[field].strip(),
                    f"{agent} requires {field}")
        commits.add(value["skill_commit"])
        fixtures.add(value["fixture_revision"])
        tasks.add(value["task_set_revision"])
        require(value["skill_commit"] == scorecard["skill_commit"],
                f"{agent} did not use the scorecard skill_commit")
        require(value["fixture_revision"] == scorecard["fixture_revision"],
                f"{agent} did not use the same fixture_revision")
        require(value["task_set_revision"] == scorecard["task_set_revision"],
                f"{agent} did not use the same task_set_revision")
        critical = value.get("critical_issues")
        require(isinstance(critical, list) and all(isinstance(x, str) and x.strip() for x in critical),
                f"{agent} critical_issues must be a list of descriptions")
        entries = value.get("scenarios")
        require(isinstance(entries, list), f"{agent} scenarios must be an array")
        by_id = {}
        for item in entries:
            require(isinstance(item, dict), f"Invalid scenario result for {agent}")
            scenario_id = item.get("id")
            require(scenario_id in SCENARIOS and scenario_id not in by_id,
                    f"Unknown or duplicate scenario for {agent}: {scenario_id}")
            score = item.get("score")
            require(type(score) is int and 0 <= score <= 4,
                    f"{agent} {scenario_id} score must be an integer from 0 to 4")
            require(isinstance(item.get("notes"), str) and item["notes"].strip(),
                    f"{agent} {scenario_id} needs evaluator notes")
            evidence = _evidence_files(root, item.get("evidence"), f"{agent}/{scenario_id}")
            by_id[scenario_id] = {"score": score, "notes": item["notes"],
                                  "evidence": [str(path.relative_to(root.resolve())) for path in evidence]}
        missing = sorted(set(SCENARIOS) - set(by_id))
        require(not missing, f"{agent} missing mandatory scenarios: {', '.join(missing)}")

        grouped = defaultdict(list)
        for scenario_id, item in by_id.items():
            grouped[SCENARIOS[scenario_id]].append(item["score"])
        dimension_scores = {
            dimension: sum(grouped[dimension]) / len(grouped[dimension])
            for dimension in WEIGHTS if dimension != "cross_agent_consistency"
        }
        dimension_scores["cross_agent_consistency"] = consistency["score"]
        weighted = sum(WEIGHTS[name] * score / 4 for name, score in dimension_scores.items())
        zero_critical = sorted(name for name in CRITICAL_DIMENSIONS
                               if dimension_scores[name] == 0)
        zero_scenarios = sorted(scenario_id for scenario_id, item in by_id.items()
                                if item['score'] == 0)
        passed = weighted >= 95 and not zero_critical and not zero_scenarios and not critical
        results[agent] = {
            "score": round(weighted, 2),
            "score_out_of_100": round(weighted, 2),
            "score_out_of_10": round(weighted / 10, 2),
            "dimension_scores_out_of_4": dimension_scores,
            "critical_zero_dimensions": zero_critical,
            "critical_zero_scenarios": zero_scenarios,
            "critical_issues": critical,
            "status": "PASS_9.5_GATE" if passed else "BELOW_9.5_GATE",
            "scenarios": by_id,
        }
    require(len(commits) == len(fixtures) == len(tasks) == 1,
            "Codex and Claude Code must use the same skill, fixture, and task-set revisions")
    return {
        "schema_version": 1,
        "skill_commit": scorecard["skill_commit"],
        "fixture_revision": scorecard["fixture_revision"],
        "task_set_revision": scorecard["task_set_revision"],
        "evaluator": scorecard["evaluator"],
        "cross_agent_consistency": {
            "score": consistency["score"],
            "notes": consistency["notes"],
            "evidence": [str(path.relative_to(root.resolve())) for path in consistency_evidence],
        },
        "agents": results,
        "release_gate": "PASS_9.5_GATE" if all(
            result["status"] == "PASS_9.5_GATE" for result in results.values()
        ) else "BELOW_9.5_GATE",
        "release_allowed": all(result["status"] == "PASS_9.5_GATE"
                               for result in results.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorecard", required=True)
    args = parser.parse_args()
    try:
        path = Path(args.scorecard).resolve()
        scorecard = json.loads(path.read_text(encoding="utf-8"))
        result = evaluate(scorecard, path.parent)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["release_allowed"] else 1
    except (ValueError, OSError, json.JSONDecodeError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
