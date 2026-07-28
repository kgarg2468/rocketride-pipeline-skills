"""Static acceptance tests for the MCP/SDK v1 snapshots."""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
TOOLS = CONTRACTS / "mcp-tools-list.json"
PARITY = CONTRACTS / "mcp-sdk-parity.json"
PYTHON = CONTRACTS / "python-sdk-surface.json"
TYPESCRIPT = CONTRACTS / "typescript-sdk-surface.json"
VALIDATOR = ROOT / "tools" / "validate-contracts.py"
REFRESHER = ROOT / "tools" / "refresh-contracts.py"
GENERATOR = ROOT / "tools" / "generate-mcp-skill-references.py"
SKILLS = (
    "rocketride-building-pipelines",
    "rocketride-configuring-pipelines",
    "rocketride-debugging-pipelines",
    "rocketride-designing-pipelines",
    "rocketride-running-pipelines",
)
QUERY_TOOLS = {"sql_query", "graph_query", "vector_search"}


def load(path):
    return json.loads(path.read_text())


class McpContractTests(unittest.TestCase):
    def test_contract_generation_provenance_is_complete_and_checksums_payload(self):
        expected_versions = {
            "rocketride-mcp": "1.2.0",
            "python-rocketride": "1.3.0",
            "typescript-rocketride": "1.3.0",
        }
        expected_capture_kinds = {
            TOOLS.name: "source-derived",
            PYTHON.name: "source-install-verified",
            TYPESCRIPT.name: "source-install-verified",
            PARITY.name: "source-derived",
        }
        generated_at = None
        for path in (TOOLS, PYTHON, TYPESCRIPT, PARITY):
            contract = load(path)
            generation = contract["generation"]
            self.assertRegex(
                generation["generated_at_utc"],
                r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$",
            )
            self.assertEqual("tools/refresh-contracts.py", generation["generator"])
            self.assertEqual(3, generation["generator_version"])
            self.assertEqual(expected_capture_kinds[path.name], generation["capture_kind"])
            self.assertEqual(expected_versions, generation["package_versions"])
            payload = dict(contract)
            del payload["generation"]
            canonical_payload = json.dumps(
                payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
            ).encode()
            self.assertEqual(
                hashlib.sha256(canonical_payload).hexdigest(), generation["payload_sha256"]
            )
            if generated_at is None:
                generated_at = generation["generated_at_utc"]
            else:
                self.assertEqual(generated_at, generation["generated_at_utc"])

    def test_source_snapshot_is_honest_about_23_registered_zero_live_and_3_gated(self):
        contract = load(TOOLS)
        self.assertEqual(contract["source"]["commit"], "b6a7bb5939900fe40a092a24276566bd12c7f5ed")
        self.assertEqual(contract["expected_final_count"], 26)
        self.assertEqual(contract["observed_registry_count"], 23)
        self.assertEqual(contract["observed_live_count"], 0)
        self.assertFalse(contract["release_ready"])
        self.assertEqual({item["name"] for item in contract["release_gated"]}, QUERY_TOOLS)
        self.assertTrue(all(item["inputSchema"] is None for item in contract["release_gated"]))
        self.assertEqual(len({item["name"] for item in contract["tools"]}), 23)
        self.assertTrue(all(item["description"] and item["inputSchema"] for item in contract["tools"]))
        building = (ROOT / "skills" / "rocketride-building-pipelines" / "SKILL.md").read_text()
        self.assertNotIn("lists the live tools", building)

    def test_sdk_surfaces_and_parity_capture_important_distinctions(self):
        python = load(PYTHON)
        typescript = load(TYPESCRIPT)
        parity = {item["mcp_tool"]: item for item in load(PARITY)["tools"]}
        self.assertEqual(python["package"]["name"], "rocketride")
        self.assertEqual(typescript["package"]["name"], "rocketride")
        self.assertEqual(python["package"]["version"], "1.3.0")
        self.assertEqual(typescript["package"]["version"], "1.3.0")
        self.assertEqual(python["package"]["verified_installed_version"], "1.3.0")
        self.assertEqual(typescript["package"]["verified_installed_version"], "1.3.0")
        self.assertEqual(python["package"]["verification"]["kind"], "isolated-source-install")
        self.assertEqual(typescript["package"]["verification"]["kind"], "isolated-source-install")
        python_methods = {
            method["name"]
            for cls in python["classes"]
            for method in cls.get("public_methods", [])
        }
        typescript_members = {
            member["name"]
            for cls in typescript["classes"]
            for member in cls.get("public_members", [])
        }
        python_types = {item["name"]: item for item in python["types"]}
        typescript_types = {item["name"]: item for item in typescript["types"]}
        python_classes = {item["name"]: item for item in python["classes"]}
        typescript_classes = {item["name"]: item for item in typescript["classes"]}
        self.assertTrue(
            all(
                member.get("signature")
                for cls in typescript["classes"]
                for member in cls.get("public_members", [])
                if member["kind"] != "enum-member"
            )
        )
        self.assertTrue({"validate", "use", "send_files", "add_monitor", "list_tasks"} <= python_methods)
        self.assertTrue({"validate", "use", "sendFiles", "addMonitor", "listTasks", "tool"} <= typescript_members)
        self.assertTrue(
            {"RocketRideClientConfig", "PipelineConfig", "PipelineComponent", "SERVICE_DEFINITION"}
            <= set(python_types)
        )
        self.assertTrue(
            {"RocketRideClientConfig", "PipelineConfig", "PipelineComponent", "ServiceDefinition"}
            <= set(typescript_types)
        )
        self.assertIn("Question", python_classes)
        self.assertIn("Question", typescript_classes)
        self.assertIn("DataPipe", python_classes)
        self.assertIn("DataPipe", typescript_classes)
        self.assertTrue(
            {"open", "write", "close", "tool"}
            <= {
                method["name"]
                for method in python_classes["DataPipe"]["public_methods"]
            }
        )
        self.assertTrue(
            {"open", "write", "close", "tool"}
            <= {
                member["name"]
                for member in typescript_classes["DataPipe"]["public_members"]
            }
        )
        self.assertIn(
            "addQuestion",
            {method["name"] for method in python_classes["Question"]["public_methods"]},
        )
        self.assertIn(
            "addQuestion",
            {member["name"] for member in typescript_classes["Question"]["public_members"]},
        )
        self.assertIn(
            "question: Question",
            next(
                member["signature"]
                for member in typescript_classes["RocketRideClient"]["public_members"]
                if member["name"] == "chat"
            ),
        )
        self.assertTrue(
            {"uri", "auth"}
            <= {field["name"] for field in python_types["RocketRideClientConfig"]["fields"]}
        )
        self.assertTrue(
            {"uri?: string", "auth?: string"}
            <= set(typescript_types["RocketRideClientConfig"]["members"])
        )
        self.assertTrue(
            {"components", "source", "project_id"}
            <= {field["name"] for field in python_types["PipelineConfig"]["fields"]}
        )
        self.assertTrue(
            {"components: PipelineComponent[]", "source?: string", "project_id?: string"}
            <= set(typescript_types["PipelineConfig"]["members"])
        )
        self.assertEqual(parity["describe_pipeline"]["classification"], "mcp-synthesized")
        self.assertIsNone(parity["describe_pipeline"]["python"])
        self.assertEqual(parity["run_dropper_pipe"]["classification"], "mcp-composed")
        self.assertEqual(parity["get_pipeline_trace"]["classification"], "mcp-only")
        self.assertEqual(parity["send_files"]["classification"], "semantic-conflict")
        self.assertEqual(parity["run_pipeline"]["release_state"], "registered")
        self.assertTrue(
            all(parity[name]["classification"] == "release-gated-unconfirmed" for name in QUERY_TOOLS)
        )

    def test_no_automatic_sdk_fallback_and_send_files_conflict_are_explicit(self):
        parity = load(PARITY)
        tools = load(TOOLS)
        self.assertFalse(parity["execution_policy"]["automatic_sdk_fallback"])
        self.assertEqual(tools["known_contract_conflicts"][0]["tool"], "send_files")
        self.assertIn("store-relative", tools["known_contract_conflicts"][0]["owner_contract"])
        self.assertIn("local filesystem", tools["known_contract_conflicts"][0]["source_implementation"])

    def test_checked_in_references_are_generated_and_progressively_disclosed(self):
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--check"],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for skill in SKILLS:
            mcp = ROOT / "skills" / skill / "references" / "mcp-tools.md"
            sdk = ROOT / "skills" / skill / "references" / "sdk-parity.md"
            self.assertTrue(mcp.is_file(), mcp)
            self.assertTrue(sdk.is_file(), sdk)
            mcp_text = mcp.read_text()
            self.assertIn("Use MCP as execution authority", mcp_text)
            self.assertIn("Source-derived registry snapshot", mcp_text)
            self.assertIn("final live `tools/list` capture is pending", mcp_text)
            sdk_text = sdk.read_text()
            self.assertIn("Never use it as automatic fallback", sdk_text)
            self.assertIn("from rocketride import RocketRideClient", sdk_text)
            self.assertIn('import { RocketRideClient } from "rocketride";', sdk_text)
            self.assertIn("RocketRideClient(uri=uri, auth=auth)", sdk_text)
            self.assertIn("new RocketRideClient({ uri, auth })", sdk_text)
            self.assertIn("never `apiKey`", sdk_text)
            self.assertIn("`auth` is a string in both SDKs", sdk_text)
            self.assertIn("never `JSON.parse` it", sdk_text)
            self.assertIn("serialized pipeline keys remain snake_case", sdk_text)
        running_sdk = (
            ROOT
            / "skills"
            / "rocketride-running-pipelines"
            / "references"
            / "sdk-parity.md"
        ).read_text()
        self.assertIn("started[\"token\"]", running_sdk)
        self.assertIn("started.token", running_sdk)
        self.assertIn("status.get(\"completed\")", running_sdk)
        self.assertIn("status.completed", running_sdk)
        self.assertIn("client.chat(token=task_token, question=question)", running_sdk)
        self.assertIn("client.chat({ token: taskToken, question })", running_sdk)
        self.assertIn("Question.addQuestion", running_sdk)
        self.assertIn("no `terminal` field", running_sdk)
        self.assertIn("client.pipe(task_token, mime_type=", running_sdk)
        self.assertIn("await pipe.write(chunk_bytes)", running_sdk)
        self.assertIn("client.pipe(taskToken, {},", running_sdk)
        self.assertIn("await pipe.write(chunkBytes)", running_sdk)
        self.assertIn("Python `write` accepts `bytes`", running_sdk)
        self.assertIn("TypeScript `write` accepts `Uint8Array`", running_sdk)

    def test_checksum_manifest_and_pre_release_validator(self):
        expected = []
        for name in sorted(
            ("mcp-tools-list.json", "python-sdk-surface.json", "typescript-sdk-surface.json", "mcp-sdk-parity.json")
        ):
            digest = hashlib.sha256((CONTRACTS / name).read_bytes()).hexdigest()
            expected.append(f"{digest}  {name}")
        self.assertEqual((CONTRACTS / "SHA256SUMS").read_text(), "\n".join(expected) + "\n")

        pre_release = subprocess.run(
            [sys.executable, str(VALIDATOR)],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertEqual(pre_release.returncode, 0, pre_release.stdout + pre_release.stderr)
        self.assertIn("23 registered / 26 expected; live capture pending", pre_release.stdout)

        release = subprocess.run(
            [sys.executable, str(VALIDATOR), "--release"],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(release.returncode, 0)
        self.assertIn("release requires 26 live tools", release.stdout)
        self.assertIn("contract conflicts", release.stdout)

    def test_release_validator_accepts_closed_send_files_proof(self):
        spec = importlib.util.spec_from_file_location("contract_validator", VALIDATOR)
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        with tempfile.TemporaryDirectory() as directory:
            contracts = Path(directory)
            for name in validator.FILES:
                shutil.copy2(CONTRACTS / name, contracts / name)
            tools = load(contracts / "mcp-tools-list.json")
            for name in sorted(QUERY_TOOLS):
                tools["tools"].append(
                    {
                        "name": name,
                        "description": "Synthetic live schema used only to exercise release logic.",
                        "inputSchema": {"type": "object", "properties": {}},
                    }
                )
            tools["observed_live_count"] = 26
            tools["observed_registry_count"] = 26
            tools["release_gated"] = []
            tools["release_ready"] = True
            tools["known_contract_conflicts"] = []
            tools["acceptance_evidence"]["live_tools_list"] = {
                "file": "contracts/mcp-tools-list.json#tools",
                "sha256": hashlib.sha256(
                    json.dumps(
                        {"tools": tools["tools"]},
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=True,
                    ).encode()
                ).hexdigest(),
            }
            tools["acceptance_evidence"]["send_files_store_relative"] = "acceptance/send-files.json"
            tool_payload = dict(tools)
            del tool_payload["generation"]
            tools["generation"]["payload_sha256"] = hashlib.sha256(
                json.dumps(
                    tool_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                ).encode()
            ).hexdigest()
            (contracts / "mcp-tools-list.json").write_text(json.dumps(tools))
            parity = load(contracts / "mcp-sdk-parity.json")
            for item in parity["tools"]:
                item["release_state"] = "live"
                if item["mcp_tool"] in QUERY_TOOLS:
                    item["classification"] = "mcp-only"
                    item["distinction"] = "Synthetic finalized query parity used only to exercise release logic."
            parity_payload = dict(parity)
            del parity_payload["generation"]
            parity["generation"]["payload_sha256"] = hashlib.sha256(
                json.dumps(
                    parity_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
                ).encode()
            ).hexdigest()
            (contracts / "mcp-sdk-parity.json").write_text(json.dumps(parity))
            checksums = [
                "{}  {}".format(hashlib.sha256((contracts / name).read_bytes()).hexdigest(), name)
                for name in sorted(validator.FILES)
            ]
            (contracts / "SHA256SUMS").write_text("\n".join(checksums) + "\n")
            validator.CONTRACTS = contracts
            self.assertEqual([], validator.validate(release=True))

    def test_live_query_tools_become_mcp_only_not_unconfirmed_sdk_calls(self):
        spec = importlib.util.spec_from_file_location("contract_refresher", REFRESHER)
        refresher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(refresher)
        parity = refresher._parity(
            {"commit": "test"},
            set(refresher.EXPECTED_TOOLS),
            "1.3.0",
            "1.3.0",
            live_capture=True,
        )
        query_entries = {
            item["mcp_tool"]: item
            for item in parity["tools"]
            if item["mcp_tool"] in QUERY_TOOLS
        }
        self.assertEqual(set(query_entries), QUERY_TOOLS)
        for item in query_entries.values():
            self.assertEqual(item["release_state"], "live")
            self.assertEqual(item["classification"], "mcp-only")
            self.assertIsNone(item["python"])
            self.assertIsNone(item["typescript"])
            self.assertNotIn("unconfirmed", item["distinction"])

    def test_sdk_surface_class_order_is_hash_seed_independent(self):
        code = """
import importlib.util
import json
from pathlib import Path
spec = importlib.util.spec_from_file_location("refresher", {refresher!r})
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
server = Path({server!r})
source = {source!r}
verification = {verification!r}
payload = {{
    "python": [
        (item["source_file"], item["name"])
        for item in module._python_surface(server, source, verification)["classes"]
    ],
    "typescript": [
        (item["source_file"], item["name"])
        for item in module._typescript_surface(server, source, verification)["classes"]
    ],
    "python_types": [
        (item["source_file"], item["name"])
        for item in module._python_surface(server, source, verification)["types"]
    ],
    "typescript_types": [
        (item["source_file"], item["name"])
        for item in module._typescript_surface(server, source, verification)["types"]
    ],
}}
print(json.dumps(payload, sort_keys=True))
""".format(
            refresher=str(REFRESHER),
            server=str((ROOT / "../server-mcp-contract").resolve()),
            source=load(PYTHON)["source"],
            verification={
                "version": "1.3.0",
                "metadata": load(PYTHON)["package"]["verification"],
            },
        )
        outputs = set()
        for seed in range(1, 6):
            environment = os.environ.copy()
            environment["PYTHONHASHSEED"] = str(seed)
            outputs.add(
                subprocess.check_output(
                    [sys.executable, "-c", code],
                    text=True,
                    env=environment,
                )
            )
        self.assertEqual(1, len(outputs), outputs)


if __name__ == "__main__":
    unittest.main()
