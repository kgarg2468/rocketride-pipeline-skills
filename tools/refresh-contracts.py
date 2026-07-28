#!/usr/bin/env python3
"""Refresh deterministic RocketRide MCP and SDK contract snapshots.

This script reads a checkout of rocketride-server. It never changes that
checkout. The checked-in snapshots are the portable runtime contract used by
the skills; rerun this script whenever the MCP server or either SDK changes.
"""

from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import importlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
EXPECTED_TOOLS = (
    "list_components",
    "describe_component",
    "validate_pipeline",
    "describe_pipeline",
    "run_pipeline",
    "run_dropper_pipe",
    "send_data",
    "terminate",
    "send_files",
    "monitor",
    "list_running_pipelines",
    "get_pipeline_trace",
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
)
QUERY_TOOLS = {"sql_query", "graph_query", "vector_search"}

GROUPS = {
    "list_components": "introspection",
    "describe_component": "introspection",
    "validate_pipeline": "introspection",
    "describe_pipeline": "introspection",
    "run_pipeline": "execution",
    "run_dropper_pipe": "execution",
    "send_data": "execution",
    "terminate": "execution",
    "send_files": "ingestion",
    "monitor": "visibility",
    "list_running_pipelines": "visibility",
    "get_pipeline_trace": "visibility",
    "store_read": "store",
    "store_list": "store",
    "store_stat": "store",
    "store_get_url": "store",
    "save_template": "templates",
    "load_template": "templates",
    "deploy_add": "deployments",
    "deploy_list": "deployments",
    "deploy_status": "deployments",
    "deploy_remove": "deployments",
    "deploy_update": "deployments",
    "sql_query": "query",
    "graph_query": "query",
    "vector_search": "query",
}

PARITY = {
    "list_components": {
        "classification": "composed",
        "python": "await client.get_services()",
        "typescript": "await client.getServices()",
        "distinction": "MCP reshapes the services dictionary into stable name/category/summary records.",
    },
    "describe_component": {
        "classification": "normalized-direct",
        "python": "await client.get_service(name)",
        "typescript": "await client.getService(name)",
        "distinction": "MCP adds ok/error normalization around one engine service definition.",
    },
    "validate_pipeline": {
        "classification": "normalized-direct",
        "python": "await client.validate(pipeline, source=source)",
        "typescript": "await client.validate({ pipeline, source })",
        "distinction": "Python accepts positional pipeline plus keyword source; TypeScript accepts one options object. MCP also loads/unwraps a pipeline object.",
    },
    "describe_pipeline": {
        "classification": "mcp-synthesized",
        "python": None,
        "typescript": None,
        "distinction": "No SDK method exists. MCP parses the pipeline and best-effort enriches each provider through get_service/getService.",
    },
    "run_pipeline": {
        "classification": "composed",
        "python": "await client.use(pipeline=pipeline, pipelineTraceLevel='full')",
        "typescript": "await client.use({ pipeline, pipelineTraceLevel: 'full' })",
        "distinction": "MCP owns task-token registration, 120-second seam bounds, normalized errors, optional initial send, and FLOW subscription.",
    },
    "run_dropper_pipe": {
        "classification": "mcp-composed",
        "python": None,
        "typescript": None,
        "distinction": "No direct SDK method. MCP composes use() with task/public-token URL construction for out-of-band raw-byte ingress.",
    },
    "send_data": {
        "classification": "normalized-direct",
        "python": "await client.send(task_token, input_string)",
        "typescript": "await client.send(taskToken, inputString)",
        "distinction": "MCP accepts only an inline string and normalizes result/timeouts; SDK send also accepts raw bytes/Uint8Array and data-pipe options.",
    },
    "terminate": {
        "classification": "normalized-direct",
        "python": "await client.terminate(task_token)",
        "typescript": "await client.terminate(taskToken)",
        "distinction": "MCP also removes the token from its process-local task registry.",
    },
    "send_files": {
        "classification": "semantic-conflict",
        "python": "await client.send_files(local_paths, task_token)",
        "typescript": "await client.sendFiles(fileObjects, taskToken)",
        "distinction": "The approved MCP contract says store-relative references; both public SDKs upload caller-local content. Current MCP code forwards strings into Python send_files(), which checks local filesystem paths. Live proof is required before release.",
    },
    "monitor": {
        "classification": "composed",
        "python": "await client.get_task_status(task_token)",
        "typescript": "await client.getTaskStatus(taskToken)",
        "distinction": "MCP performs bounded repeated polling and returns a normalized terminal/non-terminal snapshot; neither SDK has this bounded monitor method.",
    },
    "list_running_pipelines": {
        "classification": "normalized-direct",
        "python": "await client.list_tasks()",
        "typescript": "await client.listTasks()",
        "distinction": "MCP uses the server-authoritative task seam and returns a simple tasks list/count; public SDK list methods use their documented list response envelope.",
    },
    "get_pipeline_trace": {
        "classification": "mcp-only",
        "python": "await client.add_monitor({'token': task_token}, ['flow'])",
        "typescript": "await client.addMonitor({ token: taskToken }, ['flow'])",
        "distinction": "There is no SDK pull method. MCP subscribes to push-only FLOW events, buffers at most 32 tokens/500 events each, and pages with since/cursor.",
    },
    "store_read": {
        "classification": "normalized-direct",
        "python": "await client.fs_read_string(path)",
        "typescript": "await client.fsReadString(path)",
        "distinction": "MCP exposes only text reads from the approved read-only store subset.",
    },
    "store_list": {
        "classification": "normalized-direct",
        "python": "await client.fs_list_dir(path)",
        "typescript": "await client.fsListDir(path)",
        "distinction": "The empty path lists the account-store root.",
    },
    "store_stat": {
        "classification": "normalized-direct",
        "python": "await client.fs_stat(path)",
        "typescript": "await client.fsStat(path)",
        "distinction": "MCP preserves the SDK metadata result and normalizes errors.",
    },
    "store_get_url": {
        "classification": "normalized-direct",
        "python": "await client.fs_get_url(path, expires_in=3600, download_name=name)",
        "typescript": "await client.fsGetUrl(path, 3600, name)",
        "distinction": "Returned signed URLs are sensitive out-of-band credentials.",
    },
    "save_template": {
        "classification": "normalized-direct",
        "python": "await client.save_template(template_id, pipeline)",
        "typescript": "await client.saveTemplate({ templateId, pipeline })",
        "distinction": "MCP accepts inline pipeline/local-engine filepath and adds the skill approval boundary.",
    },
    "load_template": {
        "classification": "renamed-direct",
        "python": "await client.get_template(template_id)",
        "typescript": "await client.getTemplate({ templateId })",
        "distinction": "The MCP verb is load while both SDK methods are named get.",
    },
    "deploy_add": {
        "classification": "normalized-direct",
        "python": "await client.deploy.add(pipeline, schedule=schedule)",
        "typescript": "await client.deploy.add(pipeline, { schedule })",
        "distinction": "MCP accepts inline pipeline/local-engine filepath and adds the skill approval boundary.",
    },
    "deploy_list": {
        "classification": "normalized-direct",
        "python": "await client.deploy.list()",
        "typescript": "await client.deploy.list()",
        "distinction": "Read-only deployment discovery; distinct from running tasks.",
    },
    "deploy_status": {
        "classification": "normalized-direct",
        "python": "await client.deploy.status(project_id)",
        "typescript": "await client.deploy.status(projectId)",
        "distinction": "Project identifiers use snake_case in MCP/Python variables and camelCase in TypeScript variables.",
    },
    "deploy_remove": {
        "classification": "normalized-direct",
        "python": "await client.deploy.remove(project_id)",
        "typescript": "await client.deploy.remove(projectId)",
        "distinction": "Destructive removal requires exact-target confirmation in the skill workflow.",
    },
    "deploy_update": {
        "classification": "normalized-direct",
        "python": "await client.deploy.update(project_id, pipeline=pipeline, schedule=schedule)",
        "typescript": "await client.deploy.update(projectId, { pipeline, schedule })",
        "distinction": "MCP accepts pipeline and/or schedule and adds the skill approval boundary.",
    },
    "sql_query": {
        "classification": "release-gated-unconfirmed",
        "python": None,
        "typescript": None,
        "distinction": "Final cloud-backed mapping and schema are absent. client.database.query is not authority for the future MCP tool.",
    },
    "graph_query": {
        "classification": "release-gated-unconfirmed",
        "python": None,
        "typescript": None,
        "distinction": "Final cloud-backed mapping and schema are absent. Do not reuse the removed implementation or infer a direct SDK equivalent.",
    },
    "vector_search": {
        "classification": "release-gated-unconfirmed",
        "python": None,
        "typescript": None,
        "distinction": "No final MCP schema or public SDK equivalent exists in the approved source.",
    },
}

PYTHON_CLASSES = {
    "client.py": {"RocketRideClient"},
    "schema/question.py": {"Question"},
    "mixins/connection.py": {"ConnectionMixin"},
    "mixins/services.py": {"ServicesMixin"},
    "mixins/execution.py": {"ExecutionMixin"},
    "mixins/data.py": {"DataMixin", "DataPipe"},
    "mixins/chat.py": {"ChatMixin"},
    "mixins/events.py": {"EventMixin"},
    "mixins/dashboard.py": {"DashboardMixin"},
    "mixins/store.py": {"StoreMixin"},
    "database.py": {"DatabaseApi", "DatabaseDialect"},
    "deploy.py": {"DeployApi"},
    "log.py": {"LogApi"},
}

TYPESCRIPT_CLASSES = {
    "client.ts": {"RocketRideClient", "DataPipe"},
    "schema/Question.ts": {"Question"},
    "database.ts": {"DatabaseApi", "DatabaseDialect"},
    "deploy.ts": {"DeployApi"},
    "log.ts": {"LogApi"},
}

PYTHON_TYPES = {
    "types/client.py": {"RocketRideClientConfig"},
    "types/pipeline.py": {
        "PipelineInputConnection",
        "PipelineControlConnection",
        "PipelineComponent",
        "PipelineConfig",
    },
    "types/service.py": {
        "SERVICE_SECTION",
        "SERVICE_INVOKE_SLOT",
        "SERVICE_INPUT_LANE",
        "SERVICE_DEFINITION",
        "SERVICES_RESPONSE",
        "VALIDATION_ERROR",
        "VALIDATION_RESULT",
    },
    "types/data.py": {"PIPELINE_RESULT", "UPLOAD_RESULT"},
    "types/task.py": {"TASK_STATUS"},
}

TYPESCRIPT_TYPES = {
    "client.ts": {"RocketRideClientConfig"},
    "pipeline.ts": {
        "PipelineInputConnection",
        "PipelineControlConnection",
        "PipelineComponent",
        "PipelineConfig",
    },
    "service.ts": {
        "ServiceSection",
        "ServiceInvokeSlot",
        "ServiceInputLane",
        "ServiceDefinition",
        "ServicesResponse",
        "ValidationError",
        "ValidationResult",
    },
    "data.ts": {"PIPELINE_RESULT", "UPLOAD_RESULT"},
    "task.ts": {"TASK_STATUS"},
}

PYTHON_PUBLIC_PROTOCOL_METHODS = {
    "__init__",
    "__aenter__",
    "__aexit__",
    "__aiter__",
    "__anext__",
}


def _git(server_tree: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(server_tree), *args], text=True).strip()


def _source(server_tree: Path, commit: str, ref: str) -> dict:
    return {
        "repository": "rocketride-org/rocketride-server",
        "ref": ref,
        "commit": commit,
    }


def _load_tools(server_tree: Path) -> list[dict]:
    module_root = server_tree / "packages/ai/src/ai/modules/mcp"
    package_name = "_rocketride_contract_snapshot"
    previous = {name: sys.modules.get(name) for name in ("mcp", "mcp.types")}
    loaded_prefixes = []
    try:
        fake_package = types.ModuleType(package_name)
        fake_package.__path__ = [str(module_root)]  # type: ignore[attr-defined]
        sys.modules[package_name] = fake_package
        loaded_prefixes.append(package_name)

        fake_mcp = types.ModuleType("mcp")
        fake_types = types.ModuleType("mcp.types")

        class Tool:
            def __init__(self, name: str, description: str, inputSchema: dict):
                self.name = name
                self.description = description
                self.inputSchema = inputSchema

        fake_types.Tool = Tool  # type: ignore[attr-defined]
        fake_mcp.types = fake_types  # type: ignore[attr-defined]
        sys.modules["mcp"] = fake_mcp
        sys.modules["mcp.types"] = fake_types

        tooling = importlib.import_module(f"{package_name}.tooling")
        tool_modules = importlib.import_module(f"{package_name}.tools")
        registry = tooling.ToolRegistry()
        tool_modules.register_all(registry)
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "inputSchema": tool.inputSchema,
            }
            for tool in registry.tools()
        ]
    finally:
        for name in list(sys.modules):
            if name == package_name or name.startswith(f"{package_name}."):
                sys.modules.pop(name, None)
        for name, prior in previous.items():
            if prior is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prior


def _decorator_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    return [ast.unparse(item) for item in node.decorator_list]


def _python_type_fields(parsed: ast.Module, relative: str, wanted: set[str]) -> list[dict]:
    results = []
    for node in parsed.body:
        if isinstance(node, ast.ClassDef) and node.name in wanted:
            bases = {ast.unparse(base) for base in node.bases}
            kind = (
                "typed-dict"
                if "TypedDict" in bases
                else "pydantic-model"
                if "BaseModel" in bases
                else "class"
            )
            total = True
            for keyword in node.keywords:
                if keyword.arg == "total" and isinstance(keyword.value, ast.Constant):
                    total = bool(keyword.value.value)
            fields = []
            for child in node.body:
                if not isinstance(child, ast.AnnAssign) or not isinstance(child.target, ast.Name):
                    continue
                annotation = ast.unparse(child.annotation)
                required = total if kind == "typed-dict" else child.value is None
                if annotation.startswith("Required["):
                    required = True
                elif annotation.startswith("NotRequired["):
                    required = False
                fields.append(
                    {
                        "name": child.target.id,
                        "type": annotation,
                        "required": required,
                    }
                )
            results.append(
                {
                    "name": node.name,
                    "kind": kind,
                    "source_file": relative,
                    "fields": fields,
                }
            )
            continue

        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        targets = [
            target.id
            for target in node.targets
            if isinstance(target, ast.Name) and target.id in wanted
        ]
        if not targets or ast.unparse(node.value.func) != "TypedDict" or len(node.value.args) < 2:
            continue
        field_map = node.value.args[1]
        if not isinstance(field_map, ast.Dict):
            continue
        total = True
        for keyword in node.value.keywords:
            if keyword.arg == "total" and isinstance(keyword.value, ast.Constant):
                total = bool(keyword.value.value)
        fields = []
        for key, value in zip(field_map.keys, field_map.values):
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                continue
            fields.append(
                {
                    "name": key.value,
                    "type": ast.unparse(value),
                    "required": total,
                }
            )
        for name in targets:
            results.append(
                {
                    "name": name,
                    "kind": "typed-dict",
                    "source_file": relative,
                    "fields": fields,
                }
            )
    return results


def _python_surface(server_tree: Path, source: dict, verification: dict) -> dict:
    package_root = server_tree / "packages/client-python/src/rocketride"
    pyproject = tomllib.loads((server_tree / "packages/client-python/pyproject.toml").read_text())
    classes = []
    for relative, wanted in PYTHON_CLASSES.items():
        parsed = ast.parse((package_root / relative).read_text())
        # DataMixin.DataPipe is a nested public SDK class. Walk the full AST so
        # nested public classes are captured alongside top-level classes.
        for node in ast.walk(parsed):
            if not isinstance(node, ast.ClassDef) or node.name not in wanted:
                continue
            methods = []
            members = []
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    not child.name.startswith("_") or child.name in PYTHON_PUBLIC_PROTOCOL_METHODS
                ):
                    decorators = _decorator_names(child)
                    kind = (
                        "constructor"
                        if child.name == "__init__"
                        else "protocol-method"
                        if child.name in PYTHON_PUBLIC_PROTOCOL_METHODS
                        else "property"
                        if any(name in {"property", "cached_property"} for name in decorators)
                        else "async-method"
                        if isinstance(child, ast.AsyncFunctionDef)
                        else "method"
                    )
                    methods.append(
                        {
                            "name": child.name,
                            "kind": kind,
                            "signature": f"{child.name}({ast.unparse(child.args)})"
                            + (f" -> {ast.unparse(child.returns)}" if child.returns else ""),
                        }
                    )
                elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                    names = []
                    targets = child.targets if isinstance(child, ast.Assign) else [child.target]
                    for target in targets:
                        if isinstance(target, ast.Name) and not target.id.startswith("_"):
                            names.append(target.id)
                    members.extend(names)
            classes.append(
                {
                    "name": node.name,
                    "source_file": relative,
                    "public_methods": methods,
                    "public_members": sorted(set(members)),
                }
            )
    types = []
    for relative, wanted in PYTHON_TYPES.items():
        parsed = ast.parse((package_root / relative).read_text())
        types.extend(_python_type_fields(parsed, relative, wanted))
    return {
        "snapshot_version": 1,
        "source": source,
        "package": {
            "name": pyproject["project"]["name"],
            "version": pyproject["project"]["version"],
            "verified_installed_version": verification["version"],
            "verification": verification["metadata"],
        },
        "scope": "Public RocketRide client, Question/chat framing, data pipe, execution/visibility/store mixins, deploy/database/log namespaces, and pipeline/service/config/result types relevant to skills.",
        "classes": classes,
        "types": types,
    }


def _typescript_signature(body: str, start: int, separator: str) -> str:
    masked = re.sub(r"/\*.*?\*/", lambda match: " " * len(match.group(0)), body, flags=re.S)
    masked = re.sub(r"//[^\n]*", lambda match: " " * len(match.group(0)), masked)

    def normalize(end: int) -> str:
        signature = re.sub(r"/\*.*?\*/", " ", body[start:end], flags=re.S)
        signature = re.sub(r"//[^\n]*", " ", signature)
        return " ".join(signature.split())

    if separator == ":":
        end = masked.find(";", start)
        return normalize(end if end >= 0 else len(body))

    opening = masked.find("(", start)
    if opening < 0:
        return ""
    paren_depth = 0
    square_depth = 0
    angle_depth = 0
    curly_depth = 0
    phase = "parameters"
    return_type_started = False
    quote = None
    escaped = False
    for index in range(opening, len(masked)):
        char = masked[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"', "`"}:
            quote = char
            continue
        if char == "(":
            paren_depth += 1
        elif char == ")":
            paren_depth -= 1
            if paren_depth == 0 and phase == "parameters":
                phase = "suffix"
        elif phase == "parameters":
            continue
        elif char == "[":
            square_depth += 1
        elif char == "]":
            square_depth -= 1
        elif char == "<":
            angle_depth += 1
            return_type_started = True
        elif char == ">" and angle_depth:
            angle_depth -= 1
        elif char == ":" and phase == "suffix":
            phase = "return"
        elif char == "{" and not (paren_depth or square_depth or angle_depth or curly_depth):
            if phase == "return" and not return_type_started:
                curly_depth = 1
                return_type_started = True
            else:
                return normalize(index)
        elif char == "{" and curly_depth:
            curly_depth += 1
        elif char == "}" and curly_depth:
            curly_depth -= 1
        elif char == ";" and not (paren_depth or square_depth or angle_depth or curly_depth):
            return normalize(index)
        elif phase == "return" and not char.isspace():
            return_type_started = True
    return normalize(len(body))


def _typescript_public_names(text: str, class_name: str) -> list[dict]:
    class_match = re.search(rf"\b(?:export\s+)?class\s+{re.escape(class_name)}\b", text)
    if not class_match:
        enum_match = re.search(rf"\bexport\s+enum\s+{re.escape(class_name)}\s*\{{(.*?)\}}", text, re.S)
        if not enum_match:
            return []
        values = re.findall(r"^\s*([A-Za-z_$][\w$]*)\s*=", enum_match.group(1), re.M)
        return [{"name": name, "kind": "enum-member"} for name in values]

    # Exported SDK classes are top-level declarations. Slicing at the next
    # declaration is more reliable than brace-counting TypeScript examples in
    # JSDoc (which legitimately contain object literals and template strings).
    brace = text.find("{", class_match.end())
    next_declaration = re.search(r"(?m)^export\s+(?:class|enum)\s+", text[brace + 1 :])
    end = brace + 1 + next_declaration.start() if next_declaration else len(text)
    body = text[brace + 1 : end]
    results = []
    method_pattern = re.compile(
        r"^\t(?!\t)(?!private\b|protected\b)"
        r"(?:(?:public|static|async|readonly)\s+)*"
        r"(?:(get)\s+)?"
        r"([A-Za-z_$][\w$]*|\[Symbol\.[^\]]+\])"
        r"(?:<[^\n(]+>)?\s*(\(|:)",
        re.M,
    )
    for match in method_pattern.finditer(body):
        name = match.group(2)
        if name.startswith("_"):
            continue
        prefix = body[match.start() : match.end()]
        if name == "constructor":
            kind = "constructor"
        elif match.group(1):
            kind = "getter"
        elif "async" in prefix:
            kind = "async-method"
        else:
            kind = "method"
        results.append(
            {
                "name": name,
                "kind": kind,
                "signature": _typescript_signature(body, match.start(), match.group(3)),
            }
        )
    deduped = []
    seen = set()
    for item in results:
        key = (item["name"], item["kind"])
        if key not in seen:
            deduped.append(item)
            seen.add(key)
    return deduped


def _typescript_interface_members(text: str, interface_name: str) -> list[str]:
    masked = re.sub(r"/\*.*?\*/", lambda match: " " * len(match.group(0)), text, flags=re.S)
    masked = re.sub(r"//[^\n]*", lambda match: " " * len(match.group(0)), masked)
    match = re.search(rf"\bexport\s+interface\s+{re.escape(interface_name)}\b", masked)
    if not match:
        return []
    opening = masked.find("{", match.end())
    if opening < 0:
        return []
    closing = None
    depth = 0
    quote = None
    escaped = False
    for index in range(opening, len(masked)):
        char = masked[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"', "`"}:
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                closing = index
                break
    if closing is None:
        return []

    body = masked[opening + 1 : closing]
    members = []
    start = 0
    curly = square = paren = 0
    quote = None
    escaped = False
    for index, char in enumerate(body):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"', "`"}:
            quote = char
        elif char == "{":
            curly += 1
        elif char == "}":
            curly -= 1
        elif char == "[":
            square += 1
        elif char == "]":
            square -= 1
        elif char == "(":
            paren += 1
        elif char == ")":
            paren -= 1
        elif char == ";" and not (curly or square or paren):
            signature = " ".join(body[start:index].split())
            if signature:
                members.append(signature)
            start = index + 1
    trailing = " ".join(body[start:].split())
    if trailing:
        members.append(trailing)
    return members


def _typescript_surface(server_tree: Path, source: dict, verification: dict) -> dict:
    package_root = server_tree / "packages/client-typescript"
    package = json.loads((package_root / "package.json").read_text())
    classes = []
    for relative, wanted in TYPESCRIPT_CLASSES.items():
        text = (package_root / "src/client" / relative).read_text()
        for class_name in sorted(wanted):
            classes.append(
                {
                    "name": class_name,
                    "source_file": relative,
                    "public_members": _typescript_public_names(text, class_name),
                }
            )
    types = []
    for relative, wanted in TYPESCRIPT_TYPES.items():
        text = (package_root / "src/client/types" / relative).read_text()
        for interface_name in sorted(wanted):
            members = _typescript_interface_members(text, interface_name)
            if not members:
                raise ValueError(
                    f"missing or empty TypeScript interface {interface_name} in {relative}"
                )
            types.append(
                {
                    "name": interface_name,
                    "kind": "interface",
                    "source_file": f"types/{relative}",
                    "members": members,
                }
            )
    return {
        "snapshot_version": 1,
        "source": source,
        "package": {
            "name": package["name"],
            "version": package["version"],
            "verified_installed_version": verification["version"],
            "verification": verification["metadata"],
            "exports": package["exports"],
        },
        "scope": "Public RocketRide client, Question/chat framing, DataPipe, deploy/database/log namespaces, and pipeline/service/config/result types relevant to skills.",
        "classes": classes,
        "types": types,
    }


def _parity(
    source: dict,
    available_names: set[str],
    python_version: str,
    typescript_version: str,
    *,
    live_capture: bool = False,
) -> dict:
    tools = []
    for name in EXPECTED_TOOLS:
        mapping = dict(PARITY[name])
        if name in {"sql_query", "graph_query", "vector_search"} and name in available_names:
            mapping = {
                "classification": "mcp-only",
                "python": None,
                "typescript": None,
                "distinction": (
                    "Live cloud-authenticated MCP query with no direct equivalent in the "
                    "pinned public RocketRide SDK surfaces; MCP remains authoritative even "
                    "when the engine is local."
                ),
            }
        item = {
            "mcp_tool": name,
            "group": GROUPS[name],
            "release_state": (
                "live"
                if name in available_names and live_capture
                else "registered"
                if name in available_names
                else "release-gated"
            ),
            **mapping,
        }
        tools.append(item)
    return {
        "snapshot_version": 1,
        "source": source,
        "sdk_versions": {"python": python_version, "typescript": typescript_version},
        "execution_policy": {
            "authority": "MCP for every capability it exposes",
            "direct_sdk_allowed_only_for": [
                "explicit Python or TypeScript SDK code requests",
                "node-test fixture setup or an API unavailable through MCP",
                "tasks specifically about an SDK-only capability",
            ],
            "automatic_sdk_fallback": False,
        },
        "tools": tools,
    }


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _canonical_json(payload: dict) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()


def _package_versions(server_tree: Path) -> dict[str, str]:
    mcp = tomllib.loads((server_tree / "packages/client-mcp/pyproject.toml").read_text())
    python = tomllib.loads((server_tree / "packages/client-python/pyproject.toml").read_text())
    typescript = json.loads(
        (server_tree / "packages/client-typescript/package.json").read_text()
    )
    return {
        "rocketride-mcp": mcp["project"]["version"],
        "python-rocketride": python["project"]["version"],
        "typescript-rocketride": typescript["version"],
    }


def _generated_at(value: str | None) -> str:
    if value is None:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
            "+00:00", "Z"
        )
    if not value.endswith("Z"):
        raise SystemExit("--generated-at must be an RFC 3339 UTC value ending in Z")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as error:
        raise SystemExit("--generated-at must be an RFC 3339 UTC value") from error
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise SystemExit("--generated-at must be UTC")
    return value


def _with_generation(
    payload: dict,
    generated_at: str,
    capture_kind: str,
    package_versions: dict[str, str],
) -> dict:
    return {
        **payload,
        "generation": {
            "generated_at_utc": generated_at,
            "generator": "tools/refresh-contracts.py",
            "generator_version": 3,
            "capture_kind": capture_kind,
            "package_versions": package_versions,
            "payload_sha256": hashlib.sha256(_canonical_json(payload)).hexdigest(),
        },
    }


def _write_checksums(paths: list[Path]) -> None:
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in sorted(paths)]
    (CONTRACTS / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def _python_install_interpreter() -> str:
    candidates = [sys.executable, "python3.13", "python3.12", "python3.11", "python3.10"]
    for candidate in candidates:
        executable = candidate if Path(candidate).is_absolute() else shutil.which(candidate)
        if not executable:
            continue
        version = subprocess.check_output(
            [executable, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
            text=True,
        ).strip()
        if tuple(map(int, version.split("."))) >= (3, 10):
            return executable
    raise SystemExit("SDK install verification requires Python 3.10 or newer")


def _verify_sdk_installs(server_tree: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="rocketride-sdk-contract-") as temporary:
        root = Path(temporary)
        python = _python_install_interpreter()
        venv = root / "python"
        subprocess.run([python, "-m", "venv", str(venv)], check=True)
        venv_python = venv / "bin" / "python"
        python_source = root / "client-python-source"
        shutil.copytree(
            server_tree / "packages/client-python",
            python_source,
            ignore=shutil.ignore_patterns(
                "build",
                "*.egg-info",
                "__pycache__",
                "*.pyc",
            ),
        )
        subprocess.run(
            [
                str(venv_python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-deps",
                str(python_source),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        python_version = subprocess.check_output(
            [
                str(venv_python),
                "-c",
                "import importlib.metadata as m; print(m.version('rocketride'))",
            ],
            text=True,
        ).strip()

        typescript_root = root / "typescript"
        typescript_root.mkdir()
        typescript_source = root / "client-typescript-source"
        shutil.copytree(
            server_tree / "packages/client-typescript",
            typescript_source,
            ignore=shutil.ignore_patterns("node_modules", "dist", "coverage"),
        )
        subprocess.run(
            [
                "npm",
                "install",
                "--prefix",
                str(typescript_root),
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "--omit=optional",
                str(typescript_source),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        typescript_package = json.loads(
            (typescript_root / "node_modules/rocketride/package.json").read_text()
        )

    metadata = {
        "kind": "isolated-source-install",
        "source_commit": _git(server_tree, "rev-parse", "HEAD"),
    }
    return {
        "python": {"version": python_version, "metadata": metadata},
        "typescript": {"version": typescript_package["version"], "metadata": metadata},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-tree", type=Path, required=True, help="checkout of rocketride-server")
    parser.add_argument("--server-ref", default="origin/feat/http-mcp", help="human-readable source ref")
    parser.add_argument(
        "--generated-at",
        help="RFC 3339 UTC timestamp shared by all generated contract artifacts",
    )
    parser.add_argument(
        "--tools-list-json",
        type=Path,
        help="captured live MCP tools/list JSON (object with tools[] or a raw tools array)",
    )
    parser.add_argument(
        "--send-files-live-proof",
        help="acceptance report/probe identifier proving live store-relative send_files behavior",
    )
    parser.add_argument(
        "--skip-sdk-install-verification",
        action="store_true",
        help="capture source surfaces without installing them; generated contracts will not validate",
    )
    args = parser.parse_args()

    server_tree = args.server_tree.resolve()
    commit = _git(server_tree, "rev-parse", "HEAD")
    source = _source(server_tree, commit, args.server_ref)
    generated_at = _generated_at(args.generated_at)
    package_versions = _package_versions(server_tree)
    registry_tools = _load_tools(server_tree)
    registry_names = {tool["name"] for tool in registry_tools}
    if args.tools_list_json:
        captured = json.loads(args.tools_list_json.read_text())
        tools = captured.get("tools") if isinstance(captured, dict) else captured
        if not isinstance(tools, list):
            raise SystemExit("--tools-list-json must contain a tools array or be a tools array")
        capture = "Live MCP tools/list response."
        live_capture = True
    else:
        tools = registry_tools
        capture = (
            "ToolRegistry output equivalent to MCP tools/list; source-derived because "
            "the release server is not yet live."
        )
        live_capture = False
    available_names = {tool["name"] for tool in tools}
    unknown = (available_names | registry_names) - set(EXPECTED_TOOLS)
    if unknown:
        raise SystemExit(f"unknown MCP tools require parity classification: {sorted(unknown)}")
    unexpected_registry_gaps = set(EXPECTED_TOOLS) - registry_names - QUERY_TOOLS
    if unexpected_registry_gaps:
        raise SystemExit(
            "only finalized query tools may be absent from the authoritative registry: "
            f"{sorted(unexpected_registry_gaps)}"
        )

    if args.skip_sdk_install_verification:
        not_run = {
            "version": None,
            "metadata": {
                "kind": "not-run",
                "source_commit": commit,
            },
        }
        installed = {"python": not_run, "typescript": not_run}
    else:
        installed = _verify_sdk_installs(server_tree)
    python = _python_surface(server_tree, source, installed["python"])
    typescript = _typescript_surface(server_tree, source, installed["typescript"])
    tool_snapshot = {
        "snapshot_version": 1,
        "source": source,
        "capture": capture,
        "expected_final_count": len(EXPECTED_TOOLS),
        "observed_registry_count": len(registry_tools),
        "observed_live_count": len(tools) if live_capture else 0,
        "release_ready": (
            live_capture
            and available_names == set(EXPECTED_TOOLS)
            and bool(args.send_files_live_proof)
        ),
        "acceptance_evidence": {
            "live_tools_list": (
                {
                    "file": "contracts/mcp-tools-list.json#tools",
                    "sha256": hashlib.sha256(_canonical_json({"tools": tools})).hexdigest(),
                }
                if args.tools_list_json
                else None
            ),
            "send_files_store_relative": args.send_files_live_proof,
        },
        "tools": tools,
        "release_gated": [
            {
                "name": name,
                "inputSchema": None,
                "reason": "Absent from the authoritative server registry; final cloud-backed schema must be captured when implemented.",
            }
            for name in EXPECTED_TOOLS
            if name not in available_names
        ],
        "known_contract_conflicts": (
            []
            if args.send_files_live_proof
            else [
                {
                    "tool": "send_files",
                    "owner_contract": "store-relative references to files already in the RocketRide store",
                    "source_implementation": "forwards string entries to Python SDK send_files(), which validates and uploads server-local filesystem paths",
                    "release_gate": "prove store-relative behavior against the live server; any conflict blocks release",
                }
            ]
        ),
    }
    parity = _parity(
        source,
        available_names,
        python["package"]["version"],
        typescript["package"]["version"],
        live_capture=live_capture,
    )

    CONTRACTS.mkdir(parents=True, exist_ok=True)
    outputs = [
        CONTRACTS / "mcp-tools-list.json",
        CONTRACTS / "python-sdk-surface.json",
        CONTRACTS / "typescript-sdk-surface.json",
        CONTRACTS / "mcp-sdk-parity.json",
    ]
    generated_contracts = (
        _with_generation(tool_snapshot, generated_at, "source-derived", package_versions),
        _with_generation(python, generated_at, "source-install-verified", package_versions),
        _with_generation(typescript, generated_at, "source-install-verified", package_versions),
        _with_generation(parity, generated_at, "source-derived", package_versions),
    )
    for path, payload in zip(outputs, generated_contracts):
        _write_json(path, payload)
    _write_checksums(outputs)
    print(f"contracts refreshed from {commit}")
    if live_capture:
        print(f"MCP tools: {len(tools)} live / {len(EXPECTED_TOOLS)} expected")
    else:
        print(
            f"MCP tools: {len(registry_tools)} registered / {len(EXPECTED_TOOLS)} expected; "
            "live tools/list capture pending"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
