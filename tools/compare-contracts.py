#!/usr/bin/env python3
"""Require byte-identical RocketRide contract snapshots across skill repos."""

from __future__ import annotations

import argparse
from pathlib import Path


FILES = (
    "mcp-tools-list.json",
    "python-sdk-surface.json",
    "typescript-sdk-surface.json",
    "mcp-sdk-parity.json",
    "SHA256SUMS",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("other_repo", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    other = args.other_repo.resolve()
    errors = []
    for name in FILES:
        left = root / "contracts" / name
        right = other / "contracts" / name
        if not left.is_file() or not right.is_file():
            errors.append(f"{name}: missing from one repository")
        elif left.read_bytes() != right.read_bytes():
            errors.append(f"{name}: byte mismatch")
    if errors:
        print("cross-repository contract parity failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("cross-repository contract parity passed: 5 byte-identical artifacts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
