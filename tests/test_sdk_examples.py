"""Fast, offline checks for the pinned SDK examples verifier."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "tools" / "verify-sdk-examples.py"
REFRESHER = ROOT / "tools" / "refresh-contracts.py"
EXAMPLES = (
    ROOT / "examples" / "sdk" / "python_pipeline.py",
    ROOT / "examples" / "sdk" / "typescript_pipeline.ts",
)
FORBIDDEN = (
    "describe_pipeline",
    "run_dropper_pipe",
    "get_pipeline_trace",
    "sql_query",
    "graph_query",
    "vector_search",
    "send_files",
    "sendFiles",
)


class SdkExamplesTests(unittest.TestCase):
    def make_server_tree(self, git_body, expected_commit="expected"):
        temporary = tempfile.TemporaryDirectory()
        root = pathlib.Path(temporary.name)
        (root / "contracts").mkdir()
        package = {
            "package": {
                "verification": {"source_commit": expected_commit},
                "verified_installed_version": "1.3.0",
            }
        }
        for name in ("python-sdk-surface.json", "typescript-sdk-surface.json"):
            (root / "contracts" / name).write_text(json.dumps(package), encoding="utf-8")
        fake_bin = root / "bin"
        fake_bin.mkdir()
        fake_git = fake_bin / "git"
        fake_git.write_text("#!/bin/sh\n" + git_body + "\n", encoding="utf-8")
        fake_git.chmod(0o755)
        return temporary, root, fake_bin

    def run_verifier(self, server_tree, fake_bin):
        environment = os.environ.copy()
        environment["PATH"] = str(fake_bin) + os.pathsep + environment.get("PATH", "")
        return subprocess.run(
            [sys.executable, str(VERIFIER), "--server-tree", str(server_tree), "--python-only"],
            cwd=ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            timeout=15,
        )

    def test_version_mismatch_fails_closed(self):
        temporary, server_tree, fake_bin = self.make_server_tree("echo wrong-commit")
        with temporary:
            result = self.run_verifier(server_tree, fake_bin)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HEAD", result.stderr)

    def test_git_subprocess_failure_fails_closed(self):
        temporary, server_tree, fake_bin = self.make_server_tree("exit 17")
        with temporary:
            result = self.run_verifier(server_tree, fake_bin)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("git", result.stderr.lower())

    def test_examples_do_not_contain_forbidden_mcp_equivalents(self):
        for example in EXAMPLES:
            text = example.read_text(encoding="utf-8")
            for name in FORBIDDEN:
                self.assertNotIn(name, text, f"{name} must not appear in {example}")
            self.assertIn("explicit SDK-code example only", text)
            self.assertIn("never use as fallback", text)

    def test_python_status_poll_uses_the_sdk_dict_result_shape(self):
        text = EXAMPLES[0].read_text(encoding="utf-8")
        self.assertIn('status.get("completed")', text)
        self.assertNotIn("status.completed", text)

    def test_sdk_install_verification_builds_from_temporary_copies(self):
        verifier = VERIFIER.read_text(encoding="utf-8")
        refresher = REFRESHER.read_text(encoding="utf-8")
        self.assertIn('source_copy = temporary_root / "python-client"', verifier)
        self.assertIn("pip\", \"install\", \"--no-input\", str(source_copy)", verifier)
        self.assertIn('python_example = temporary_root / "python-example.py"', verifier)
        self.assertIn("shutil.copy2(str(PYTHON_EXAMPLE), str(python_example))", verifier)
        self.assertNotIn('"py_compile", str(PYTHON_EXAMPLE)', verifier)
        self.assertIn("from rocketride import Question, RocketRideClient", verifier)
        self.assertIn("'chat': (('self', 'token', 'question', 'on_sse')", verifier)
        self.assertIn("'pipe': (('self', 'token', 'objinfo', 'mime_type', 'provider', 'on_sse')", verifier)
        self.assertIn("'send_files': (('self', 'files', 'token')", verifier)
        self.assertIn("RocketRideClient.DataPipe", verifier)
        self.assertIn("await pipe.write(new Uint8Array())", verifier)
        self.assertIn('typescript-shape-check.ts', verifier)
        self.assertIn("await client.chat({ token, question });", verifier)
        self.assertIn("const taskToken: string = started.token;", verifier)
        self.assertIn("const completed: boolean = status.completed;", verifier)
        self.assertIn('python_source = root / "client-python-source"', refresher)
        self.assertIn('typescript_source = root / "client-typescript-source"', refresher)


if __name__ == "__main__":
    unittest.main()
