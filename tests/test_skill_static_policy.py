"""Acceptance tests for the static MCP/SDK skill policy validator."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "tools" / "validate-skills.py"


def run_validator(root):
    return subprocess.run(
        [sys.executable, str(VALIDATOR), "--root", str(root)],
        text=True,
        capture_output=True,
    )


class SkillStaticPolicyTests(unittest.TestCase):
    def make_fixture(self):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "skills" / "example-skill" / "references").mkdir(parents=True)
        (root / "contracts").mkdir()
        shutil.copy2(
            ROOT / "contracts" / "mcp-sdk-parity.json",
            root / "contracts" / "mcp-sdk-parity.json",
        )
        shutil.copytree(ROOT / "benchmarks", root / "benchmarks")
        (root / "skills" / "example-skill" / "references" / "mcp-tools.md").write_text("MCP tools\n")
        (root / "skills" / "example-skill" / "references" / "sdk-parity.md").write_text("SDK parity\n")
        (root / "skills" / "example-skill" / "SKILL.md").write_text(
            "---\n"
            "name: example-skill\n"
            "description: Use when Python SDK client or API work needs MCP policy guidance.\n"
            "---\n\n"
            "The RocketRide MCP server is the runtime execution and acceptance authority.\n"
            "Read `references/mcp-tools.md` and `references/sdk-parity.md`.\n"
            "Never use a RocketRide SDK as a fallback, bypass, or substitute when MCP fails.\n"
        )
        return temporary, root

    def test_real_repository_passes(self):
        result = run_validator(ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skills", result.stdout)
        self.assertIn("26 MCP tools", result.stdout)

    def test_rejects_extra_frontmatter_key(self):
        temporary, root = self.make_fixture()
        self.addCleanup(temporary.cleanup)
        skill = root / "skills" / "example-skill" / "SKILL.md"
        skill.write_text(skill.read_text().replace("name: example-skill\n", "name: example-skill\nworkflow: execute\n"))
        result = run_validator(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("frontmatter key 'workflow' is not allowed", result.stdout)

    def test_rejects_indirect_reference_path(self):
        temporary, root = self.make_fixture()
        self.addCleanup(temporary.cleanup)
        skill = root / "skills" / "example-skill" / "SKILL.md"
        skill.write_text(skill.read_text().replace("references/mcp-tools.md", "../rocketride-other/references/mcp-tools.md"))
        result = run_validator(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cross-skill reference path", result.stdout)

    def test_rejects_obsolete_alias(self):
        temporary, root = self.make_fixture()
        self.addCleanup(temporary.cleanup)
        skill = root / "skills" / "example-skill" / "SKILL.md"
        skill.write_text(skill.read_text() + "\nDo not call fetch_node_index.\n")
        result = run_validator(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("obsolete or invented MCP alias 'fetch_node_index'", result.stdout)

    def test_rejects_missing_no_fallback_policy(self):
        temporary, root = self.make_fixture()
        self.addCleanup(temporary.cleanup)
        skill = root / "skills" / "example-skill" / "SKILL.md"
        skill.write_text(skill.read_text().replace("Never use a RocketRide SDK as a fallback, bypass, or substitute when MCP fails.\n", ""))
        result = run_validator(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("explicitly refuse SDK fallback", result.stdout)

    def test_rejects_description_without_sdk_relevant_trigger(self):
        temporary, root = self.make_fixture()
        self.addCleanup(temporary.cleanup)
        skill = root / "skills" / "example-skill" / "SKILL.md"
        skill.write_text(
            skill.read_text().replace(
                "description: Use when Python SDK client or API work needs MCP policy guidance.",
                "description: Use when MCP runtime work needs policy guidance.",
            )
        )
        result = run_validator(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("description must mention an SDK-relevant trigger", result.stdout)

    def test_rejects_missing_evaluation_coverage(self):
        temporary, root = self.make_fixture()
        self.addCleanup(temporary.cleanup)
        scenarios_path = root / "benchmarks" / "mcp-v1" / "scenarios.json"
        scenarios = json.loads(scenarios_path.read_text())
        for scenario in scenarios["scenarios"]:
            scenario.pop("required_mcp_tools", None)
            concepts = scenario.get("required_concepts")
            if isinstance(concepts, dict):
                concepts["mcp"] = [item for item in concepts.get("mcp", []) if item != "list_components"]
        scenarios_path.write_text(json.dumps(scenarios))
        result = run_validator(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing behavioral-evaluation coverage:", result.stdout)
        self.assertIn("list_components", result.stdout)


if __name__ == "__main__":
    unittest.main()
