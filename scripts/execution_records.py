#!/usr/bin/env python3
"""Assess UI/API execution plans and report observations; never executes tests."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import zipfile
from copy import copy
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from html_report import render_html
from record_contracts import (canonical_digest, plan_digest, evidence_metadata, verify_evidence, normalize_checks,
                              validate_checks, observation_fingerprint, read_review, closure, private_evidence)
from privacy_export import project_report, sanitize
from reliability import atomic_write_text
from execution_state import (transition as transition_execution_state, current_states,
                             reconcile_event_journal)

STATUSES = ("PASS", "FAIL", "BLOCK", "NOT RUN")
EXECUTION_METHODS = ("web_ui", "api", "hybrid")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return "" if value is None else str(value).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def check_sources(manifest):
    for key in ("source", "original_source"):
        source = manifest.get(key)
        if source:
            path = Path(source["path"])
            require(path.is_file() and digest(path) == source["sha256"],
                    f"Source changed or missing ({key}); prepare a new run")


def ensure_distinct_lifecycle_paths(ledger_path, manifest, *other_paths):
    """Protect immutable inputs, their lock files, and the event journal."""
    ledger = Path(ledger_path).resolve()
    ledger_paths = {ledger, ledger.with_name(ledger.name + ".lock")}
    protected = set()
    for value in other_paths:
        if value:
            path = Path(value).resolve()
            protected.update((path, path.with_name(path.name + ".lock")))
    for key in ("source", "original_source"):
        source = manifest.get(key)
        if source and source.get("path"):
            path = Path(source["path"]).resolve()
            protected.update((path, path.with_name(path.name + ".lock")))
    require(ledger_paths.isdisjoint(protected),
            "Lifecycle ledger and lock paths must be distinct from manifest, source, assessment, and event journal paths")


def manifest_fingerprint(manifest):
    value = {key: manifest[key] for key in ("run_id", "source", "base_url", "cases")}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def normalize_assessment(value, manifest):
    require(isinstance(value, dict) and value.get("schema_version") in (1, 2)
            and value.get("run_id") == manifest["run_id"], "Assessment schema/run_id mismatch")
    require(isinstance(value.get("items"), list), "Assessment items must be an array")
    expected = {(c["id"], s["number"]) for c in manifest["cases"] for s in c["steps"]}
    seen, items = set(), []
    for item in value["items"]:
        require(isinstance(item, dict), "Invalid assessment item")
        cid, steps = item.get("case_id"), item.get("steps")
        require(isinstance(cid, str) and isinstance(steps, list) and steps,
                "Assessment needs case_id and nonempty steps")
        for number in steps:
            require(type(number) is int and (cid, number) in expected, "Unknown assessment case/step")
            require((cid, number) not in seen, "Duplicate assessment case/step")
            seen.add((cid, number))
        decision, route = item.get("decision"), item.get("route")
        routes = {"execute": EXECUTION_METHODS, "blocked": (*EXECUTION_METHODS, "undetermined"),
                  "refer": ("engineering", "manual", "product")}
        require(decision in routes and route in routes[decision], "Invalid assessment decision/route")
        for key in ("reason", "basis", *(('recommended_owner', 'next_action') if decision != "execute" else ())):
            require(isinstance(item.get(key), str) and item[key].strip(), f"Assessment needs {key}")
        # Whitelist only the public plan fields; private task state is not copied to reports.
        normalized = {key: item[key] for key in ("case_id", "steps", "decision", "route", "reason", "basis",
                                                "recommended_owner", "next_action") if key in item}
        if decision == 'execute' and (value.get('schema_version') == 2 or manifest.get('record_protocol', 1) >= 2):
            normalized['checks'] = normalize_checks(item, next(c for c in manifest['cases'] if c['id'] == cid))
        items.append(normalized)
    require(seen == expected, "Assessment must cover every selected step exactly once")
    decisions = {i["decision"] for i in items}
    overall = ("execute" if decisions == {"execute"} else "partial" if "execute" in decisions else
               "not_recommended" if "refer" in decisions else "blocked")
    plan = {"schema_version": 2 if manifest.get('record_protocol', 1) >= 2 or value['schema_version'] == 2 else 1, "run_id": manifest["run_id"],
            "manifest_fingerprint": manifest_fingerprint(manifest),
            "overall": overall, "items": items}
    if plan['schema_version'] == 2:
        plan.update(revision=value.get('revision', 1), parent_digest=value.get('parent_digest'),
                    change_reason=value.get('change_reason', 'Initial Agent assessment'))
        require(type(plan['revision']) is int and plan['revision'] > 0 and isinstance(plan['change_reason'], str)
                and plan['change_reason'].strip(), 'Plan revision needs number and change reason')
        plan['history'] = value.get('history', [])
        plan['plan_digest'] = plan_digest(plan)
    return plan


def assessment_markdown(plan):
    lines = [f"# 执行适配分析：{plan['run_id']}", "", f"整体结论：`{plan['overall']}`。", "",
             "这是基于材料的执行路由判断，不代表用例已执行或业务已通过。", "",
             "| 用例/步骤 | 决定 | 层级/建议方式 | 理由与依据 | 建议负责人/下一步 |",
             "| --- | --- | --- | --- | --- |"]
    for item in plan["items"]:
        values = [f"{item['case_id']} / {', '.join(str(s) for s in item['steps'])}", item["decision"],
                  item["route"], item["reason"] + "；依据：" + item["basis"],
                  item.get("recommended_owner", "当前执行者") + "；" + item.get("next_action", "按计划执行")]
        lines.append("| " + " | ".join(escape(v) for v in values) + " |")
    return "\n".join(lines) + "\n"


def assess(args):
    manifest = read_json(Path(args.manifest))
    check_sources(manifest)
    draft = read_json(Path(args.input))
    previous_path = getattr(args, 'previous', None)
    existing_journal = Path(args.manifest).resolve().parent / 'events.jsonl'
    if not previous_path:
        require(not existing_journal.exists() or existing_journal.stat().st_size == 0,
                'Existing observations require an assessment revision; supply --previous and --events')
    if previous_path:
        previous = load_assessment(Path(previous_path), manifest)
        require(previous.get('schema_version') == 2, 'Use a linked new run to migrate an unversioned assessment')
        require(isinstance(draft.get('change_reason'), str) and draft['change_reason'].strip(), 'Revision needs change_reason')
        draft.update(schema_version=2, revision=previous['revision'] + 1, parent_digest=previous['plan_digest'],
                     history=[*previous.get('history', []), {k: v for k, v in previous.items() if k != 'history'}])
        candidate = normalize_assessment(draft, manifest)
        require(not existing_journal.exists() or getattr(args, 'events', None),
                'Revision needs --events for the existing journal')
        if getattr(args, 'events', None):
            old_events = load_events(Path(args.events).resolve(), manifest, previous)
            new_items = {(i['case_id'], n): i for i in candidate['items'] for n in i['steps']}
            old_items = {(i['case_id'], n): i for i in previous['items'] for n in i['steps']}
            for event in old_events:
                key = event['case_id'], event['step']
                if event['status'] in ('PASS', 'FAIL'):
                    def signature(item, number):
                        return {**{k: v for k, v in item.items() if k not in ('steps', 'checks')},
                                'checks': [c for c in item.get('checks', []) if c['step'] == number]}
                    require(new_items.get(key) and signature(new_items[key], key[1]) == signature(old_items[key], key[1]),
                            'Observed judged steps cannot be reinterpreted; create a linked new run')
    plan = normalize_assessment(draft, manifest)
    output = Path(args.out).resolve()
    markdown = output.with_suffix(".md")
    require(output.suffix.lower() == ".json" and not output.exists() and not markdown.exists(),
            "Assessment output must be a new JSON/Markdown pair")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, plan)
    if plan.get('schema_version') == 2:
        archive_plan(output.parent, plan)
    atomic_write_text(markdown, assessment_markdown(plan))
    return {"assessment": str(output), "overall": plan["overall"], "steps": sum(len(i["steps"]) for i in plan["items"])}


def load_assessment(path, manifest):
    if path is None:
        require(not manifest.get("requires_assessment"), "New runs require --assessment before recording/reporting")
        return None
    value = read_json(path)
    plan = normalize_assessment(value, manifest)
    require(value.get("manifest_fingerprint") == plan["manifest_fingerprint"],
            "Assessment does not match the current manifest; run assess")
    if plan.get('schema_version') == 2:
        require(value.get('plan_digest') == plan['plan_digest'], 'Assessment digest mismatch; never edit a sealed plan')
        history = plan.get('history')
        require(isinstance(history, list), 'Assessment history must be an array')
        parent = None
        for revision, old in enumerate([*history, plan], 1):
            require(old.get('revision') == revision and old.get('parent_digest') == parent
                    and old.get('plan_digest') == plan_digest(old), 'Broken assessment revision history')
            normalized = normalize_assessment({**old, 'history': []}, manifest)
            require(normalized['plan_digest'] == old['plan_digest'], 'Historical plan no longer matches the manifest')
            parent = old['plan_digest']
        archive = path.parent / 'plans' / (plan['plan_digest'] + '.json')
        if archive.exists():
            require(read_json(archive) == plan, 'Archived plan differs from the active plan')
    return plan


def archive_plan(directory, plan):
    archive = directory / 'plans' / (plan['plan_digest'] + '.json')
    archive.parent.mkdir(parents=True, exist_ok=True)
    if archive.exists():
        require(read_json(archive) == plan, 'Plan archive already contains different content')
    else:
        write_json(archive, plan)


def read_context(path, manifest):
    if path is None:
        return {}
    context = read_json(path)
    require(isinstance(context, dict) and context.get("run_id") == manifest["run_id"],
            "Context must be an object with the current run_id")
    supported = {"run_id", "role", "build", "browser", "allowed_origins", "excluded_systems",
                 "data_policy", "data", "limitations"}
    require(not set(context) - supported, "Unsupported context fields; keep credentials/private state outside reports")
    require(isinstance(context.get("data", []), list), "Context data must be an array")
    case_ids = {c["id"] for c in manifest["cases"]} | set(manifest["excluded_case_ids"])
    for record in context.get("data", []):
        require(isinstance(record, dict) and text(record.get("alias")), "Data record needs an alias")
        ids = record.get("case_ids", [])
        require(isinstance(ids, list) and all(i in case_ids for i in ids), "Unknown data case_ids")
    # Data entries are a public ledger, not a container for arbitrary application/session state.
    public = {'alias', 'id', 'name', 'case_ids', 'created_by_run', 'creation_entry', 'source_ui', 'final_state', 'retained'}
    context = {**context, 'data': [{k: v for k, v in record.items() if k in public} for record in context.get('data', [])]}
    return context


def field(obj, *names, default=""):
    values = [obj[n] for n in names if n in obj]
    require(not values or all(v == values[0] for v in values), f"Conflicting aliases: {names}")
    return values[0] if values else default


def open_workbook(path):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("XLSX needs openpyxl in the selected Python environment") from exc
    return load_workbook(path, data_only=False)


def normalize_case(raw, source_ref):
    require(isinstance(raw, dict), f"Invalid case at {source_ref}")
    conditions = field(raw, "preconditions", "前提条件", "前置条件", default=[])
    if isinstance(conditions, str):
        conditions = [conditions] if conditions.strip() else []
    require(isinstance(conditions, list) and all(isinstance(v, str) for v in conditions),
            f"Invalid preconditions at {source_ref}")
    steps = raw.get("steps", [])
    require(isinstance(steps, list) and steps, f"Missing steps at {source_ref}")
    result = {
        "id": text(field(raw, "id", "case_id", "用例编号")),
        "title": text(field(raw, "title", "用例标题")),
        "priority": text(field(raw, "priority", "优先级")),
        "type": text(field(raw, "type", "用例类型")),
        "module": text(field(raw, "module", "所属模块")),
        "preconditions": conditions,
        "source_ref": raw.get("source_ref", source_ref),
        "steps": [],
    }
    require(result["id"] and result["title"], f"Missing case id/title at {source_ref}")
    for number, step in enumerate(steps, 1):
        require(isinstance(step, dict), f"Invalid step {result['id']}:{number}")
        action = text(field(step, "action", "step"))
        require(action, f"Missing action {result['id']}:{number}")
        result["steps"].append({
            "number": number, "action": action,
            "expected": text(step.get("expected")),
            "source_ref": step.get("source_ref", f"{source_ref}/steps/{number - 1}"),
            "source_row": step.get("source_row"),
        })
    for name in ("_testpoints", "_order_requirement_id", "depends_on"):
        if name in raw:
            result[name] = raw[name]
    return result


def import_json(path):
    data = read_json(path)
    cases = data.get("cases") if isinstance(data, dict) else data
    require(isinstance(cases, list), "JSON must contain a cases array or be an array")
    return [normalize_case(c, f"{path.name}#/cases/{i}") for i, c in enumerate(cases)], {}


def import_xlsx(path, sheet_name, header_row):
    wb = open_workbook(path)
    try:
        if sheet_name:
            require(sheet_name in wb.sheetnames, f"Unknown sheet: {sheet_name}")
        elif "测试用例" in wb.sheetnames:
            sheet_name = "测试用例"
        else:
            require(len(wb.sheetnames) == 1, "Multiple sheets: specify --sheet")
            sheet_name = wb.sheetnames[0]
        ws = wb[sheet_name]
        headers = {}
        for cell in ws[header_row]:
            label = text(cell.value).lstrip("\ufeff")
            if label:
                require(label not in headers, f"Duplicate header: {label}")
                headers[label] = cell.column
        require("用例编号" in headers and "用例标题" in headers, "Missing case id/title headers")

        def value(row, *labels):
            return next((text(ws.cell(row, headers[label]).value)
                         for label in labels if label in headers), "")

        def base(row):
            return {"id": value(row, "用例编号"), "title": value(row, "用例标题"),
                    "priority": value(row, "优先级"), "type": value(row, "用例类型"),
                    "module": value(row, "所属模块"),
                    "preconditions": [], "steps": [], "source_ref": f"{sheet_name}!{row}"}

        horizontal = "标识" in headers and "用例内容" in headers
        cases, current = [], None
        if not horizontal:
            require(any(n in headers for n in ("测试步骤", "操作步骤", "用例内容", "步骤"))
                    and "预期结果" in headers, "Unknown table layout")
        for row in range(header_row + 1, ws.max_row + 1):
            if not any(ws.cell(row, col).value is not None for col in headers.values()):
                continue
            case_id = value(row, "用例编号")
            if horizontal:
                flag = value(row, "标识")
                if case_id:
                    require(flag in ("前提条件", "前置条件"), f"Unexpected case start at row {row}")
                    current = base(row)
                    current["preconditions"] = [value(row, "用例内容")] if value(row, "用例内容") else []
                    cases.append(current)
                elif flag == "步骤":
                    require(current is not None, f"Orphan step at row {row}")
                    current["steps"].append({"action": value(row, "用例内容"),
                                             "expected": value(row, "预期结果"),
                                             "source_ref": f"{sheet_name}!{row}", "source_row": row})
                else:
                    raise ValueError(f"Unknown/nonempty row {row}; cannot silently skip")
            else:
                require(case_id, f"Missing case id at row {row}")
                current = base(row)
                cond = value(row, "前提条件", "前置条件")
                current["preconditions"] = [cond] if cond else []
                current["steps"] = [{"action": value(row, "测试步骤", "操作步骤", "用例内容", "步骤"),
                                     "expected": value(row, "预期结果"),
                                     "source_ref": f"{sheet_name}!{row}", "source_row": row}]
                cases.append(current)
        mapping = {"sheet": sheet_name, "layout": "horizontal" if horizontal else "wide",
                   "header_row": header_row, "result_column": headers.get("执行结果"),
                   "notes_column": headers.get("备注")}
        return [normalize_case(c, c["source_ref"]) for c in cases], mapping
    finally:
        wb.close()


def prepare(args):
    source = Path(args.source).resolve()
    output = Path(args.out).resolve()
    require(source.is_file(), f"Source missing: {source}")
    require(not output.exists(), f"Manifest already exists: {output}")
    target = urlsplit(args.base_url)
    require(target.scheme in ("http", "https") and target.hostname, "Expected HTTP(S) target URL")
    require(not target.username and not target.password and not target.query and not target.fragment,
            "Use a target URL without credentials, query or fragment")
    require(bool(args.run_id.strip()), "Empty run id")
    if source.suffix.lower() == ".xlsx":
        require(not args.original_source, "--original-source applies to converted JSON only")
        cases, mapping = import_xlsx(source, args.sheet, args.header_row)
    else:
        require(source.suffix.lower() == ".json", "prepare accepts .xlsx or .json")
        cases, mapping = import_json(source)
    ids = [c["id"] for c in cases]
    require(len(ids) == len(set(ids)), "Duplicate case ids; resolve source mapping first")
    requested = set(args.case_id or ids)
    require(requested <= set(ids), f"Unknown selected cases: {sorted(requested - set(ids))}")
    original = Path(args.original_source).resolve() if args.original_source else None
    require(original is None or original.is_file(), "Original source missing")
    manifest = {
        "schema_version": 1, "run_id": args.run_id, "requires_assessment": True, "record_protocol": 2,
        "created_at": datetime.now(timezone.utc).isoformat(), "base_url": args.base_url,
        "source": {"path": str(source), "sha256": digest(source),
                   "kind": source.suffix.lower()[1:], **mapping},
        "cases": [c for c in cases if c["id"] in requested],
        "excluded_case_ids": [i for i in ids if i not in requested],
        "context": {"role": args.role or "未记录", "build": args.build or "未核实"},
    }
    if original:
        manifest["original_source"] = {"path": str(original), "sha256": digest(original)}
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, manifest)
    return {"manifest": str(output), "cases": len(manifest["cases"]),
            "steps": sum(len(c["steps"]) for c in manifest["cases"]),
            "excluded_cases": len(manifest["excluded_case_ids"])}


def load_events(path, manifest, assessment=None):
    require(not manifest.get("requires_assessment") or assessment is not None,
            "New runs require --assessment before recording/reporting")
    if path is None:
        return []
    require(path.is_file(), f"Events file missing: {path}")
    case_map = {c["id"]: c for c in manifest["cases"]}
    planned = {(i["case_id"], s): i for i in assessment["items"] for s in i["steps"]} if assessment else {}
    events, keys = [], set()
    plans = {p.get('plan_digest'): p for p in ([*assessment.get('history', []), assessment] if assessment else [])}
    strict = manifest.get('record_protocol', 1) >= 2
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        event = json.loads(line)
        where = f"event line {line_no}"
        require(isinstance(event, dict), f"Invalid {where}")
        require(event.get("run_id") == manifest["run_id"], f"Wrong run at {where}")
        cid = event.get("case_id")
        require(cid in case_map, f"Unknown case at {where}")
        attempt, number = event.get("attempt"), event.get("step")
        require(type(attempt) is int and attempt > 0, f"Invalid attempt at {where}")
        require(type(number) is int and 1 <= number <= len(case_map[cid]["steps"]),
                f"Invalid step at {where}")
        key = (cid, attempt, number)
        require(key not in keys, f"Duplicate observation {key}; use a new attempt")
        keys.add(key)
        status = event.get("status")
        require(status in STATUSES, f"Invalid status at {where}")
        method = event.get("method", "web_ui")
        require(method in (*EXECUTION_METHODS, "none"), f"Invalid execution method at {where}")
        event_plan = assessment
        if assessment and assessment.get('schema_version') == 2:
            require(event.get('plan_digest') in plans, 'Observation plan_digest is missing or not in assessment history')
            event_plan = plans[event['plan_digest']]
        if event_plan:
            item = next(i for i in event_plan['items'] if i['case_id'] == cid and number in i['steps'])
            require(item["decision"] != "refer" or status == "NOT RUN",
                    f"Referred step must remain NOT RUN at {where}")
            require(item["decision"] != "blocked" or status in ("BLOCK", "NOT RUN"),
                    f"Blocked assessment cannot be judged at {where}")
            if status in ("PASS", "FAIL"):
                require(item["decision"] == "execute" and method == item["route"],
                        f"Execution method does not match assessment at {where}")
            elif method != "none":
                require(item["decision"] in ("execute", "blocked") and method == item["route"],
                        f"Unexecuted method does not match assessment at {where}")
        require(isinstance(event.get("actual"), str) and event["actual"].strip(),
                f"Missing actual result at {where}")
        if "recovery_retry_count" in event:
            require(type(event["recovery_retry_count"]) is int and event["recovery_retry_count"] >= 0,
                    f"Invalid recovery_retry_count at {where}")
        for optional in ("comparison_basis", "shared_observation_id", "defect_id", "cleanup"):
            if optional in event:
                require(isinstance(event[optional], str) and event[optional].strip(),
                        f"Invalid {optional} at {where}")
        if "observation" in event:
            observation = event["observation"]
            require(isinstance(observation, dict) and all(isinstance(observation.get(k), str)
                    and observation[k].strip() for k in ("id", "kind", "description")),
                    f"Observation needs id/kind/description at {where}")
            require(observation["kind"] in ("presentation", "expectation", "tooling", "data"),
                    f"Invalid observation kind at {where}")
        require(isinstance(event.get("observed_at"), str), f"Missing timestamp at {where}")
        stamp = datetime.fromisoformat(event["observed_at"].replace("Z", "+00:00"))
        require(stamp.utcoffset() is not None, f"Timestamp must include timezone at {where}")
        evidence = event.get("evidence", [])
        require(isinstance(evidence, list) and all(isinstance(p, str) and p.strip() for p in evidence),
                f"Invalid evidence at {where}")
        resolved = []
        for filename in evidence:
            item = Path(filename)
            item = item.resolve() if item.is_absolute() else (path.parent / item).resolve()
            require(not private_evidence(item), 'Authentication/private files cannot be observation evidence')
            require(item.is_file() and item.stat().st_size > 0, f"Evidence missing/empty: {item}")
            resolved.append(str(item))
        integrity = verify_evidence(event, resolved, strict)
        if status in ("PASS", "FAIL"):
            require(method != "none" and evidence, f"PASS/FAIL needs execution evidence at {where}")
            partial_hybrid_failure = strict and method == 'hybrid' and status == 'FAIL'
            if method in ("web_ui", "hybrid") and not partial_hybrid_failure:
                require(event.get("ui_observed") is True, f"PASS/FAIL needs UI observation at {where}")
            if method in ("api", "hybrid") and not partial_hybrid_failure:
                require(event.get("api_observed") is True, f"PASS/FAIL needs API observation at {where}")
            require(bool(case_map[cid]["steps"][number - 1]["expected"]),
                    f"Cannot judge missing expected result at {where}")
        else:
            require(isinstance(event.get("reason"), str) and event["reason"].strip(),
                    f"BLOCK/NOT RUN needs reason at {where}")
        if event_plan:
            planned_item = next(i for i in event_plan['items'] if i['case_id'] == cid and number in i['steps'])
            validate_checks(event, planned_item, path, resolved, strict)
            if strict and status in ('PASS', 'FAIL'):
                observed_layers = {o['layer'] for check in event['checks'] for o in check.get('observations', [])}
                for layer, flag in (('web_ui', 'ui_observed'), ('api', 'api_observed')):
                    require(layer not in observed_layers or event.get(flag) is True,
                            'Layer observation flag must match the actual check observations')
                event['unobserved_required_layers'] = sorted({layer for c in planned_item.get('checks', [])
                    if c['step'] == number for layer in c['layers']} - observed_layers)
                pending_checks = [c['id'] for c in event['checks'] if c['status'] in ('BLOCK', 'NOT RUN')]
                if pending_checks:
                    event['unjudged_checks'] = pending_checks
        events.append({**event, "method": method, "evidence": resolved, 'integrity': integrity})
    return events


def append_events(args):
    """Validate an entire batch before appending; no shell text encoding involved."""
    manifest = read_json(Path(args.manifest))
    check_sources(manifest)
    assessment = load_assessment(Path(args.assessment).resolve() if getattr(args, "assessment", None) else None, manifest)
    incoming = read_json(Path(args.input))
    incoming = incoming if isinstance(incoming, list) else [incoming]
    require(incoming and all(isinstance(e, dict) for e in incoming), "Expected nonempty event object/array")
    target = Path(args.events).resolve()
    require(target not in (Path(args.manifest).resolve(), Path(args.input).resolve(),
                           Path(manifest["source"]["path"]).resolve()), "Events destination conflicts with input")
    target.parent.mkdir(parents=True, exist_ok=True)
    lock = target.with_name(target.name + ".lock")
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    temporary = None
    try:
        # Leave ownership metadata to diagnose locks left by crashed processes.
        # Never auto-delete a stale-looking lock: PID reuse/shared filesystems make
        # that unsafe without confirming that no writer is active.
        lock_info = json.dumps({
            "pid": os.getpid(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "run_id": manifest["run_id"],
            "events": str(target),
        }, ensure_ascii=False).encode("utf-8")
        os.write(descriptor, lock_info)
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = None
        existing = load_events(target, manifest, assessment) if target.exists() else []
        if assessment and assessment.get('schema_version') == 2:
            archive_plan(Path(args.assessment).resolve().parent, assessment)
        for event in incoming:
            if assessment and assessment.get('schema_version') == 2:
                require('plan_digest' not in event or event['plan_digest'] == assessment['plan_digest'],
                        'New observations must use the active assessment')
                event['plan_digest'] = assessment['plan_digest']
            filenames = []
            for name in event.get('evidence', []):
                value = Path(name)
                filenames.append(str(value.resolve() if value.is_absolute() else (target.parent / value).resolve()))
            if 'evidence_metadata' in event:
                verify_evidence(event, filenames)
            event['evidence_metadata'] = evidence_metadata(filenames)
        # Validate the complete new journal before one atomic replacement. This avoids
        # leaving a truncated JSONL tail if the process or filesystem fails mid-append.
        payload = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in [*existing, *incoming])
        # Reserve a unique sibling so validation cannot overwrite existing evidence
        # or an input whose name happens to match a deterministic temporary path.
        with tempfile.NamedTemporaryFile(prefix=f".{target.name}.validation.", suffix=".jsonl",
                                         dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
        try:
            atomic_write_text(temporary, payload)
            validated = load_events(temporary, manifest, assessment)
            additions = validated[len(existing):]
            atomic_write_text(target, payload)
        finally:
            temporary.unlink(missing_ok=True)
        return {"events": str(target), "appended": len(additions), "total": len(validated)}
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)


def aggregate(statuses):
    if "FAIL" in statuses:
        return "FAIL"
    if "BLOCK" in statuses:
        return "BLOCK"
    return "PASS" if statuses and all(s == "PASS" for s in statuses) else "NOT RUN"


def current_results(manifest, events, assessment=None, lifecycle_states=None):
    planned = {(i["case_id"], s): i for i in assessment["items"] for s in i["steps"]} if assessment else {}
    lifecycle_enabled = lifecycle_states is not None
    lifecycle_states = lifecycle_states or []
    lifecycle = {(item["case_id"], item["step"]): item for item in lifecycle_states}
    results = []
    for case in manifest["cases"]:
        history = [e for e in events if e["case_id"] == case["id"]]
        lifecycle_attempts = [item["attempt"] for item in lifecycle_states if item["case_id"] == case["id"]]
        attempt = max([e["attempt"] for e in history] + lifecycle_attempts, default=1)
        latest = {e["step"]: e for e in history if e["attempt"] == attempt}
        steps = []
        for step in case["steps"]:
            event = latest.get(step["number"])
            lifecycle_item = lifecycle.get((case["id"], step["number"]))
            lifecycle_state = (lifecycle_item["state"] if lifecycle_item and lifecycle_item["attempt"] == attempt
                               else "NOT RUN IN CURRENT CASE ATTEMPT" if lifecycle_item else "UNTRACKED") if lifecycle_enabled else None
            if not lifecycle_enabled:
                lifecycle_reason = "未执行"
            elif lifecycle_item and lifecycle_item["attempt"] == attempt:
                lifecycle_reason = lifecycle_item.get("reason", "生命周期状态未提供原因")
            elif lifecycle_item:
                lifecycle_reason = (f"当前 case attempt {attempt} 未记录此步骤；上一 attempt "
                                    f"{lifecycle_item['attempt']} 状态为 {lifecycle_item['state']}："
                                    f"{lifecycle_item.get('reason', '')}")
            else:
                lifecycle_reason = f"当前 case attempt {attempt} 没有此步骤的生命周期记录"
            steps.append({**step, "status": event["status"] if event else "NOT RUN",
                          "actual": event["actual"] if event else
                          ("执行过程状态：" + lifecycle_state + "；" + lifecycle_reason
                           if lifecycle_state else "本 attempt 无执行记录"),
                          "evidence": event.get("evidence", []) if event else [],
                          "reason": event.get("reason", "") if event else lifecycle_reason})
            steps[-1]["method"] = event.get("method", "web_ui") if event else "none"
            if lifecycle_state is not None:
                steps[-1]["execution_state"] = lifecycle_state
                if lifecycle_item:
                    steps[-1]["execution_attempt"] = lifecycle_item["attempt"]
                    if lifecycle_item.get("plan_digest"):
                        steps[-1]["lifecycle_plan_digest"] = lifecycle_item["plan_digest"]
            item = planned.get((case["id"], step["number"]))
            if item:
                steps[-1]["assessment"] = item
                if not event and item["decision"] in ("refer", "blocked"):
                    steps[-1].update(status="NOT RUN" if item["decision"] == "refer" else "BLOCK",
                                     actual=item["reason"], reason=item.get("next_action", "未执行"))
            if event:
                for key in ("category", "comparison_basis", "observation", "shared_observation_id", "defect_id",
                            'checks', 'evidence_metadata', 'integrity', 'plan_digest', 'unobserved_required_layers', 'unjudged_checks'):
                    if key in event:
                        steps[-1][key] = event[key]
                if assessment and event.get('plan_digest'):
                    bound = next(p for p in [*assessment.get('history', []), assessment] if p.get('plan_digest') == event['plan_digest'])
                    steps[-1]['assessment'] = next(i for i in bound['items'] if i['case_id'] == case['id'] and step['number'] in i['steps'])
        results.append({**case, "attempt": attempt, "steps": steps,
                        "status": aggregate([s["status"] for s in steps]),
                        "history": history,
                        "had_prior_failure": any(e["status"] == "FAIL" and e["attempt"] < attempt
                                                 for e in history)})
    return results


def counts(statuses):
    counted = Counter(statuses)
    return {s: counted[s] for s in STATUSES}


def escape(value):
    return str(value).replace("|", "\\|").replace("\n", "<br>").replace("\r", "")


def evidence_links(paths):
    return " ".join(f"[证据{i + 1}](<{Path(p).as_posix()}>)" for i, p in enumerate(paths)) or "—"


def render_report(manifest, results, stats, context=None, assessment=None):
    context = context or {}
    lines = [f"# Web UI / API 用例执行报告：{manifest['run_id']}", "",
             f"目标：{manifest['base_url']}", "",
             f"源文件：{manifest['source']['path']}", "",
             f"源 SHA-256：`{manifest['source']['sha256']}`", "",
             "## 执行上下文与限制", "",
             f"角色：{context.get('role', manifest.get('context', {}).get('role', '未记录'))}；"
             f"版本：{context.get('build', manifest.get('context', {}).get('build', '未核实'))}。", "",
             "浏览器/视口、数据准备与保留、授权范围和限制见本报告的数据准备与范围；未核实项由执行者说明。", "",
             "统计、适配范围和证据存在性由脚本校验；实际执行及业务结论由观察负责。", "",
             "## 本轮统计", "", "| 层级 | 总量 | PASS | FAIL | BLOCK | NOT RUN |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for label, key, total in (("用例", "cases", len(results)),
                              ("步骤", "steps", sum(len(c["steps"]) for c in results))):
        c = stats[key]
        lines.append(f"| {label} | {total} | {c['PASS']} | {c['FAIL']} | {c['BLOCK']} | {c['NOT RUN']} |")
    lines += ["", f"用例通过率 PASS/(PASS+FAIL)：{stats['pass_rate']}。"
              f"本轮判定完成比例 (PASS+FAIL)/纳入用例：{stats['completion_rate']}。", ""]
    if stats.get('execution_states'):
        lines += ["执行过程状态（独立于业务结论）：" +
                  json.dumps(stats['execution_states'], ensure_ascii=False) + "。", ""]
    lines += [f"未纳入本轮的源用例：{', '.join(manifest['excluded_case_ids']) or '无'}。", "",
              f"适配分析建议移交的步骤：{stats.get('referred_steps', 0)}；"
              f"缺条件的步骤：{stats.get('assessment_blocked_steps', 0)}；二者均保留在总量中。", "",
              f"实际已判定步骤层级：{json.dumps(stats.get('executed_methods', {}), ensure_ascii=False)}。", "",
              f"当前独立失败组：{stats.get('failure_groups', 0)}；"
              f"当前差异观察组：{stats.get('observation_groups', 0)}。这些是按已记录ID归并的数量，不自动证明同根因。", "",
              "## 逐例结果", "", "| 编号 | 标题 | 当前 attempt | 状态 | 复测历史 |",
              "| --- | --- | ---: | --- | --- |"]
    for c in results:
        lines.append(f"| {escape(c['id'])} | {escape(c['title'])} | {c['attempt']} | {c['status']} | "
                     f"{'先前有 FAIL，详见历史事件' if c['had_prior_failure'] else '—'} |")
    for c in results:
        lines += ["", f"### {c['id']}：{c['title']}", "",
                  f"前提：{'；'.join(c['preconditions']) or '未声明'}", "",
                  "| 步骤 | 动作 | 预期 | 业务结论 | 执行过程状态 | 实际层 | 实际/原因 | 证据 |",
                  "| ---: | --- | --- | --- | --- | --- | --- | --- |"]
        for s in c["steps"]:
            links = evidence_links(s["evidence"])
            actual = s["actual"]
            if s.get("comparison_basis"):
                actual += "；判定依据：" + s["comparison_basis"]
            lines.append(f"| {s['number']} | {escape(s['action'])} | {escape(s['expected'])} | "
                         f"{s['status']} | {escape(s.get('execution_state', '—'))} | "
                         f"{s.get('method', 'web_ui')} | {escape(actual)} | {links} |")
    lines += ["", "## 执行前适配结论", ""]
    if assessment:
        lines.append(assessment_markdown(assessment).split("\n", 1)[1])
    else:
        lines.append("旧版运行未记录适配计划；仅回读历史，不视为已完成执行前分析。")
    lines += ["", "## 数据准备与范围", ""]
    if context:
        for key, label in (("allowed_origins", "允许系统"), ("excluded_systems", "排除范围"),
                           ("browser", "浏览器"), ("data_policy", "数据保留/清理"), ("limitations", "执行限制")):
            if key in context:
                lines.append(f"- {label}：{json.dumps(context[key], ensure_ascii=False)}")
        if context.get("data"):
            lines += ["", "| 别名/场景 | 实际ID/名称 | 用例 | 创建入口 | 最终状态 | 保留 |",
                      "| --- | --- | --- | --- | --- | --- |"]
            for d in context["data"]:
                values = [d["alias"], f"{d.get('id', '')} / {d.get('name', '')}",
                          ", ".join(d.get("case_ids", [])), d.get("creation_entry", d.get("source_ui", "未记录")),
                          d.get("final_state", "未记录"), d.get("retained", "未记录")]
                lines.append("| " + " | ".join(escape(v) for v in values) + " |")
    else:
        lines.append("未提供上下文清单；执行者需说明数据映射、准备入口、保留对象及限制。")
    observations = {}
    for c in results:
        for s in c["steps"]:
            if s.get("observation"):
                o = s["observation"]
                observations.setdefault(o["id"], []).append((c, s, o))
    lines += ["", "## 差异观察（不自动等于产品缺陷）", ""]
    if not observations:
        lines.append("未记录额外差异观察。")
    for oid, entries in observations.items():
        lines += [f"### {oid}", ""]
        for c, s, o in entries:
            lines.append(f"- {c['id']} s{s['number']} [{s['status']}] {o['kind']}：{o['description']}；{evidence_links(s['evidence'])}")
    shared = {s["shared_observation_id"] for c in results for s in c["steps"] if s.get("shared_observation_id")}
    if shared:
        lines += ["", f"本轮有 {len(shared)} 组共享执行观察；关联步骤共享真实操作证据，不代表各用例独立重建执行。"]
    lines += ["", "## 失败与缺陷摘要", ""]
    groups = {}
    for c in results:
        for e in c["history"]:
            if e["status"] == "FAIL":
                key = e.get("defect_id") or f"{c['id']}-a{e['attempt']}-s{e['step']}"
                groups.setdefault(key, []).append((c, e))
    if not groups:
        lines.append("未记录 FAIL；BLOCK/NOT RUN 不代表已验证无缺陷。")
    for group, entries in groups.items():
        lines += [f"### {group}", ""]
        for c, e in entries:
            s = c["steps"][e["step"] - 1]
            evidence = evidence_links(e["evidence"])
            lines += [f"- {c['id']} attempt {e['attempt']} 步骤 {e['step']}；{e['observed_at']}。",
                      f"  操作：{s['action']}；预期：{s['expected']}；实际：{e['actual']}。",
                      f"  证据：{evidence}。当前用例状态：{c['status']}。"]
        lines.append("")
    lines += ["", "## 全部观察事件", "", "完整事件与复测历史同时保存在 execution-results.json。", ""]
    for c in results:
        for e in c["history"]:
            cleanup = f"；清理：{e['cleanup']}" if e.get("cleanup") else ""
            lines.append(f"- {c['id']} a{e['attempt']} s{e['step']} {e['status']} "
                         f"{e['observed_at']}：{e['actual']}{cleanup}")
    return "\n".join(lines) + "\n"


def wrap_note(note, width=62):
    lines, line, units = [], "", 0
    for char in note:
        size = 2 if ord(char) > 255 else 1
        if char == "\n" or units + size > width:
            lines.append(line)
            line, units = "", 0
            if char == "\n":
                continue
        line += char
        units += size
    return "\n".join([*lines, line])


def writeback_plan(manifest, results):
    source = manifest["source"]
    path = Path(source["path"])
    require(path.is_file() and digest(path) == source["sha256"], "Source workbook changed; prepare a new run")
    require(source.get("result_column") and source.get("notes_column"),
            "Workbook needs execution-result and notes columns for writeback")
    wb = open_workbook(path)
    try:
        ws = wb[source["sheet"]]
        patches, cells = [], set()
        for c in results:
            for s in c["steps"]:
                row = s["source_row"]
                require(type(row) is int, "Missing source row")
                result_cell = ws.cell(row, source["result_column"])
                note_cell = ws.cell(row, source["notes_column"])
                for cell in (result_cell, note_cell):
                    require(cell.__class__.__name__ != "MergedCell" and cell.data_type != "f"
                            and not any(cell.coordinate in area for area in ws.merged_cells.ranges),
                            f"Unsafe formula/merged destination: {cell.coordinate}")
                require(row > source["header_row"] and row <= ws.max_row, "Source row out of bounds")
                require(row not in cells, "Conflicting source-row mapping")
                cells.add(row)
                note = (f"[{manifest['run_id']}; a{c['attempt']}; s{s['number']}] "
                        f"{s['actual']}" + (f"；原因：{s['reason']}" if s["reason"] else "")
                        + (f"；判定依据：{s['comparison_basis']}" if s.get("comparison_basis") else "")
                        + (f"；差异观察：{s['observation']['id']}" if s.get("observation") else "")
                        + (f"；证据见报告：{' ; '.join(Path(p).name for p in s['evidence'])}" if s["evidence"] else ""))
                item = s.get("assessment")
                if item:
                    note += f"；计划：{item['decision']}/{item['route']}"
                    if item.get("recommended_owner"):
                        note += "；建议负责人：" + item["recommended_owner"]
                note = wrap_note((text(note_cell.value) + "\n" + note).lstrip("\n"))
                patches.append({"case_id": c["id"], "step": s["number"], "row": row,
                                "result_cell": result_cell.coordinate, "notes_cell": note_cell.coordinate,
                                "status": s["status"], "note": note,
                                "row_height": min(400, max(ws.row_dimensions[row].height or 30,
                                                          len(note.splitlines()) * 15 + 10))})
        return {"run_id": manifest["run_id"], "source": source, "notes_width": 72, "patches": patches,
                "preserve": {"sheets": wb.sheetnames, "auto_filter": ws.auto_filter.ref,
                             "freeze_panes": ws.freeze_panes, "row_count": ws.max_row,
                             "column_count": ws.max_column, "validation_count": len(ws.data_validations.dataValidation)}}
    finally:
        wb.close()


def updated_workbook(manifest, results):
    plan = writeback_plan(manifest, results)
    wb = open_workbook(Path(manifest["source"]["path"]))
    try:
        ws = wb[manifest["source"]["sheet"]]
        for patch in plan["patches"]:
            ws[patch["result_cell"]] = patch["status"]
            ws[patch["notes_cell"]] = patch["note"]
            alignment = copy(ws[patch["notes_cell"]].alignment)
            alignment.wrap_text = True
            ws[patch["notes_cell"]].alignment = alignment
            ws.row_dimensions[patch["row"]].height = patch["row_height"]
        from openpyxl.utils import get_column_letter
        col = get_column_letter(manifest["source"]["notes_column"])
        ws.column_dimensions[col].width = max(ws.column_dimensions[col].width or 12, plan["notes_width"])
        return wb
    except Exception:
        wb.close()
        raise


def execution_summary(results):
    case_counts = counts([c["status"] for c in results])
    judged = case_counts["PASS"] + case_counts["FAIL"]
    failures = {s.get("defect_id") or f"{c['id']}-s{s['number']}"
                for c in results for s in c["steps"] if s["status"] == "FAIL"}
    observations = {s["observation"]["id"] for c in results for s in c["steps"] if s.get("observation")}
    shared = {s["shared_observation_id"] for c in results for s in c["steps"] if s.get("shared_observation_id")}
    step_counts = counts([s['status'] for c in results for s in c['steps']])
    step_total = sum(step_counts.values())
    summary = {"cases": case_counts,
            "steps": counts([s["status"] for c in results for s in c["steps"]]),
            "pass_rate": f"{case_counts['PASS'] / judged:.1%}" if judged else "N/A",
            "completion_rate": f"{judged / len(results):.1%}" if results else "N/A",
            'case_conclusion_rate': f"{judged / len(results):.1%}" if results else 'N/A',
            'step_judgment_rate': f"{(step_counts['PASS'] + step_counts['FAIL']) / step_total:.1%}" if step_total else 'N/A',
            'legacy_unbound_observations': sum(e.get('integrity') == 'legacy_unbound' for c in results for e in c['history']),
            'partially_observed_steps': sum(bool(s.get('unobserved_required_layers')) for c in results for s in c['steps']),
            "failure_groups": len(failures), "observation_groups": len(observations),
            "shared_observation_groups": len(shared),
            "referred_steps": sum(s.get("assessment", {}).get("decision") == "refer" for c in results for s in c["steps"]),
            "assessment_blocked_steps": sum(s.get("assessment", {}).get("decision") == "blocked" for c in results for s in c["steps"]),
            "executed_methods": dict(Counter(s.get("method", "web_ui") for c in results for s in c["steps"]
                                             if s["status"] in ("PASS", "FAIL")))}
    lifecycle_counts = Counter(s.get('execution_state') for case in results for s in case['steps']
                               if s.get('execution_state'))
    if lifecycle_counts:
        summary['execution_states'] = dict(lifecycle_counts)
    return summary


def validate(args):
    manifest = read_json(Path(args.manifest))
    require(manifest.get("schema_version") == 1, "Unsupported manifest schema")
    check_sources(manifest)
    assessment = load_assessment(Path(args.assessment).resolve() if getattr(args, "assessment", None) else None, manifest)
    event_path = Path(args.events).resolve() if args.events else None
    events = load_events(event_path, manifest, assessment)
    lifecycle_path = getattr(args, 'lifecycle', None)
    lifecycle_states, lifecycle_reconciliation = None, None
    if lifecycle_path:
        ensure_distinct_lifecycle_paths(lifecycle_path, manifest, args.manifest, event_path,
                                        getattr(args, "assessment", None))
        validate_lifecycle_scope(lifecycle_path, manifest)
        lifecycle_reconciliation = reconcile_event_journal(lifecycle_path, manifest['run_id'], events)
        lifecycle_states = current_states(lifecycle_path, manifest['run_id'])
    results = current_results(manifest, events, assessment, lifecycle_states)
    read_context(Path(args.context).resolve(), manifest) if getattr(args, "context", None) else None
    review_path = getattr(args, 'review', None)
    review = read_review(read_json(Path(review_path)), manifest, events, results, assessment) if review_path else None
    final_requested = getattr(args, 'final', False)
    if lifecycle_path and final_requested:
        active = [item for item in lifecycle_states
                  if item['state'] in ('PENDING', 'RUNNING', 'OUTCOME_UNKNOWN', 'RECONCILING')]
        untracked = [(case['id'], step['number']) for case in results for step in case['steps']
                     if step.get('execution_state') in ('UNTRACKED', 'NOT RUN IN CURRENT CASE ATTEMPT')]
        require(not active and not untracked,
                "Cannot finalize: lifecycle has unresolved or untracked steps; run resume and resolve every current case attempt")
    lifecycle_summary = None
    if lifecycle_path:
        lifecycle_summary = {'reconciliation': lifecycle_reconciliation,
                             'states': lifecycle_states}
    return {"valid": True, "observations": len(events), 'observations_digest': observation_fingerprint(manifest, events, assessment),
            'closure': closure(results, review, final_requested, getattr(args, 'stopped', False)),
            **({"execution_lifecycle": lifecycle_summary} if lifecycle_summary is not None else {}),
            **execution_summary(results)}


def review_template(args):
    summary = validate(args)
    output = Path(args.out).resolve()
    require(not output.exists(), 'Review template destination already exists')
    manifest = read_json(Path(args.manifest))
    value = {'schema_version': 1, 'run_id': manifest['run_id'], 'observations_digest': summary['observations_digest'],
             'summary': '', 'findings': [], 'remaining_risks': [], 'evidence_limits': [], 'manual_checks': [],
             'retest_scope': [], 'open_items': []}
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, value)
    return {'review': str(output), 'next_action': 'Agent fills reasoned review and concrete open_items; template is not a quality judgment'}


def bundle_report(output, events=None):
    bundle = output / "execution-bundle.zip"
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(output.rglob('*')):
            if file == bundle or not file.is_file():
                continue
            archive.write(file, file.relative_to(output).as_posix())
    return bundle


def report(args):
    validation = validate(args)
    manifest = read_json(Path(args.manifest))
    assessment = load_assessment(Path(args.assessment).resolve() if getattr(args, "assessment", None) else None, manifest)
    event_path = Path(args.events).resolve() if args.events else None
    events = load_events(event_path, manifest, assessment)
    lifecycle_path = getattr(args, 'lifecycle', None)
    if lifecycle_path:
        ensure_distinct_lifecycle_paths(lifecycle_path, manifest, args.manifest, event_path,
                                        getattr(args, "assessment", None))
    lifecycle_states = current_states(lifecycle_path, manifest['run_id']) if lifecycle_path else None
    results = current_results(manifest, events, assessment, lifecycle_states)
    context = read_context(Path(args.context).resolve(), manifest) if getattr(args, "context", None) else {}
    stats = execution_summary(results)
    review_path = getattr(args, 'review', None)
    review = read_review(read_json(Path(review_path)), manifest, events, results, assessment) if review_path else None
    state = closure(results, review, getattr(args, 'final', False), getattr(args, 'stopped', False))
    output = Path(args.out_dir).resolve()
    require(not output.exists() or (output.is_dir() and not any(output.iterdir())),
            f"Output directory must be new or empty: {output}")
    mode = getattr(args, "workbook_mode", "copy")
    require(mode in ("copy", "plan"), "Unknown workbook mode")
    xlsx = manifest["source"]["kind"] == "xlsx"
    plan = writeback_plan(manifest, results) if xlsx else None
    wb = updated_workbook(manifest, results) if xlsx and mode == "copy" else None
    try:
        output.mkdir(parents=True, exist_ok=True)
        if wb:
            require(all(not isinstance(cell.value, str) or sanitize(cell.value) == cell.value
                        for sheet in wb for row in sheet for cell in row),
                    'Workbook contains common private text patterns; use plan and create a reviewed workbook copy')
            wb.properties.creator = 'testcase-executor-assistant'
            wb.properties.lastModifiedBy = 'testcase-executor-assistant'
            wb.save(output / "executed-cases.xlsx")
        if plan:
            write_json(output / "writeback-plan.json", sanitize(plan))
        private_data = {"schema_version": 2, "run_id": manifest["run_id"],
                   "base_url": manifest["base_url"], "source": manifest["source"],
                   "original_source": manifest.get("original_source"), "context": manifest.get("context", {}),
                   "execution_context": context,
                   "assessment": assessment,
                   'quality_review': review, 'closure': state,
                   'execution_lifecycle': validation.get('execution_lifecycle'),
                   "workbook_delivery": "pending" if xlsx and mode == "plan" else "generated" if xlsx else "not_requested",
                   "excluded_case_ids": manifest["excluded_case_ids"], "summary": stats, "cases": results}
        safe = project_report(private_data, output)
        write_json(output / 'execution-results.json', safe)
        write_json(output / 'export-check.json', safe['export_check'])
        if context:
            write_json(output / 'test-data.json', safe['execution_context'])
        if assessment:
            write_json(output / 'assessment.json', safe['assessment'])
            atomic_write_text(output / 'assessment.md', assessment_markdown(safe['assessment']))
        if review:
            write_json(output / 'quality-review.json', safe['quality_review'])
        delivery = ("\nExcel 尚待生成：当前为回填计划模式，需按 writeback-plan.json 完成执行副本并核验后交付。\n"
                    if xlsx and mode == "plan" else "")
        safe_manifest = {**manifest, 'source': safe['source'], 'context': safe['context']}
        narrative = review_markdown(safe)
        atomic_write_text(output / "execution-report.md",
                          narrative + render_report(safe_manifest, safe['cases'], stats,
                                                    safe['execution_context'], safe['assessment']) + delivery)
        atomic_write_text(output / "execution-report.html", render_html(safe, evidence_root=output))
    finally:
        if wb:
            wb.close()
    bundle = bundle_report(output, events) if getattr(args, "bundle", False) else None
    return {"output": str(output), "workbook_pending": xlsx and mode == "plan",
            "bundle": str(bundle) if bundle else None, 'closure': state, **stats}


def review_markdown(data):
    lines = ['## 执行收尾与质量判断', '', '运行状态：' + data['closure']['state'], '',
             '未说明原因的步骤：' + json.dumps(data['closure']['unexplained_steps'], ensure_ascii=False), '',
             '步骤已判定比例：' + data['summary']['step_judgment_rate'], '']
    review = data.get('quality_review')
    if not review:
        lines += ['质量判断尚未补充；阶段报告不代表充分完成。', '']
    else:
        lines += [review['summary'], '']
        for field in ('findings', 'remaining_risks', 'evidence_limits', 'manual_checks', 'retest_scope', 'open_items'):
            lines += [field + '：', '']
            for entry in review[field]:
                lines.append('- ' + entry['description'] + '；' + json.dumps(entry['refs'], ensure_ascii=False)
                             + ('；下一步：' + entry['next_action'] if 'next_action' in entry else ''))
            lines.append('')
    lines += ['隐私检查：常见字段自动处理；截图、个人信息和业务敏感内容仍待实际审阅。', '']
    return '\n'.join(lines) + '\n'



def validate_lifecycle_scope(ledger_path, manifest):
    """Ensure every lifecycle identity belongs to the frozen run manifest."""
    require(isinstance(manifest, dict) and isinstance(manifest.get('run_id'), str),
            "Invalid manifest for lifecycle operation")
    cases = manifest.get('cases')
    require(isinstance(cases, list), "Manifest cases must be an array")
    case_map = {item['id']: item for item in cases}
    states = current_states(ledger_path, manifest['run_id'])
    require(all(item['case_id'] in case_map
                and 1 <= item['step'] <= len(case_map[item['case_id']].get('steps', []))
                for item in states),
            "Execution lifecycle contains case_id/step outside manifest")
    return states



def build_resume_plan(manifest, assessment, states, events):
    """Describe safe next actions without replaying or executing business operations."""
    state_map = {(item['case_id'], item['step']): item for item in states}
    event_map = {(item['case_id'], item['step'], item['attempt']): item for item in events}
    latest_events = {}
    case_attempts = {}
    for item in states:
        case_attempts[item['case_id']] = max(case_attempts.get(item['case_id'], 0), item['attempt'])
    for event in events:
        key = (event['case_id'], event['step'])
        if key not in latest_events or event['attempt'] > latest_events[key]['attempt']:
            latest_events[key] = event
        case_attempts[event['case_id']] = max(case_attempts.get(event['case_id'], 0), event['attempt'])
    planned = {(item['case_id'], number): item
               for item in assessment['items'] for number in item['steps']} if assessment else {}
    rows = []
    for case in manifest['cases']:
        for step in case['steps']:
            key = (case['id'], step['number'])
            state = state_map.get(key)
            event = event_map.get((case['id'], step['number'], state['attempt'])) if state else None
            latest_event = latest_events.get(key)
            plan = planned.get(key)
            decision = plan['decision'] if plan else 'unassessed'
            case_attempt = case_attempts.get(case['id'], 0)
            if latest_event and latest_event['attempt'] == case_attempt and (state is None or state['attempt'] < case_attempt):
                event = latest_event
                lifecycle, action = 'UNTRACKED', 'REVIEW_UNTRACKED_EVENT'
            elif case_attempt and (state is None or state['attempt'] < case_attempt):
                if state and state['state'] not in ('OBSERVATION_RECORDED', 'BLOCKED', 'NOT RUN'):
                    lifecycle, action = 'PRIOR_ATTEMPT_OPEN', 'RESOLVE_PRIOR_ATTEMPT_BEFORE_CASE_RETEST'
                else:
                    lifecycle, action = 'NOT RUN IN CURRENT CASE ATTEMPT', 'RECORD_NOT_RUN_FOR_CURRENT_CASE_ATTEMPT'
                event = None
            elif state is None and key in latest_events:
                event = latest_events[key]
                action, lifecycle = 'REVIEW_UNTRACKED_EVENT', 'UNTRACKED'
            elif state is None and decision == 'execute':
                action, lifecycle = 'INITIALIZE_PENDING', 'UNTRACKED'
            elif state is None and decision == 'blocked':
                action, lifecycle = 'RESOLVE_ASSESSMENT_BLOCK', 'UNTRACKED'
            elif state is None and decision == 'refer':
                action, lifecycle = 'RECORD_HANDOFF_OR_NOT_RUN', 'UNTRACKED'
            elif state is None:
                action, lifecycle = 'ASSESS_BEFORE_EXECUTION', 'UNTRACKED'
            else:
                lifecycle = state['state']
                if lifecycle == 'PENDING':
                    active_digest = assessment.get('plan_digest') if assessment else None
                    bound_digest = state.get('plan_digest')
                    if plan is None:
                        action = 'ASSESS_PLAN_BEFORE_EXECUTION'
                    elif decision != 'execute':
                        action = 'ASSESSMENT_NO_LONGER_APPROVES_EXECUTION'
                    elif bound_digest is not None and bound_digest != active_digest:
                        action = 'PLAN_REVISION_MISMATCH_REQUIRES_NEW_ATTEMPT'
                    elif active_digest is not None and bound_digest is None:
                        action = 'LEGACY_UNBOUND_ATTEMPT_REVIEW'
                    else:
                        action = 'READY_TO_EXECUTE'
                elif lifecycle in ('OUTCOME_UNKNOWN', 'RECONCILING', 'RUNNING'):
                    action = 'RECONCILE_AUTHORITATIVE_STATE_NO_RETRY'
                elif lifecycle == 'OBSERVATION_RECORDED':
                    action = 'READ_BUSINESS_VERDICT'
                elif lifecycle == 'BLOCKED':
                    action = 'RECHECK_PREREQUISITE_THEN_START_EXPLICIT_NEW_ATTEMPT'
                else:
                    action = 'REQUIRES_EXPLICIT_NEW_ATTEMPT'
            row_attempt = (case_attempt if lifecycle == 'NOT RUN IN CURRENT CASE ATTEMPT'
                           else state['attempt'] if state else event['attempt'] if event else None)
            rows.append({
                'case_id': case['id'], 'step': step['number'],
                'attempt': row_attempt,
                'lifecycle_state': lifecycle, 'assessment_decision': decision,
                'next_action': action,
                'business_status': event.get('status') if event else None,
                'plan_digest': state.get('plan_digest') if state else event.get('plan_digest') if event else None,
            })
    counts_by_action = {}
    for row in rows:
        counts_by_action[row['next_action']] = counts_by_action.get(row['next_action'], 0) + 1
    return {'run_id': manifest['run_id'], 'steps': rows, 'action_counts': counts_by_action,
            'automatic_business_retries': 0}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare", help="Freeze case source and row mapping")
    prep.add_argument("--source", required=True)
    prep.add_argument("--base-url", required=True)
    prep.add_argument("--run-id", required=True)
    prep.add_argument("--out", required=True)
    prep.add_argument("--case-id", action="append")
    prep.add_argument("--sheet")
    prep.add_argument("--header-row", type=int, default=1)
    prep.add_argument("--original-source")
    prep.add_argument("--role")
    prep.add_argument("--build")
    rep = commands.add_parser("report", help="Validate observations and write reports/copy")
    rep.add_argument("--manifest", required=True)
    rep.add_argument("--events")
    rep.add_argument("--out-dir", required=True)
    rep.add_argument("--context")
    rep.add_argument("--assessment")
    rep.add_argument("--lifecycle", help="Optional execution-state ledger; keeps in-progress/unknown states separate in reports")
    rep.add_argument('--review')
    rep.add_argument('--final', action='store_true')
    rep.add_argument('--stopped', action='store_true')
    rep.add_argument("--workbook-mode", choices=("copy", "plan"), default="copy")
    rep.add_argument("--bundle", action="store_true", help="Package only referenced evidence and report outputs")
    app = commands.add_parser("append", help="Validate UTF-8 JSON batch and append observations")
    app.add_argument("--manifest", required=True)
    app.add_argument("--events", required=True)
    app.add_argument("--input", required=True)
    app.add_argument("--assessment")
    val = commands.add_parser("validate", help="Check source, event integrity, latest attempts and counts")
    val.add_argument("--manifest", required=True)
    val.add_argument("--events")
    val.add_argument("--context")
    val.add_argument("--assessment")
    val.add_argument("--lifecycle", help="Optional execution-state ledger; validates current execution lifecycle")
    val.add_argument('--review')
    ana = commands.add_parser("assess", help="Validate a reasoned execution plan; does not infer suitability or run tests")
    ana.add_argument("--manifest", required=True)
    ana.add_argument("--input", required=True)
    ana.add_argument("--out", required=True)
    ana.add_argument('--previous')
    ana.add_argument('--events', help='Required on revisions once observation journal exists')
    rev = commands.add_parser('review-template', help='Create an observation-bound draft; Agent supplies quality judgment')
    for name in ('manifest', 'assessment', 'events', 'out', 'lifecycle'):
        rev.add_argument('--' + name, required=name in ('manifest', 'assessment', 'out'))
    lifecycle = commands.add_parser('transition', help='Record a legal execution lifecycle transition, separate from PASS/FAIL')
    lifecycle.add_argument('--ledger', required=True)
    lifecycle.add_argument('--manifest', required=True)
    lifecycle.add_argument('--run-id', required=True)
    lifecycle.add_argument('--case-id', required=True)
    lifecycle.add_argument('--step', type=int, required=True)
    lifecycle.add_argument('--attempt', type=int, required=True)
    lifecycle.add_argument('--state', choices=('PENDING', 'RUNNING', 'OUTCOME_UNKNOWN', 'RECONCILING',
                                               'OBSERVATION_RECORDED', 'BLOCKED', 'NOT RUN'), required=True)
    lifecycle.add_argument('--reason', required=True)
    lifecycle.add_argument('--events', help='Validated observation journal; required to record OBSERVATION_RECORDED')
    lifecycle.add_argument('--assessment', help='Assessment bound to the observation journal')
    state = commands.add_parser('state', help='Show current execution lifecycle states')
    state.add_argument('--ledger', required=True)
    state.add_argument('--manifest', required=True)
    state.add_argument('--run-id', required=True)
    reconcile = commands.add_parser('reconcile', help='Recover lifecycle states against the validated event journal')
    reconcile.add_argument('--ledger', required=True)
    reconcile.add_argument('--manifest', required=True)
    reconcile.add_argument('--events', required=True)
    reconcile.add_argument('--assessment')
    resume = commands.add_parser('resume', help='Reconcile and report safe next actions without executing business operations')
    resume.add_argument('--ledger', required=True)
    resume.add_argument('--manifest', required=True)
    resume.add_argument('--events', required=True)
    resume.add_argument('--assessment')
    args = parser.parse_args()
    try:
        require(getattr(args, "header_row", 1) >= 1, "Header row must be positive")
        if args.command == 'transition':
            manifest = read_json(Path(args.manifest))
            require(manifest.get('run_id') == args.run_id,
                    "Execution lifecycle run_id must match manifest")
            ensure_distinct_lifecycle_paths(args.ledger, manifest, args.manifest,
                                            args.assessment, args.events)
            validate_lifecycle_scope(args.ledger, manifest)
            case = next((item for item in manifest.get('cases', []) if item.get('id') == args.case_id), None)
            require(case is not None and 1 <= args.step <= len(case.get('steps', [])),
                    "Execution lifecycle case_id/step must exist in manifest")
            assessment = load_assessment(
                Path(args.assessment).resolve() if args.assessment else None, manifest)
            plan_item = next((item for item in assessment['items']
                              if item['case_id'] == args.case_id and args.step in item['steps']), None) if assessment else None
            if assessment:
                require(plan_item is not None, "Lifecycle case/step is absent from the assessment")
                if args.state == 'RUNNING':
                    require(plan_item['decision'] == 'execute',
                            "Only an execute-approved assessment step may enter PENDING/RUNNING")
                if plan_item['decision'] == 'refer':
                    require(args.state in ('PENDING', 'NOT RUN', 'OBSERVATION_RECORDED'),
                            "Referred assessment steps cannot enter RUNNING")
                if plan_item['decision'] == 'blocked':
                    require(args.state in ('PENDING', 'BLOCKED', 'NOT RUN', 'OBSERVATION_RECORDED'),
                            "Blocked assessment steps cannot enter RUNNING")
            current = next((item for item in current_states(args.ledger, args.run_id)
                            if item['case_id'] == args.case_id and item['step'] == args.step), None)
            if current and current['attempt'] == args.attempt:
                plan_digest = current.get('plan_digest')
                if plan_digest is not None:
                    require(assessment is not None and assessment.get('plan_digest') == plan_digest,
                            "This lifecycle attempt is bound to a different assessment; use its archived plan")
            else:
                plan_digest = assessment.get('plan_digest') if assessment else None
            if args.state == 'OBSERVATION_RECORDED':
                require(args.events, "OBSERVATION_RECORDED requires --events; a reason string is not evidence")
                events = load_events(Path(args.events).resolve(), manifest, assessment)
                matching = next((event for event in events
                                 if event['case_id'] == args.case_id and event['step'] == args.step
                                 and event['attempt'] == args.attempt), None)
                require(matching is not None,
                        "No validated observation event matches this case/step/attempt")
                if current and current['attempt'] == args.attempt and current['state'] == 'PENDING':
                    require(matching['status'] in ('BLOCK', 'NOT RUN'),
                            "PENDING may record only a BLOCK/NOT RUN event; judged observations require RUNNING")
                if plan_digest is not None:
                    require(matching.get('plan_digest') == plan_digest,
                            "Observation event plan_digest does not match the lifecycle attempt")
            result = transition_execution_state(args.ledger, run_id=args.run_id, case_id=args.case_id,
                                                 step=args.step, attempt=args.attempt,
                                                 state=args.state, reason=args.reason,
                                                 plan_digest=plan_digest)
        elif args.command == 'state':
            manifest = read_json(Path(args.manifest))
            require(manifest.get('run_id') == args.run_id,
                    "Execution lifecycle run_id must match manifest")
            ensure_distinct_lifecycle_paths(args.ledger, manifest, args.manifest)
            states = validate_lifecycle_scope(args.ledger, manifest)
            result = {"states": states}
        elif args.command in ('reconcile', 'resume'):
            manifest = read_json(Path(args.manifest))
            check_sources(manifest)
            ensure_distinct_lifecycle_paths(args.ledger, manifest, args.manifest,
                                            args.events, args.assessment)
            validate_lifecycle_scope(args.ledger, manifest)
            assessment = load_assessment(
                Path(args.assessment).resolve() if args.assessment else None, manifest)
            event_path = Path(args.events).resolve()
            # An absent journal means no durable observation is available; interrupted
            # RUNNING/RECONCILING attempts must become unknown, never silently retried.
            events = load_events(event_path if event_path.is_file() else None, manifest, assessment)
            reconciliation = reconcile_event_journal(args.ledger, manifest['run_id'], events)
            result = reconciliation if args.command == 'reconcile' else {
                'reconciliation': reconciliation,
                **build_resume_plan(manifest, assessment,
                                    current_states(args.ledger, manifest['run_id']), events)}
        else:
            result = {"prepare": prepare, "append": append_events, "validate": validate, "report": report,
                      "assess": assess, 'review-template': review_template}[args.command](args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
