# RocketRide MCP tool reference

Source: `rocketride-server@b6a7bb5939900fe40a092a24276566bd12c7f5ed`. Source-derived registry snapshot: 23/26 tools registered; final live `tools/list` capture is pending.

Use MCP as execution authority. A release-gated tool is unavailable, not permission to call the SDK. Surface missing/auth/connection errors and stop that path.

| Tool | State | Arguments | Purpose |
| --- | --- | --- | --- |
| `validate_pipeline` | registered | `filepath?, pipeline?` | Validate a pipeline against the engine own rules (zero client-side rules -- zero drift). |
| `run_pipeline` | registered | `filepath?, inputs?, pipeline?, pipelineTraceLevel?, source?, threads?, ttl?, use_existing?` | Start a RocketRide pipeline from an inline definition or filepath, returning a task_token. Pass inputs to also send data immediately and get a result back in the same call. |
| `run_dropper_pipe` | registered | `filepath?, pipeline?, pipelineTraceLevel?, source?, threads?, ttl?, use_existing?` | Start a RocketRide pipeline and return two self-contained URLs for getting files in over a separate HTTP data channel (file bytes cannot ride the MCP tool call): upload_url for a programmatic multipart POST, and dropper_url for a human to drag-drop files in a browser. Same inputs as run_pipeline, minus the inline-send path. |
| `send_data` | registered | `input, task_token` | Send data to a running pipeline task (by task_token) and return its result. |
| `send_files` | registered | `files, task_token` | Upload one or more store-relative file paths to a running pipeline task by task_token. |
| `monitor` | registered | `interval?, task_token, timeout?` | Poll a running pipeline task (by task_token) until it reaches a terminal state or the timeout elapses, returning a status snapshot. Long-lived tasks (e.g. webhooks) may never reach a terminal state -- the snapshot returned at timeout has terminal=false. |
| `list_running_pipelines` | registered | `none` | List running pipelines on the connected server with their task tokens, names, and state. Use the tokens with monitor, send_data, or terminate. |
| `get_pipeline_trace` | registered | `since?, task_token` | Drain the per-node trace stream for a task (by task_token): component enter/leave plus per-node trace.error/trace.data -- the granular detail monitor cannot see. Requires the task to run with pipelineTraceLevel (use "full"). Auto-subscribes on first call for a token: for externally-started tasks call once BEFORE sending work, then drain. Pass since (the prior cursor) to page incrementally. |
| `terminate` | registered | `task_token` | Terminate a running pipeline task by task_token -- also the stop-runaway-task path. |
| `store_read` | registered | `path` | Read a text file from the RocketRide store by its store-relative path. |
| `store_list` | registered | `path?` | List entries under a store-relative directory path (default '' = root). |
| `store_stat` | registered | `path` | Get metadata for a store file or directory: exists, type (file|dir), size, modified. |
| `store_get_url` | registered | `download_name?, expires_in?, path` | Get a time-limited signed download URL for a store file -- the out-of-band counterpart to store_read for large files that cannot ride an in-band result. |
| `save_template` | registered | `filepath?, pipeline?, template_id` | Save a pipeline (inline or from filepath) as a reusable template under a template_id. |
| `load_template` | registered | `template_id` | Load a previously saved pipeline template by its template_id. |
| `deploy_add` | registered | `filepath?, pipeline?, schedule?` | Register a pipeline (inline or from filepath) as a deployment, optionally on a cron schedule. |
| `deploy_list` | registered | `none` | List the user's deployments with their status and schedule. |
| `deploy_status` | registered | `project_id` | Get detailed status of one deployment by project_id. |
| `deploy_remove` | registered | `project_id` | Undeploy and remove a deployment by project_id. |
| `deploy_update` | registered | `filepath?, pipeline?, project_id, schedule?` | Update a deployment's pipeline and/or schedule by project_id. |
| `sql_query` | release-gated | `schema pending` | Final cloud-backed schema is not yet present in authoritative source. |
| `graph_query` | release-gated | `schema pending` | Final cloud-backed schema is not yet present in authoritative source. |
| `vector_search` | release-gated | `schema pending` | Final cloud-backed schema is not yet present in authoritative source. |

Safety invariants:

- Canonical cloud calls pass a parsed pipeline object; `filepath` is local-engine-only and server-local.
- `send_data` is inline string input. Raw bytes use `run_dropper_pipe`. `send_files` is reserved for proven store-relative references; the current implementation conflict blocks release.
- Start diagnostics with `pipelineTraceLevel: full`; subscribe before input and page traces with `since`/`cursor`.
- A monitor/result timeout is ambiguous. Discover status/trace; never duplicate a send.
- Query tools require cloud authentication even when the engine is local.
- Treat task/public tokens and signed upload/dropper/download URLs as sensitive.
