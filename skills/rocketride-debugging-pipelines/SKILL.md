---
name: rocketride-debugging-pipelines
description: Use when a RocketRide pipeline fails, times out, disconnects, or returns wrong or empty output, or when the user requests MCP trace diagnosis or Python/TypeScript SDK diagnostic code.
---

# Debugging RocketRide Pipelines

Diagnose, don't guess. A failed run has a real cause in the status/trace; find it, then route the
fix to the right phase. No re-running or resending until the cause is identified, the fix is
validated, and any required Gate C.5 approval is fresh. The RocketRide MCP server is the diagnostic
authority — read `references/mcp-tools.md` before calling anything.

## Evidence order (walk it top to bottom; stop when you've found the first cause)

1. **Discover the token if you don't have it.** `list_running_pipelines` returns running tasks with
   their `task_token` + name/state — use it to find the task to inspect.
2. **Read status.** `monitor(task_token)` → the terminal/non-terminal snapshot with `state`,
   error/warning counts, exit info. Quote the actual error verbatim — don't paraphrase. `monitor` is
   task-level state only; it does **not** show per-node detail.
3. **Read the trace, paged.** `get_pipeline_trace(task_token, since=<cursor>)` drains the per-node
   FLOW stream (component enter/leave, per-node `trace.error`/`trace.data`) — the granularity
   `monitor` can't see. It **requires the run to have used `pipelineTraceLevel: "full"`**. It
   **auto-subscribes on first call for a token**, and buffers are **bounded** (events before
   subscription are lost) — so for an **adopted / externally-started** task, call `get_pipeline_trace`
   **once BEFORE sending any work**, then drain. Page incrementally with `since` (the prior cursor);
   don't assume one call returns everything.
4. **Find the first causal node.** In the trace, the **first** node whose op shows an error or whose
   output is empty/wrong is the failure point. Downstream errors are usually consequences — fix the
   first, not the last.
5. **Corroborate with descriptions / store evidence.** `describe_component` (is the config field
   real?) and `describe_pipeline` (does the parsed topology match intent?); read-only store checks
   (`store_read`/`store_list`/`store_stat`) for data evidence. Query tools (`sql_query`,
   `graph_query`, `vector_search`) are **release-gated** — don't call or promise them.
6. **Validate the targeted fix.** After the fix, `validate_pipeline` must return zero errors before
   any rerun. **Do not rerun (`run_pipeline`) or resend (`send_data`) until the fix validates** — and
   if the rerun is a paid/cloud run, a **fresh Gate C.5** approval is required.

## MCP-only trace boundary — never switch to the SDK because MCP failed

`get_pipeline_trace` is **MCP-only**: there is **no public SDK `get_trace()`**. It is composed from
`RocketRideClient.add_monitor({'token': task_token}, ['flow'])` (TS `addMonitor(...)`) subscribing to
push-only FLOW events, buffered MCP-side with `since`/cursor paging — but that subscription seam is
not a public paged-trace API you can call as a substitute. If `get_pipeline_trace` (or `monitor`) is
unavailable, unauthenticated, or errors, **surface the MCP failure and STOP** — do not invent
`RocketRideClient.get_trace()`, and do not fetch the trace "some other way" through the SDK. You may
**explain** the underlying SDK connection/task/FLOW/DataPipe semantics; you may not **switch execution
to the SDK** because MCP failed.

## Classify the cause (see `ERROR_TABLE.md`)

- **Config** — bad/missing field, wrong API key, wrong model name → fix in
  `rocketride-configuring-pipelines` (re-`describe_component`, re-`validate_pipeline`).
- **Wiring/lane** — lane mismatch, missing converter, wrong source method → fix in
  `rocketride-designing-pipelines` (re-wire), then re-configure + re-validate.
- **Runtime** — event-loop blocked (`Connection closed`/timeout), `Pipeline already running`,
  blocking I/O, wrong source tool (`send_files` for raw bytes) → fix the run path in
  `rocketride-running-pipelines`.
- **Data** — empty/garbage input, wrong response key (`KeyError`) → check input + the result mapping.

## SDK diagnostic code (only on explicit request)

If asked for the Python or TypeScript SDK diagnostic form, generate it from
`references/sdk-parity.md`: Python `await client.add_monitor(...)`,
`await client.get_task_status(task_token)` vs TypeScript `await client.addMonitor(...)`,
`await client.getTaskStatus(taskToken)`. State explicitly that `get_pipeline_trace` is **MCP-only**
with cursor/paging behavior **not** exposed as a public SDK `get_trace`, map `get_task_status`→
`monitor`, require `validate_pipeline` before any `run_pipeline` retry, and **do not** rerun or resend
in the diagnostic code. SDK code is never a fallback for a failed MCP tool.

## Common diagnoses (full table in ERROR_TABLE.md)
- `Connection closed` / `Websocket closed unexpectedly` → **event loop blocked by sync I/O** (most
  common runtime failure) — fix the run code, not the pipeline.
- `Component not found` → misspelled `provider`; check `list_components`/`describe_component`.
- `Lane not supported` → lane mismatch; add a converter or pick compatible nodes.
- `KeyError: '<key>'` → response key vs `laneName` mismatch; read the result mapping.
- `Pipeline already running` → `use_existing: true` or `terminate` first.
- `Invalid API key` / `project_id must be a GUID` → config fix.

## Red flags

| Thought | Reality |
|---|---|
| "I'll just re-run, maybe it works" | Find the cause first, then validate the fix. Blind re-runs cost money and teach nothing. |
| "The last node errored, fix that node" | The **first** failing node in the trace is usually the cause; later errors cascade. |
| "`get_pipeline_trace` is down, I'll pull the trace via the SDK" | It's MCP-only — no public `get_trace()`. Surface the failure and STOP; no SDK bypass. |
| "One `get_pipeline_trace` call is the whole story" | Buffers are bounded and paged. Subscribe before input for adopted tasks; page with `since`. |
| "Connection dropped — the engine is flaky" | Almost always a blocked event loop (sync I/O in async code), not the engine. |
| "I'll paraphrase the error" | Quote it verbatim — the exact message maps to the exact fix. |
| "Fixed it, re-running" | Re-`validate_pipeline` after any fix; a paid rerun also needs fresh Gate C.5. |

## Supporting files
- `references/mcp-tools.md` — `monitor`/`get_pipeline_trace`/`list_running_pipelines` arguments, trace/cursor semantics, safety invariants
- `references/sdk-parity.md` — SDK diagnostic signatures + the MCP-only trace boundary (read only for an explicit SDK-code request)
- `ERROR_TABLE.md` — error message → cause → owning phase → fix
- **deep docs** — for failure modes the table doesn't cover, fetch ONE page:
  `../rocketride-building-pipelines/tools/fetch-doc.py "error handling"`
  (→ `/concepts/error-handling.md`) or `… "observability"` (→ `/protocols/websocket/observability.md`).
  Never `llms-full.txt`.
