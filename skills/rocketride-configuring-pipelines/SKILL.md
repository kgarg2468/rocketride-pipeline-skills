---
name: rocketride-configuring-pipelines
description: Use when an approved RocketRide topology needs schema-grounded configuration, validation repair, or Python or TypeScript SDK code.
---

# Configuring RocketRide Pipelines

Use only for an explicit configuration/validation phase or recovered Gate C state; otherwise route a
new request to `rocketride-building-pipelines`. RocketRide MCP is the runtime execution authority.
Read `references/mcp-tools.md` before MCP work. Read `references/sdk-parity.md` only for explicit SDK
code or SDK-only setup; references are conditional and one level deep.

For each approved node, call `describe_component` lazily and state required fields and conditional
constraints. Fill only schema-defined fields, use `${ROCKETRIDE_*}` for secrets, and keep source
configuration complete. Do not guess fields or use stale bundled indexes. Build a parsed pipeline
object (`components`, literal GUID `project_id`, viewport, version); cloud validation receives that
object inline, never a local-engine filepath.

Call `validate_pipeline`. It is the only v1 validation authority: show errors verbatim, repair only
the affected schema-supported fields, and call it again until `errors == []`; address or explain
warnings. Gate C is clean tool output, not a claim. If MCP validation is unavailable or errors,
surface the exact failure and stop. Never use the RocketRide SDK or `RocketRideClient.validate` as a fallback, bypass, or
substitute, and do not claim the pipeline is clean.

Before execution calculate the cost basis, present Gate C.5, write `.context/GATE_STATE.md` as
`AWAITING`, and stop. Read it first on a later turn; no implicit approval. Hand a clean, approved
object to `rocketride-running-pipelines`.

For requested SDK code, use exact Python snake_case or TypeScript camelCase/options-object shapes from
`references/sdk-parity.md`, map `get_service`/`getService` to `describe_component` and `validate` to
`validate_pipeline`, and include the re-validation loop. It is illustrative code, not recovery from a
failed MCP operation.

For any capability that `references/mcp-tools.md` marks unavailable or unconfirmed, do not advertise,
call, invent, or generate its schema. For an unfamiliar provider, read one mapped doc page, never
`llms-full.txt`.
