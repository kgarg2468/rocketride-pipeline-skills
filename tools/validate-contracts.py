#!/usr/bin/env python3
"""Validate checked-in MCP/SDK snapshots and release readiness."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
FILES = (
    "mcp-tools-list.json",
    "python-sdk-surface.json",
    "typescript-sdk-surface.json",
    "mcp-sdk-parity.json",
)
EXPECTED_TOOLS = {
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
}
QUERY_TOOLS = {"sql_query", "graph_query", "vector_search"}
GENERATOR = "tools/refresh-contracts.py"
PACKAGE_VERSION_KEYS = {
    "rocketride-mcp",
    "python-rocketride",
    "typescript-rocketride",
}
CAPTURE_KINDS = {
    "mcp-tools-list.json": "source-derived",
    "python-sdk-surface.json": "source-install-verified",
    "typescript-sdk-surface.json": "source-install-verified",
    "mcp-sdk-parity.json": "source-derived",
}


def _load(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text())


def _checksum_lines() -> list[str]:
    return [
        f"{hashlib.sha256((CONTRACTS / name).read_bytes()).hexdigest()}  {name}"
        for name in sorted(FILES)
    ]


def _canonical_json(payload: dict) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()


def _valid_utc_timestamp(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", value
    ):
        return False
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return False
    return parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def _generation_errors(name: str, contract: dict) -> list[str]:
    generation = contract.get("generation")
    if not isinstance(generation, dict):
        return [f"{name} missing generation provenance"]
    errors = []
    if not _valid_utc_timestamp(generation.get("generated_at_utc")):
        errors.append(f"{name} generation timestamp must be RFC 3339 UTC")
    if generation.get("generator") != GENERATOR:
        errors.append(f"{name} generation generator is invalid")
    if generation.get("generator_version") != 3:
        errors.append(f"{name} generation generator_version must be 3")
    if generation.get("capture_kind") != CAPTURE_KINDS[name]:
        errors.append(f"{name} generation capture_kind is invalid")
    versions = generation.get("package_versions")
    if (
        not isinstance(versions, dict)
        or set(versions) != PACKAGE_VERSION_KEYS
        or any(
            not isinstance(value, str)
            or not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", value)
            for value in versions.values()
        )
    ):
        errors.append(f"{name} generation package_versions are invalid")
    payload = dict(contract)
    payload.pop("generation", None)
    expected_checksum = hashlib.sha256(_canonical_json(payload)).hexdigest()
    if generation.get("payload_sha256") != expected_checksum:
        errors.append(f"{name} generation payload_sha256 is invalid")
    return errors


def validate(release: bool) -> list[str]:
    errors = []
    for name in FILES:
        if not (CONTRACTS / name).is_file():
            errors.append(f"missing {name}")
    if errors:
        return errors

    tools = _load("mcp-tools-list.json")
    parity = _load("mcp-sdk-parity.json")
    python = _load("python-sdk-surface.json")
    typescript = _load("typescript-sdk-surface.json")
    snapshots = {
        "mcp-tools-list.json": tools,
        "python-sdk-surface.json": python,
        "typescript-sdk-surface.json": typescript,
        "mcp-sdk-parity.json": parity,
    }
    for name, contract in snapshots.items():
        errors.extend(_generation_errors(name, contract))
    generations = [contract.get("generation") for contract in snapshots.values()]
    if all(isinstance(generation, dict) for generation in generations):
        timestamps = {generation.get("generated_at_utc") for generation in generations}
        package_versions = [generation.get("package_versions") for generation in generations]
        if len(timestamps) != 1:
            errors.append("generation timestamps must match across all contracts")
        if any(versions != package_versions[0] for versions in package_versions[1:]):
            errors.append("generation package_versions must match across all contracts")
        elif isinstance(package_versions[0], dict):
            if package_versions[0].get("python-rocketride") != python["package"]["version"]:
                errors.append("generation Python package version must match the SDK surface")
            if package_versions[0].get("typescript-rocketride") != typescript["package"]["version"]:
                errors.append("generation TypeScript package version must match the SDK surface")
    available = {item["name"] for item in tools["tools"]}
    mapped = {item["mcp_tool"] for item in parity["tools"]}
    parity_by_tool = {item["mcp_tool"]: item for item in parity["tools"]}
    gated = {item["name"] for item in tools["release_gated"]}
    evidence = tools.get("acceptance_evidence", {})
    live_capture = evidence.get("live_tools_list") if isinstance(evidence, dict) else None
    expected_live_hash = hashlib.sha256(
        _canonical_json({"tools": tools.get("tools", [])})
    ).hexdigest()
    live_capture_valid = (
        isinstance(live_capture, dict)
        and live_capture.get("file") == "contracts/mcp-tools-list.json#tools"
        and live_capture.get("sha256") == expected_live_hash
    )
    send_files_proof = (
        evidence.get("send_files_store_relative")
        if isinstance(evidence, dict)
        else None
    )
    conflicts = tools.get("known_contract_conflicts", [])
    send_files_conflicts = [
        item for item in conflicts
        if isinstance(item, dict) and item.get("tool") == "send_files"
    ]

    if mapped != EXPECTED_TOOLS:
        errors.append(f"parity tool mismatch: {sorted(mapped ^ EXPECTED_TOOLS)}")
    if available | gated != EXPECTED_TOOLS or available & gated:
        errors.append("available plus release-gated tools must partition the exact 26-tool contract")
    registry_count = tools.get("observed_registry_count")
    if not isinstance(registry_count, int) or registry_count < 0:
        errors.append("observed_registry_count must be a non-negative integer")
    if live_capture:
        if not live_capture_valid:
            errors.append("live MCP tools/list checksum must bind the embedded tools payload")
        if tools["observed_live_count"] != len(available):
            errors.append("observed_live_count does not match the live tools/list snapshot")
    else:
        if tools["observed_live_count"] != 0:
            errors.append("observed_live_count must be zero without a live tools/list capture")
        if registry_count != len(available):
            errors.append("source-derived snapshot count must match observed_registry_count")
    if tools["expected_final_count"] != 26:
        errors.append("expected_final_count must be 26")
    if len(available) != len({item["name"] for item in tools["tools"]}):
        errors.append("duplicate MCP tool name")
    if any(not item.get("description") or not isinstance(item.get("inputSchema"), dict) for item in tools["tools"]):
        errors.append("every available tool needs an exact description and inputSchema")
    if python["package"]["version"] != "1.3.0" or typescript["package"]["version"] != "1.3.0":
        errors.append("both SDK snapshots must be version 1.3.0")
    for language, surface in (("Python", python), ("TypeScript", typescript)):
        package = surface["package"]
        if package.get("verified_installed_version") != package["version"]:
            errors.append(f"{language} installed SDK version must match its source version")
        if package.get("verification", {}).get("kind") != "isolated-source-install":
            errors.append(f"{language} SDK needs isolated install verification")
    if parity["execution_policy"]["automatic_sdk_fallback"] is not False:
        errors.append("automatic SDK fallback must be false")
    expected_available_state = "live" if live_capture else "registered"
    inconsistent_states = sorted(
        name
        for name in EXPECTED_TOOLS
        if parity_by_tool.get(name, {}).get("release_state")
        != (expected_available_state if name in available else "release-gated")
    )
    if inconsistent_states:
        errors.append(f"parity release_state disagrees with capture: {inconsistent_states}")
    if not send_files_proof and not send_files_conflicts:
        errors.append("send_files contract conflict must remain explicit until live proof closes it")
    if send_files_proof and send_files_conflicts:
        errors.append("send_files live proof and an open send_files conflict cannot coexist")

    expected_checksums = "\n".join(_checksum_lines()) + "\n"
    actual_checksums = (CONTRACTS / "SHA256SUMS").read_text() if (CONTRACTS / "SHA256SUMS").is_file() else ""
    if actual_checksums != expected_checksums:
        errors.append("SHA256SUMS is stale")

    if release:
        if available != EXPECTED_TOOLS or gated or tools["observed_live_count"] != 26:
            errors.append(f"release requires 26 live tools; observed {tools['observed_live_count']}")
        if not tools.get("release_ready"):
            errors.append("release_ready is false")
        if conflicts:
            errors.append("release requires all live contract conflicts to be closed")
        if not live_capture_valid:
            errors.append("release requires a checksum-stamped live MCP tools/list capture")
        if not send_files_proof:
            errors.append("release requires live proof of store-relative send_files behavior")
        query_live = available & QUERY_TOOLS if live_capture_valid else set()
        if query_live != QUERY_TOOLS:
            errors.append(f"release requires all query tools; live={sorted(query_live)}")
        unresolved_query_parity = sorted(
            name
            for name in QUERY_TOOLS
            if parity_by_tool.get(name, {}).get("release_state") != "live"
            or "unconfirmed" in parity_by_tool.get(name, {}).get("classification", "")
        )
        if unresolved_query_parity:
            errors.append(
                "release requires finalized query parity classifications: "
                f"{unresolved_query_parity}"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true", help="enforce final v1 release gates")
    args = parser.parse_args()
    errors = validate(args.release)
    if errors:
        print("contract validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    tools = _load("mcp-tools-list.json")
    evidence = tools.get("acceptance_evidence", {})
    if isinstance(evidence, dict) and evidence.get("live_tools_list"):
        status = f"{tools['observed_live_count']} live / {tools['expected_final_count']} expected"
    else:
        status = (
            f"{tools['observed_registry_count']} registered / "
            f"{tools['expected_final_count']} expected; live capture pending"
        )
    print(f"contracts valid: {status}; release_ready={tools['release_ready']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
