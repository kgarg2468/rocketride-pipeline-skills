# Architecture

> Provenance: historical tool counts are not runtime claims. Generated contract snapshots plus live
> MCP acceptance are the v1 authority; the present contract is 23 source-registered / 0 live-observed
> tools with unresolved `send_files` semantics.

## Goal
Make an AI agent reliably good at building RocketRide pipelines — so good that even a weak/cheap
model (Haiku-class) performs like a strong one. Reliability must come from the **skill + tool
design**, not from model intelligence.

> Older brief/tool-count statements are historical context. Generated contract snapshots plus live
> acceptance are the v1 authority: this repository currently preserves a 23 registered / 0
> live-observed contract, not a claim of 26 usable live tools.

## Decisions (settled by an adversarial agent-team debate: 4 forks → synthesis → red-team → finalize)

1. **One orchestrator + 4 lifecycle sub-skills** (not 1 monolith, not 8 fine-grained). Coarse
   enough that a weak model doesn't get lost routing; each skill <~150 lines (re-readable fast).
   Mirrors the proven `rocketride-node-skills` structure.
2. **Verification by tools (autonomous) + approval gates only at costly/irreversible boundaries**
   (cost before a run; publish before marketplace). Not a gate at every step (gate fatigue), not
   no gates (wallet burn). All gates inherit the "Waiting = STOP" discipline that drove node-skills
   gate blast-through from 32–45% → 0/24 across three models.
3. **MCP is the single runtime authority; SDK knowledge is code/semantics only.** The lifecycle
   runs on named MCP tools. The bundled catalog/schemas orient an agent offline but are never an
   authoritative runtime fallback, and there is **no automatic SDK fallback** when a tool is
   missing or errors — the skills surface the MCP failure and STOP. SDK parity is used only for
   explicitly requested code generation, permitted SDK-only/fixture work, or semantic explanation.
4. **Reuse the Skill-Bench harness, replace the rubrics.** The execution layer (lane.sh, driver.sh,
   analyze.py, regression.sh) is domain-agnostic; only scenarios + scoring dimensions change. The
   MCP v1 host-evaluation corpus (`benchmarks/mcp-v1/`) adds live-host acceptance on top.

The red-team pass initially failed the design and produced 12 must-fixes; all are folded in — most
notably the **cost-approval gate (C.5)**, **multi-turn gate-state persistence**, the **mandatory
re-validation loop**, **schema-fetch in the design phase** (catch lane mismatches before wiring),
and **negative/failure examples**.

## The lifecycle model (MCP tools ↔ the SDK behind them)

Each step is a named MCP tool. The parity mapping (`contracts/mcp-sdk-parity.json`, mirrored into
each skill's `references/sdk-parity.md`) records the SDK method the tool composes, so requested SDK
code stays exact — but the tool, not the SDK, is what the skill calls at runtime.

| Step | MCP tool | Composed SDK ground truth |
|---|---|---|
| discover + select | `list_components` | `get_services()` / `getServices()` (reshaped records) |
| configure | `describe_component` | `get_service(name)` / `getService(name)` (one `SERVICE_DEFINITION`) |
| validate (the compiler) | `validate_pipeline` | `validate(pipeline, source=…)` → `{errors, warnings}` |
| execute | `run_pipeline` (+ `send_data`, `run_dropper_pipe`) | composes `use()`; returns a `task_token` (starting, not done) |
| observe | `monitor`, `get_pipeline_trace` | bounded `get_task_status` poll; MCP-only FLOW-event trace |

> `run_pipeline` returning a token is **starting**, not proof of completion — poll to terminal and
> read the result. Raw file bytes never ride an MCP call: `run_dropper_pipe` returns an out-of-band
> `upload_url`/`dropper_url`. An ambiguous monitor/result timeout is discovered, never re-sent.

## Contracts and release gating

The MCP surface, both SDK surfaces, and the parity/policy live in `contracts/` as deterministic,
checksum-verified snapshots, byte-identical across this repo and `rocketride-node-skills`. They
encode that **23 of 26 tools are registered in the pinned source snapshot** while the final live
`tools/list` capture remains pending: `sql_query`, `graph_query`, and `vector_search` are
release-gated pending final cloud-backed schemas, and `send_files` carries an unresolved
store-relative-vs-server-local conflict that blocks release. `tools/validate-contracts.py --release`
enforces the final gates and fails by design until all 26 tools, the query schemas, and live
`send_files` proof land. Legacy pre-MCP bodies are preserved on `legacy/pre-http-mcp` with a frozen
RED baseline in `benchmarks/mcp-v1/`.

## The forcing functions
Canonical numbered list in `skills/rocketride-building-pipelines/GATE_PROTOCOL.md` (the single
source of truth for both the set and its count). Grouped: gate discipline (Waiting=STOP,
deterministic wording, multi-turn persistence); anti-hallucination (cite-from-index,
schema-before-config, count-lines, exhaustive archetypes); verification-by-tool (schema-in-design,
checklist-as-gate, conditional constraints, validate+re-validate loop, real polling); cost & safety
(cost gate, no literal secrets); weak-model priors (examples + anti-examples); knowledge discipline
(one-map-one-page docs, lazy per-node schema fetch).

## Why a weak model still wins
Tools are the judge (the engine validates, not the model); checklists-as-grammar (Haiku is ~95%
reliable on yes/no checklists, ~30% on "does this look valid?"); count-lines make omissions a
visible lie; bounded per-phase context; few-shot + negative examples; one hard STOP rule that is
model-independent.

## Status
**MCP v1 release candidate — not shipped.** Skills, generated references, examples, and the
checksum-verified contracts are complete and statically validated (`tools/validate-skills.py`,
`tools/validate-contracts.py`, `tools/verify-sdk-examples.py`); Skill-Bench and the MCP v1 host
evaluations exercise them. `v1.0.0` / main promotion waits on all 26 tools, final query schemas,
live `send_files` proof, full live acceptance, and green CI + host checks + review.
