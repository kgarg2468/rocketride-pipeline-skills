# RocketRide SDK parity

Pinned public SDKs: Python `1.3.0` and TypeScript `1.3.0`.
- Python import: `from rocketride import RocketRideClient`
- Python lifecycle: `async with RocketRideClient(uri=uri, auth=auth) as client: ...`
- TypeScript import: `import { RocketRideClient } from "rocketride";`
- TypeScript lifecycle: `const client = new RocketRideClient({ uri, auth }); await client.connect(); try { ... } finally { await client.disconnect(); }`
- Client authentication configuration is `auth` in both SDKs, never `apiKey`.
- `auth` is a string in both SDKs. Pass the environment value unchanged; never `JSON.parse` it or construct a credential object.

Canonical parsed pipeline types:

- Both SDKs serialize `PipelineConfig` with `components`, optional `source`, and `project_id`; serialized pipeline keys remain snake_case even in TypeScript.
- Each `PipelineComponent` carries `id`, `provider`, and `config`; data edges are `input` entries with exact `lane` and `from`, while control edges use `classType` and `from`.
- `ServiceDefinition`/`SERVICE_DEFINITION` carry live lanes, invoke slots, and dynamic schema/UI sections. Do not invent configuration from SDK types; MCP `describe_component` remains runtime authority.
- The Python `total=False` TypedDict declarations are looser than TypeScript required fields. Canonical pipeline requirements and MCP validation win over that typing difference.
- `use` returns a start envelope, not a bare token: Python `started = await client.use(...); task_token = started["token"]`; TypeScript `const started = await client.use({...}); const taskToken = started.token`.
- Poll the pinned status shape: Python `status.get("completed")`; TypeScript `status.completed`. `TASK_STATUS` has no `terminal` field.

Read this only to generate explicitly requested SDK code, build an SDK-only test fixture, or explain semantics. Never use it as automatic fallback for MCP failure.

| MCP tool | Classification | Python | TypeScript | Important distinction |
| --- | --- | --- | --- | --- |
| `describe_component` | normalized-direct | `await client.get_service(name)` | `await client.getService(name)` | MCP adds ok/error normalization around one engine service definition. |
| `describe_pipeline` | mcp-synthesized | none | none | No SDK method exists. MCP parses the pipeline and best-effort enriches each provider through get_service/getService. |
| `validate_pipeline` | normalized-direct | `await client.validate(pipeline, source=source)` | `await client.validate({ pipeline, source })` | Python accepts positional pipeline plus keyword source; TypeScript accepts one options object. MCP also loads/unwraps a pipeline object. |
| `monitor` | composed | `await client.get_task_status(task_token)` | `await client.getTaskStatus(taskToken)` | MCP performs bounded repeated polling and returns a normalized terminal/non-terminal snapshot; neither SDK has this bounded monitor method. |
| `list_running_pipelines` | normalized-direct | `await client.list_tasks()` | `await client.listTasks()` | MCP uses the server-authoritative task seam and returns a simple tasks list/count; public SDK list methods use their documented list response envelope. |
| `get_pipeline_trace` | mcp-only | `await client.add_monitor({'token': task_token}, ['flow'])` | `await client.addMonitor({ token: taskToken }, ['flow'])` | There is no SDK pull method. MCP subscribes to push-only FLOW events, buffers at most 32 tokens/500 events each, and pages with since/cursor. |
| `store_read` | normalized-direct | `await client.fs_read_string(path)` | `await client.fsReadString(path)` | MCP exposes only text reads from the approved read-only store subset. |
| `store_list` | normalized-direct | `await client.fs_list_dir(path)` | `await client.fsListDir(path)` | The empty path lists the account-store root. |
| `store_stat` | normalized-direct | `await client.fs_stat(path)` | `await client.fsStat(path)` | MCP preserves the SDK metadata result and normalizes errors. |
| `store_get_url` | normalized-direct | `await client.fs_get_url(path, expires_in=3600, download_name=name)` | `await client.fsGetUrl(path, 3600, name)` | Returned signed URLs are sensitive out-of-band credentials. |
| `sql_query` | release-gated-unconfirmed | none | none | Final cloud-backed mapping and schema are absent. client.database.query is not authority for the future MCP tool. |
| `graph_query` | release-gated-unconfirmed | none | none | Final cloud-backed mapping and schema are absent. Do not reuse the removed implementation or infer a direct SDK equivalent. |
| `vector_search` | release-gated-unconfirmed | none | none | No final MCP schema or public SDK equivalent exists in the approved source. |
| `terminate` | normalized-direct | `await client.terminate(task_token)` | `await client.terminate(taskToken)` | MCP also removes the token from its process-local task registry. |

SDK-only capabilities stay outside automatic MCP workflow: local file/DataPipe uploads, direct tool-lane calls, chat framing, logs, store mutations, template deletion/listing, and raw database APIs.
