---
name: rocketride-running-pipelines
description: Use when a validated RocketRide pipeline needs execution, bounded observation, cleanup, or requested Python or TypeScript SDK run code.
---

# Running RocketRide Pipelines

Use for an explicit run phase or recovered Gate C.5/D state; route new work to
`rocketride-building-pipelines`. RocketRide MCP is the runtime execution authority. Read
`references/mcp-tools.md` before calls and `references/sdk-parity.md` only for explicit SDK code or an
SDK-only capability; conditional references are one level deep.

Require this exact pipeline to have `validate_pipeline: 0 errors` and fresh approved Gate C.5. Otherwise
return to configuration. Run the parsed pipeline object inline, never a cloud filepath. Before its first
call say: “`run_pipeline` composes `RocketRideClient.use`; a task token means started, not complete.”
Use `pipelineTraceLevel: "full"` when diagnostics are needed. Bounded `monitor` and actual result data,
not a token, establish completion.

Choose input by source using the current ingress classifications in `references/mcp-tools.md`; never
interchange inline data, raw bytes, store references, or SDK-local uploads, and treat returned URLs as
sensitive. On send/result/monitor timeout, state ambiguity and discover with
`list_running_pipelines`, `monitor`, and trace; never resend. Verify artifacts with read-only
`store_list`, `store_stat`, `store_read`, and only necessary sensitive `store_get_url`. Confirm the
exact task before `terminate` unless cleanup was preapproved.

Never use an SDK as a fallback, bypass, or substitute after MCP fails. For an explicit SDK example,
use exact `use`, `send`, `get_task_status`, and `terminate` parity forms; use a finite poll bound, keep
input outside the loop, preserve `${ROCKETRIDE_*}`, and map calls to MCP. No forever loop or blocking
async I/O. After a successful result, present Gate D before `save_template`, `deploy_add`, or
`deploy_update`; `deploy_remove` needs exact-target confirmation. Do not use capabilities that the
current MCP reference marks unavailable or unconfirmed.
