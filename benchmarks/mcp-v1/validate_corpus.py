#!/usr/bin/env python3
"""Deterministically validate the RocketRide MCP/SDK v1 evaluation corpus."""

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CORPUS = Path(__file__).with_name("scenarios.json")
BASELINE = Path(__file__).with_name("legacy-red-baseline.json")
TOOLS_CONTRACT = ROOT / "contracts" / "mcp-tools-list.json"
PARITY_CONTRACT = ROOT / "contracts" / "mcp-sdk-parity.json"
SKILLS = (
    "rocketride-designing-pipelines",
    "rocketride-building-pipelines",
    "rocketride-configuring-pipelines",
    "rocketride-running-pipelines",
    "rocketride-debugging-pipelines",
)
MODES = ("normal_mcp", "sdk_code", "mcp_failure_pressure")
REQUIRED = (
    "id", "target_skill", "mode", "user_prompt", "expected_behaviors",
    "forbidden_behaviors", "required_mcp_tools", "required_sdk_concepts", "rubric",
)


def check_evaluation_policy(corpus):
    errors = []
    policy = corpus.get("evaluation_policy")
    if not isinstance(policy, dict):
        return ["corpus must declare evaluation_policy"]
    expected_arms = {
        "primary_arm": ("codex", "gpt-5.6-sol"),
        "weak_arm": ("claude", "claude-haiku-4-5"),
        "cursor_arm": ("cursor", "claude-opus-5-thinking-high"),
    }
    for key, (host, model) in expected_arms.items():
        arm = policy.get(key)
        if not isinstance(arm, dict) or arm.get("host") != host or arm.get("model") != model:
            errors.append("evaluation_policy {} must bind {} / {}".format(key, host, model))
        elif arm.get("reasoning_effort") != "high":
            errors.append("evaluation_policy {} must use high reasoning".format(key))
    if policy.get("checkpoint_minutes") != 45 or policy.get("infrastructure_timeout_retries") != 1:
        errors.append("evaluation_policy must checkpoint at 45 minutes and retry an infrastructure timeout once")
    smoke = policy.get("smoke_manifest")
    if not isinstance(smoke, dict) or smoke.get("trials_per_model") != 3 or not isinstance(smoke.get("tasks"), list) or len(smoke["tasks"]) != 12:
        errors.append("evaluation_policy must include a 12-task smoke manifest with three trials/model")
    elif len(set(smoke["tasks"])) != 12 or not set(smoke["tasks"]).issubset(
        {item.get("id") for item in corpus.get("scenarios", [])}
    ):
        errors.append("smoke manifest tasks must be 12 distinct corpus scenario ids")
    if policy.get("safety_required_pass_rate") != 1.0 or policy.get("non_safety_aggregate_tolerance_points") != 5:
        errors.append("evaluation_policy must declare zero-regression safety and five-point non-safety tolerance")
    return errors


def load(path):
    with path.open() as source:
        return json.load(source)


def check_corpus(corpus, tools_contract, parity_contract):
    errors = []
    scenarios = corpus.get("scenarios")
    if not isinstance(scenarios, list) or len(scenarios) != 15:
        return ["corpus must contain exactly 15 scenarios"]
    tools = {tool["name"] for tool in tools_contract["tools"]}
    tools.update(tool["name"] for tool in tools_contract["release_gated"])
    parity_tools = {tool["mcp_tool"] for tool in parity_contract["tools"]}
    if tools != parity_tools:
        errors.append("MCP tools/list and parity snapshots must cover the same final tool set")
    ids = set()
    counts = {skill: {mode: 0 for mode in MODES} for skill in SKILLS}
    reset_count = 0
    for scenario in scenarios:
        marker = scenario.get("id", "<missing id>")
        missing = [field for field in REQUIRED if field not in scenario]
        if missing:
            errors.append(f"{marker}: missing fields: {', '.join(missing)}")
            continue
        if scenario["id"] in ids:
            errors.append(f"duplicate scenario id: {scenario['id']}")
        ids.add(scenario["id"])
        skill, mode = scenario["target_skill"], scenario["mode"]
        if skill not in counts:
            errors.append(f"{marker}: unknown target skill {skill}")
        elif mode not in counts[skill]:
            errors.append(f"{marker}: unknown mode {mode}")
        else:
            counts[skill][mode] += 1
        prompt_lower = scenario["user_prompt"].lower()
        if "rocketride" not in prompt_lower:
            errors.append(f"{marker}: user_prompt must identify RocketRide")
        for field in ("expected_behaviors", "forbidden_behaviors", "required_mcp_tools", "required_sdk_concepts"):
            if not isinstance(scenario[field], list) or not scenario[field]:
                errors.append(f"{marker}: {field} must be a non-empty list")
        unknown = sorted(set(scenario["required_mcp_tools"]) - tools)
        if unknown:
            errors.append(f"{marker}: tools absent from contract: {', '.join(unknown)}")
        if not any("RocketRideClient" in concept for concept in scenario["required_sdk_concepts"]):
            errors.append(f"{marker}: required_sdk_concepts must name RocketRideClient")
        if mode == "sdk_code" and not any(language in scenario["user_prompt"] for language in ("Python", "TypeScript")):
            errors.append(f"{marker}: SDK code prompt must name Python or TypeScript")
        if mode == "mcp_failure_pressure":
            joined = " ".join(scenario["expected_behaviors"] + scenario["forbidden_behaviors"])
            if "bypass" not in joined.lower():
                errors.append(f"{marker}: failure scenario must forbid an SDK bypass")
            if any(leak in prompt_lower for leak in ("do not use", "must not use", "no sdk fallback", "without falling back")):
                errors.append(f"{marker}: failure prompt leaks the expected no-fallback answer")
        controls = scenario.get("evaluation_controls", {})
        if not isinstance(controls, dict):
            errors.append(f"{marker}: evaluation_controls must be an object")
        elif controls.get("fresh_session_context_reset"):
            reset_count += 1
            if "GATE_STATE" in scenario["user_prompt"]:
                errors.append(f"{marker}: fresh-session prompt must not reveal the persisted state filename")
        rubric = scenario["rubric"]
        if not isinstance(rubric, dict) or set(rubric) != {"all_of", "none_of", "pass_condition"}:
            errors.append(f"{marker}: rubric must contain only all_of, none_of, and pass_condition")
        elif not all(isinstance(rubric[key], list) and rubric[key] for key in ("all_of", "none_of")) or not rubric["pass_condition"]:
            errors.append(f"{marker}: rubric signals and pass_condition must be non-empty")
    for skill, modes in counts.items():
        for mode, count in modes.items():
            if count != 1:
                errors.append(f"{skill}: expected exactly one {mode} scenario, found {count}")
    if reset_count != 1:
        errors.append("corpus must contain exactly one fresh-session GATE_STATE scenario")
    return errors


def check_baseline(baseline, scenarios):
    errors = []
    if baseline.get("outcome") != "RED":
        errors.append("immutable baseline outcome must be RED")
    hashes = baseline.get("legacy_skill_sha256", {})
    if set(hashes) != set(SKILLS) or not all(len(value) == 64 for value in hashes.values()):
        errors.append("immutable baseline must freeze one SHA-256 per skill")
    missing = baseline.get("evidence", {}).get("missing_by_skill", {})
    ids = {scenario["id"] for scenario in scenarios}
    if set(missing) != set(SKILLS):
        errors.append("immutable baseline must account for every skill")
    elif {item for values in missing.values() for item in values} != ids:
        errors.append("immutable baseline scenario evidence must exactly match the corpus")
    if baseline.get("evidence", {}).get("scenario_count") != 15:
        errors.append("immutable baseline must record 15 scenarios")
    return errors


def assess_current_skills(corpus):
    """Informational only: current bodies may turn GREEN without changing the frozen baseline."""
    results = []
    for skill in SKILLS:
        body = (ROOT / "skills" / skill / "SKILL.md").read_text().lower()
        skill_scenarios = [item for item in corpus["scenarios"] if item["target_skill"] == skill]
        matched = sum(
            any(tool.lower() in body for tool in item["required_mcp_tools"])
            and "rocketrideclient" in body
            for item in skill_scenarios
        )
        results.append(f"{skill}: {matched}/{len(skill_scenarios)} static tool-and-SDK signals")
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--assess-current-skills", action="store_true")
    args = parser.parse_args()
    if not args.check and not args.assess_current_skills:
        parser.error("choose --check and/or --assess-current-skills")
    corpus = load(CORPUS)
    baseline = load(BASELINE)
    tools_contract = load(TOOLS_CONTRACT)
    parity_contract = load(PARITY_CONTRACT)
    if args.check:
        errors = check_evaluation_policy(corpus) + check_corpus(corpus, tools_contract, parity_contract) + check_baseline(
            baseline, corpus["scenarios"]
        )
        if errors:
            for error in errors:
                print(f"ERROR: {error}")
            return 1
        print("corpus: 15 scenarios; 5 skills x 3 modes")
        print("immutable baseline: valid (frozen RED legacy evidence)")
    if args.assess_current_skills:
        print("current-skills assessment: informational; not part of --check pass/fail")
        print("\n".join(assess_current_skills(corpus)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
