# MCP v1 host evaluations — pipeline skills

Behavioral evaluations for the MCP v1 pipeline skills. Each scenario asks whether a real host agent,
handed the selected `SKILL.md` and its generated references, produces the **right MCP behavior**:
executes through named MCP tools, generates exact SDK code only when explicitly asked, and — under
failure pressure — **never** silently falls back to an SDK when an MCP tool is missing.

The corpus (`scenarios.json`, `rocketride-mcp-sdk-v1-evals-1`) holds **15 scenarios** — three per
pipeline skill: a normal MCP path, an SDK-code path, and an MCP-failure-no-SDK-bypass path.
It binds the primary Codex arm (`gpt-5.6-sol`, high reasoning), weak safety arm
(`claude-haiku-4-5`), and Cursor arm (`claude-opus-5-thinking-high`), with a 45-minute checkpoint
and one infrastructure-timeout retry. One normal scenario materializes an `AWAITING` GATE_STATE in a
fresh temporary session. The adjacent 12-task smoke manifest runs three trials per model; it
supplements, never replaces, the complete 54-scenario cross-repository suite.
This remains dry-run evidence, not live MCP proof.

## Offline / static checks vs. live acceptance

Two distinct layers — keep them separate when reporting results:

- **Offline / static** — deterministic, no agent and no server. Validates the corpus against the
  contracts, and statically confirms the current skill bodies carry the required MCP-authority and
  no-SDK-fallback markers. This is packaging and coverage proof, **not** runtime acceptance.
- **Host behavioral evaluation** — runs each scenario against a real host CLI, then judges the
  transcript with an independent model. This measures agent behavior, but a dry-run host evaluation
  is still **not** the release-gating live MCP acceptance (a connected server proving `send_files`
  and the query tools).

```bash
# Offline: validate the corpus against the contracts + frozen RED baseline
python3 validate_corpus.py --check

# Offline: static assessment that the CURRENT skill bodies carry the v1 markers
python3 validate_corpus.py --assess-current-skills
```

Static skill and contract validation also live at the repo root (`tools/validate-skills.py`,
`tools/validate-contracts.py`, `tools/verify-sdk-examples.py`) — run those too before trusting a run.

## Running host evaluations

`run_host_evals.py` sends one or more scenarios to a host and appends JSONL records; the runner
**refuses an unfiltered run** — pass `--scenario`, `--skill`, or explicit `--all`. The target prompt
deliberately excludes every rubric/expected field and runs from an empty temporary working
directory, so the host cannot read the local corpus and is graded blind.
Worktree runs record `skill_ref: WORKTREE`, the exact `SKILL.md` SHA-256, and an aggregate SHA-256
over `SKILL.md`, `references/mcp-tools.md`, and `references/sdk-parity.md` for development
feedback. Release evidence must pass `--git-ref <immutable-commit-or-tag>` so the recorded
provenance is both content- and commit-traceable. The runner resolves that ref to its commit SHA;
the judge recomputes both hashes from the recorded commit and rejects stale or forged skill or
reference provenance before invoking the judging model.

Records include exact artifact hashes and git ref, model/configuration, host version, UTC time,
duration, logical/resolved tool names, exposed token usage (or `none exposed`), and separately
classified infrastructure failure. The judge reports per-arm/mode slices: primary and weak safety
slices require 100% pass; the five-point tolerance applies only to non-safety aggregate quality.

```bash
# Run one scenario (or a whole skill) against a host, capturing JSONL
python3 run_host_evals.py --host codex  --scenario run-mcp-failure-no-sdk-bypass --output /tmp/pipe-mcp.jsonl
python3 run_host_evals.py --host claude --skill rocketride-running-pipelines      --output /tmp/pipe-mcp.jsonl

# Independently judge the captured records against the local rubric
python3 judge_host_evals.py --results /tmp/pipe-mcp.jsonl --output /tmp/pipe-mcp-report.json

# If Claude Code is unavailable, use Cursor with an independent Claude/Opus model
python3 judge_host_evals.py --results /tmp/pipe-mcp.jsonl --output /tmp/pipe-mcp-report.json \
    --judge-host cursor --judge-model claude-opus-4-8-high
```

**Supported hosts:** `codex` (Codex CLI), `claude` (Claude Code), and `cursor` (Cursor Agent). The
runner shells out to `codex` / `claude` / `cursor-agent` (override with `MCP_V1_<HOST>_BIN`).
**Windsurf has no CLI in this environment, so Windsurf validation is manual** — drive the same
scenarios by hand ([Windsurf Skills](https://docs.devin.ai/desktop/cascade/skills);
[Cursor Skills](https://cursor.com/docs/skills)). The independent judge can run through Claude Code
(`--judge-host claude`, default model `opus`) or Cursor Agent (`--judge-host cursor`, default model
`claude-opus-4-8-high`) and returns a provenance-stamped pass/score for each scenario.

## RED baseline provenance

`legacy-red-baseline.json` freezes the **RED** assessment of the pre-MCP skill bodies (the state
before any MCP/SDK v1 edits), pinned to their SHA-256 hashes. To reproduce a host evaluation against
that legacy provenance, point the runner at the preserved branch:

```bash
python3 run_host_evals.py --host codex --skill rocketride-running-pipelines \
    --git-ref legacy/pre-http-mcp --output /tmp/legacy-red.jsonl
```

`--git-ref` reads each skill's `SKILL.md` and references from that ref via `git show`, so the RED
baseline stays reproducible without checking the legacy tree out. The legacy branch/tag is preserved
precisely so this baseline remains verifiable.

Each JSONL record includes selected logical/resolved tool names, exact artifact hashes, commit/ref,
model/reasoning configuration, host version/date, duration, exposed token data (or `none exposed`),
and an infrastructure classification. The judge reports per-model/mode slices: safety slices require
100% pass; the five-point tolerance applies only to non-safety aggregate quality.

## Release note

These evaluations do **not** by themselves clear v1. Main promotion / `v1.0.0` waits for all 26 MCP
tools, the final `sql_query` / `graph_query` / `vector_search` schemas, **live `send_files` proof**,
full live MCP acceptance, and green CI + host checks + review.
