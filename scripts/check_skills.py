"""Validate canonical researcher skill packages and public CLI bindings."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\((?P<target><[^>]+>|[^)\s]+)(?:\s+[^)]*)?\)")
FENCED_EXECUTABLE = re.compile(
    r"^```(?:bash|console|py|python|sh|shell)\s*$", re.IGNORECASE | re.MULTILINE
)
FENCED_JSON = re.compile(
    r"^```json\s*\n(?P<body>.*?)^```\s*$", re.MULTILINE | re.DOTALL
)
DIRECT_DVC = re.compile(r"^\s*(?:\$\s*)?dvc(?:\s|$)", re.IGNORECASE | re.MULTILINE)
PRIVATE_IMPORT = re.compile(
    r"^\s*(?:from|import)\s+agentic_researcher(?:\.|\s|$)", re.MULTILINE
)
HUMAN_OUTPUT_PARSING = re.compile(
    r"(?<!never )(?<!not )\b(?:parse|match|branch(?:ing)?\s+on)\s+(?:the\s+)?"
    r"(?:stdout|stderr)\b"
    r"|\b(?:stdout|stderr)\s*\.\s*(?:split|find|index|match|replace)\s*\(",
    re.IGNORECASE,
)
SHELL_SYNTAX = re.compile(r"\$\(|`|(?:^|\s)(?:&&|\|\||;|\|)(?:\s|$)")
SCAFFOLD = re.compile(
    r"\b(?:FIXME|TBD|TODO|XXX)\b|\[(?:TODO|TBD)\]|"
    r"replace (?:this|with your)",
    re.IGNORECASE,
)
DISALLOWED_NAMES = frozenset({".DS_Store", "__pycache__"})
SUPPORTED_EXITS = frozenset({0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 70})


class _UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects ambiguous duplicate mapping keys."""


def _construct_unique_mapping(
    loader: _UniqueKeyLoader, node: MappingNode, deep: bool = False
) -> dict[object, object]:
    loader.flatten_mapping(node)
    mapping: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


@dataclass(frozen=True, slots=True)
class OperationContract:
    command: tuple[str, str]
    request_models: tuple[str, ...]
    result_models: tuple[str, ...]
    effect: str
    policy_action: str
    approval: str


OPERATION_CONTRACTS: dict[str, OperationContract] = {
    "project.inspect": OperationContract(
        ("project", "inspect"),
        ("ProjectInspectRequest",),
        ("ProjectInspection",),
        "read-only",
        "inspect",
        "none",
    ),
    "project.doctor": OperationContract(
        ("project", "doctor"),
        ("ProjectDoctorRequest",),
        ("ProjectReadinessReport",),
        "read-only",
        "none",
        "none",
    ),
    "study.add": OperationContract(
        ("study", "add"),
        ("StudyAddPreviewRequest", "StudyAddExecutionRequest"),
        ("ProvisioningPlanDocument", "StudyInstallationResult"),
        "plan-bound-mutation",
        "none",
        "actor-key-plan-digest",
    ),
    "study.validate": OperationContract(
        ("study", "validate"),
        ("StudyValidateRequest",),
        ("SpecificationValidationReport",),
        "read-only",
        "inspect",
        "none",
    ),
    "study.plan": OperationContract(
        ("study", "plan"),
        ("StudyPlanRequest",),
        ("StudyPlanPreview",),
        "read-only",
        "plan",
        "none",
    ),
    "study.get": OperationContract(
        ("study", "get"),
        ("StudyGetRequest",),
        ("StudyEvidenceView",),
        "read-only",
        "inspect",
        "none",
    ),
    "experiment.add": OperationContract(
        ("experiment", "add"),
        ("ExperimentAddPreviewRequest", "ExperimentAddExecutionRequest"),
        ("ProvisioningPlanDocument", "ExperimentInstallationResult"),
        "plan-bound-mutation",
        "none",
        "actor-key-plan-digest",
    ),
    "experiment.validate": OperationContract(
        ("experiment", "validate"),
        ("ExperimentValidateRequest",),
        ("SpecificationValidationReport",),
        "read-only",
        "inspect",
        "none",
    ),
    "experiment.plan": OperationContract(
        ("experiment", "plan"),
        ("ExperimentPlanRequest",),
        ("RunPlanPreview",),
        "read-only",
        "plan",
        "none",
    ),
    "data.register": OperationContract(
        ("data", "register"),
        ("DataRegisterPreviewRequest", "DataRegisterExecutionRequest"),
        ("ProvisioningPlanDocument", "DataRegistrationResult"),
        "plan-bound-mutation",
        "none",
        "actor-key-plan-digest",
    ),
    "data.materialize": OperationContract(
        ("data", "materialize"),
        ("DataMaterializeRequest",),
        ("ProvisioningPlanDocument", "DataMaterializationResult"),
        "exact-binding-mutation",
        "none",
        "actor-key",
    ),
    "run.submit": OperationContract(
        ("run", "submit"),
        ("RunSubmitIntent",),
        ("RunPlanPreview", "RunSubmissionResult"),
        "run-and-evidence-mutation",
        "plan/execute",
        "actor-key-policy-admission",
    ),
    "run.status": OperationContract(
        ("run", "status"),
        ("RunStatusRequest",),
        ("RunStatusView",),
        "read-only",
        "inspect",
        "none",
    ),
    "run.compare": OperationContract(
        ("run", "compare"),
        ("RunCompareRequest",),
        ("ComparisonPreview", "RunComparisonResult"),
        "comparison-mutation",
        "inspect",
        "actor-key-owner-admission",
    ),
    "run.reproduce": OperationContract(
        ("run", "reproduce"),
        ("RunReproduceRequest",),
        ("ReproductionPreview", "RunReproductionResult"),
        "linked-run-and-comparison-mutation",
        "plan/execute",
        "actor-key-policy-admission",
    ),
}


@dataclass(frozen=True, slots=True)
class SkillPackage:
    root: Path
    name: str
    frontmatter: dict[str, Any]
    interface: dict[str, Any]
    binding: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ValidationResult:
    packages: tuple[SkillPackage, ...]
    failures: tuple[str, ...]


def _yaml_load(text: str, *, source: Path) -> Any:
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as error:
        raise ValueError(f"invalid YAML: {error}") from error


def _frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing opening YAML frontmatter delimiter")
    try:
        closing = next(
            index
            for index, line in enumerate(lines[1:], start=1)
            if line.strip() == "---"
        )
    except StopIteration as error:
        raise ValueError("missing closing YAML frontmatter delimiter") from error
    loaded = _yaml_load("".join(lines[1:closing]), source=path)
    if not isinstance(loaded, dict):
        raise ValueError("frontmatter must be a YAML mapping")
    return loaded, "".join(lines[closing + 1 :])


def _schema_titles() -> frozenset[str]:
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    return frozenset(
        title
        for path in schema_root.glob("*.schema.json")
        if isinstance(
            (title := json.loads(path.read_text(encoding="utf-8")).get("title")), str
        )
    )


def _string_values_are_quoted(node: Node, *, mapping_key: bool = False) -> bool:
    if isinstance(node, MappingNode):
        return all(
            _string_values_are_quoted(key, mapping_key=True)
            and _string_values_are_quoted(value)
            for key, value in node.value
        )
    if isinstance(node, SequenceNode):
        return all(_string_values_are_quoted(value) for value in node.value)
    if isinstance(node, ScalarNode):
        return (
            mapping_key
            or node.tag != "tag:yaml.org,2002:str"
            or node.style in {"'", '"'}
        )
    return True


def _confined_links(path: Path, skill_root: Path) -> list[str]:
    failures: list[str] = []
    text = path.read_text(encoding="utf-8")
    root = skill_root.resolve()
    for match in MARKDOWN_LINK.finditer(text):
        target = match.group("target").strip("<>")
        parsed = urlsplit(target)
        if parsed.scheme or parsed.netloc or not parsed.path:
            continue
        destination = (path.parent / unquote(parsed.path)).resolve()
        try:
            destination.relative_to(root)
        except ValueError:
            failures.append(
                f"{path}: linked resource escapes the skill package: {target}"
            )
            continue
        if not destination.is_file():
            failures.append(
                f"{path}: linked resource is missing or not a file: {target}"
            )
    return failures


def _validate_text(path: Path, *, allow_cli_binding: bool) -> list[str]:
    text = path.read_text(encoding="utf-8")
    failures: list[str] = []
    if SCAFFOLD.search(text):
        failures.append(f"{path}: unfinished scaffold placeholder")
    if FENCED_EXECUTABLE.search(text):
        failures.append(f"{path}: executable shell/Python fence is prohibited")
    if DIRECT_DVC.search(text):
        failures.append(f"{path}: direct DVC command is prohibited")
    if PRIVATE_IMPORT.search(text):
        failures.append(f"{path}: private Python binding is prohibited")
    if HUMAN_OUTPUT_PARSING.search(text):
        failures.append(f"{path}: human-output parsing is prohibited")
    if not allow_cli_binding and ("agentic-researcher" in text or "--json" in text):
        failures.append(f"{path}: transport mechanics belong in the binding reference")
    return failures


def _validate_documented_vectors(
    path: Path, body: str, *, declared_commands: set[tuple[str, str]]
) -> list[str]:
    """Reject JSON CLI examples that drift beyond this skill's declarations."""
    failures: list[str] = []
    for match in FENCED_JSON.finditer(body):
        try:
            vector = json.loads(match.group("body"))
        except json.JSONDecodeError as error:
            failures.append(f"{path}: invalid JSON argument vector: {error.msg}")
            continue
        if not isinstance(vector, list) or not all(
            isinstance(token, str) for token in vector
        ):
            failures.append(f"{path}: JSON argument vector must contain only strings")
            continue
        if not vector or vector[0] != "agentic-researcher":
            continue
        if "--json" not in vector:
            failures.append(f"{path}: documented CLI vector must request --json")
            continue
        json_index = vector.index("--json")
        command = tuple(vector[json_index + 1 : json_index + 3])
        if len(command) != 2 or command not in declared_commands:
            failures.append(
                f"{path}: documented CLI vector uses an undeclared public command"
            )
        if any(token == "dvc" or SHELL_SYNTAX.search(token) for token in vector):
            failures.append(
                f"{path}: documented CLI vector contains shell or DVC syntax"
            )
    return failures


def _validate_frontmatter(skill_root: Path, frontmatter: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    unexpected = set(frontmatter) - {"name", "description", "metadata"}
    if unexpected:
        failures.append(
            f"{skill_root / 'SKILL.md'}: unsupported frontmatter fields: {sorted(unexpected)}"
        )
    name = frontmatter.get("name")
    if name != skill_root.name:
        failures.append(
            f"{skill_root / 'SKILL.md'}: frontmatter name must equal folder name {skill_root.name!r}"
        )
    if not isinstance(name, str) or len(name) >= 64 or not SKILL_NAME.fullmatch(name):
        failures.append(f"{skill_root / 'SKILL.md'}: invalid skill name")
    description = frontmatter.get("description")
    if not isinstance(description, str) or len(description.strip()) < 40:
        failures.append(
            f"{skill_root / 'SKILL.md'}: description must be a discriminating nonempty string"
        )
    metadata = frontmatter.get("metadata")
    if not isinstance(metadata, dict):
        failures.append(f"{skill_root / 'SKILL.md'}: metadata must be a mapping")
    else:
        if metadata.get("skill-contract") != "ar-skill-v1":
            failures.append(
                f"{skill_root / 'SKILL.md'}: skill-contract must be ar-skill-v1"
            )
        if metadata.get("binding-contract") != "ar-cli-json-v1":
            failures.append(
                f"{skill_root / 'SKILL.md'}: binding-contract must be ar-cli-json-v1"
            )
    return failures


def _validate_interface(
    path: Path, skill_name: str
) -> tuple[dict[str, Any], list[str]]:
    failures: list[str] = []
    text = path.read_text(encoding="utf-8")
    try:
        data = _yaml_load(text, source=path)
        node = yaml.compose(text)
    except ValueError as error:
        return {}, [f"{path}: {error}"]
    if not isinstance(data, dict) or not isinstance(node, MappingNode):
        return {}, [f"{path}: metadata must be a YAML mapping"]
    if not _string_values_are_quoted(node):
        failures.append(f"{path}: all YAML string values must be quoted")
    unexpected = set(data) - {"interface", "policy"}
    if unexpected:
        failures.append(
            f"{path}: unsupported initial metadata fields: {sorted(unexpected)}"
        )
    interface = data.get("interface")
    if not isinstance(interface, dict):
        failures.append(f"{path}: interface must be a mapping")
        return {}, failures
    expected_fields = {"display_name", "short_description", "default_prompt"}
    if set(interface) != expected_fields:
        failures.append(
            f"{path}: interface fields must be exactly {sorted(expected_fields)}"
        )
    for field in expected_fields:
        if not isinstance(interface.get(field), str) or not interface[field].strip():
            failures.append(f"{path}: interface.{field} must be a nonempty string")
    short = interface.get("short_description", "")
    if isinstance(short, str) and not 25 <= len(short) <= 64:
        failures.append(f"{path}: short_description must contain 25 to 64 characters")
    prompt = interface.get("default_prompt", "")
    if isinstance(prompt, str) and f"${skill_name}" not in prompt:
        failures.append(f"{path}: default_prompt must explicitly mention ${skill_name}")
    policy = data.get("policy")
    if policy is not None and policy != {"allow_implicit_invocation": True}:
        failures.append(f"{path}: initial skills must allow implicit invocation")
    return interface, failures


def _string_list(value: Any) -> tuple[str, ...] | None:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        return None
    return tuple(value)


def _validate_binding(path: Path, skill_name: str) -> tuple[dict[str, Any], list[str]]:
    failures: list[str] = []
    try:
        data, body = _frontmatter(path)
    except ValueError as error:
        return {}, [f"{path}: {error}"]
    if data.get("binding-contract") != "ar-cli-json-v1":
        failures.append(f"{path}: binding-contract must be ar-cli-json-v1")
    if data.get("skill") != skill_name:
        failures.append(f"{path}: binding skill must match {skill_name!r}")
    preflight = data.get("preflight")
    if not isinstance(preflight, dict):
        failures.append(f"{path}: preflight must be a mapping")
    else:
        required_context = _string_list(preflight.get("required-context"))
        if not required_context:
            failures.append(f"{path}: preflight.required-context must be nonempty")
        if preflight.get("missing-information") != "stop-before-invocation":
            failures.append(f"{path}: missing information must stop before invocation")
        if preflight.get("missing-authority") != "stop-before-mutation":
            failures.append(f"{path}: missing authority must stop before mutation")
    operations = data.get("operations")
    if not isinstance(operations, list) or not operations:
        failures.append(f"{path}: operations must be a nonempty list")
        return data, failures
    seen: set[str] = set()
    declared_commands: set[tuple[str, str]] = set()
    schema_titles = _schema_titles()
    required_fields = {
        "operation",
        "command",
        "purpose",
        "required",
        "argv",
        "request-models",
        "result-models",
        "error-model",
        "effect",
        "policy-action",
        "approval",
        "exits",
        "limitations",
        "stop-condition",
    }
    for index, entry in enumerate(operations):
        label = f"{path}: operations[{index}]"
        if not isinstance(entry, dict):
            failures.append(f"{label} must be a mapping")
            continue
        if set(entry) != required_fields:
            failures.append(f"{label} fields must be exactly {sorted(required_fields)}")
        operation = entry.get("operation")
        if not isinstance(operation, str) or operation not in OPERATION_CONTRACTS:
            failures.append(f"{label} names an unsupported public operation")
            continue
        if operation in seen:
            failures.append(f"{label} duplicates operation {operation!r}")
        seen.add(operation)
        contract = OPERATION_CONTRACTS[operation]
        declared_commands.add(contract.command)
        command = _string_list(entry.get("command"))
        if command != contract.command:
            failures.append(f"{label} command does not match {operation}")
        request_models = _string_list(entry.get("request-models"))
        result_models = _string_list(entry.get("result-models"))
        if request_models != contract.request_models:
            failures.append(f"{label} request models do not match {operation}")
        if result_models != contract.result_models:
            failures.append(f"{label} result models do not match {operation}")
        models = tuple(request_models or ()) + tuple(result_models or ())
        if entry.get("error-model") != "FrameworkError":
            failures.append(f"{label} error-model must be FrameworkError")
        else:
            models += ("FrameworkError",)
        missing_schemas = sorted(set(models) - schema_titles)
        if missing_schemas:
            failures.append(f"{label} models lack public schemas: {missing_schemas}")
        for field, expected in (
            ("effect", contract.effect),
            ("policy-action", contract.policy_action),
            ("approval", contract.approval),
        ):
            if entry.get(field) != expected:
                failures.append(f"{label} {field} does not match {operation}")
        for field in ("purpose", "stop-condition"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                failures.append(f"{label} {field} must be a nonempty string")
        for field in ("required", "limitations"):
            if not _string_list(entry.get(field)):
                failures.append(f"{label} {field} must be a nonempty string list")
        argv = _string_list(entry.get("argv"))
        if argv is None:
            failures.append(f"{label} argv must be a literal string vector")
        else:
            if not argv or argv[0] != "agentic-researcher":
                failures.append(f"{label} argv must invoke agentic-researcher")
            if "--json" not in argv:
                failures.append(f"{label} argv must request global --json output")
            if any(token == "dvc" for token in argv):
                failures.append(f"{label} argv must not invoke or pass through DVC")
            if any(
                token in {"bash", "sh"}
                or SHELL_SYNTAX.search(token)
                or ".research" in token
                for token in argv
            ):
                failures.append(
                    f"{label} argv contains shell syntax or generated-state probing"
                )
            json_index = argv.index("--json") if "--json" in argv else -1
            command_index = next(
                (
                    offset
                    for offset in range(max(json_index + 1, 1), len(argv) - 1)
                    if tuple(argv[offset : offset + 2]) == contract.command
                ),
                None,
            )
            if command_index is None:
                failures.append(
                    f"{label} argv must place the documented command after --json"
                )
        exits = entry.get("exits")
        if (
            not isinstance(exits, list)
            or not exits
            or any(
                type(value) is not int or value not in SUPPORTED_EXITS
                for value in exits
            )
            or len(exits) != len(set(exits))
            or 0 not in exits
        ):
            failures.append(
                f"{label} exits must be unique supported integers including 0"
            )
    failures.extend(
        _validate_documented_vectors(path, body, declared_commands=declared_commands)
    )
    if not body.strip():
        failures.append(f"{path}: binding reference body must not be empty")
    return data, failures


def validate_skill_root(root: Path) -> ValidationResult:
    root = root.resolve()
    failures: list[str] = []
    packages: list[SkillPackage] = []
    if not root.is_dir():
        return ValidationResult((), (f"{root}: skill root is not a directory",))
    candidates = tuple(
        path
        for path in sorted(root.iterdir())
        if path.is_dir() and not path.name.startswith(".")
    )
    if not candidates:
        failures.append(f"{root}: no skill packages found")
    for skill_root in candidates:
        if skill_root.is_symlink():
            failures.append(f"{skill_root}: skill package must not be a symlink")
            continue
        if skill_root.name in DISALLOWED_NAMES or not SKILL_NAME.fullmatch(
            skill_root.name
        ):
            failures.append(f"{skill_root}: invalid skill directory name")
            continue
        for path in skill_root.rglob("*"):
            if path.is_symlink():
                failures.append(f"{path}: symlinks are not allowed in skill packages")
            if path.name in DISALLOWED_NAMES:
                failures.append(f"{path}: generated/host metadata is not allowed")
        entrypoint = skill_root / "SKILL.md"
        interface_path = skill_root / "agents" / "openai.yaml"
        binding_path = skill_root / "references" / "cli-binding.md"
        missing = [
            path
            for path in (entrypoint, interface_path, binding_path)
            if not path.is_file() or path.is_symlink()
        ]
        if missing:
            failures.extend(
                f"{path}: required package file is missing" for path in missing
            )
            continue
        try:
            frontmatter, body = _frontmatter(entrypoint)
        except ValueError as error:
            failures.append(f"{entrypoint}: {error}")
            continue
        failures.extend(_validate_frontmatter(skill_root, frontmatter))
        for path in skill_root.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            if path.suffix.lower() not in {".md", ".yaml", ".yml"}:
                continue
            failures.extend(_confined_links(path, skill_root))
            failures.extend(
                _validate_text(path, allow_cli_binding=path == binding_path)
            )
        if not body.strip():
            failures.append(f"{entrypoint}: skill instructions must not be empty")
        interface, interface_failures = _validate_interface(
            interface_path, skill_root.name
        )
        failures.extend(interface_failures)
        binding, binding_failures = _validate_binding(binding_path, skill_root.name)
        failures.extend(binding_failures)
        packages.append(
            SkillPackage(
                root=skill_root,
                name=skill_root.name,
                frontmatter=frontmatter,
                interface=interface,
                binding=binding,
            )
        )
    return ValidationResult(tuple(packages), tuple(failures))


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("skills"))
    options = parser.parse_args(arguments)
    result = validate_skill_root(options.root)
    if result.failures:
        print("\n".join(result.failures), file=sys.stderr)
        return 1
    print(f"Checked {len(result.packages)} skill package(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
