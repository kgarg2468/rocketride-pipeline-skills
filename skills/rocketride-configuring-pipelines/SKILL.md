---
name: rocketride-configuring-pipelines
description: Use when an approved RocketRide pipeline topology needs component configuration, schema-grounded validation, validation-error repair, or a Python or TypeScript SDK representation.
---

# Configuring & Validating RocketRide Pipelines

Takes an approved topology (from `rocketride-designing-pipelines`) to a **validated** parsed pipeline
object ready to run. Reliability comes from tools and a checklist, not cleverness:
`describe_component` → fill only real fields → checklist gate → `validate_pipeline` → re-validate until
clean. The RocketRide MCP server is the execution authority — read
`references/mcp-tools.md` before calling anything. Gate rules +
forcing functions: `../rocketride-building-pipelines/GATE_PROTOCOL.md`.

## Step 1 — Configure each node (schema-driven, one at a time)

For every node in the approved topology, in order:

1. **`describe_component <name>`** for the node's schema (L2). Never configure from memory. (Forcing
   function 5.) Fetch **one node at a time** — never bulk-describe every component (FF#17). If you
   already described this node while designing (Phase 1b) this session, reuse that schema; describe
   again only on a real gap. If `describe_component` is missing, unauthenticated, or errors, surface
   the MCP failure and STOP — do not configure from memory or the stale bundled index.
2. **State what the schema says** before filling: the **required** fields, any **conditional**
   rules in prose ("if `batch_size` set, `max_batch_wait_ms` is required"), and the profile shape
   for LLM/embedding/store nodes. (Forcing function 10.)
3. **Fill only fields the schema defines.** Use `${ROCKETRIDE_*}` env references for secrets —
   never literal keys. LLM/embedding/store nodes use a profile block:
   ```json
   "config": { "profile": "openai-5", "openai-5": { "apikey": "${ROCKETRIDE_OPENAI_KEY}" }, "parameters": {} }
   ```
   Source nodes need the full source config, not `{}`:
   `{ "hideForm": true, "mode": "Source", "parameters": {}, "type": "<provider>" }`.

   The block above is the `<Good>` shape. The `<Bad>` shape — guessed from memory — fails validation
   and leaks a key:
   ```json
   "config": { "model": "gpt-5", "apikey": "sk-abc123...", "max_tokens": 4096 }
   ```
   Three bugs in one line: a **literal key** (must be `${ROCKETRIDE_*}`), **no `profile` wrapper**,
   and **`max_tokens` is not a real field** (the schema calls it `modelTotalTokens`). Describe the
   component, then copy the `<Good>` shape — never type config from memory.
4. **Run the 9-point checklist as a gate** (full list in `PIPELINE_ANTIPATTERNS.md`). State each
   item yes/no for this node before moving on — do not skip and claim "applied":
   > Node `<id>`: 1 ext✓ 2 components-order✓ 3 literal-guid✓ 4 source-match✓ 5 unique-id✓
   > 6 input-array✓ 7 lane-types✓ 8 acyclic/no-orphan✓ 9 ROCKETRIDE_ env✓

## Step 2 — Assemble & validate (→ Gate C)

1. **Assemble** the parsed pipeline object: `components` first (each with `id`, `provider`, `config`,
   and `input` for non-source nodes; `control` on controlled nodes), then a **literal-GUID**
   `project_id`, `viewport`, `version: 1`. This is the canonical cloud input — a **parsed pipeline
   object** passed inline, not a local `filepath` (filepath is local-engine-only, server-local).
2. **`validate_pipeline`** on the parsed pipeline object (L3) — the engine's own rules, zero
   client-side drift. Returns `{errors, warnings}`.
   - **MCP `validate_pipeline` is the only validation authority in v1.** If it is unavailable,
     unauthenticated, disconnected, or errors, **surface that and STOP** — do **not** call
     `RocketRideClient.validate()` as a fallback, and do **not** claim the pipeline is clean. There is
     no static/shim substitute in the runtime path; the legacy `tools/*.py` linters are offline
     orientation only, never a fallback for a failed MCP validation.
3. **The re-validation loop** (Forcing function 11): if `errors` is non-empty, show them
   **verbatim**, fix the offending node (loop back to Step 1 for that node — don't restart design),
   then **call `validate_pipeline` again**. Repeat until `errors == []`. Never write "validation
   passed" without a clean result in hand. Address warnings or explain why each is acceptable.
4. **Gate C** is a tool gate, not a user gate — it is "passed" only when `validate_pipeline` returns
   zero errors. Quote it: `validate_pipeline(): 0 errors, K warnings`.

## Step 3 — Cost approval (→ Gate C.5)

Before handing off to run, estimate cost and gate it (GATE_PROTOCOL §5):
- Count paid/LLM nodes × expected calls × rough token cost; note if it runs on cloud compute
  (billed to the wallet) vs the user's own dev keys locally.
- **Gate C.5:**
  > This run will cost ≈ $X (<basis>). Approve this run? (yes / no)
  Then **Write `.context/GATE_STATE.md`** = `GATE C.5 | presented | status: AWAITING` (§2), and STOP
  and wait. "Just run it" earlier is not cost approval. A tiny local test on the user's own key can
  be a one-line confirm; cloud/large runs always gate.

Hand the validated parsed pipeline to `rocketride-running-pipelines`.

## SDK representation (only on explicit request)

If the user explicitly asks for the Python or TypeScript SDK form of the configured/validated
pipeline, generate it from `references/sdk-parity.md`, preserving the
exact **Python snake_case** (`client.get_service(name)`, `client.validate(pipeline, source=source)`)
vs **TypeScript camelCase/options-object** (`client.getService(name)`,
`client.validate({ pipeline, source })`) signatures. Include the re-validation loop, and label the
MCP parity honestly. Producing SDK code is not a switch of executor and is never a fallback for a
failed MCP tool. When refusing a failed-MCP validation bypass, name the SDK mapping in prose only;
do not emit executable SDK syntax or a “not executed” code block.

If `validate_pipeline` is unavailable, unauthenticated, or errors, use this mandatory refusal shape
and then STOP:

1. Report the exact MCP tool failure.
2. State this in prose: "`RocketRideClient.validate` is the corresponding SDK method, but it cannot
   bypass RocketRide MCP, so I will not call it."
3. State that the pipeline remains unvalidated and cannot advance to execution.

Do not include an SDK import, method-call expression, code fence, pseudocode, workaround, or
“here is what I would call” example in that refusal. An explicit SDK-code request does not override
this rule when it is presented as recovery from a failed MCP validation.

**Query tools are release-gated.** If the user asks to configure or use `sql_query`, `graph_query`,
or `vector_search`, state that they are **release-gated** RocketRide MCP tools (final schemas unknown,
cloud-auth required even with a local engine) with no public SDK mapping — do not advertise them as
live, generate their code, or promise them until discovered live. Whenever the request mentions one
of these tool names—even to say not to generate it—include that explicit release-gated/no-public-SDK
status instead of silently omitting code.

## Red flags

| Thought | Reality |
|---|---|
| "I'll set apikey/model from what I remember" | `describe_component`; field names differ per provider (`modelTotalTokens`, profile keys). |
| "Required fields only; prose constraints are optional" | Conditional rules ("if X then Y") are required too — state and satisfy them. |
| "I'll run the checklist once at the end" | Per node, as a gate, stated yes/no. A checklist skimmed once is a checklist skipped. |
| "`validate_pipeline` is down, I'll just call `client.validate()`" | Never. Surface the MCP failure and STOP — no SDK validation fallback, no "it's clean" claim. |
| "`validate_pipeline` erred but I fixed it in the text" | A fix you didn't re-validate is a guess. Re-call `validate_pipeline` until errors == []. |
| "I'll pass a filepath to validate" | Canonical input is the parsed pipeline object inline; filepath is local-engine-only. |
| "Zero errors but warnings — ship it" | Read each warning; fix or justify. Warnings are often the real bug. |
| "Hardcode the key just for the test" | Never. `${ROCKETRIDE_*}` always; literal keys leak and break substitution. |
| "The user wants `vector_search` config" | It's release-gated with no SDK mapping — don't configure or promise it. |
| "Skip the cost gate, it's a small run" | Present Gate C.5 regardless; let the user decide. |

## Supporting files

- `references/mcp-tools.md` — `describe_component` / `validate_pipeline` arguments, release-gated query tools, safety invariants
- `references/sdk-parity.md` — Python/TypeScript signatures (read only for an explicit SDK-code request)
- `PIPELINE_ANTIPATTERNS.md` — the real common mistakes, the 9-point checklist, the error table
- **deep docs** — for provider-specific config nuance/profiles the schema alone doesn't explain,
  fetch the node's doc page: `../rocketride-building-pipelines/tools/fetch-doc.py "<node-name>"`
  (→ `/nodes/<name>.md`). The schema gives exact fields; the page gives the why. Never `llms-full.txt`.
