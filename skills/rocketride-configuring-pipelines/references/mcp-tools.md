# RocketRide MCP tool reference

Source: `rocketride-server@b6a7bb5939900fe40a092a24276566bd12c7f5ed`. Source-derived registry snapshot: 23/26 tools registered; final live `tools/list` capture is pending.

Use MCP as execution authority. A release-gated tool is unavailable, not permission to call the SDK. Surface missing/auth/connection errors and stop that path.

| Tool | State | Arguments | Purpose |
| --- | --- | --- | --- |
| `describe_component` | registered | `name` | Describe a single RocketRide component: full metadata, lanes, and config schema. |
| `describe_pipeline` | registered | `filepath?, pipeline?` | Statically describe a pipeline source and components (id, provider, title, classType, inputs). |
| `validate_pipeline` | registered | `filepath?, pipeline?` | Validate a pipeline against the engine own rules (zero client-side rules -- zero drift). |
| `store_list` | registered | `path?` | List entries under a store-relative directory path (default '' = root). |
| `store_read` | registered | `path` | Read a text file from the RocketRide store by its store-relative path. |
| `load_template` | registered | `template_id` | Load a previously saved pipeline template by its template_id. |

Safety invariants:

- Canonical cloud calls pass a parsed pipeline object; `filepath` is local-engine-only and server-local.
- `send_data` is inline string input. Raw bytes use `run_dropper_pipe`. `send_files` is reserved for proven store-relative references; the current implementation conflict blocks release.
- Start diagnostics with `pipelineTraceLevel: full`; subscribe before input and page traces with `since`/`cursor`.
- A monitor/result timeout is ambiguous. Discover status/trace; never duplicate a send.
- Query tools require cloud authentication even when the engine is local.
- Treat task/public tokens and signed upload/dropper/download URLs as sensitive.
