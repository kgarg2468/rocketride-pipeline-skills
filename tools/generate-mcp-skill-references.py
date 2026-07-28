#!/usr/bin/env python3
"""Generate concise per-skill MCP and conditional SDK references."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
SKILL_TOOLS = {
    "rocketride-building-pipelines": (
        "list_components",
        "describe_component",
        "validate_pipeline",
        "run_pipeline",
        "run_dropper_pipe",
        "send_data",
        "send_files",
        "monitor",
        "get_pipeline_trace",
        "terminate",
        "save_template",
        "deploy_add",
    ),
    "rocketride-designing-pipelines": (
        "list_components",
        "describe_component",
        "describe_pipeline",
        "store_list",
        "store_read",
        "store_stat",
        "load_template",
        "sql_query",
        "graph_query",
        "vector_search",
    ),
    "rocketride-configuring-pipelines": (
        "describe_component",
        "describe_pipeline",
        "validate_pipeline",
        "store_list",
        "store_read",
        "load_template",
    ),
    "rocketride-running-pipelines": (
        "validate_pipeline",
        "run_pipeline",
        "run_dropper_pipe",
        "send_data",
        "send_files",
        "monitor",
        "list_running_pipelines",
        "get_pipeline_trace",
        "terminate",
        "store_read",
        "store_list",
        "store_stat",
        "store_get_url",
        "save_template",
        "load_template",
        "deploy_add",
        "deploy_list",
        "deploy_status",
        "deploy_remove",
        "deploy_update",
        "sql_query",
        "graph_query",
        "vector_search",
    ),
    "rocketride-debugging-pipelines": (
        "describe_component",
        "describe_pipeline",
        "validate_pipeline",
        "monitor",
        "list_running_pipelines",
        "get_pipeline_trace",
        "store_read",
        "store_list",
        "store_stat",
        "store_get_url",
        "sql_query",
        "graph_query",
        "vector_search",
        "terminate",
    ),
}


def _args(schema: dict | None) -> str:
    if not schema:
        return "schema pending"
    required = schema.get("required", [])
    properties = schema.get("properties", {})
    values = []
    for name in properties:
        values.append(name if name in required else f"{name}?")
    return ", ".join(values) if values else "none"


def _mcp_reference(skill: str, tools_snapshot: dict, parity_snapshot: dict) -> str:
    live = {tool["name"]: tool for tool in tools_snapshot["tools"]}
    parity = {tool["mcp_tool"]: tool for tool in parity_snapshot["tools"]}
    has_live_capture = bool(
        tools_snapshot.get("acceptance_evidence", {}).get("live_tools_list")
    )
    if has_live_capture:
        observation = (
            f"Live `tools/list` capture: {tools_snapshot['observed_live_count']}/26 tools."
        )
    else:
        observation = (
            f"Source-derived registry snapshot: {tools_snapshot['observed_registry_count']}/26 tools "
            "registered; final live `tools/list` capture is pending."
        )
    lines = [
        "# RocketRide MCP tool reference",
        "",
        f"Source: `rocketride-server@{tools_snapshot['source']['commit']}`. {observation}",
        "",
        "Use MCP as execution authority. A release-gated tool is unavailable, not permission to call the SDK. "
        "Surface missing/auth/connection errors and stop that path.",
        "",
        "| Tool | State | Arguments | Purpose |",
        "| --- | --- | --- | --- |",
    ]
    for name in SKILL_TOOLS[skill]:
        state = parity[name]["release_state"]
        if state == "live" and not has_live_capture:
            state = "registered"
        schema = live.get(name, {}).get("inputSchema")
        description = live.get(name, {}).get(
            "description", "Final cloud-backed schema is not yet present in authoritative source."
        )
        lines.append(f"| `{name}` | {state} | `{_args(schema)}` | {description} |")
    lines.extend(
        [
            "",
            "Safety invariants:",
            "",
            "- Canonical cloud calls pass a parsed pipeline object; `filepath` is local-engine-only and server-local.",
            "- `send_data` is inline string input. Raw bytes use `run_dropper_pipe`. `send_files` is reserved for proven store-relative references; the current implementation conflict blocks release.",
            "- Start diagnostics with `pipelineTraceLevel: full`; subscribe before input and page traces with `since`/`cursor`.",
            "- A monitor/result timeout is ambiguous. Discover status/trace; never duplicate a send.",
            "- Query tools require cloud authentication even when the engine is local.",
            "- Treat task/public tokens and signed upload/dropper/download URLs as sensitive.",
            "",
        ]
    )
    return "\n".join(lines)


def _sdk_reference(
    skill: str,
    parity_snapshot: dict,
    python_snapshot: dict,
    typescript_snapshot: dict,
) -> str:
    parity = {tool["mcp_tool"]: tool for tool in parity_snapshot["tools"]}
    versions = parity_snapshot["sdk_versions"]
    python_package = python_snapshot["package"]["name"]
    typescript_package = typescript_snapshot["package"]["name"]
    python_types = {item["name"]: item for item in python_snapshot["types"]}
    typescript_types = {item["name"]: item for item in typescript_snapshot["types"]}
    python_classes = {item["name"]: item for item in python_snapshot["classes"]}
    typescript_classes = {item["name"]: item for item in typescript_snapshot["classes"]}

    def method_signature(classes: dict, class_name: str, key: str, method: str) -> str:
        for item in classes[class_name][key]:
            if item["name"] == method:
                return item["signature"]
        raise ValueError(f"SDK surface is missing {class_name}.{method}")

    python_use = method_signature(
        python_classes, "ExecutionMixin", "public_methods", "use"
    )
    python_chat = method_signature(
        python_classes, "ChatMixin", "public_methods", "chat"
    )
    python_add_question = method_signature(
        python_classes, "Question", "public_methods", "addQuestion"
    )
    python_pipe = method_signature(
        python_classes, "DataMixin", "public_methods", "pipe"
    )
    python_pipe_open = method_signature(
        python_classes, "DataPipe", "public_methods", "open"
    )
    python_pipe_write = method_signature(
        python_classes, "DataPipe", "public_methods", "write"
    )
    python_pipe_close = method_signature(
        python_classes, "DataPipe", "public_methods", "close"
    )
    typescript_use = method_signature(
        typescript_classes, "RocketRideClient", "public_members", "use"
    )
    typescript_chat = method_signature(
        typescript_classes, "RocketRideClient", "public_members", "chat"
    )
    typescript_add_question = method_signature(
        typescript_classes, "Question", "public_members", "addQuestion"
    )
    typescript_pipe = method_signature(
        typescript_classes, "RocketRideClient", "public_members", "pipe"
    )
    typescript_pipe_open = method_signature(
        typescript_classes, "DataPipe", "public_members", "open"
    )
    typescript_pipe_write = method_signature(
        typescript_classes, "DataPipe", "public_members", "write"
    )
    typescript_pipe_close = method_signature(
        typescript_classes, "DataPipe", "public_members", "close"
    )
    if not all(
        (
            "Dict[str, Any]" in python_use,
            "*, token: str, question: Question" in python_chat,
            "question: str" in python_add_question,
            "{ token: string }" in typescript_use,
            "options: { token: string; question: Question;" in typescript_chat,
            "question: string" in typescript_add_question,
            "pipe(self, token: str" in python_pipe,
            "open(self) -> 'DataMixin.DataPipe'" in python_pipe_open,
            "write(self, buffer: bytes) -> None" in python_pipe_write,
            "close(self) -> PIPELINE_RESULT" in python_pipe_close,
            "pipe(token: string" in typescript_pipe,
            "open(): Promise<DataPipe>" in typescript_pipe_open,
            "write(buffer: Uint8Array): Promise<void>" in typescript_pipe_write,
            "close(): Promise<PIPELINE_RESULT | undefined>" in typescript_pipe_close,
        )
    ):
        raise ValueError("pinned use/chat/Question/DataPipe SDK shapes changed")
    python_config_fields = {
        field["name"] for field in python_types["RocketRideClientConfig"]["fields"]
    }
    typescript_config_members = set(
        typescript_types["RocketRideClientConfig"]["members"]
    )
    if not {"uri", "auth"} <= python_config_fields or not {
        "uri?: string",
        "auth?: string",
    } <= typescript_config_members:
        raise ValueError("SDK client configuration no longer supports the pinned uri/auth lifecycle")
    lines = [
        "# RocketRide SDK parity",
        "",
        f"Pinned public SDKs: Python `{versions['python']}` and TypeScript `{versions['typescript']}`.",
        f"- Python import: `from {python_package} import RocketRideClient`",
        "- Python lifecycle: `async with RocketRideClient(uri=uri, auth=auth) as client: ...`",
        f'- TypeScript import: `import {{ RocketRideClient }} from "{typescript_package}";`',
        "- TypeScript lifecycle: `const client = new RocketRideClient({ uri, auth }); await client.connect(); try { ... } finally { await client.disconnect(); }`",
        "- Client authentication configuration is `auth` in both SDKs, never `apiKey`.",
        "- `auth` is a string in both SDKs. Pass the environment value unchanged; never `JSON.parse` it or construct a credential object.",
        "",
        "Canonical parsed pipeline types:",
        "",
        "- Both SDKs serialize `PipelineConfig` with `components`, optional `source`, and `project_id`; serialized pipeline keys remain snake_case even in TypeScript.",
        "- Each `PipelineComponent` carries `id`, `provider`, and `config`; data edges are `input` entries with exact `lane` and `from`, while control edges use `classType` and `from`.",
        "- `ServiceDefinition`/`SERVICE_DEFINITION` carry live lanes, invoke slots, and dynamic schema/UI sections. Do not invent configuration from SDK types; MCP `describe_component` remains runtime authority.",
        "- The Python `total=False` TypedDict declarations are looser than TypeScript required fields. Canonical pipeline requirements and MCP validation win over that typing difference.",
        "- `use` returns a start envelope, not a bare token: Python `started = await client.use(...); task_token = started[\"token\"]`; TypeScript `const started = await client.use({...}); const taskToken = started.token`.",
        "- Poll the pinned status shape: Python `status.get(\"completed\")`; TypeScript `status.completed`. `TASK_STATUS` has no `terminal` field.",
        "",
        "Read this only to generate explicitly requested SDK code, build an SDK-only test fixture, "
        "or explain semantics. Never use it as automatic fallback for MCP failure.",
        "",
        "| MCP tool | Classification | Python | TypeScript | Important distinction |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in SKILL_TOOLS[skill]:
        item = parity[name]
        python = f"`{item['python']}`" if item["python"] else "none"
        typescript = f"`{item['typescript']}`" if item["typescript"] else "none"
        lines.append(
            f"| `{name}` | {item['classification']} | {python} | {typescript} | {item['distinction']} |"
        )
    if skill == "rocketride-running-pipelines":
        lines.extend(
            [
                "",
                "SDK-only chat framing (explicit SDK requests only):",
                "",
                "- Import `Question` from `rocketride`; `Question.addQuestion(text)` is camelCase in both SDKs.",
                "- Python: `question = Question(); question.addQuestion(text); await client.chat(token=task_token, question=question)`.",
                "- TypeScript: `const question = new Question(); question.addQuestion(text); await client.chat({ token: taskToken, question })`.",
                "- Chat framing has no direct MCP equivalent. Do not invent positional TypeScript `chat(taskToken, text)` or treat chat as MCP fallback.",
                "",
                "SDK-only DataPipe shape (explicit SDK requests only):",
                "",
                "- Python: `pipe = await client.pipe(task_token, mime_type=\"application/octet-stream\"); await pipe.open(); await pipe.write(chunk_bytes); result = await pipe.close()`.",
                "- TypeScript: `const pipe = await client.pipe(taskToken, {}, \"application/octet-stream\"); await pipe.open(); await pipe.write(chunkBytes); const result = await pipe.close()`.",
                "- Python `write` accepts `bytes`; TypeScript `write` accepts `Uint8Array`. This local streaming seam is not MCP evidence and is never recovery for failed `send_files`.",
            ]
        )
    lines.extend(
        [
            "",
            "SDK-only capabilities stay outside automatic MCP workflow: local file/DataPipe uploads, direct tool-lane calls, chat framing, logs, store mutations, template deletion/listing, and raw database APIs.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    tools = json.loads((CONTRACTS / "mcp-tools-list.json").read_text())
    parity = json.loads((CONTRACTS / "mcp-sdk-parity.json").read_text())
    python = json.loads((CONTRACTS / "python-sdk-surface.json").read_text())
    typescript = json.loads((CONTRACTS / "typescript-sdk-surface.json").read_text())
    stale = []
    for skill in SKILL_TOOLS:
        outputs = {
            ROOT / "skills" / skill / "references" / "mcp-tools.md": _mcp_reference(skill, tools, parity),
            ROOT / "skills" / skill / "references" / "sdk-parity.md": _sdk_reference(
                skill,
                parity,
                python,
                typescript,
            ),
        }
        for path, expected in outputs.items():
            if args.check:
                if not path.is_file() or path.read_text() != expected:
                    stale.append(path)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(expected)
    if stale:
        for path in stale:
            print(f"stale: {path.relative_to(ROOT)}")
        return 1
    print("MCP/SDK skill references are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
