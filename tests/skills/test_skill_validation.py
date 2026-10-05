"""M5 skill-package structure and safety-boundary validation."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.check_skills import validate_skill_root

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
VALIDATOR = REPOSITORY_ROOT / "scripts" / "check_skills.py"


def test_canonical_skill_and_disposable_copy_pass_validation(
    disposable_skill_root: Path,
) -> None:
    canonical = validate_skill_root(REPOSITORY_ROOT / "skills")
    copied = validate_skill_root(disposable_skill_root)

    assert canonical.failures == ()
    assert copied.failures == ()
    assert tuple(package.name for package in copied.packages) == (
        "audit-experiment-provenance",
        "compare-experiment-runs",
        "design-computational-experiment",
        "design-computational-study",
        "execute-and-monitor-experiment",
        "plan-experiment-run",
        "prepare-versioned-inputs",
        "reproduce-result",
    )


def test_repository_validator_cli_accepts_disposable_skill_root(
    disposable_skill_root: Path,
) -> None:
    completed = subprocess.run(
        (
            sys.executable,
            str(VALIDATOR),
            "--root",
            str(disposable_skill_root),
        ),
        cwd=REPOSITORY_ROOT,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
    )

    assert completed.returncode == 0
    assert completed.stdout == "Checked 8 skill package(s).\n"
    assert completed.stderr == ""


def test_validator_rejects_name_and_contract_metadata_drift(
    disposable_skill_root: Path,
) -> None:
    entrypoint = disposable_skill_root / "plan-experiment-run" / "SKILL.md"
    entrypoint.write_text(
        entrypoint.read_text(encoding="utf-8")
        .replace("name: plan-experiment-run", "name: another-skill", 1)
        .replace("binding-contract: ar-cli-json-v1", "binding-contract: future-v2", 1),
        encoding="utf-8",
    )

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("frontmatter name must equal folder name" in item for item in failures)
    assert any("binding-contract must be ar-cli-json-v1" in item for item in failures)


@pytest.mark.parametrize(
    ("relative_path", "addition", "expected"),
    [
        ("SKILL.md", "\nTODO: finish this skill\n", "unfinished scaffold"),
        (
            "references/cli-binding.md",
            "\ndvc repro\n",
            "direct DVC command is prohibited",
        ),
        (
            "SKILL.md",
            "\n[escaped](../../outside.md)\n",
            "linked resource escapes the skill package",
        ),
        (
            "references/cli-binding.md",
            "\n```shell\nagentic-researcher --json project inspect\n```\n",
            "executable shell/Python fence is prohibited",
        ),
        (
            "references/cli-binding.md",
            "\nParse stdout after a successful command.\n",
            "human-output parsing is prohibited",
        ),
        (
            "references/cli-binding.md",
            "\nfrom agentic_researcher.adapters import hidden_service\n",
            "private Python binding is prohibited",
        ),
    ],
)
def test_validator_rejects_scaffolds_and_unsafe_resources(
    disposable_skill_root: Path,
    relative_path: str,
    addition: str,
    expected: str,
) -> None:
    target = disposable_skill_root / "plan-experiment-run" / relative_path
    target.write_text(target.read_text(encoding="utf-8") + addition, encoding="utf-8")

    failures = validate_skill_root(disposable_skill_root).failures

    assert any(expected in item for item in failures)


def test_validator_rejects_missing_binding(
    disposable_skill_root: Path,
) -> None:
    skill = disposable_skill_root / "plan-experiment-run"
    (skill / "references" / "cli-binding.md").unlink()

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("required package file is missing" in item for item in failures)


def test_validator_rejects_unquoted_ui_metadata(
    disposable_skill_root: Path,
) -> None:
    skill = disposable_skill_root / "plan-experiment-run"
    interface = skill / "agents" / "openai.yaml"
    interface.write_text(
        interface.read_text(encoding="utf-8").replace(
            'display_name: "Plan Experiment Run"',
            "display_name: Plan Experiment Run",
            1,
        ),
        encoding="utf-8",
    )

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("all YAML string values must be quoted" in item for item in failures)


def test_validator_rejects_undocumented_operation_binding(
    disposable_skill_root: Path,
) -> None:
    binding = (
        disposable_skill_root / "plan-experiment-run" / "references" / "cli-binding.md"
    )
    binding.write_text(
        binding.read_text(encoding="utf-8").replace(
            "operation: project.inspect", "operation: project.delete", 1
        ),
        encoding="utf-8",
    )

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("unsupported public operation" in item for item in failures)


def test_validator_rejects_shell_syntax_in_argument_vector(
    disposable_skill_root: Path,
) -> None:
    binding = (
        disposable_skill_root / "plan-experiment-run" / "references" / "cli-binding.md"
    )
    binding.write_text(
        binding.read_text(encoding="utf-8").replace(
            "- <project-directory>", "- $(pwd)", 1
        ),
        encoding="utf-8",
    )

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("shell syntax or generated-state probing" in item for item in failures)


def test_validator_checks_links_in_supporting_resources(
    disposable_skill_root: Path,
) -> None:
    resource = disposable_skill_root / "plan-experiment-run" / "references" / "note.md"
    resource.write_text("[escaped](../../../outside.md)\n", encoding="utf-8")

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("linked resource escapes the skill package" in item for item in failures)


def test_validator_rejects_undeclared_json_cli_vectors(
    disposable_skill_root: Path,
) -> None:
    binding = (
        disposable_skill_root / "plan-experiment-run" / "references" / "cli-binding.md"
    )
    binding.write_text(
        binding.read_text(encoding="utf-8")
        + '\n```json\n["agentic-researcher", "--json", "project", "delete"]\n```\n',
        encoding="utf-8",
    )

    failures = validate_skill_root(disposable_skill_root).failures

    assert any("uses an undeclared public command" in item for item in failures)
