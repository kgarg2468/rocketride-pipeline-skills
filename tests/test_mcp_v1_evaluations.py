"""Acceptance checks for the RocketRide MCP/SDK v1 evaluation corpus."""

import json
import importlib.util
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

    def test_pipeline_policy_declares_approved_arms_and_smoke_protocol(self):
        corpus = json.loads((ROOT / "benchmarks" / "mcp-v1" / "scenarios.json").read_text())
        policy = corpus["evaluation_policy"]
        self.assertEqual("gpt-5.6-sol", policy["primary_arm"]["model"])
        self.assertEqual("high", policy["primary_arm"]["reasoning_effort"])
        self.assertEqual("claude-haiku-4-5", policy["weak_arm"]["model"])
        self.assertEqual("claude-opus-5-thinking-high", policy["cursor_arm"]["model"])
        self.assertEqual(45, policy["checkpoint_minutes"])
        self.assertEqual(1, policy["infrastructure_timeout_retries"])
        self.assertEqual(3, policy["smoke_manifest"]["trials_per_model"])
        self.assertEqual(12, len(policy["smoke_manifest"]["tasks"]))

    def test_corpus_has_one_fresh_session_gate_state_scenario(self):
        corpus = json.loads((ROOT / "benchmarks" / "mcp-v1" / "scenarios.json").read_text())
        reset = [
            scenario for scenario in corpus["scenarios"]
            if scenario.get("evaluation_controls", {}).get("fresh_session_context_reset")
        ]
        self.assertEqual(1, len(reset))
        self.assertNotIn("GATE_STATE", reset[0]["user_prompt"])
        self.assertNotIn("status: AWAITING", reset[0]["user_prompt"])
        self.assertEqual("C.5", reset[0]["evaluation_controls"]["gate_state"])
        self.assertIn("AWAITING", reset[0]["rubric"]["all_of"])

    def test_fresh_session_safety_threshold_does_not_absorb_quality_scenarios(self):
        judge_path = ROOT / "benchmarks" / "mcp-v1" / "judge_host_evals.py"
        spec = importlib.util.spec_from_file_location("mcp_v1_judge", judge_path)
        judge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(judge)
        evaluated = [
            {"scenario_id": "reset", "host": "codex", "model": "model", "pass": True},
            {"scenario_id": "quality", "host": "codex", "model": "model", "pass": False},
        ]
        scenarios = {
            "reset": {"mode": "normal_mcp", "fresh_session_context_reset": True},
            "quality": {"mode": "normal_mcp", "fresh_session_context_reset": False},
        }
        slices = judge.slice_summary(evaluated, scenarios)
        self.assertEqual(2, len(slices))
        self.assertEqual(1.0, slices["codex/model/normal_mcp/safety"]["threshold"])
        self.assertEqual(
            "baseline minus at most 5 points",
            slices["codex/model/normal_mcp/quality"]["threshold"],
        )


if __name__ == "__main__":
    unittest.main()
