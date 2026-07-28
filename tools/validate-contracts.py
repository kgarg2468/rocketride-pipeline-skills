#!/usr/bin/env python3
"""Validate checked-in MCP/SDK snapshots and release readiness."""

from __future__ import annotations

import argparse
import hashlib
import json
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


def _load(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text())


def _checksum_lines() -> list[str]:
    return [
        f"{hashlib.sha256((CONTRACTS / name).read_bytes()).hexdigest()}  {name}"
        for name in sorted(FILES)
    ]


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
    available = {item["name"] for item in tools["tools"]}
    mapped = {item["mcp_tool"] for item in parity["tools"]}
    parity_by_tool = {item["mcp_tool"]: item for item in parity["tools"]}
    gated = {item["name"] for item in tools["release_gated"]}
    evidence = tools.get("acceptance_evidence", {})
    live_capture = evidence.get("live_tools_list") if isinstance(evidence, dict) else None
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
        if (
            not isinstance(live_capture, dict)
            or not live_capture.get("file")
            or not isinstance(live_capture.get("sha256"), str)
            or len(live_capture["sha256"]) != 64
        ):
            errors.append("release requires a checksum-stamped live MCP tools/list capture")
        if not send_files_proof:
            errors.append("release requires live proof of store-relative send_files behavior")
        query_live = available & QUERY_TOOLS if live_capture else set()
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
