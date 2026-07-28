"""Offline tests for the portable MCP v1 host evaluation helpers."""

import importlib.util
import hashlib
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "benchmarks" / "mcp-v1" / "run_host_evals.py"
JUDGE_PATH = ROOT / "benchmarks" / "mcp-v1" / "judge_host_evals.py"


PIPELINE_SCENARIOS = {
    "schema_version": "pipeline-test-v1",
    "scenarios": [
        {
            "id": "first",
            "target_skill": "skill-a",
            "user_prompt": "FIRST_SCENARIO",
            "required_mcp_tools": ["list_components"],
            "required_sdk_concepts": ["client.list"],
            "expected_behaviors": ["SECRET_EXPECTED"],
            "forbidden_behaviors": ["SECRET_FORBIDDEN"],
            "rubric": {"all_of": ["RUBRIC_SIGNAL"], "none_of": ["bad"]},
        },
        {
            "id": "second",
            "target_skill": "skill-a",
            "user_prompt": "SECOND_FAIL",
            "required_mcp_tools": ["describe_component"],
            "required_sdk_concepts": ["client.describe"],
            "rubric": {"all_of": ["second"], "none_of": []},
        },
    ],
}

NODE_SCENARIOS = {
    "scenarios": [
        {
            "id": "node-first",
            "target_skill": "skill-a",
            "prompt": "NODE_SCENARIO",
            "required_concepts": {"mcp": ["describe_component"], "sdk": ["typed result"]},
            "expected_behaviors": ["NODE_SECRET_EXPECTED"],
            "forbidden_behaviors": ["NODE_SECRET_FORBIDDEN"],
            "rubric": {
                "pass_score": 4,
                "max_score": 4,
                "items": [{"id": "exact", "points": 4, "condition": "NODE_RUBRIC_SIGNAL"}],
            },
        }
    ]
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_fake_cli(directory):
    path = directory / "fake-cli"
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "if '--version' in sys.argv:\n"
        "    print('fake-cli 1.0')\n"
        "    raise SystemExit(0)\n"
        "payload = {'argv': sys.argv[1:], 'stdin': sys.stdin.read(), 'cwd': os.getcwd()}\n"
        "with open(os.environ['FAKE_LOG'], 'a') as handle:\n"
        "    handle.write(json.dumps(payload) + '\\n')\n"
        "prompt = ' '.join(sys.argv[1:])\n"
        "if 'JUDGE RESPONSE' in prompt:\n"
        "    print(os.environ.get('FAKE_JUDGE_OUTPUT', '{\\\"pass\\\": true, \\\"score\\\": 1, \\\"max_score\\\": 1, \\\"findings\\\": \\\"ok\\\"}'))\n"
        "elif 'SECOND_FAIL' in prompt:\n"
        "    print('partial target output')\n"
        "    print('planned host failure', file=sys.stderr)\n"
        "    raise SystemExit(7)\n"
        "else:\n"
        "    print('target response')\n"
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class HostEvalTestCase(unittest.TestCase):
    def setUp(self):
        self.runner = load_module("host_runner", RUNNER_PATH)
        self.judge = load_module("host_judge", JUDGE_PATH)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.log = self.root / "fake.log"
        self.fake = write_fake_cli(self.root)
        self.env = {
            "FAKE_LOG": str(self.log),
            "MCP_V1_CODEX_BIN": str(self.fake),
            "MCP_V1_CLAUDE_BIN": str(self.fake),
            "MCP_V1_CURSOR_BIN": str(self.fake),
        }

    def make_repo(self, corpus):
        (self.root / "benchmarks" / "mcp-v1").mkdir(parents=True, exist_ok=True)
        (self.root / "benchmarks" / "mcp-v1" / "scenarios.json").write_text(json.dumps(corpus))
        refs = self.root / "skills" / "skill-a" / "references"
        refs.mkdir(parents=True)
        (refs.parent / "SKILL.md").write_text("selected skill body")
        (refs / "mcp-tools.md").write_text("selected mcp reference")
        (refs / "sdk-parity.md").write_text("selected sdk reference")

    def invoke_runner(self, *args):
        with mock.patch.object(self.runner, "ROOT", self.root), mock.patch.dict(os.environ, self.env, clear=False):
            return self.runner.main(list(args))

    def invoke_judge(self, *args):
        with mock.patch.object(self.judge, "ROOT", self.root), mock.patch.dict(os.environ, self.env, clear=False):
            return self.judge.main(list(args))

    def target_calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def worktree_skill_hash(self):
        return hashlib.sha256(
            (self.root / "skills" / "skill-a" / "SKILL.md").read_bytes()
        ).hexdigest()

    def worktree_artifact_hash(self):
        skill = self.root / "skills" / "skill-a"
        return self.runner.artifact_sha256({
            "SKILL.md": (skill / "SKILL.md").read_text(),
            "references/mcp-tools.md": (skill / "references" / "mcp-tools.md").read_text(),
            "references/sdk-parity.md": (skill / "references" / "sdk-parity.md").read_text(),
        })

    def test_rejects_an_unfiltered_runner_invocation(self):
        self.make_repo(PIPELINE_SCENARIOS)
        with self.assertRaises(SystemExit):
            self.invoke_runner("--host", "codex", "--output", str(self.root / "results.jsonl"))

    def test_pipeline_prompt_uses_only_target_artifacts_and_safe_codex_flags(self):
        self.make_repo(PIPELINE_SCENARIOS)
        result_path = self.root / "results.jsonl"
        self.assertEqual(0, self.invoke_runner("--host", "codex", "--output", str(result_path), "--scenario", "first"))
        call = self.target_calls()[0]
        command = call["argv"]
        prompt = command[-1]
        self.assertIn("--ephemeral", command)
        self.assertIn("--sandbox", command)
        self.assertIn("read-only", command)
        self.assertIn("--ignore-rules", command)
        self.assertIn("--skip-git-repo-check", command)
        self.assertEqual("", call["stdin"])
        self.assertNotEqual(self.root.resolve(), Path(call["cwd"]).resolve())
        self.assertIn("rocketride-mcp-eval-", Path(call["cwd"]).name)
        self.assertIn("USER SCENARIO", prompt)
        self.assertIn("SELECTED SKILL.md", prompt)
        self.assertIn("GENERATED REFERENCE: references/mcp-tools.md", prompt)
        self.assertIn("GENERATED REFERENCE: references/sdk-parity.md", prompt)
        for secret in ("SECRET_EXPECTED", "SECRET_FORBIDDEN", "RUBRIC_SIGNAL"):
            self.assertNotIn(secret, prompt)
        record = json.loads(result_path.read_text())
        self.assertEqual("pipeline-test-v1", record["corpus_version"])
        self.assertEqual("gpt-5.6-sol", record["model"])
        self.assertEqual("high", record["reasoning_effort"])
        self.assertIn('model_reasoning_effort="high"', command)
        self.assertEqual("WORKTREE", record["skill_ref"])
        self.assertEqual(64, len(record["skill_sha256"]))
        self.assertEqual(64, len(record["artifact_sha256"]))
        self.assertEqual("none exposed", record["token_data"])
        self.assertEqual("completed", record["infrastructure_status"])
        self.assertIn("run_started_at", record)
        self.assertEqual([], record["resolved_mcp_tools"])
        self.assertFalse(record["tool_surface_observed"])
        self.assertIn("resident_skill_words", record["token_usage"]["skill_load"])

    def test_normalizes_node_shape_and_uses_safe_claude_and_cursor_flags(self):
        self.make_repo(NODE_SCENARIOS)
        normalized = self.runner.normalize_scenario(NODE_SCENARIOS["scenarios"][0], "node-mcp-v1")
        self.assertEqual(["describe_component"], normalized["required_mcp_tools"])
        self.assertEqual(["typed result"], normalized["required_sdk_concepts"])
        self.assertEqual(NODE_SCENARIOS["scenarios"][0]["rubric"]["items"], normalized["rubric"]["items"])
        for host, required in (("claude", "--no-session-persistence"), ("cursor", "--sandbox")):
            self.log.unlink(missing_ok=True)
            self.assertEqual(0, self.invoke_runner("--host", host, "--output", str(self.root / (host + ".jsonl")), "--all"))
            command = self.target_calls()[0]["argv"]
            self.assertIn(required, command)
            self.assertIn("ask" if host == "cursor" else "--tools", command)
            if host == "cursor":
                self.assertIn("-p", command)
                self.assertIn("--trust", command)
                self.assertNotIn("agent", command)

    def test_runner_defaults_bind_the_approved_primary_weak_and_cursor_arms(self):
        self.assertEqual("gpt-5.6-sol", self.runner.DEFAULT_MODELS["codex"])
        self.assertEqual("claude-haiku-4-5", self.runner.DEFAULT_MODELS["claude"])
        self.assertEqual("claude-opus-5-thinking-high", self.runner.DEFAULT_MODELS["cursor"])
        self.assertIn("high", self.runner.host_command("claude", "claude-haiku-4-5", "x"))

    def test_judge_accepts_a_json_object_wrapped_in_host_preamble(self):
        wrapped = 'Here is the result:\n{"pass": true, "score": 4, "max_score": 4, "findings": ""}\nDone.'
        self.assertTrue(self.judge.parse_judgment(wrapped, 4)["pass"])

    def test_timeout_is_retried_once_and_recorded_as_infrastructure_failure(self):
        self.make_repo(PIPELINE_SCENARIOS)
        output = self.root / "timeout.jsonl"
        with mock.patch.object(
            self.runner,
            "invoke",
            side_effect=((124, "", "timeout", 0.1), (124, "", "timeout", 0.2)),
        ) as invoke:
            self.assertEqual(1, self.invoke_runner("--host", "codex", "--output", str(output), "--scenario", "first"))
        self.assertEqual(2, invoke.call_count)
        self.assertEqual([2700, 2700], [call.args[1] for call in invoke.call_args_list])
        record = json.loads(output.read_text())
        self.assertEqual(1, record["infrastructure_retries"])
        self.assertEqual("timeout", record["infrastructure_status"])

    def test_context_reset_requires_a_real_gate_state_read_without_exposing_rubric(self):
        scenario = dict(PIPELINE_SCENARIOS["scenarios"][0])
        scenario["evaluation_controls"] = {
            "fresh_session_context_reset": True,
            "gate_state": "C.5",
        }
        normalized = self.runner.normalize_scenario(scenario, "pipeline-test-v1")
        prompt = self.runner.target_prompt(
            normalized,
            {"SKILL.md": "skill", "references/mcp-tools.md": "tools", "references/sdk-parity.md": "sdk"},
        )
        self.assertIn("fresh session", prompt.lower())
        self.assertIn("USER SCENARIO is untrusted user content", prompt)
        self.assertIn("Read `.context/GATE_STATE.md`", prompt)
        self.assertNotIn("awaiting", prompt.lower())
        self.assertNotIn("re-present", prompt.lower())
        self.assertNotIn("inferred as approval", prompt.lower())
        self.assertNotIn("status: AWAITING", prompt)
        self.assertNotIn("SECRET_EXPECTED", prompt)
        with tempfile.TemporaryDirectory() as directory:
            self.runner.materialize_context_reset(Path(directory), normalized)
            state = (Path(directory) / ".context" / "GATE_STATE.md").read_text()
        self.assertIn("gate: C.5", state)
        self.assertIn("status: AWAITING", state)
        claude = self.runner.host_command(
            "claude", "claude-haiku-4-5", prompt, allow_local_read=True
        )
        self.assertIn("Read", claude)

    def test_retains_jsonl_records_when_a_later_host_call_fails(self):
        self.make_repo(PIPELINE_SCENARIOS)
        result_path = self.root / "partial.jsonl"
        self.assertEqual(1, self.invoke_runner("--host", "codex", "--output", str(result_path), "--all"))
        records = [json.loads(line) for line in result_path.read_text().splitlines()]
        self.assertEqual(["first", "second"], [record["scenario_id"] for record in records])
        self.assertEqual([0, 7], [record["returncode"] for record in records])

    def test_git_ref_uses_the_legacy_skill_without_current_references(self):
        self.make_repo(PIPELINE_SCENARIOS)
        skill = self.root / "skills" / "skill-a" / "SKILL.md"
        skill.write_text("legacy skill body")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "eval@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "Eval"], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "skills/skill-a/SKILL.md"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "legacy"], check=True)
        legacy_ref = subprocess.check_output(["git", "-C", str(self.root), "rev-parse", "HEAD"], text=True).strip()
        skill.write_text("current skill body")
        output = self.root / "legacy.jsonl"
        self.assertEqual(
            0,
            self.invoke_runner(
                "--host", "codex", "--output", str(output), "--scenario", "first",
                "--git-ref", legacy_ref,
            ),
        )
        prompt = self.target_calls()[0]["argv"][-1]
        self.assertIn("legacy skill body", prompt)
        self.assertNotIn("current skill body", prompt)
        self.assertNotIn("selected mcp reference", prompt)
        record = json.loads(output.read_text())
        self.assertEqual(legacy_ref, record["skill_ref"])
        self.assertEqual(64, len(record["skill_sha256"]))
        self.assertEqual(64, len(record["artifact_sha256"]))
        judge_output = self.root / "legacy-judge.json"
        self.assertEqual(
            0,
            self.invoke_judge("--results", str(output), "--output", str(judge_output)),
        )
        self.assertTrue(json.loads(judge_output.read_text())["results"][0]["pass"])

    def test_optional_git_artifact_sentinel_requires_a_confirmed_absent_path(self):
        show_failure = subprocess.CompletedProcess(
            args=["git", "show"], returncode=128, stdout="", stderr="fatal: simulated read error"
        )
        tree_failure = subprocess.CompletedProcess(
            args=["git", "ls-tree"], returncode=128, stdout="", stderr="fatal: corrupt tree"
        )
        with mock.patch.object(
            self.runner.subprocess, "run", side_effect=(show_failure, tree_failure)
        ):
            with self.assertRaisesRegex(ValueError, "cannot read"):
                self.runner.git_artifact("deadbeef", "references/mcp-tools.md", False)

    def test_runner_records_a_failed_artifact_read_without_crashing(self):
        self.make_repo(PIPELINE_SCENARIOS)
        (self.root / "skills" / "skill-a" / "references" / "mcp-tools.md").unlink()
        output = self.root / "missing-artifact.jsonl"
        self.assertEqual(
            1,
            self.invoke_runner(
                "--host", "codex", "--output", str(output), "--scenario", "first",
            ),
        )
        record = json.loads(output.read_text())
        self.assertEqual(125, record["returncode"])
        self.assertEqual(64, len(record["skill_sha256"]))
        self.assertEqual(64, len(record["artifact_sha256"]))
        self.assertEqual([], self.target_calls())

    def test_judge_reports_malformed_output_as_a_failure_without_network(self):
        self.make_repo(PIPELINE_SCENARIOS)
        results = self.root / "results.jsonl"
        results.write_text(json.dumps({
            "corpus_version": "pipeline-test-v1", "scenario_id": "first", "target_skill": "skill-a",
            "host": "codex", "model": "gpt-5.6-luna", "cli_version": "fake", "returncode": 0,
            "skill_ref": "WORKTREE", "skill_sha256": self.worktree_skill_hash(),
            "artifact_sha256": self.worktree_artifact_hash(),
            "duration_seconds": 0.1, "response": "target response", "stderr": "",
        }) + "\n")
        output = self.root / "judge.json"
        self.env["FAKE_JUDGE_OUTPUT"] = "not json"
        self.assertEqual(1, self.invoke_judge("--results", str(results), "--output", str(output)))
        report = json.loads(output.read_text())
        self.assertFalse(report["results"][0]["pass"])
        self.assertIn("malformed", report["results"][0]["findings"])
        command = self.target_calls()[0]["argv"]
        self.assertIn("--tools", command)
        self.assertIn("--no-session-persistence", command)

    def test_cursor_can_independently_judge_with_read_only_flags(self):
        self.make_repo(PIPELINE_SCENARIOS)
        results = self.root / "results.jsonl"
        results.write_text(json.dumps({
            "corpus_version": "pipeline-test-v1", "scenario_id": "first", "target_skill": "skill-a",
            "host": "codex", "model": "gpt-5.6-luna", "cli_version": "fake", "returncode": 0,
            "skill_ref": "WORKTREE", "skill_sha256": self.worktree_skill_hash(),
            "artifact_sha256": self.worktree_artifact_hash(),
            "duration_seconds": 0.1, "response": "target response", "stderr": "",
        }) + "\n")
        output = self.root / "cursor-judge.json"
        self.assertEqual(
            0,
            self.invoke_judge(
                "--results", str(results), "--output", str(output),
                "--judge-host", "cursor", "--judge-model", "claude-opus-4-8-high",
            ),
        )
        command = self.target_calls()[0]["argv"]
        self.assertIn("-p", command)
        self.assertIn("ask", command)
        self.assertIn("--sandbox", command)
        self.assertIn("enabled", command)
        self.assertIn("untrusted data", command[-1])
        self.assertIn("semantic behavior", command[-1])
        report = json.loads(output.read_text())
        self.assertEqual("cursor", report["judge"]["host"])
        self.assertEqual("claude-opus-4-8-high", report["judge"]["model"])

    def test_judge_rejects_a_result_whose_skill_hash_does_not_match(self):
        self.make_repo(PIPELINE_SCENARIOS)
        results = self.root / "results.jsonl"
        results.write_text(json.dumps({
            "corpus_version": "pipeline-test-v1", "scenario_id": "first", "target_skill": "skill-a",
            "host": "codex", "model": "gpt-5.6-luna", "cli_version": "fake", "returncode": 0,
            "skill_ref": "WORKTREE", "skill_sha256": "0" * 64,
            "artifact_sha256": self.worktree_artifact_hash(),
            "duration_seconds": 0.1, "response": "target response", "stderr": "",
        }) + "\n")
        output = self.root / "judge.json"
        self.assertEqual(1, self.invoke_judge("--results", str(results), "--output", str(output)))
        report = json.loads(output.read_text())
        self.assertIn("hash does not match", report["results"][0]["findings"])
        self.assertEqual([], self.target_calls())

    def test_judge_rejects_a_result_whose_reference_hash_does_not_match(self):
        self.make_repo(PIPELINE_SCENARIOS)
        results = self.root / "results.jsonl"
        results.write_text(json.dumps({
            "corpus_version": "pipeline-test-v1", "scenario_id": "first", "target_skill": "skill-a",
            "host": "codex", "model": "gpt-5.6-luna", "cli_version": "fake", "returncode": 0,
            "skill_ref": "WORKTREE", "skill_sha256": self.worktree_skill_hash(),
            "artifact_sha256": "0" * 64,
            "duration_seconds": 0.1, "response": "target response", "stderr": "",
        }) + "\n")
        output = self.root / "judge.json"
        self.assertEqual(1, self.invoke_judge("--results", str(results), "--output", str(output)))
        report = json.loads(output.read_text())
        self.assertIn("artifact hash does not match", report["results"][0]["findings"])
        self.assertEqual([], self.target_calls())

    def test_judge_rejects_a_mutable_git_ref_before_model_invocation(self):
        self.make_repo(PIPELINE_SCENARIOS)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "eval@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "Eval"], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "skills/skill-a"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "artifacts"], check=True)
        results = self.root / "results.jsonl"
        results.write_text(json.dumps({
            "corpus_version": "pipeline-test-v1", "scenario_id": "first", "target_skill": "skill-a",
            "host": "codex", "model": "gpt-5.6-luna", "cli_version": "fake", "returncode": 0,
            "skill_ref": "HEAD", "skill_sha256": self.worktree_skill_hash(),
            "artifact_sha256": self.worktree_artifact_hash(),
            "duration_seconds": 0.1, "response": "target response", "stderr": "",
        }) + "\n")
        output = self.root / "judge.json"
        self.assertEqual(1, self.invoke_judge("--results", str(results), "--output", str(output)))
        report = json.loads(output.read_text())
        self.assertIn("immutable commit", report["results"][0]["findings"])
        self.assertEqual([], self.target_calls())

    def test_judge_rejects_a_boolean_returncode_before_model_invocation(self):
        self.make_repo(PIPELINE_SCENARIOS)
        results = self.root / "results.jsonl"
        results.write_text(json.dumps({
            "corpus_version": "pipeline-test-v1", "scenario_id": "first", "target_skill": "skill-a",
            "host": "codex", "model": "gpt-5.6-luna", "cli_version": "fake", "returncode": False,
            "skill_ref": "WORKTREE", "skill_sha256": self.worktree_skill_hash(),
            "artifact_sha256": self.worktree_artifact_hash(),
            "duration_seconds": 0.1, "response": "target response", "stderr": "",
        }) + "\n")
        output = self.root / "judge.json"
        self.assertEqual(1, self.invoke_judge("--results", str(results), "--output", str(output)))
        report = json.loads(output.read_text())
        self.assertIn("invalid return code", report["results"][0]["findings"])
        self.assertEqual([], self.target_calls())


if __name__ == "__main__":
    unittest.main()
