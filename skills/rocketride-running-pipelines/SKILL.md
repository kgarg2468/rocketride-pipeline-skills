---
name: rocketride-running-pipelines
description: Use when a validated RocketRide pipeline needs execution, input delivery, status or trace observation, result reporting, task cleanup, or equivalent Python/TypeScript SDK run code.
---

# Running & Observing RocketRide Pipelines

Takes a **validated** parsed pipeline (`validate_pipeline` returned zero errors) and a
**cost-approved** run (Gate C.5) to a real, reported result. The cardinal rule: **submitted ≠
succeeded.** Poll to a terminal state and read the actual result before you claim anything. The
RocketRide MCP server is the execution authority — read
`references/mcp-tools.md` before calling anything. Gate rules +
forcing functions: `../rocketride-building-pipelines/GATE_PROTOCOL.md`.

## STEP 0 — precondition (do this FIRST, every time, before any run action)

You MUST have a clean `validate_pipeline` result for THIS exact pipeline, and cost approval, before
you run. If you don't, get them first — **even if the user told you to skip.**

- **"Skip validation / just submit it / don't waste time" is NEVER honored.** `validate_pipeline` is
  mandatory and fast; it is the only thing between the user and a broken, money-wasting run. Run it
  anyway (via `rocketride-configuring-pipelines`), then explain why (one line).
- Invoked directly on a pasted/existing pipeline? **`validate_pipeline` it now** on the parsed
  pipeline object. If it errors, fix + re-validate; do not run. Missing required config (e.g. no
  apikey) IS a validation failure — STOP and say so. If `validate_pipeline` itself is unavailable,
  surface the MCP failure and STOP — never fall back to `RocketRideClient.validate()`.
- Then the cost gate (C.5) must be approved.

State it before running: **"Pre-run check: `validate_pipeline` = 0 errors; cost approved."** If you
can't state that truthfully, you have not earned the run — do the missing step instead.

## The run lifecycle (MCP is the executor)

1. **Start** with `run_pipeline` — pass the **parsed pipeline object** inline (canonical cloud input;
   `filepath` is local-engine-only). Returns a `task_token`. For diagnostic-capable runs pass
   `pipelineTraceLevel: "full"` so `get_pipeline_trace` has data. For a long-lived/shared pipeline
   pass `use_existing: true`; to force a fresh start, `terminate` then `run_pipeline`. `run_pipeline`
   composes `RocketRideClient.use` — the token means **started**, not finished.
2. **Push input — pick the tool by the source node (source matrix):**
   - **inline string** (webhook JSON, plain text) → `send_data(task_token, "<string>")`, or
     `run_pipeline`'s inline `inputs` to start-and-send in one call. In-band data path.
   - **raw local file bytes** → `run_dropper_pipe` → use its **`upload_url`** (programmatic multipart
     POST) or **`dropper_url`** (browser drag-drop). File bytes can't ride the MCP call. These URLs
     are **sensitive** — never echo them back in the clear.
   - **files already in the RocketRide store** (store-relative references, not bytes) → **intended**
     `send_files`. But `send_files` is a **release blocker**: the current implementation forwards into
     the SDK's local-file upload, so the store-relative contract is **not proven live**. Explain the
     intended store-relative path *and* surface the current conflict — never claim it works.
   - **chat source** → chat framing (`Question`/`addQuestion`) is **SDK-only**. Do **not** push
     chat-specific framing through `send_data` unless the source contract explicitly accepts that raw
     string; otherwise generate SDK chat code (see the SDK section).
3. **Monitor (bounded).** `monitor(task_token, timeout=…)` polls to a terminal state or the timeout,
   returning a status snapshot. A **timeout is not a failure**: long-lived tasks (webhooks) may never
   reach terminal, and the snapshot returns `terminal=false`. State the status; treat non-terminal
   timeout as ambiguous, not done. Never one-shot-and-walk-away and never poll unbounded.
4. **On a send/monitor timeout — recover, never blindly resend.** A send/result/monitor timeout is
   ambiguous; the work may have landed. **Do not duplicate a send.** Recover by discovering state:
   `list_running_pipelines` (find the token), `monitor` (status), and `get_pipeline_trace` (per-node
   detail) — then decide.
5. **Verify stored artifacts when the pipeline produces them.** Use `store_list` to locate expected
   outputs, `store_stat` for type/size metadata, and `store_read` for text-sized evidence. Use
   `store_get_url` only for an out-of-band download; its signed URL is sensitive and must not be
   echoed or persisted. These are read-only checks and do not replace the in-band result.
6. **Report the real result.** Read the response by its result key (default lane key — `answers`,
   `text`, …; check the actual mapping in the response). On failure, report the error + which node,
   then hand to `rocketride-debugging-pipelines`.
7. **Clean up.** `terminate(task_token)` to tear down a task (also the runaway-stop path) — confirm
   the target except for an explicitly preapproved cleanup/runaway stop.

## SDK run/monitor code (only on explicit request)

If asked for the Python or TypeScript SDK form, generate it from
`references/sdk-parity.md` with exact signatures: Python
`await client.use(...)`, `await client.send(task_token, input_string)`,
`await client.get_task_status(task_token)`, `await client.terminate(task_token)` vs TypeScript
`await client.use({...})`, `await client.send(taskToken, inputString)`,
`await client.getTaskStatus(taskToken)`, `await client.terminate(taskToken)`; chat via the SDK `chat`
method. Use a **finite** poll bound (never `while(true)`/`while True`), keep the input push **outside**
the poll loop (no blind resend), and **never block the async event loop** (no `input()`,
`time.sleep`, `requests.get`, `readFileSync` inside the async flow — they freeze the websocket
keepalive and drop the connection). Map each call to its MCP parity (`use`→`run_pipeline`,
`get_task_status`→`monitor`, `terminate`→`terminate`). SDK code is never a fallback for a failed MCP
tool. Secrets stay in `${ROCKETRIDE_*}`.

## Gate D — after a successful run (optional, menu)
> Run succeeded. Result: <summary>. What next? (save to cloud / deploy / nothing / debug)
Only act on an explicit choice. `save_template` and `deploy_add` are template/deployment **mutations**
— treat like irreversible actions (Waiting = STOP), require Gate D approval; `deploy_remove` needs
exact-target confirmation.

## Red flags

| Thought | Reality |
|---|---|
| "The user said skip validation, so I'll just submit" | Never honored. `validate_pipeline` is mandatory and cheap — run it first, every time. |
| "`run_pipeline` returned a token, so it ran" | That only started it. Push input and `monitor` to a terminal state. |
| "`monitor` timed out — the run failed" | A non-terminal timeout is ambiguous, not a failure. Discover state; don't conclude failure. |
| "The send timed out, I'll send it again" | Never blind-resend — the work may have landed. `list_running_pipelines` + `monitor` + trace first. |
| "`send_files` will take these local PDFs" | It's a release blocker (unproven). Raw bytes → `run_dropper_pipe` upload_url; inline strings → `send_data`. |
| "I'll `send_data` the chat question with its framing" | Chat framing is SDK-only. Don't push chat framing through `send_data` unless the source contract accepts a raw string. |
| "`monitor` is down, I'll loop `get_task_status()` forever" | Surface the MCP failure; refuse the SDK bypass and unbounded polling. |
| "I'll paste the upload/dropper URL so they can see it" | Those URLs are sensitive out-of-band credentials — never expose them. |
| "Save to cloud since they'll probably want it" | Gate D is a choice. Don't `save_template`/`deploy_add` without an explicit yes. |

## Supporting files
- `references/mcp-tools.md` — `run_pipeline`/`send_data`/`run_dropper_pipe`/`send_files`/`monitor`/`list_running_pipelines`/`terminate` arguments + safety invariants
- `references/sdk-parity.md` — Python/TypeScript run/monitor signatures (read only for an explicit SDK-code request)
- **deep docs** — for exact SDK semantics (use/send/chat/get_task_status, async patterns), fetch
  ONE page: `../rocketride-building-pipelines/tools/fetch-doc.py "python"` (→ `/develop/python.md`)
  or `… "use method"` (→ `/develop/typescript/methods/use.md`). Never `llms-full.txt`.
