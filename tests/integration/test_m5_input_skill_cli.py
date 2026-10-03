"""M5 WP4 versioned-input skill against the native local DVC workflow."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import (
    DataMaterializationResult,
    DataRegistrationResult,
    ProvisioningPlanDocument,
    SpecificationValidationReport,
)
from agentic_researcher.domain import FrameworkError
from scripts.check_skills import SkillPackage, validate_skill_root

COMMAND = Path(sys.executable).with_name("agentic-researcher")
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
STUDY = "finite-difference-convergence"
DATASET = "analytic-reference"
ACTOR = "researcher:skill-test"


def _package() -> SkillPackage:
    result = validate_skill_root(REPOSITORY_ROOT / "skills")
    assert result.failures == ()
    return next(
        package
        for package in result.packages
        if package.name == "prepare-versioned-inputs"
    )


def _operations() -> dict[str, dict[str, object]]:
    operations = _package().binding["operations"]
    assert isinstance(operations, list)
    return {entry["operation"]: entry for entry in operations}


def _invoke(
    arguments: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (str(COMMAND), *arguments),
        cwd=cwd,
        env=environment,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
    )


def _document(completed: subprocess.CompletedProcess[str], model):
    assert completed.stdout.endswith("\n")
    assert completed.stdout.count("\n") == 1
    assert completed.stderr == ""
    return model.model_validate_json(completed.stdout)


def _argv(entry: dict[str, object], **substitutions: str) -> tuple[str, ...]:
    raw = entry["argv"]
    assert isinstance(raw, list)
    values = {"agentic-researcher": str(COMMAND), **substitutions}
    result = tuple(values.get(str(item), str(item)) for item in raw)
    assert not any(item.startswith("<") and item.endswith(">") for item in result)
    return result


def _save_plan(plan: ProvisioningPlanDocument, path: Path) -> Path:
    path.write_text(plan.model_dump_json(), encoding="utf-8")
    return path


def _create_site(fixture, tmp_path: Path) -> tuple[Path, Path]:
    site = tmp_path / "site.toml"
    remote = tmp_path / "registered-objects"
    previewed = _invoke(
        (
            "--project",
            str(fixture.root),
            "--json",
            "site",
            "init",
            "--output",
            str(site),
            "--profile-id",
            "m5-wp4-local",
            "--executable",
            f"dvc={fixture.dvc_executable}",
            "--allocation-root",
            str(tmp_path / "allocations"),
            "--object-remote-root",
            str(remote),
            "--remote-name",
            "registered",
            "--actor",
            ACTOR,
            "--preview",
        ),
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert previewed.returncode == 0, (previewed.stdout, previewed.stderr)
    plan = _document(previewed, ProvisioningPlanDocument)
    installed = _invoke(
        (
            "--project",
            str(fixture.root),
            "--json",
            "site",
            "init",
            "--plan",
            _save_plan(plan, tmp_path / "site-plan.json").name,
            "--approve-plan",
            plan.plan_digest,
            "--actor",
            ACTOR,
            "--idempotency-key",
            "m5-wp4-site",
        ),
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert installed.returncode == 0, (installed.stdout, installed.stderr)
    return site, remote


def _registration_preview(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    source: Path,
) -> tuple[str, ...]:
    return _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<absolute-source-file>": str(source),
            "<portable-target>": "data/prepared-input.bin",
            "<backend-id>": "dvc",
            "<study-slug>": STUDY,
            "<dataset-id>": DATASET,
            "<portable-target-dvc-metadata>": "data/prepared-input.bin.dvc",
            "<source-origin>": "reviewed local instrument export",
            "<known-license-or-access>": "internal research use",
            "<researcher-actor>": ACTOR,
        },
    )


def _materialization_preview(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
) -> tuple[str, ...]:
    return _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<study-slug>": STUDY,
            "<dataset-id>": DATASET,
            "<researcher-actor>": ACTOR,
        },
    )


def _execute_registration(
    *,
    project: Path,
    site: Path,
    plan: ProvisioningPlanDocument,
    plan_path: Path,
    key: str,
    cwd: Path,
    environment: dict[str, str],
    approve: bool = True,
) -> subprocess.CompletedProcess[str]:
    arguments = [
        "--project",
        str(project),
        "--site-config",
        str(site),
        "--json",
        "data",
        "register",
        "--plan",
        _save_plan(plan, plan_path).name,
    ]
    if approve:
        arguments.extend(("--approve-plan", plan.plan_digest))
    arguments.extend(("--actor", ACTOR, "--idempotency-key", key))
    return _invoke(tuple(arguments), cwd=cwd, environment=environment)


def _install_binding(fixture, fragment: str) -> Path:
    study = fixture.root / "research/studies" / STUDY / "study.toml"
    original = study.read_text(encoding="utf-8")
    study.write_text(
        original.replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 3", "revision = 4", 1)
        .replace(
            'identity = "generated deterministically from cos(x) at the declared evaluation points"',
            'identity = "generated deterministically from cos(x) at the declared evaluation points"\n\n'
            + fragment,
            1,
        ),
        encoding="utf-8",
    )
    fixture.git(
        "add",
        "data/.gitignore",
        "data/prepared-input.bin.dvc",
        str(study.relative_to(fixture.root)),
    )
    fixture.git("commit", "--quiet", "-m", "Install reviewed input binding")
    return study


def _fresh_clone(fixture, destination: Path) -> Path:
    completed = subprocess.run(
        (
            "git",
            "clone",
            "--quiet",
            "--no-hardlinks",
            str(fixture.root),
            str(destination),
        ),
        env=fixture.environment,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", errors="replace")
    return destination


def test_skill_registration_and_fresh_clone_materialization_fail_closed(
    dvc_repository,
    tmp_path: Path,
) -> None:
    fixture = dvc_repository
    operations = _operations()
    site, remote = _create_site(fixture, tmp_path)
    shutil.rmtree(fixture.root / ".dvc")
    source = tmp_path / "researcher-input.bin"
    source.write_bytes(b"previewed source bytes\n")
    study = fixture.root / "research/studies" / STUDY / "study.toml"
    original_study = study.read_bytes()

    previewed = _invoke(
        _registration_preview(
            operations["data.register"],
            project=fixture.root,
            site=site,
            source=source,
        )[1:],
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert previewed.returncode == 0, (previewed.stdout, previewed.stderr)
    stale_plan = _document(previewed, ProvisioningPlanDocument)
    assert not (fixture.root / "data/prepared-input.bin").exists()
    assert study.read_bytes() == original_study

    missing_approval = _execute_registration(
        project=fixture.root,
        site=site,
        plan=stale_plan,
        plan_path=tmp_path / "unapproved-registration-plan.json",
        key="m5-wp4-unapproved",
        cwd=tmp_path,
        environment=fixture.environment,
        approve=False,
    )
    assert missing_approval.returncode == 2
    assert _document(missing_approval, FrameworkError).error.code == "input.invalid"

    payload = b"changed exact researcher-owned bytes\x00\xff\n"
    source.write_bytes(payload)
    stale = _execute_registration(
        project=fixture.root,
        site=site,
        plan=stale_plan,
        plan_path=tmp_path / "stale-registration-plan.json",
        key="m5-wp4-stale",
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert stale.returncode == 3
    stale_error = _document(stale, FrameworkError)
    assert stale_error.error.code == "reference.stale"
    assert not (fixture.root / "data/prepared-input.bin").exists()
    assert study.read_bytes() == original_study

    previewed = _invoke(
        _registration_preview(
            operations["data.register"],
            project=fixture.root,
            site=site,
            source=source,
        )[1:],
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert previewed.returncode == 0, (previewed.stdout, previewed.stderr)
    plan = _document(previewed, ProvisioningPlanDocument)
    registered_process = _execute_registration(
        project=fixture.root,
        site=site,
        plan=plan,
        plan_path=tmp_path / "registration-plan.json",
        key="m5-wp4-register",
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert registered_process.returncode == 0, (
        registered_process.stdout,
        registered_process.stderr,
    )
    registered = _document(registered_process, DataRegistrationResult)
    assert registered.status == "completed"
    assert source.read_bytes() == payload
    assert (fixture.root / "data/prepared-input.bin").read_bytes() == payload
    assert study.read_bytes() == original_study
    assert registered.content_contract.size_bytes == len(payload)
    assert registered.content_contract.locator.kind == "dvc"
    assert 'origin = "reviewed local instrument export"' in (
        registered.proposed_toml_fragment
    )
    assert 'license_access = "internal research use"' in (
        registered.proposed_toml_fragment
    )

    _install_binding(fixture, registered.proposed_toml_fragment)
    validated = _invoke(
        (
            "--project",
            str(fixture.root),
            "--json",
            "study",
            "validate",
            "--study",
            STUDY,
        ),
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert validated.returncode == 0
    assert _document(validated, SpecificationValidationReport).valid is True

    object_files = tuple(path for path in remote.rglob("*") if path.is_file())
    assert len(object_files) == 1
    object_path = object_files[0]
    object_bytes = object_path.read_bytes()
    object_mode = object_path.stat().st_mode

    corrupt_clone = _fresh_clone(fixture, tmp_path / "corrupt-clone")
    corrupt_preview = _invoke(
        _materialization_preview(
            operations["data.materialize"], project=corrupt_clone, site=site
        )[1:],
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert corrupt_preview.returncode == 0
    _document(corrupt_preview, ProvisioningPlanDocument)
    object_path.chmod(0o600)
    object_path.write_bytes(b"corrupt remote object")
    corrupt_execution = _invoke(
        (
            *_materialization_preview(
                operations["data.materialize"], project=corrupt_clone, site=site
            )[1:-1],
            "--idempotency-key",
            "m5-wp4-corrupt",
        ),
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert corrupt_execution.returncode == 7
    corrupt_error = _document(corrupt_execution, FrameworkError)
    assert corrupt_error.error.code == "integrity.digest-mismatch"
    assert corrupt_error.error.effect == "none"
    object_path.write_bytes(object_bytes)
    object_path.chmod(object_mode)

    clone = _fresh_clone(fixture, tmp_path / "fresh-clone")
    target = clone / "data/prepared-input.bin"
    assert not target.exists()
    assert not (clone / ".dvc/cache").exists()
    materialize_preview = _invoke(
        _materialization_preview(
            operations["data.materialize"], project=clone, site=site
        )[1:],
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert materialize_preview.returncode == 0, (
        materialize_preview.stdout,
        materialize_preview.stderr,
    )
    materialization_plan = _document(materialize_preview, ProvisioningPlanDocument)
    assert materialization_plan.plan.binding.content == registered.content_contract

    materialized_process = _invoke(
        (
            *_materialization_preview(
                operations["data.materialize"], project=clone, site=site
            )[1:-1],
            "--idempotency-key",
            "m5-wp4-materialize",
        ),
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert materialized_process.returncode == 0, (
        materialized_process.stdout,
        materialized_process.stderr,
    )
    materialized = _document(materialized_process, DataMaterializationResult)
    assert materialized.status == "completed"
    assert target.read_bytes() == payload

    target.write_bytes(b"different occupied bytes")
    occupied = _invoke(
        (
            *_materialization_preview(
                operations["data.materialize"], project=clone, site=site
            )[1:-1],
            "--idempotency-key",
            "m5-wp4-occupied",
        ),
        cwd=tmp_path,
        environment=fixture.environment,
    )
    assert occupied.returncode == 4
    occupied_error = _document(occupied, FrameworkError)
    assert occupied_error.error.code == "state.not-ready"
    assert target.read_bytes() == b"different occupied bytes"
