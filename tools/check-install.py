#!/usr/bin/env python3
"""Check RocketRide skill discovery, duplicates, MCP config, and contracts."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


CANONICAL_TARGETS = (".agents/skills", ".claude/skills")
DUPLICATE_TARGETS = (".codex/skills", ".cursor/skills", ".windsurf/skills")
MCP_CONFIG_CANDIDATES = (
    ".claude.json",
    ".claude/settings.json",
    ".cursor/mcp.json",
    ".codeium/windsurf/mcp_config.json",
    ".codex/config.toml",
)


def _frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text().splitlines()
    if not lines or lines[0] != "---":
        return {}
    result: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            return result
        if ":" in line:
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip()
    return {}


def _same_target(installed: Path, source: Path) -> bool:
    try:
        return installed.resolve(strict=True) == source.resolve(strict=True)
    except (FileNotFoundError, OSError):
        return False


def _mcp_configured(home: Path) -> tuple[bool, list[Path]]:
    if os.environ.get("ROCKETRIDE_MCP_CONFIGURED") == "1" or os.environ.get("ROCKETRIDE_MCP_URL"):
        return True, []
    inspected = []
    for relative in MCP_CONFIG_CANDIDATES:
        path = home / relative
        if not path.is_file():
            continue
        inspected.append(path)
        try:
            text = path.read_text(errors="ignore").lower()
        except OSError:
            continue
        if "rocketride-mcp" in text or ("rocketride" in text and "/mcp" in text):
            return True, inspected
    return False, inspected


def _run_check(repo: Path, command: list[str], label: str, errors: list[str]) -> None:
    result = subprocess.run(command, cwd=repo, text=True, capture_output=True)
    if result.returncode:
        detail = (result.stdout + result.stderr).strip()
        errors.append(f"{label} failed" + (f": {detail}" if detail else ""))


def check(repo: Path, home: Path, require_mcp: bool) -> list[str]:
    errors: list[str] = []
    skills = sorted(path for path in (repo / "skills").iterdir() if (path / "SKILL.md").is_file())
    if not skills:
        return ["no skills found"]

    names = []
    for skill in skills:
        metadata = _frontmatter(skill / "SKILL.md")
        name = metadata.get("name")
        description = metadata.get("description")
        if name != skill.name:
            errors.append(f"{skill}: frontmatter name must equal directory name")
        if not description:
            errors.append(f"{skill}: missing frontmatter description")
        names.append(skill.name)
    if len(names) != len(set(names)):
        errors.append("duplicate skill names in repository")

    discovered_targets = 0
    for relative in CANONICAL_TARGETS:
        target = home / relative
        if not target.is_dir():
            errors.append(f"missing discovery directory: {target}")
            continue
        discovered_targets += 1
        for skill in skills:
            installed = target / skill.name
            if not installed.exists():
                errors.append(f"skill not discovered: {installed}")
            elif not _same_target(installed, skill):
                errors.append(f"conflicting installation: {installed}")
    if not discovered_targets:
        errors.append("no canonical skill discovery directory is available")

    for relative in DUPLICATE_TARGETS:
        target = home / relative
        if not target.is_dir():
            continue
        for skill in skills:
            duplicate = target / skill.name
            if duplicate.exists() or duplicate.is_symlink():
                errors.append(f"duplicate installation outside ~/.agents/skills: {duplicate}")

    _run_check(repo, [sys.executable, "tools/validate-contracts.py"], "contract checksum", errors)
    _run_check(
        repo,
        [sys.executable, "tools/generate-mcp-skill-references.py", "--check"],
        "generated reference",
        errors,
    )

    if require_mcp:
        configured, inspected = _mcp_configured(home)
        if not configured:
            suffix = f" (inspected {len(inspected)} existing config file(s))"
            errors.append(
                "RocketRide MCP configuration not detected; configure rocketride-mcp or set "
                f"ROCKETRIDE_MCP_CONFIGURED=1 for an externally managed connection{suffix}"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--skip-mcp-config", action="store_true")
    args = parser.parse_args()
    errors = check(args.repo.resolve(), args.home.resolve(), not args.skip_mcp_config)
    if errors:
        print("installation check failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("installation check passed: discovery, duplicates, MCP configuration, and contract checksums")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
