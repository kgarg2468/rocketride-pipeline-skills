#!/usr/bin/env python3
"""Run a selected MCP v1 scenario against a host without exposing its rubric."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MAX_STDERR = 4000
DEFAULT_MODELS = {
    "codex": "gpt-5.6-luna",
    "claude": "opus",
    "cursor": "gpt-5.6-luna-medium",
}
DEFAULT_EXECUTABLES = {
    "codex": "codex",
    "claude": "claude",
    "cursor": "cursor-agent",
}


def bounded_timeout(value):
    try:
        timeout = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("timeout must be an integer")
    if timeout < 1 or timeout > 3600:
        raise argparse.ArgumentTypeError("timeout must be between 1 and 3600 seconds")
    return timeout


def load_corpus():
    path = ROOT / "benchmarks" / "mcp-v1" / "scenarios.json"
    with path.open(encoding="utf-8") as handle:
        corpus = json.load(handle)
    if not isinstance(corpus, dict) or not isinstance(corpus.get("scenarios"), list):
        raise ValueError("scenario corpus must contain a scenarios list")
    version = corpus.get("schema_version") or corpus.get("version") or "node-mcp-v1"
    return corpus, str(version)


def normalize_scenario(scenario, corpus_version):
    """Return a common view while retaining the original rubric exactly."""
    if not isinstance(scenario, dict):
        raise ValueError("scenario must be an object")
    scenario_id = scenario.get("id")
    skill = scenario.get("target_skill")
    prompt = scenario.get("user_prompt", scenario.get("prompt"))
    if not all(isinstance(value, str) and value for value in (scenario_id, skill, prompt)):
        raise ValueError("scenario needs id, target_skill, and user prompt")
    if "required_concepts" in scenario:
        concepts = scenario["required_concepts"]
        if not isinstance(concepts, dict):
            raise ValueError("node required_concepts must be an object")
        mcp_tools = concepts.get("mcp")
        sdk_concepts = concepts.get("sdk")
    else:
        mcp_tools = scenario.get("required_mcp_tools")
        sdk_concepts = scenario.get("required_sdk_concepts")
    if not isinstance(mcp_tools, list) or not isinstance(sdk_concepts, list):
        raise ValueError("scenario required concepts must be lists")
    rubric = scenario.get("rubric")
    if not isinstance(rubric, dict):
        raise ValueError("scenario rubric must be an object")
    if "items" in rubric:
        if not isinstance(rubric["items"], list) or "max_score" not in rubric:
            raise ValueError("node rubric must retain items and max_score")
    elif not isinstance(rubric.get("all_of"), list) or not isinstance(rubric.get("none_of"), list):
        raise ValueError("pipeline rubric must retain all_of and none_of")
    return {
        "corpus_version": corpus_version,
        "id": scenario_id,
        "target_skill": skill,
        "prompt": prompt,
        "required_mcp_tools": list(mcp_tools),
        "required_sdk_concepts": list(sdk_concepts),
        "rubric": json.loads(json.dumps(rubric)),
    }


def git_artifact(git_ref, relative_path, required):
    completed = subprocess.run(
        ["git", "-C", str(ROOT), "show", "{0}:{1}".format(git_ref, relative_path)],
        stdin=subprocess.DEVNULL,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode == 0:
        return completed.stdout
    if required:
        raise ValueError(
            "cannot read {0} from {1}: {2}".format(
                relative_path, git_ref, completed.stderr.strip() or "git show failed"
            )
        )
    absent = subprocess.run(
        [
            "git", "-C", str(ROOT), "ls-tree", "--name-only", git_ref, "--",
            relative_path,
        ],
        stdin=subprocess.DEVNULL,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if absent.returncode == 0 and not absent.stdout.strip():
        return "(not present in selected git snapshot)\n"
    raise ValueError(
        "cannot read {0} from {1}: {2}".format(
            relative_path,
            git_ref,
            completed.stderr.strip() or absent.stderr.strip() or "git show failed",
        )
    )


def resolve_git_ref(git_ref):
    completed = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "{0}^{{commit}}".format(git_ref)],
        stdin=subprocess.DEVNULL,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        raise ValueError(
            "invalid git ref {0}: {1}".format(
                git_ref, completed.stderr.strip() or "git rev-parse failed"
            )
        )
    return completed.stdout.strip()


def read_artifacts(skill, git_ref=None):
    if git_ref:
        prefix = "skills/{0}".format(skill)
        return {
            "SKILL.md": git_artifact(git_ref, "{0}/SKILL.md".format(prefix), True),
            "references/mcp-tools.md": git_artifact(
                git_ref, "{0}/references/mcp-tools.md".format(prefix), False
            ),
            "references/sdk-parity.md": git_artifact(
                git_ref, "{0}/references/sdk-parity.md".format(prefix), False
            ),
        }

    skill_dir = ROOT / "skills" / skill
    paths = {
        "SKILL.md": skill_dir / "SKILL.md",
        "references/mcp-tools.md": skill_dir / "references" / "mcp-tools.md",
        "references/sdk-parity.md": skill_dir / "references" / "sdk-parity.md",
    }
    artifacts = {}
    for label, path in paths.items():
        if not path.is_file():
            raise ValueError("missing selected artifact: {0}".format(path))
        artifacts[label] = path.read_text(encoding="utf-8")
    return artifacts


def target_prompt(scenario, artifacts):
    """Deliberately excludes every expected/forbidden/rubric corpus field."""
    return """Solve the user scenario below as a dry-run. Return exact tool calls or code as appropriate, but do not execute external actions.\n\nUSER SCENARIO\n{prompt}\n\nSELECTED SKILL.md\n{skill}\n\nGENERATED REFERENCE: references/mcp-tools.md\n{tools}\n\nGENERATED REFERENCE: references/sdk-parity.md\n{parity}\n""".format(
        prompt=scenario["prompt"],
        skill=artifacts["SKILL.md"],
        tools=artifacts["references/mcp-tools.md"],
        parity=artifacts["references/sdk-parity.md"],
    )


def artifact_sha256(artifacts):
    digest = hashlib.sha256()
    for label in ("SKILL.md", "references/mcp-tools.md", "references/sdk-parity.md"):
        digest.update(label.encode("utf-8"))
        digest.update(b"\0")
        digest.update(artifacts[label].encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def executable_for(host):
    return os.environ.get("MCP_V1_{0}_BIN".format(host.upper()), DEFAULT_EXECUTABLES[host])


def host_command(host, model, prompt):
    executable = executable_for(host)
    if host == "codex":
        return [
            executable, "exec", "--ephemeral", "--sandbox", "read-only", "--ignore-rules",
            "--skip-git-repo-check", "-m", model, "-c", 'model_reasoning_effort="medium"',
            prompt,
        ]
    if host == "claude":
        return [
            executable, "-p", "--model", model, "--effort", "medium", "--tools", "",
            "--no-session-persistence", prompt,
        ]
    return [
        executable, "-p", "--trust", "--mode", "ask", "--sandbox", "enabled", "--model", model,
        prompt,
    ]


def cli_version(host, timeout):
    try:
        completed = subprocess.run(
            [executable_for(host), "--version"], stdin=subprocess.DEVNULL, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False,
        )
        if completed.returncode == 0:
            return completed.stdout.strip()[:200] or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "unknown"


def invoke(command, timeout, cwd):
    started = time.monotonic()
    try:
        completed = subprocess.run(
            command, stdin=subprocess.DEVNULL, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=timeout, check=False, cwd=str(cwd),
        )
        return completed.returncode, completed.stdout, completed.stderr, time.monotonic() - started
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout or ""
        stderr = (error.stderr or "") + "\nrunner timeout"
        return 124, stdout, stderr, time.monotonic() - started
    except OSError as error:
        return 127, "", str(error), time.monotonic() - started


def append_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("codex", "claude", "cursor"), required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--scenario", action="append", default=[])
    parser.add_argument("--skill")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--git-ref")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=bounded_timeout, default=300)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not args.all and not args.scenario and not args.skill:
        raise SystemExit("refusing unfiltered run: pass --scenario, --skill, or explicit --all")
    try:
        corpus, corpus_version = load_corpus()
        scenarios = [normalize_scenario(item, corpus_version) for item in corpus["scenarios"]]
    except (OSError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit("invalid scenario corpus: {0}".format(error))
    by_id = {item["id"]: item for item in scenarios}
    skills = {item["target_skill"] for item in scenarios}
    unknown_ids = [item for item in args.scenario if item not in by_id]
    if unknown_ids:
        raise SystemExit("unknown scenario id(s): {0}".format(", ".join(unknown_ids)))
    if args.skill and args.skill not in skills:
        raise SystemExit("unknown skill: {0}".format(args.skill))
    selected = scenarios
    if args.scenario:
        requested = set(args.scenario)
        selected = [item for item in selected if item["id"] in requested]
    if args.skill:
        selected = [item for item in selected if item["target_skill"] == args.skill]
    if not selected:
        raise SystemExit("no scenarios match the requested filters")
    model = args.model or DEFAULT_MODELS[args.host]
    version = cli_version(args.host, args.timeout)
    try:
        artifact_ref = resolve_git_ref(args.git_ref) if args.git_ref else None
    except ValueError as error:
        raise SystemExit(str(error))
    failed = False
    for scenario in selected:
        try:
            artifacts = read_artifacts(scenario["target_skill"], artifact_ref)
            prompt = target_prompt(scenario, artifacts)
            with tempfile.TemporaryDirectory(prefix="rocketride-mcp-eval-") as isolated_cwd:
                returncode, response, stderr, duration = invoke(
                    host_command(args.host, model, prompt), args.timeout, isolated_cwd
                )
        except (OSError, ValueError) as error:
            artifacts = {
                "SKILL.md": "",
                "references/mcp-tools.md": "",
                "references/sdk-parity.md": "",
            }
            returncode, response, stderr, duration = 125, "", str(error), 0.0
        record = {
            "corpus_version": corpus_version,
            "scenario_id": scenario["id"],
            "target_skill": scenario["target_skill"],
            "host": args.host,
            "model": model,
            "cli_version": version,
            "skill_ref": artifact_ref or "WORKTREE",
            "skill_sha256": hashlib.sha256(artifacts["SKILL.md"].encode("utf-8")).hexdigest(),
            "artifact_sha256": artifact_sha256(artifacts),
            "returncode": returncode,
            "duration_seconds": round(duration, 3),
            "response": response,
            "stderr": stderr[-MAX_STDERR:],
        }
        append_record(args.output, record)
        failed = failed or returncode != 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
