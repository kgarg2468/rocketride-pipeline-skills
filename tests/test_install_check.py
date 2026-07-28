"""Tests for portable skill installation checks."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools" / "check-install.py"


class InstallCheckTests(unittest.TestCase):
    def make_home(self):
        temporary = tempfile.TemporaryDirectory()
        home = Path(temporary.name)
        for relative in (".agents/skills", ".claude/skills"):
            target = home / relative
            target.mkdir(parents=True)
            for skill in (ROOT / "skills").iterdir():
                if (skill / "SKILL.md").is_file():
                    (target / skill.name).symlink_to(skill, target_is_directory=True)
        return temporary, home

    def run_check(self, home, configured=True):
        env = os.environ.copy()
        if configured:
            env["ROCKETRIDE_MCP_CONFIGURED"] = "1"
        else:
            env.pop("ROCKETRIDE_MCP_CONFIGURED", None)
            env.pop("ROCKETRIDE_MCP_URL", None)
        return subprocess.run(
            [sys.executable, str(CHECKER), "--repo", str(ROOT), "--home", str(home)],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
        )

    def test_check_accepts_canonical_discovery_and_external_mcp_marker(self):
        temporary, home = self.make_home()
        self.addCleanup(temporary.cleanup)
        result = self.run_check(home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("installation check passed", result.stdout)

    def test_check_rejects_conflicting_duplicate_installation(self):
        temporary, home = self.make_home()
        self.addCleanup(temporary.cleanup)
        duplicate_root = home / ".codex/skills"
        duplicate_root.mkdir(parents=True)
        first_skill = next(path for path in (ROOT / "skills").iterdir() if (path / "SKILL.md").is_file())
        (duplicate_root / first_skill.name).mkdir()
        result = self.run_check(home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate installation", result.stdout)

    def test_check_rejects_same_source_duplicate_installation(self):
        temporary, home = self.make_home()
        self.addCleanup(temporary.cleanup)
        duplicate_root = home / ".cursor/skills"
        duplicate_root.mkdir(parents=True)
        first_skill = next(path for path in (ROOT / "skills").iterdir() if (path / "SKILL.md").is_file())
        (duplicate_root / first_skill.name).symlink_to(first_skill, target_is_directory=True)
        result = self.run_check(home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate installation", result.stdout)


if __name__ == "__main__":
    unittest.main()
