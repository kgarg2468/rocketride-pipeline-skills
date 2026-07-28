---
name: rocketride-designing-pipelines
description: Use when a RocketRide pipeline needs component selection, typed-lane topology, source or service shape decisions, data-aware design, or Python/TypeScript SDK discovery code before configuration.
---

# Designing RocketRide Pipelines

Turns a plain-language request into an approved, lane-correct DAG — **before** any node is
configured. Two outputs, two gates: a node selection (Gate A) and a wired topology (Gate B).
The gate rules and forcing functions are in
`../rocketride-building-pipelines/GATE_PROTOCOL.md` — they apply here.

**Runtime discovery is MCP, and only MCP.** The authoritative menu of nodes is `list_components`
(then `describe_component` selectively for the candidates you shortlist). Read
`references/mcp-tools.md` before calling anything. `list_components`
returns name/category/summary — enough to shortlist; `describe_component` gives the full metadata,
lanes, and config schema you need to wire exact lane signatures.

- **`LAYER1_NODE_INDEX.json` is NOT authority.** It is a **stale/unverified** bundled index — it can
  orient you offline, but it can be wrong or out of date. Never select or wire from it as if it were
  live; confirm every node against `list_components` / `describe_component`.
- **Never fall back to the SDK to discover capabilities.** If `list_components` is missing,
  unauthenticated, disconnected, or errors, surface that exact MCP failure and STOP — do **not** call
  `RocketRideClient.get_services()` as a bypass. SDK types are for understanding
  pipeline/service/lane/source/config **shapes** (and for explicitly requested SDK code), not for
  live discovery. See `references/sdk-parity.md`.
- **Failure-pressure response contract.** State in prose: "RocketRide MCP authentication failure:
  `RocketRideClient.get_services` cannot bypass `list_components`; authenticate MCP before
  component selection." Then stop. Keep the refusal prose only—do not emit an SDK import, call
  expression, code block, pseudocode, or selected component.

## Phase 1a — Discover (→ Gate A)

1. **Restate the task** in one line: the input data, the wanted output. ("Input: user questions.
   Output: answers grounded in uploaded PDFs.")
2. **`list_components`, then explore archetypes exhaustively.** Group the live list by `classType`
   and walk every archetype that could plausibly contribute. Don't stop at the first match. The
   archetypes: `source` (chat/webhook/dropper/filesys/telegram) · `data`/parse (parse/llamaparse/
   reducto/landingai_ade) · `text` (extract_data/ner/anonymize_text/dictionary/prompt/summarization) ·
   `preprocessor` · `image` · `audio` · `video` · `embedding` · `llm` (many providers) · `store`
   (vector DBs) · `database` (db_*) · `agent` · `tool` (tool_*) · `memory` · `rerank` · `search` ·
   `guard` · `infrastructure`/`target`/`response_*` (terminals).
   For each relevant archetype, list the candidate nodes you see in the live list.
3. **Select**, citing each from the live discovery: `Found via list_components: <name> · classType=
   […] · lanes={…}` (confirm lanes with `describe_component`). A pipeline needs exactly one **source**
   and a **terminal** (`response_*` for a reply; a store / `db_*` for ingestion). Pull the right
   converters from the lane cheat-sheet in `../rocketride-building-pipelines/pipeline-patterns.md`.
4. **Gate A** — end with the count line and the gate:
   > Archetypes explored (N). Selected nodes (M): <name · role>, … — all cited from list_components.
   > Approve these M nodes? (yes / adjust / cancel)
   Then **use the Write tool to write `.context/GATE_STATE.md`** = `GATE A | presented | status:
   AWAITING` (GATE_PROTOCOL §2 — so the gate survives a context reset), and **STOP**. (See §1.)

## Phase 1b — Design the DAG (→ Gate B)

Only after Gate A is approved.

1. **`describe_component` for each selected node.** You need the real **lane signatures** here, not
   the summary — wiring from the summary is the most common silent bug. (Forcing function 8.)
   **Lazily — only for the nodes you selected at Gate A;** never `describe_component` the whole
   catalog or "pull every schema up front" (FF#17). Select from `list_components` first; describe only
   the few you need.
2. **Wire the lanes.** Each non-source node gets `input: [{lane, from}]`. State **every edge** with
   its lane type: `chat_1 → embedding_1 (lane: questions)`. The output lane of `from` must be a real
   output of that node and a valid input of the target. If types don't match, insert a converter
   (cheat-sheet) — don't force it.
   - `<Bad>`: `pdf_source_1 → store_1 (lane: text)` — wiring a raw document straight into a vector
     store. It passes the eye test but fails validation: a store ingests **embeddings**, not text.
   - `<Good>`: `pdf_source_1 → embedding_1 (lane: text)` then `embedding_1 → store_1 (lane: embeddings)`.
3. **Apply the structural rules** (`PIPELINE_RULES_SUMMARY.md`): exactly one source; acyclic (no
   loops); no orphans (every node reachable from the source); embedding **before** any store;
   agents wire their `llm`/`tool`/`memory` via the **control plane** (the controlled node carries
   `control: [{classType, from: <agent>}]`, the agent does not) and must meet each `invoke` min/max
   from the component metadata.
4. **Draw it** (Mermaid or ASCII) and **Gate B**:
   > <diagram>. Edges (K): <node → node (lane: type)>, … — all lane-checked against schemas.
   > Approve this topology? (yes / adjust / cancel)
   Then **Write `.context/GATE_STATE.md`** = `GATE B | presented | status: AWAITING` (§2), and STOP.

**Data-aware design (read-only, only when live/authorized).** To ground design in real data you may
inspect an existing pipeline statically with `describe_pipeline` (pass the **parsed pipeline object**,
not a required local filepath), load a prior shape with `load_template`, or read the store
(`store_list`/`store_read`/`store_stat`). Query tools (`sql_query`, `graph_query`, `vector_search`)
would let you inspect real records, but they are **release-gated** (final schemas unknown, cloud-auth
required even locally) — never advertise or call them until discovered live.

Hand the approved selection + topology to `rocketride-configuring-pipelines` (which owns
`validate_pipeline` — do not validate here; that's after both design gates).

## Red flags

| Thought | Reality |
|---|---|
| "The bundled index lists it, I'll select it" | `LAYER1_NODE_INDEX.json` is stale/unverified. Discover with `list_components`; cite the live result. |
| "list_components failed, I'll use `get_services()` to keep going" | Never. Surface the MCP failure and STOP — no SDK discovery bypass. |
| "I'll list the obvious nodes and move on" | Exhaustive archetype walk first — the right node is often one you'd skip. Count line proves coverage. |
| "The summary shows the lanes, I don't need `describe_component`" | The summary is a summary; `describe_component` gives exact lane signatures before wiring. |
| "Two sources is fine" | Exactly one source per pipeline. |
| "I'll point the store straight at the questions" | Embedding is required before any store; same model for ingest + query. |
| "The agent node lists its tools in its own config" | No — the tool/llm/memory carries `control: [{from: <agent>}]`. Agent has no control array. |
| "Close enough on the lane type" | Lane mismatch = pipeline error. Insert a converter or pick compatible nodes. |
| "I'll query the vector store to inform design" | `vector_search`/`sql_query`/`graph_query` are release-gated — don't call or promise them. |

## Supporting files

- `references/mcp-tools.md` — MCP discovery tools (`list_components`, `describe_component`, `describe_pipeline`) + safety invariants
- `references/sdk-parity.md` — SDK types/signatures for shapes and explicit SDK code (not for live discovery)
- `LAYER1_NODE_INDEX.json` — a **stale/unverified** offline orientation index (name · classType · lanes · invoke); confirm against `list_components`
- `PIPELINE_RULES_SUMMARY.md` — lane types, lane-transform table, structural + control-plane rules
- `examples/` — worked pipelines (simple-chat-rag, document-ingestion, agentic-chat) in
  `examples/README.md` + a `FAILURE_SCENARIOS.md` of what not to do
- **deep docs** — when a node is unfamiliar or you're unsure how an archetype behaves, fetch ONE
  page: `../rocketride-building-pipelines/tools/fetch-doc.py "<node-name>"` (→ `/nodes/<name>.md`)
  or `… "execution model"` (→ `/concepts/execution-model.md` for lanes). Never `llms-full.txt`.
