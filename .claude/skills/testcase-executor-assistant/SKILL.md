---
name: testcase-executor-assistant
description: Execute existing Web UI and API test cases with evidence-backed Agent judgment, prerequisite data preparation, and auditable reports. Use for test execution, regression, retesting, and continuation; not for test-case design alone.
---

# Test case execution assistant

This is the Claude Code entry point for the repository's shared skill.

Before planning or executing any task, read the repository-root `SKILL.md` in full. Then read the referenced `references/*.md` documents required by the selected execution phase. Treat the root `SKILL.md` as the canonical, cross-agent contract; do not fork or paraphrase its safety, authorization, evidence, status, or reporting rules here.

Use the repository's standard Python CLI and regression tests as documented in the root `README.md`. Do not assume Codex-specific tools are available. Discover the tools available in the current Claude Code session and use only their documented interfaces. If a required browser/API capability is unavailable, record the affected scope as BLOCK or NOT RUN rather than silently changing the validation layer.

The Python helpers validate manifests, plans, events, evidence references, and reports. Running them is not proof that the business test itself was executed.
