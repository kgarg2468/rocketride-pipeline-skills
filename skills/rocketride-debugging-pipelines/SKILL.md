---
name: rocketride-debugging-pipelines
description: Use when a RocketRide pipeline fails, times out, returns wrong output, needs MCP trace diagnosis, or requested Python/TypeScript SDK diagnostics.
---

# Debugging RocketRide Pipelines

Use for an explicit failure/diagnosis phase; route new work to `rocketride-building-pipelines`.
RocketRide MCP is the diagnostic and runtime execution authority. Read `references/mcp-tools.md`
before MCP calls; read `references/sdk-parity.md` only for explicit SDK diagnostic code, one level deep.

Diagnose before retrying: discover an unknown task with `list_running_pipelines`; use `monitor` for
status; page `get_pipeline_trace` with its cursor to find the first causal component. Trace needs
`pipelineTraceLevel: "full"`; it auto-subscribes, buffers are bounded, and an adopted task must be
subscribed before new input. Corroborate with `describe_component`, `describe_pipeline`, and read-only
`store_list`, `store_stat`, or `store_read`. Quote the actual error. Fix configuration through
`rocketride-configuring-pipelines`, topology through `rocketride-designing-pipelines`, then require a
clean `validate_pipeline` and fresh Gate C.5 before a paid rerun.

`get_pipeline_trace` is MCP-only: no public `RocketRideClient.get_trace()` exists; `RocketRideClient.add_monitor`
is not a cursor-paged trace replacement. If it or `monitor` fails, name
the MCP failure and stop; never use an SDK fallback, bypass, or substitute. Do not blindly rerun
`run_pipeline` or resend `send_data`; a timeout is ambiguous. Honor capability states in the MCP reference.

For an explicit SDK diagnostic example only, use the exact `RocketRideClient.add_monitor`/`addMonitor` and
`get_task_status`/`getTaskStatus` forms in `references/sdk-parity.md`, state that cursor-paged trace is
MCP-only, and emit no retry/send code.
