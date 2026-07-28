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
| `list_components` | composed | `await client.get_services()` | `await client.getServices()` | MCP reshapes the services dictionary into stable name/category/summary records. |
| `describe_component` | normalized-direct | `await client.get_service(name)` | `await client.getService(name)` | MCP adds ok/error normalization around one engine service definition. |
| `describe_pipeline` | mcp-synthesized | none | none | No SDK method exists. MCP parses the pipeline and best-effort enriches each provider through get_service/getService. |
| `store_list` | normalized-direct | `await client.fs_list_dir(path)` | `await client.fsListDir(path)` | The empty path lists the account-store root. |
| `store_read` | normalized-direct | `await client.fs_read_string(path)` | `await client.fsReadString(path)` | MCP exposes only text reads from the approved read-only store subset. |
| `store_stat` | normalized-direct | `await client.fs_stat(path)` | `await client.fsStat(path)` | MCP preserves the SDK metadata result and normalizes errors. |
| `load_template` | renamed-direct | `await client.get_template(template_id)` | `await client.getTemplate({ templateId })` | The MCP verb is load while both SDK methods are named get. |
| `sql_query` | release-gated-unconfirmed | none | none | Final cloud-backed mapping and schema are absent. client.database.query is not authority for the future MCP tool. |
| `graph_query` | release-gated-unconfirmed | none | none | Final cloud-backed mapping and schema are absent. Do not reuse the removed implementation or infer a direct SDK equivalent. |
| `vector_search` | release-gated-unconfirmed | none | none | No final MCP schema or public SDK equivalent exists in the approved source. |

SDK-only capabilities stay outside automatic MCP workflow: local file/DataPipe uploads, direct tool-lane calls, chat framing, logs, store mutations, template deletion/listing, and raw database APIs.
