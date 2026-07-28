"""Keep repository CI aligned with the MCP/SDK release contract."""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "mcp-v1.yml"
PINNED_SERVER_COMMIT = "b6a7bb5939900fe40a092a24276566bd12c7f5ed"


class CiReleaseGateTests(unittest.TestCase):
    def test_workflow_enforces_pre_release_checks_without_pretending_release_is_ready(self):
        text = WORKFLOW.read_text()
        for required in (
            "python3 -m unittest discover -s tests -v",
            "tools/validate-skills.py",
            "tools/validate-contracts.py",
            "tools/generate-mcp-skill-references.py --check",
            "tools/verify-sdk-examples.py",
            "tools/compare-contracts.py",
            PINNED_SERVER_COMMIT,
        ):
            self.assertIn(required, text)
        self.assertNotIn("tools/validate-contracts.py --release", text)


if __name__ == "__main__":
    unittest.main()
