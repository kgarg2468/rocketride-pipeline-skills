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
| `validate_pipeline` | normalized-direct | `await client.validate(pipeline, source=source)` | `await client.validate({ pipeline, source })` | Python accepts positional pipeline plus keyword source; TypeScript accepts one options object. MCP also loads/unwraps a pipeline object. |
| `run_pipeline` | composed | `await client.use(pipeline=pipeline, pipelineTraceLevel='full')` | `await client.use({ pipeline, pipelineTraceLevel: 'full' })` | MCP owns task-token registration, 120-second seam bounds, normalized errors, optional initial send, and FLOW subscription. |
| `run_dropper_pipe` | mcp-composed | none | none | No direct SDK method. MCP composes use() with task/public-token URL construction for out-of-band raw-byte ingress. |
| `send_data` | normalized-direct | `await client.send(task_token, input_string)` | `await client.send(taskToken, inputString)` | MCP accepts only an inline string and normalizes result/timeouts; SDK send also accepts raw bytes/Uint8Array and data-pipe options. |
| `send_files` | semantic-conflict | `await client.send_files(local_paths, task_token)` | `await client.sendFiles(fileObjects, taskToken)` | The approved MCP contract says store-relative references; both public SDKs upload caller-local content. Current MCP code forwards strings into Python send_files(), which checks local filesystem paths. Live proof is required before release. |
| `monitor` | composed | `await client.get_task_status(task_token)` | `await client.getTaskStatus(taskToken)` | MCP performs bounded repeated polling and returns a normalized terminal/non-terminal snapshot; neither SDK has this bounded monitor method. |
| `get_pipeline_trace` | mcp-only | `await client.add_monitor({'token': task_token}, ['flow'])` | `await client.addMonitor({ token: taskToken }, ['flow'])` | There is no SDK pull method. MCP subscribes to push-only FLOW events, buffers at most 32 tokens/500 events each, and pages with since/cursor. |
| `terminate` | normalized-direct | `await client.terminate(task_token)` | `await client.terminate(taskToken)` | MCP also removes the token from its process-local task registry. |
| `save_template` | normalized-direct | `await client.save_template(template_id, pipeline)` | `await client.saveTemplate({ templateId, pipeline })` | MCP accepts inline pipeline/local-engine filepath and adds the skill approval boundary. |
| `deploy_add` | normalized-direct | `await client.deploy.add(pipeline, schedule=schedule)` | `await client.deploy.add(pipeline, { schedule })` | MCP accepts inline pipeline/local-engine filepath and adds the skill approval boundary. |

SDK-only capabilities stay outside automatic MCP workflow: local file/DataPipe uploads, direct tool-lane calls, chat framing, logs, store mutations, template deletion/listing, and raw database APIs.
