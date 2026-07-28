#!/usr/bin/env python3
"""Verify the pinned SDK examples in isolated temporary environments."""

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, Iterable, Optional, Sequence, Tuple


ROOT = pathlib.Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
PYTHON_EXAMPLE = ROOT / "examples" / "sdk" / "python_pipeline.py"
TYPESCRIPT_EXAMPLE = ROOT / "examples" / "sdk" / "typescript_pipeline.ts"
COMMAND_TIMEOUT = 180


class VerificationError(RuntimeError):
    """A local build or verification step did not establish the required proof."""


def run(command: Sequence[str], *, cwd: Optional[pathlib.Path] = None, env: Optional[Dict[str, str]] = None) -> str:
    """Run a bounded subprocess with stdin closed and actionable failures."""
    try:
        completed = subprocess.run(
            list(command),
            cwd=str(cwd) if cwd else None,
            env=env,
            stdin=subprocess.DEVNULL,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=COMMAND_TIMEOUT,
            check=False,
        )
    except FileNotFoundError as error:
        raise VerificationError("Required executable was not found: {0}".format(command[0])) from error
    except subprocess.TimeoutExpired as error:
        raise VerificationError("Timed out after {0}s: {1}".format(COMMAND_TIMEOUT, " ".join(command))) from error
    if completed.returncode:
        raise VerificationError(
            "Command failed ({0}): {1}\nstdout:\n{2}\nstderr:\n{3}".format(
                completed.returncode,
                " ".join(command),
                completed.stdout.strip(),
                completed.stderr.strip(),
            )
        )
    return completed.stdout.strip()


def contract(path: pathlib.Path) -> Dict[str, object]:
    try:
        with path.open(encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as error:
        raise VerificationError("Cannot read SDK contract {0}: {1}".format(path, error)) from error


def contract_value(data: Dict[str, object], path: Iterable[str]) -> str:
    current = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            raise VerificationError("Contract is missing {0}".format(".".join(path)))
        current = current[key]
    if not isinstance(current, str) or not current:
        raise VerificationError("Contract value {0} must be a non-empty string".format(".".join(path)))
    return current


def load_contracts() -> Tuple[str, str, str]:
    python_contract = contract(CONTRACTS / "python-sdk-surface.json")
    typescript_contract = contract(CONTRACTS / "typescript-sdk-surface.json")
    python_commit = contract_value(python_contract, ("package", "verification", "source_commit"))
    typescript_commit = contract_value(typescript_contract, ("package", "verification", "source_commit"))
    if python_commit != typescript_commit:
        raise VerificationError("Python and TypeScript contracts pin different source commits.")
    python_version = contract_value(python_contract, ("package", "verified_installed_version"))
    typescript_version = contract_value(typescript_contract, ("package", "verified_installed_version"))
    if python_version != typescript_version:
        raise VerificationError("Python and TypeScript contracts pin different SDK versions.")
    return python_commit, python_version, typescript_version


def verify_server_head(server_tree: pathlib.Path, expected_commit: str) -> None:
    if not server_tree.is_dir():
        raise VerificationError("--server-tree is not a directory: {0}".format(server_tree))
    actual_commit = run(("git", "-C", str(server_tree), "rev-parse", "HEAD"))
    if actual_commit != expected_commit:
        raise VerificationError(
            "Server tree HEAD mismatch: expected {0}, got {1}.".format(expected_commit, actual_commit)
        )


def available_python() -> str:
    candidates = ("python3.13", "python3.12", "python3.11", "python3.10", "python3")
    for candidate in candidates:
        executable = shutil.which(candidate)
        if not executable:
            continue
        try:
            version = run((executable, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"))
            major, minor = (int(part) for part in version.split(".", 1))
        except (VerificationError, ValueError):
            continue
        if (major, minor) >= (3, 10):
            return executable
    raise VerificationError("Python >=3.10 is required to verify the pinned Python SDK example.")


def isolated_environment(root: pathlib.Path) -> Dict[str, str]:
    environment = os.environ.copy()
    environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
    environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    environment["npm_config_cache"] = str(root / "npm-cache")
    environment["npm_config_update_notifier"] = "false"
    environment["npm_config_audit"] = "false"
    environment["npm_config_fund"] = "false"
    return environment


def verify_python(server_tree: pathlib.Path, expected_version: str, temporary_root: pathlib.Path, environment: Dict[str, str]) -> str:
    source = server_tree / "packages" / "client-python"
    if not source.is_dir():
        raise VerificationError("Python SDK source is missing: {0}".format(source))
    source_copy = temporary_root / "python-client"
    shutil.copytree(
        str(source),
        str(source_copy),
        ignore=shutil.ignore_patterns("build", "*.egg-info", "__pycache__", "*.pyc"),
    )
    python = available_python()
    venv = temporary_root / "python-venv"
    run((python, "-m", "venv", str(venv)), env=environment)
    venv_python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    run((str(venv_python), "-m", "pip", "install", "--no-input", str(source_copy)), env=environment)
    version = run(
        (str(venv_python), "-c", "import importlib.metadata; print(importlib.metadata.version('rocketride'))"),
        env=environment,
    )
    if version != expected_version:
        raise VerificationError("Installed Python SDK version mismatch: expected {0}, got {1}.".format(expected_version, version))
    python_example = temporary_root / "python-example.py"
    shutil.copy2(str(PYTHON_EXAMPLE), str(python_example))
    run((str(venv_python), "-m", "py_compile", str(python_example)), env=environment)
    import_check = "".join(
        (
            "import importlib.util; ",
            "spec = importlib.util.spec_from_file_location('sdk_example', r'", str(python_example), "'); ",
            "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); ",
            "print('imported without running main')",
        )
    )
    run((str(venv_python), "-c", import_check), env=environment)
    signature_check = """
import asyncio
import inspect
import types
from rocketride import Question, RocketRideClient

required = {
    'get_services': (('self',), ()),
    'get_service': (('self', 'service'), ()),
    'validate': (('self', 'pipeline', 'source'), ('source',)),
    'use': (('self', 'token', 'filepath', 'pipeline', 'source', 'threads', 'use_existing', 'args', 'ttl', 'pipelineTraceLevel', 'name', 'env', 'team_id'), ('token', 'filepath', 'pipeline', 'source', 'threads', 'use_existing', 'args', 'ttl', 'pipelineTraceLevel', 'name', 'env', 'team_id')),
    'send': (('self', 'token', 'data', 'objinfo', 'mimetype', 'on_sse'), ()),
    'pipe': (('self', 'token', 'objinfo', 'mime_type', 'provider', 'on_sse'), ()),
    'send_files': (('self', 'files', 'token'), ()),
    'chat': (('self', 'token', 'question', 'on_sse'), ('token', 'question', 'on_sse')),
    'get_task_status': (('self', 'token'), ()),
    'terminate': (('self', 'token'), ()),
}
for name, (names, keyword_only) in required.items():
    method = getattr(RocketRideClient, name, None)
    if method is None or not inspect.iscoroutinefunction(method):
        raise AssertionError('%s must be a public async method' % name)
    parameters = list(inspect.signature(method).parameters.values())
    actual_names = tuple(parameter.name for parameter in parameters)
    if actual_names != names:
        raise AssertionError('%s signature names: %r != %r' % (name, actual_names, names))
    actual_keyword_only = tuple(parameter.name for parameter in parameters if parameter.kind is inspect.Parameter.KEYWORD_ONLY)
    if actual_keyword_only != keyword_only:
        raise AssertionError('%s keyword-only parameters: %r != %r' % (name, actual_keyword_only, keyword_only))

data_pipe_required = {
    'open': ('self',),
    'write': ('self', 'buffer'),
    'close': ('self',),
}
for name, expected_names in data_pipe_required.items():
    method = getattr(RocketRideClient.DataPipe, name, None)
    if method is None or not inspect.iscoroutinefunction(method):
        raise AssertionError('DataPipe.%s must be a public async method' % name)
    actual_names = tuple(inspect.signature(method).parameters)
    if actual_names != expected_names:
        raise AssertionError('DataPipe.%s signature names: %r != %r' % (name, actual_names, expected_names))

async def fake_call(self, command, **kwargs):
    return {'completed': True}

client = object.__new__(RocketRideClient)
client.call = types.MethodType(fake_call, client)
status = asyncio.run(client.get_task_status('test-token'))
if not isinstance(status, dict) or status.get('completed') is not True:
    raise AssertionError('get_task_status must preserve its dict result shape')
question = Question()
question.addQuestion('signature verification')
if not question.questions:
    raise AssertionError('Question.addQuestion must retain the question')
print('Python public call shapes verified')
"""
    run((str(venv_python), "-c", signature_check), env=environment)
    return version


def verify_typescript(server_tree: pathlib.Path, expected_version: str, temporary_root: pathlib.Path, environment: Dict[str, str]) -> str:
    npm = shutil.which("npm")
    if not npm:
        raise VerificationError("npm is required to verify the pinned TypeScript SDK example.")
    source = server_tree / "packages" / "client-typescript"
    if not source.is_dir():
        raise VerificationError("TypeScript SDK source is missing: {0}".format(source))
    client_copy = temporary_root / "typescript-client"
    shutil.copytree(str(source), str(client_copy), ignore=shutil.ignore_patterns("node_modules", "dist", "coverage"))
    run((npm, "install", "--include=dev", "--ignore-scripts"), cwd=client_copy, env=environment)
    tsc = client_copy / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
    if not tsc.is_file():
        raise VerificationError("TypeScript compiler was not installed in the temporary client package.")
    for config in ("tsconfig.cjs.json", "tsconfig.esm.json", "tsconfig.types.json"):
        run((str(tsc), "-p", config), cwd=client_copy, env=environment)

    example_project = temporary_root / "typescript-example"
    example_project.mkdir()
    (example_project / "package.json").write_text('{"private":true}', encoding="utf-8")
    run((npm, "install", "--ignore-scripts", str(client_copy)), cwd=example_project, env=environment)
    installed_package = example_project / "node_modules" / "rocketride" / "package.json"
    try:
        with installed_package.open(encoding="utf-8") as handle:
            installed_version = json.load(handle).get("version")
    except (OSError, ValueError) as error:
        raise VerificationError("Cannot read installed TypeScript SDK metadata: {0}".format(error)) from error
    if installed_version != expected_version:
        raise VerificationError(
            "Installed TypeScript SDK version mismatch: expected {0}, got {1}.".format(expected_version, installed_version)
        )
    shutil.copy2(str(TYPESCRIPT_EXAMPLE), str(example_project / "typescript_pipeline.ts"))
    (example_project / "typescript-shape-check.ts").write_text(
        """
import { Question, RocketRideClient } from "rocketride";

async function checkPinnedShapes(client: RocketRideClient, token: string): Promise<void> {
    const question = new Question();
    question.addQuestion("signature verification");
    await client.chat({ token, question });
    const started = await client.use({ pipelineTraceLevel: "full" });
    const taskToken: string = started.token;
    const status = await client.getTaskStatus(taskToken);
    const completed: boolean = status.completed;
    const pipe = await client.pipe(token, {}, "application/octet-stream");
    await pipe.open();
    await pipe.write(new Uint8Array());
    const pipeResult = await pipe.close();
    void completed;
    void pipeResult;
}

void checkPinnedShapes;
""".lstrip(),
        encoding="utf-8",
    )
    (example_project / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "target": "ES2020",
                    "module": "commonjs",
                    "moduleResolution": "node",
                    "strict": True,
                    "esModuleInterop": True,
                    "skipLibCheck": True,
                    "noEmit": True,
                },
                "files": ["typescript_pipeline.ts", "typescript-shape-check.ts"],
            }
        ),
        encoding="utf-8",
    )
    run((str(tsc), "-p", "tsconfig.json"), cwd=example_project, env=environment)
    return installed_version


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-tree", required=True, type=pathlib.Path, help="Pinned RocketRide server checkout")
    parser.add_argument("--python-only", action="store_true", help="Run only the fast Python verification; release verification uses the default full mode.")
    arguments = parser.parse_args(argv)
    try:
        expected_commit, python_version, typescript_version = load_contracts()
        verify_server_head(arguments.server_tree, expected_commit)
        with tempfile.TemporaryDirectory(prefix="rocketride-sdk-example-") as directory:
            temporary_root = pathlib.Path(directory)
            environment = isolated_environment(temporary_root)
            verified_python = verify_python(arguments.server_tree, python_version, temporary_root, environment)
            if arguments.python_only:
                print("Verified Python SDK version {0} (TypeScript intentionally omitted by --python-only).".format(verified_python))
                return 0
            verified_typescript = verify_typescript(arguments.server_tree, typescript_version, temporary_root, environment)
        print("Verified Python SDK version {0}; TypeScript SDK version {1}.".format(verified_python, verified_typescript))
        return 0
    except VerificationError as error:
        print("SDK example verification failed: {0}".format(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
