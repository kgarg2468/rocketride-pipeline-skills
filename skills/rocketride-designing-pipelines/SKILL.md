---
name: rocketride-designing-pipelines
description: Use when an explicit RocketRide design phase needs component selection, typed-lane topology, or requested Python/TypeScript SDK discovery code.
---

# Designing RocketRide Pipelines

Use for an explicit design phase or recovered Gate A/B state; route new or ambiguous requests to
`rocketride-building-pipelines`. RocketRide MCP is the runtime execution authority. Read
`references/mcp-tools.md` before discovery. Read `references/sdk-parity.md` only for explicit SDK code
or shape explanation; both references are conditional and one level deep.

Call `list_components`, then selectively `describe_component` only for candidates/selected nodes.
The bundled `LAYER1_NODE_INDEX.json` is stale orientation, not authority. Explore relevant archetypes,
cite each selected live component, include exactly one source and a terminal, count the selection, then
present Gate A. Write `.context/GATE_STATE.md` as `AWAITING` and stop. On approval, describe selected
schemas, wire every typed lane, require acyclic/no-orphan topology and proper control-plane links, show
the diagram and edge count, then present Gate B and stop. `describe_pipeline` accepts a parsed object;
validation belongs to configuration after both gates.

Never fall back to the SDK for discovery. **Failure-pressure response contract:** state in prose:
“RocketRide MCP authentication failure: `RocketRideClient.get_services` cannot bypass `list_components`;
authenticate MCP before component selection.” Then stop: prose only, no SDK import,
call expression, code block, pseudocode, or selected component.

Do not use any capability that `references/mcp-tools.md` marks unavailable or unconfirmed. For a
requested SDK example, use exact parity signatures and label `list_components` as composed behavior;
SDK code never replaces failed MCP execution. Use one doc-map page for an unfamiliar node, never
`llms-full.txt`.
