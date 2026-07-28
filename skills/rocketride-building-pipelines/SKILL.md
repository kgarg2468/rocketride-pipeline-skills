---
name: rocketride-building-pipelines
description: Use when a user wants a new or end-to-end RocketRide pipeline, lifecycle execution, deployment choices, or equivalent Python or TypeScript SDK code.
---

# Building RocketRide Pipelines

Use this master skill for a new, ambiguous, or end-to-end request. Route an explicit phase or a
recovered gate state to the matching phase skill. The RocketRide MCP server is the runtime execution
authority. Read `references/mcp-tools.md` before an MCP call; load `references/sdk-parity.md` only
for explicit Python/TypeScript SDK code, an SDK-only capability, node-test setup, or SDK semantics.
References are one level deep: do not chase them recursively.

MCP executes every exposed capability. Never use a RocketRide SDK as a fallback, bypass, or substitute
when MCP authentication, connection, capability, validation, execution, or observation fails. Name the
failed logical MCP tool and stop that path. SDK code is allowed only when explicitly requested and must
map to MCP in comments; it never changes the runtime executor.

## Routing and gates

Read `.context/GATE_STATE.md` first on re-engagement. `AWAITING` means re-present that gate; silence,
headless execution, dismissal, or “continue” is never approval. Write `status: AWAITING` before ending
any gate turn. `GATE_PROTOCOL.md` owns the exact wording.

1. `rocketride-designing-pipelines`: `list_components`, selective `describe_component`, Gate A node
   selection, Gate B typed DAG.
2. `rocketride-configuring-pipelines`: schema-grounded configuration, parsed-object
   `validate_pipeline`, re-validation, Gate C and cost Gate C.5.
3. `rocketride-running-pipelines`: approved run, bounded observation, result, optional Gate D.
4. `rocketride-debugging-pipelines`: status/trace evidence, targeted fix, then re-validate.

Read-only discovery needs no approval. `run_pipeline` requires clean validation and fresh Gate C.5.
`save_template`, `deploy_add`, and `deploy_update` require Gate D; `deploy_remove` requires exact-target
confirmation; `terminate` requires confirmation unless preapproved cleanup. Use `project_id`, never an
invented deployment identifier.

## Non-negotiable execution rules

- Runtime discovery is `list_components`; schema is `describe_component`. Bundled catalogs orient only.
- Cloud calls receive parsed pipeline objects; paths are local-engine-only.
- Before the first run call, state: “`run_pipeline` composes `RocketRideClient.use`; a task token means
  started, not complete.” Validate, run, bounded-monitor, and read the result.
- An ambiguous send/result/monitor timeout is unknown: use `list_running_pipelines`, `monitor`, and
  trace evidence; never resend or duplicate work.
- For file ingress, use the current classifications in `references/mcp-tools.md`; never interchange
  inline data, raw bytes, store references, or SDK-local uploads. Treat all returned URLs as sensitive.
- Honor every capability state in `references/mcp-tools.md`. Do not call an unavailable or unconfirmed
  capability, invent its schema, or claim live proof.

Never place credentials in pipeline text; use `${ROCKETRIDE_*}`. For one unfamiliar topic, use the
doc map and one page, never `llms-full.txt`.
