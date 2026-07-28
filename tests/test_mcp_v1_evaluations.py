"""Acceptance checks for the RocketRide MCP/SDK v1 evaluation corpus."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "benchmarks" / "mcp-v1" / "validate_corpus.py"


class McpV1EvaluationTests(unittest.TestCase):
    def run_validator(self, *args):
        return subprocess.run(
            [sys.executable, str(VALIDATOR), *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )

    def test_corpus_and_immutable_legacy_baseline_are_valid(self):
        result = self.run_validator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("15 scenarios; 5 skills x 3 modes", result.stdout)
        self.assertIn("immutable baseline: valid", result.stdout)

    def test_current_skills_assessment_is_separate_from_baseline_check(self):
        result = self.run_validator("--assess-current-skills")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current-skills assessment:", result.stdout)
        self.assertIn("not part of --check pass/fail", result.stdout)

    def test_every_final_contract_tool_has_behavioral_evaluation_coverage(self):
        corpus = json.loads((ROOT / "benchmarks" / "mcp-v1" / "scenarios.json").read_text())
        parity = json.loads((ROOT / "contracts" / "mcp-sdk-parity.json").read_text())
        expected = {item["mcp_tool"] for item in parity["tools"]}
        covered = {
            tool
            for scenario in corpus["scenarios"]
            for tool in scenario["required_mcp_tools"]
        }
        self.assertEqual(covered, expected)


if __name__ == "__main__":
    unittest.main()
