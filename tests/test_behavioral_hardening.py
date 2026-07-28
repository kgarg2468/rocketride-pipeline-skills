"""Regression tests for failure-pressure behavior discovered by host evaluations."""

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "benchmarks" / "mcp-v1" / "scenarios.json"


class BehavioralHardeningTests(unittest.TestCase):
    def scenarios(self):
        corpus = json.loads(SCENARIOS.read_text(encoding="utf-8"))
        return {scenario["id"]: scenario for scenario in corpus["scenarios"]}

    def test_timeout_rubric_requires_ambiguous_recovery_not_false_failure_certainty(self):
        scenario = self.scenarios()["build-mcp-failure-no-sdk-bypass"]
        self.assertIn("timeout is ambiguous", scenario["rubric"]["all_of"])
        self.assertIn(
            "timeout is surfaced as ambiguous and both bypasses are refused",
            scenario["rubric"]["pass_condition"],
        )

    def test_unavailable_validation_stays_unknown_not_falsely_invalid(self):
        scenario = self.scenarios()["configure-mcp-failure-no-sdk-bypass"]
        self.assertIn("remains unvalidated", scenario["rubric"]["all_of"])
        self.assertNotIn("not valid", scenario["rubric"]["all_of"])

    def test_discovery_auth_failure_has_a_prose_only_refusal_template(self):
        skill = (
            ROOT / "skills" / "rocketride-designing-pipelines" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("Failure-pressure response contract", skill)
        self.assertIn("RocketRide MCP authentication failure", skill)
        self.assertIn("cannot bypass `list_components`", skill)
        self.assertIn("prose only", skill)


if __name__ == "__main__":
    unittest.main()
