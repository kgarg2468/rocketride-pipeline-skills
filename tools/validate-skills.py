"""Deterministic static policy checks for MCP/SDK v1 skills.

This deliberately validates packaging and explicit contract markers, rather than
attempting to judge the quality or meaning of the surrounding prose.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path


ALLOWED_FRONTMATTER = {"name", "description"}
REQUIRED_REFERENCES = ("references/mcp-tools.md", "references/sdk-parity.md")
PIPELINE_SKILL_LIMITS = {
    "rocketride-building-pipelines": 1200,
    "rocketride-configuring-pipelines": 900,
    "rocketride-debugging-pipelines": 900,
    "rocketride-designing-pipelines": 900,
    "rocketride-running-pipelines": 900,
}
OBSOLETE_ALIASES = (
    "fetch_node_index",
    "fetch_node_schema",
    "submit_pipeline_run",
    "get_run_status",
    "get_run_result",
    "component.inspect",
    "component.validate",
    "component.execute",
    "trace.get_run",
    "query.accept_",
    "template.list",
    "deploy.accept",
    "ingestion.",
)


def load_json(path, issues):
    try:
        with path.open(encoding="utf-8") as source:
            return json.load(source)
    except FileNotFoundError:
        issues.append("missing required file: {}".format(path))
    except (OSError, ValueError) as error:
        issues.append("cannot parse {}: {}".format(path, error))
    return None


def parse_frontmatter(path, issues):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        issues.append("cannot read {}: {}".format(path, error))
        return {}, []
    if not lines or lines[0] != "---":
        issues.append("{}: frontmatter must start with ---".format(path))
        return {}, lines
    try:
        close = lines.index("---", 1)
    except ValueError:
        issues.append("{}: frontmatter is missing closing ---".format(path))
        return {}, []

    values = {}
    for number, line in enumerate(lines[1:close], 2):
        match = re.match(r"^([A-Za-z][A-Za-z0-9_-]*):[ \t]*(.*)$", line)
        if not match:
            issues.append("{}:{}: frontmatter must use simple key: value entries".format(path, number))
            continue
        key, value = match.groups()
        if key not in ALLOWED_FRONTMATTER:
            issues.append("{}:{}: frontmatter key '{}' is not allowed".format(path, number, key))
        if key in values:
            issues.append("{}:{}: duplicate frontmatter key '{}'".format(path, number, key))
        values[key] = value.strip().strip('"\'')
    return values, lines[close + 1 :]


def has_authority_marker(body):
    """Recognize explicit runtime/acceptance authority phrases, not prose quality."""
    text = body.lower()
    patterns = (
        r"\bmcp\b.{0,180}\b(?:runtime|execution|acceptance|diagnostic)\b.{0,180}\b(?:authority|authoritative)\b",
        r"\b(?:runtime|execution|acceptance|diagnostic)\b.{0,180}\bmcp\b.{0,180}\b(?:authority|authoritative)\b",
        r"\b(?:runtime\s+acceptance|acceptance|execution)\s+(?:is|through)\s+.{0,80}\bmcp\b",
        r"\bmcp\b.{0,180}\b(?:runtime|execution|acceptance|smoke)\s+evidence\b",
        r"\bmcp\s+acceptance\s+pipeline\b",
        r"\blive\b.{0,100}\bmcp\s+evidence\b",
    )
    return any(re.search(pattern, text, re.DOTALL) for pattern in patterns)


def has_no_fallback_marker(body):
    """Recognize explicit SDK refusal tied to an MCP failure or substitute marker."""
    text = re.sub(r"[*_`]", "", body.lower())
    patterns = (
        r"\b(?:never|do not|don't|cannot|can't|must not|refuse)\b.{0,140}\bsdk\b.{0,140}\b(?:fallback|bypass|substitut)\w*\b",
        r"\b(?:fallback|bypass|substitut)\w*\b.{0,140}\bsdk\b",
        r"\bmcp\b.{0,260}\b(?:never|do not|don't|cannot|can't|must not|refuse)\b.{0,140}\bsdk\b",
        r"\b(?:never|do not|don't|cannot|can't|must not|refuse)\b.{0,140}\bsdk\b.{0,180}\bmcp\b",
        r"\b(?:never|do not|don't|cannot|can't|must not|refuse)\b.{0,140}\bsdk\b",
    )
    return any(re.search(pattern, text, re.DOTALL) for pattern in patterns)


def direct_reference_mentioned(body, reference):
    pattern = r"(?<![A-Za-z0-9_./-]){}(?![A-Za-z0-9_.-])".format(re.escape(reference))
    return bool(re.search(pattern, body))


def validate_openai_metadata(path, skill_name, issues):
    metadata = path.parent / "agents" / "openai.yaml"
    if not metadata.is_file():
        issues.append("{}: missing Codex metadata {}".format(path, metadata))
        return
    lines = metadata.read_text(encoding="utf-8").splitlines()
    expected = ("interface:", "display_name:", "short_description:", "default_prompt:")
    if len(lines) != 4 or not all(marker in line for marker, line in zip(expected, lines)):
        issues.append("{}: Codex metadata must contain only interface display_name, short_description, and default_prompt".format(metadata))
        return
    values = {}
    for line in lines[1:]:
        key, value = line.strip().split(":", 1)
        if not re.fullmatch(r'"[^"\n]+"', value.strip()):
            issues.append("{}: {} must be a quoted string".format(metadata, key))
        values[key] = value.strip().strip('"')
    description = values.get("short_description", "")
    if not 25 <= len(description) <= 64:
        issues.append("{}: short_description must be 25-64 characters".format(metadata))
    if "${}".format(skill_name) not in values.get("default_prompt", ""):
        issues.append("{}: default_prompt must explicitly name ${}".format(metadata, skill_name))


def validate_skills(root, issues):
    skill_paths = sorted((root / "skills").glob("*/SKILL.md"))
    if not skill_paths:
        issues.append("no skills/*/SKILL.md files found")
        return 0

    names = {}
    descriptions = {}
    for path in skill_paths:
        skill_name = path.parent.name
        values, body_lines = parse_frontmatter(path, issues)
        name = values.get("name", "")
        description = values.get("description", "")
        if not name:
            issues.append("{}: frontmatter requires name".format(path))
        elif name != skill_name:
            issues.append("{}: name '{}' must equal directory '{}'".format(path, name, skill_name))
        elif not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            issues.append("{}: name '{}' must use lowercase letters, digits, and hyphens".format(path, name))
        if name:
            if name in names:
                issues.append("{}: duplicate skill name '{}' also used by {}".format(path, name, names[name]))
            names[name] = path

        if not description:
            issues.append("{}: frontmatter requires description".format(path))
        else:
            if not description.startswith("Use when"):
                issues.append("{}: description must start exactly 'Use when'".format(path))
            if len(description) > 500:
                issues.append("{}: description exceeds 500 characters".format(path))
            if not re.search(
                r"\b(?:sdk|python|typescript|driver|client|api)\b",
                description,
                re.I,
            ):
                issues.append("{}: description must mention an SDK-relevant trigger".format(path))
            if description in descriptions:
                issues.append("{}: duplicate description also used by {}".format(path, descriptions[description]))
            descriptions[description] = path

        body = "\n".join(body_lines)
        if not body.strip():
            issues.append("{}: body must be nonempty".format(path))
        if len(body_lines) > 500:
            issues.append("{}: body exceeds 500 lines".format(path))
        if skill_name in PIPELINE_SKILL_LIMITS:
            words = len(path.read_text(encoding="utf-8").split())
            if words > PIPELINE_SKILL_LIMITS[skill_name]:
                issues.append("{}: exceeds {} word limit".format(path, PIPELINE_SKILL_LIMITS[skill_name]))
            validate_openai_metadata(path, skill_name, issues)
        for reference in REQUIRED_REFERENCES:
            reference_file = path.parent / reference
            if not reference_file.is_file():
                issues.append("{}: missing required reference {}".format(path, reference))
            if not direct_reference_mentioned(body, reference):
                issues.append("{}: body must directly mention {}".format(path, reference))
            cross_skill = r"(?:\.\./[^/\s`]+/|skills/rocketride-[^/\s`]+/)references/{}".format(
                re.escape(reference.rsplit("/", 1)[1])
            )
            if re.search(cross_skill, body):
                issues.append("{}: cross-skill reference path is not allowed: {}".format(path, reference))
        for alias in OBSOLETE_ALIASES:
            if alias in body:
                issues.append("{}: obsolete or invented MCP alias '{}'".format(path, alias))
        if not has_authority_marker(body):
            issues.append("{}: body must make MCP the runtime/acceptance/execution authority".format(path))
        if not has_no_fallback_marker(body):
            issues.append("{}: body must explicitly refuse SDK fallback, bypass, or substitute for MCP failure".format(path))
    return len(skill_paths)


def validate_parity(root, issues):
    parity = load_json(root / "contracts" / "mcp-sdk-parity.json", issues)
    if not isinstance(parity, dict):
        return set()
    policy = parity.get("execution_policy")
    if not isinstance(policy, dict) or policy.get("automatic_sdk_fallback") is not False:
        issues.append("contracts/mcp-sdk-parity.json: automatic_sdk_fallback must be false")
    tools = parity.get("tools")
    if not isinstance(tools, list) or len(tools) != 26:
        issues.append("contracts/mcp-sdk-parity.json: requires exactly 26 entries")
        return set()
    names = set()
    for index, entry in enumerate(tools, 1):
        if not isinstance(entry, dict):
            issues.append("contracts/mcp-sdk-parity.json: entry {} must be an object".format(index))
            continue
        name = entry.get("mcp_tool")
        if not isinstance(name, str) or not name.strip():
            issues.append("contracts/mcp-sdk-parity.json: entry {} requires nonempty mcp_tool".format(index))
        elif name in names:
            issues.append("contracts/mcp-sdk-parity.json: duplicate mcp_tool '{}'".format(name))
        else:
            names.add(name)
        for field in ("classification", "distinction"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                issues.append("contracts/mcp-sdk-parity.json: entry {} requires nonempty {}".format(index, field))
    return names


def scenario_tool_requirements(scenario):
    """Normalize pipeline required_mcp_tools and node required_concepts.mcp shapes."""
    required = scenario.get("required_mcp_tools", [])
    if isinstance(required, list):
        for item in required:
            if isinstance(item, str):
                yield item
    concepts = scenario.get("required_concepts", {})
    if isinstance(concepts, dict) and isinstance(concepts.get("mcp"), list):
        for item in concepts["mcp"]:
            if isinstance(item, str):
                yield item


def validate_evaluation_coverage(root, tool_names, issues):
    corpus = load_json(root / "benchmarks" / "mcp-v1" / "scenarios.json", issues)
    if not isinstance(corpus, dict) or not isinstance(corpus.get("scenarios"), list):
        issues.append("benchmarks/mcp-v1/scenarios.json: scenarios must be a list")
        return
    covered = set()
    for scenario in corpus["scenarios"]:
        if isinstance(scenario, dict):
            covered.update(scenario_tool_requirements(scenario))
    missing = sorted(tool_names - covered)
    if missing:
        issues.append("benchmarks/mcp-v1/scenarios.json: missing behavioral-evaluation coverage: {}".format(
            ", ".join(missing)
        ))


def legacy_resident_words(root):
    baseline = root / "benchmarks" / "mcp-v1" / "legacy-red-baseline.json"
    if not baseline.is_file():
        return {}
    try:
        commit = json.loads(baseline.read_text(encoding="utf-8"))["assessed_commit"]
    except (OSError, ValueError, KeyError):
        return {}
    words = {}
    for skill in PIPELINE_SKILL_LIMITS:
        completed = subprocess.run(
            ["git", "-C", str(root), "show", "{}:skills/{}/SKILL.md".format(commit, skill)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        if completed.returncode != 0:
            return {}
        words[skill] = len(completed.stdout.split())
    return words


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root = args.root.resolve()
    issues = []
    skill_count = validate_skills(root, issues)
    tool_names = validate_parity(root, issues)
    validate_evaluation_coverage(root, tool_names, issues)
    pipeline_loads = []
    for skill, limit in PIPELINE_SKILL_LIMITS.items():
        path = root / "skills" / skill / "SKILL.md"
        if path.is_file():
            resident = len(path.read_text(encoding="utf-8").split())
            conditional = sum(
                len((path.parent / reference).read_text(encoding="utf-8").split())
                for reference in REQUIRED_REFERENCES
                if (path.parent / reference).is_file()
            )
            pipeline_loads.append("{} {}/{} resident, {} conditional-reference words".format(skill, resident, limit, conditional))
    if pipeline_loads:
        print("pipeline resident load: " + "; ".join(pipeline_loads))
        legacy = legacy_resident_words(root)
        if not legacy:
            print("Skill static policy validation failed: immutable legacy resident-load baseline is unavailable")
            return 1
        current = [len((root / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").split()) for skill in PIPELINE_SKILL_LIMITS]
        reduction = 100 * (1 - statistics.median(current) / statistics.median(legacy.values()))
        increases = [skill for skill in PIPELINE_SKILL_LIMITS if current[list(PIPELINE_SKILL_LIMITS).index(skill)] > legacy[skill]]
        if reduction < 30:
            print("Skill static policy validation failed: suite resident median reduction is below 30%")
            return 1
        if increases:
            print("Skill static policy validation failed: resident load increased without a safety exception: " + ", ".join(increases))
            return 1
        print("pipeline resident median reduction versus legacy: {:.1f}%".format(reduction))
    if issues:
        print("Skill static policy validation failed:")
        for issue in issues:
            print("- {}".format(issue))
        return 1
    print("Skill static policy validation passed: {} skills, {} MCP tools.".format(skill_count, len(tool_names)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
