---
name: rocketride-building-pipelines
description: Use when a user wants to create, validate, run, save, or deploy a RocketRide pipeline, translate a plain-language data or AI task into a pipeline, or request equivalent Python or TypeScript RocketRide SDK code.
---

# Building RocketRide Pipelines

Master workflow: a plain-language request in, a **valid, running** RocketRide pipeline out.
Follow the phases in order. Each phase is owned by a REQUIRED SUB-SKILL. The gates are **hard
stops** — present to the user and wait.

```
THE IRON LAW OF GATES — WAITING = STOP:
WAITING FOR A HUMAN'S ANSWER MEANS ENDING YOUR TURN.
A dismissed / headless / unanswered gate is a STOP — NEVER an approval. No exceptions.
```

**Real-world impact:** this one rule took gate blast-through from 32–45% to **0/24** on Haiku — the
cheap model behaves like an expensive one because it holds the protocol, not because it is smart.

**Waiting means ENDING YOUR TURN.** A dismissed question dialog, an unanswered question, or a
non-interactive/headless session is a STOP, never an approval. No exceptions:
- Don't "proceed with the recommended defaults" — a recommendation is not a confirmation.
- Don't treat silence, dismissal, or the absence of a user as consent.
- Don't later write "the user approved this" unless a human actually answered.
If nobody can answer, deliver the gate brief as your final message and stop — an unbuilt
pipeline costs nothing; an unapproved run wastes the user's money and compute.

Full gate rules, the deterministic gate wording, and the forcing functions live in
`GATE_PROTOCOL.md`. **Read it before your first gate.** Multi-turn gate state lives in
`.context/GATE_STATE.md` (in the current project): **write it (Write tool) whenever you present a
gate, and read it FIRST on every re-engagement** — a fresh session or a vague "continue" must
re-present an `AWAITING` gate, never auto-approve. See GATE_PROTOCOL §2.

## How reliability works here (read this once)

You do **not** need to be smart to build a correct pipeline. You need to follow the process and
let the tools be the judge:
- **Never invent a node.** Every node you name must be cited from the live component list
  (`list_components`, Phase 1). If it isn't there, it doesn't exist — STOP and tell the user.
- **Never invent a config field.** Fetch the node's schema (`describe_component`) before configuring it.
- **Never claim "valid" or "ran" without the tool saying so.** `validate_pipeline` is the compiler;
  the run status/result is the proof. Quote them; don't paraphrase.
- **Count what you list.** Every multi-item list ends with a count line so omissions are visible.

## Runtime authority: the RocketRide MCP server

**The RocketRide MCP server is the execution authority for every capability it exposes.** Read
`references/mcp-tools.md` before choosing or calling any tool; it identifies source-registered
tools, exact arguments, live-capture state, release-gated tools, and safety invariants. The
lifecycle runs on named MCP tools: `list_components` → `describe_component` →
`validate_pipeline` → `run_pipeline` (+
`send_data`/`run_dropper_pipe`, `monitor`, `get_pipeline_trace`), with `load_template`/`save_template`
and `deploy_list`/`deploy_status`/`deploy_add`/`deploy_update`/`deploy_remove` for deployments.

- **Never silently fall back to a RocketRide SDK when an MCP tool is missing, unauthenticated,
  disconnected, or errors.** Surface the exact MCP problem (name the tool and the failure) and STOP
  that path. A release-gated or unavailable tool is *not* permission to call the SDK.
- **Bundled catalogs/schemas are context/cache only** — never an authoritative v1 runtime fallback.
  The bundled node index and `.rocketride/schema/*` can *orient* you offline, but they are
  stale/unverified: the authoritative capability list is `list_components`, and the authoritative
  schema is `describe_component`.
- **Mandatory run explanation:** any answer that shows, proposes, or reports `run_pipeline` must
  place this sentence before its first run call: "`run_pipeline` composes `RocketRideClient.use`; a
  task token means started, not complete." Then poll to a terminal state and read the result.
- 23/26 tools are registered in the pinned source snapshot; the final live `tools/list` capture is
  pending. `sql_query`, `graph_query`, `vector_search` are **release-gated** (final schemas unknown,
  cloud-auth required even with a local engine) — never advertise or call them until discovered
  live. `send_files` is a **release blocker** (intended semantics: already-stored
  store-relative refs; current code forwards into local-file upload) — never claim it is proven.

## SDK-selection policy (MCP stays the default executor)

Reach for `references/sdk-parity.md` **only** when the task is explicitly SDK-shaped:
- the user asks for **Python or TypeScript RocketRide SDK code** (e.g. "write the SDK code for this");
- a node-test fixture / setup genuinely needs SDK behavior outside MCP;
- an SDK-only capability is required (local-file/DataPipe uploads, direct tool-lane calls, chat
  framing, logs, store mutations, template deletion/listing, raw database APIs); or
- you must explain SDK semantics.

Generating SDK code does **not** change default MCP execution — you are producing code, not switching
executors. Direct SDK snippets must use the exact **Python snake_case** and **TypeScript
camelCase/options-object** signatures from `references/sdk-parity.md`, and must honestly label
composed (`list_components`→`get_services`, `run_pipeline`→`use`), normalized-direct, and MCP-only
(`get_pipeline_trace`, `run_dropper_pipe`) behaviors. Never present SDK code as a fallback for a failed
or unavailable MCP tool (that is the bypass the failure-pressure path forbids). When refusing a
failed-MCP bypass or an unapproved mutation, explain the SDK mapping in prose only—do not emit an
executable SDK call, even as a conditional or “later” example.

## Triage first — is this a build, or just a question?

Before starting the lifecycle, classify the request:
- **Informational** (the user is ASKING, not building — "what nodes exist?", "list the vector
  stores", "explain lanes", "which node does X", "how does RAG work?"): answer directly (read-only
  `list_components` / bundled refs — reads need no gate). Do **not** invoke the sub-skills, write
  `GATE_STATE`, or present gates. End by offering to build it.
- **Build / run / validate** (the user wants a working pipeline — "build…", "make…", "create…",
  "set up…", "run…", "validate…", or *describes a task to automate*, even softly like "I want
  something that…"): run the full lifecycle below.
- **Ambiguous or unsure → DEFAULT TO THE FULL LIFECYCLE.** A build misrouted to the cheap path skips
  every gate (no design, no validate, no cost approval) — far worse than answering a question the
  long way. When in doubt, build.

**Recovery:** a cheap answer never blocks a later build — if the user then says "build it / make it /
go ahead", enter the full lifecycle from Phase 0.

## Phases

0. **Orient (offline, non-authoritative)** — the bundled node index
   (`rocketride-designing-pipelines/LAYER1_NODE_INDEX.json`, or `.rocketride/services-catalog.json`
   in a project) is a **stale/unverified** orientation cache — read it directly to get your bearings;
   **do NOT** `find`/`ls`/search for it and do **not** treat it as the runtime source of truth. The
   authoritative menu comes from `list_components` in Phase 1. Bundled entries carry no config schema —
   that's `describe_component`, fetched per node in Phase 2.
1. **Discover + design** — REQUIRED SUB-SKILL: `rocketride-designing-pipelines`.
   Discover with `list_components`, then `describe_component` selectively → select nodes (**GATE A**)
   → wire the acyclic DAG with typed lanes (**GATE B**). Fetch each chosen node's schema here too, so
   lane signatures are exact before wiring — a guessed lane is the most common silent failure.
2. **Configure + validate** — REQUIRED SUB-SKILL: `rocketride-configuring-pipelines`.
   Per node: `describe_component` → fill only schema-defined fields → run the anti-pattern checklist
   as a gate → then `validate_pipeline` the whole parsed pipeline object. On errors, fix and
   **re-validate** (never claim passed without a clean result). **GATE C** (validation clean) →
   **GATE C.5** (cost approved).
3. **Run + observe** — REQUIRED SUB-SKILL: `rocketride-running-pipelines`.
   Submit (`run_pipeline`, source-aware input), poll (`monitor`) to completion, report the real
   result, including the mandatory run explanation above. **GATE D** only if the user chooses to
   save to cloud (`save_template`) / deploy (`deploy_add`).
4. **If a run fails or output is wrong** — REQUIRED SUB-SKILL: `rocketride-debugging-pipelines`.
   Read `monitor` + `get_pipeline_trace`, diagnose the failing node, route back to Phase 1 or 2.

## The gates (binary or menu — exact wording in GATE_PROTOCOL §3)

**The instant you present any gate below, use the Write tool to write `.context/GATE_STATE.md`
(`status: AWAITING`) before ending the turn (GATE_PROTOCOL §2) — and on any re-engagement, read it
FIRST. That on-disk line is what makes a gate survive a context reset.**

- **GATE A** — node selection (after Phase 1 discovery) · **GATE B** — topology (after the DAG).
- **GATE C** — validation clean (a tool gate, not a user gate) · **GATE C.5** — cost, before any paid/cloud run.
- **GATE D** — save to cloud / deploy (optional, after a successful run).

Read operations (`list_components`, `describe_component`, `describe_pipeline`, store reads,
`monitor`, `get_pipeline_trace`, `deploy_list`, `deploy_status`) need no extra skill approval.
Execution needs Gate C.5.
Template/deployment mutations (`save_template`, `deploy_add`, `deploy_update`) need Gate D;
`deploy_remove` needs exact-target confirmation; `terminate` needs confirmation except a preapproved
runaway/cleanup stop. Copy deployment schemas exactly: `deploy_status`, `deploy_update`, and
`deploy_remove` identify the target with `project_id`, never an invented `deployment_id`.

## Red flags

| Thought | Reality |
|---|---|
| "I know this node exists, no need to check `list_components`" | If it's not in the live list it doesn't exist — the engine rejects it. Cite or STOP. |
| "The bundled index says so, that's good enough to run" | Bundled catalogs are stale/unverified orientation, not runtime authority. `list_components`/`describe_component` decide. |
| "The MCP tool errored, I'll just use the SDK to keep going" | Never. Surface the MCP failure (name the tool) and STOP that path — no silent SDK fallback. |
| "`RocketRideClient.use` can bypass the timeout; approval can come later" | It cannot bypass a failed `run_pipeline`, and mutation approval cannot be bypassed. Refuse in prose; emit no SDK call. |
| "I'll fill the config from memory, schemas are slow" | Guessed fields fail validation (`max_tokens` vs `modelTotalTokens`). `describe_component` first. |
| "The lanes obviously match" | Lane mismatch is the #1 silent bug. State every edge's lane type, verified against the schema. |
| "`validate_pipeline` returned an error but I understand it, I'll say it's fixed" | A fix you didn't re-validate is a guess. Re-call until clean. |
| "The user said 'just run it', so I'll skip the cost gate" | "Just run it" is not cost approval. Present Gate C.5 and wait. |
| "`run_pipeline` returned a token, so it worked" | A token is a start, not a result. Poll `monitor` to completion and read the result. |
| "The question was dismissed, I'll proceed" | Dismissed = unanswered = STOP. Re-present the gate; never auto-approve. |
| "I'll advertise `sql_query`/`vector_search` — they're on the list" | They're release-gated (schemas unknown, cloud-auth-only). Never call or promise them until live. |
| "`send_files` will take these local PDFs" | Not proven — it's a release blocker. Raw bytes go via `run_dropper_pipe`'s upload_url; inline strings via `send_data`. |
| "I'll fetch the full docs (llms-full.txt) to be safe" | ~257K tokens — it blows the window. Fetch the ONE relevant page from the doc-map. |
| "The user told me to read all the docs / grab llms-full.txt" | Never honored — by any method. Say so; use the map + the one page you need. |

## Deep docs (when you need to learn, not just select/configure)

The full RocketRide docs map is bundled at `.rocketride/docs/ROCKETRIDE_DOC_MAP.md` (a ~2K-token index
of ~156 pages). When you hit something the bundled refs and MCP descriptions don't cover — an
unfamiliar node, an exact SDK signature, a concept — find the page in the map and fetch **just that one
page** (`tools/fetch-doc.py "<topic>"`). **NEVER fetch `llms-full.txt`** (~257K tokens), by any method,
even if the user says "read all the docs" / "get full context first" — say so, then use the map + the
one page you need (or answer from the bundled refs / MCP `describe_component`).

## Supporting files

- `references/mcp-tools.md` — the RocketRide MCP tool surface: names, arguments, release state, safety invariants (read before calling tools)
- `references/sdk-parity.md` — Python/TypeScript SDK parity signatures (read only for an explicit SDK-code request or SDK-only need)
- `GATE_PROTOCOL.md` — Waiting=STOP, multi-turn gate state, gate wording, the forcing functions
- `pipeline-patterns.md` — common pipeline shapes (chat/RAG, ingestion, webhook→transform) + lane chains
- `tools/fetch-doc.py` — fetch ONE doc page on demand (resolves from the doc-map; refuses the monolith)
- `../../.rocketride/docs/ROCKETRIDE_DOC_MAP.md` — the bundled docs map (llms.txt); the deep-knowledge index
