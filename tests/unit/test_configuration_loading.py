"""Contract tests for conventional discovery and strict read-only TOML loading."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.application import ConfigurationIssue

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
EXPERIMENT_ID = "mesh-convergence"


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    destination = tmp_path / "tiny-study"
    shutil.copytree(TINY_STUDY_ROOT, destination)
    return destination


def _load(project_root: Path):
    loader = FilesystemConfigurationLoader()
    anchor = loader.discover_project(project_root)
    return loader, loader.load_portable(
        anchor,
        study_id=STUDY_ID,
        experiment_id=EXPERIMENT_ID,
    )


def test_exact_and_implicit_discovery_pin_the_same_project(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loader = FilesystemConfigurationLoader()
    exact_root = loader.discover_project(project_root)
    exact_marker = loader.discover_project(project_root / "project.toml")

    nested = project_root / "research" / "studies" / STUDY_ID
    monkeypatch.chdir(nested)
    implicit = loader.discover_project(None)

    assert exact_root.location == str(project_root.resolve())
    assert exact_marker == exact_root
    assert implicit == exact_root


def test_implicit_discovery_uses_nearest_nested_project(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nested = project_root / "nested"
    nested.mkdir()
    shutil.copy2(project_root / "project.toml", nested / "project.toml")
    working = nested / "work"
    working.mkdir()
    monkeypatch.chdir(working)

    anchor = FilesystemConfigurationLoader().discover_project(None)

    assert anchor.location == str(nested.resolve())


def test_project_root_indirection_is_resolved_once_but_marker_links_are_rejected(
    project_root: Path, tmp_path: Path
) -> None:
    loader = FilesystemConfigurationLoader()
    root_link = tmp_path / "project-link"
    root_link.symlink_to(project_root, target_is_directory=True)

    anchor = loader.discover_project(root_link)
    assert anchor.location == str(project_root.resolve())

    marker_link_root = tmp_path / "linked-marker"
    marker_link_root.mkdir()
    (marker_link_root / "project.toml").symlink_to(project_root / "project.toml")
    with pytest.raises(ConfigurationIssue) as captured:
        loader.discover_project(marker_link_root)
    assert captured.value.code == "input.path-invalid"


def test_explicit_directory_does_not_fall_back_to_a_parent_project(
    project_root: Path,
) -> None:
    loader = FilesystemConfigurationLoader()
    nested = project_root / "research" / "studies" / STUDY_ID

    with pytest.raises(ConfigurationIssue) as captured:
        loader.discover_project(nested)

    assert captured.value.code == "reference.not-found"


def test_load_records_separate_source_and_model_digests_without_editing(
    project_root: Path,
) -> None:
    before = {
        path.relative_to(project_root): path.read_bytes()
        for path in project_root.rglob("*.toml")
    }
    loader, loaded = _load(project_root)

    assert loaded.project.source_digest.startswith("sha256:")
    assert loaded.project.model_digest.startswith("sha256:")
    assert loaded.project.source_digest != loaded.project.model_digest
    assert "/resources/defaults/cpu_cores" in loaded.project.present_fields
    assert "/execution/parameter_overrides/0/values" in (
        loaded.experiment.present_fields
    )
    loader.verify_portable(loaded)

    after = {
        path.relative_to(project_root): path.read_bytes()
        for path in project_root.rglob("*.toml")
    }
    assert after == before


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (
            lambda text: text.replace("schema_version = 1", "schema_version = 2", 1),
            "capability.unsupported",
        ),
        (lambda text: text + '\ninclude = "other.toml"\n', "input.unknown-field"),
        (
            lambda text: text.replace(
                'id = "tiny-study"',
                'id = "tiny-study"\nid = "duplicate"',
                1,
            ),
            "input.invalid",
        ),
        (
            lambda text: text.replace("schema_version = 1", 'schema_version = "1"', 1),
            "input.invalid",
        ),
    ],
)
def test_version_unknown_include_duplicate_and_strict_type_failures(
    project_root: Path,
    change,
    code: str,
) -> None:
    project_path = project_root / "project.toml"
    project_path.write_text(
        change(project_path.read_text(encoding="utf-8")), encoding="utf-8"
    )
    loader = FilesystemConfigurationLoader()
    anchor = loader.discover_project(project_root)

    with pytest.raises(ConfigurationIssue) as captured:
        loader.load_portable(
            anchor,
            study_id=STUDY_ID,
            experiment_id=EXPERIMENT_ID,
        )

    assert captured.value.code == code


def test_layout_identifier_mismatch_fails_before_cross_record_resolution(
    project_root: Path,
) -> None:
    experiment_path = (
        project_root
        / "research"
        / "studies"
        / STUDY_ID
        / "experiments"
        / f"{EXPERIMENT_ID}.toml"
    )
    text = experiment_path.read_text(encoding="utf-8")
    experiment_path.write_text(
        text.replace('id = "mesh-convergence"', 'id = "moved-experiment"', 1),
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationIssue) as captured:
        _load(project_root)

    assert captured.value.code == "input.path-invalid"


def test_source_change_and_replacement_are_detected(project_root: Path) -> None:
    loader, loaded = _load(project_root)
    experiment_path = project_root / loaded.experiment.location
    original = experiment_path.read_text(encoding="utf-8")
    experiment_path.write_text(
        original.replace("Measure centered", "Observe centered", 1),
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationIssue) as stale:
        loader.verify_portable(loaded)
    assert stale.value.code == "reference.stale"

    experiment_path.unlink()
    experiment_path.write_text(original, encoding="utf-8")
    with pytest.raises(ConfigurationIssue) as replaced:
        loader.verify_portable(loaded)
    assert replaced.value.code == "conflict.concurrent-change"


def test_symlink_below_pinned_root_is_rejected(
    project_root: Path, tmp_path: Path
) -> None:
    study_path = project_root / "research" / "studies" / STUDY_ID / "study.toml"
    outside = tmp_path / "outside-study.toml"
    outside.write_bytes(study_path.read_bytes())
    study_path.unlink()
    study_path.symlink_to(outside)

    with pytest.raises(ConfigurationIssue) as captured:
        _load(project_root)

    assert captured.value.code == "input.path-invalid"


def test_site_profile_requires_an_exact_absolute_path(project_root: Path) -> None:
    loader = FilesystemConfigurationLoader()
    assert loader.load_site(None) is None

    with pytest.raises(ConfigurationIssue) as captured:
        loader.load_site(Path("site.toml"))
    assert captured.value.code == "input.path-invalid"

    with pytest.raises(ConfigurationIssue) as missing:
        loader.load_site(project_root / "missing" / "site.toml")
    assert missing.value.code == "reference.not-found"


def test_site_discovery_uses_explicit_environment_and_default_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loader = FilesystemConfigurationLoader()
    config_home = tmp_path / "config"
    default = config_home / "agentic-researcher" / "site.toml"
    default.parent.mkdir(parents=True)
    default.write_text("default", encoding="utf-8")
    environment = tmp_path / "environment.toml"
    environment.write_text("environment", encoding="utf-8")
    explicit = tmp_path / "explicit.toml"
    explicit.write_text("explicit", encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.setenv("AGENTIC_RESEARCHER_SITE_CONFIG", str(environment))

    assert loader.discover_site(explicit) == explicit
    assert loader.discover_site(None) == environment

    monkeypatch.delenv("AGENTIC_RESEARCHER_SITE_CONFIG")
    assert loader.discover_site(None) == default

    default.unlink()
    assert loader.discover_site(None) is None


def test_invalid_environment_site_selection_does_not_fall_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loader = FilesystemConfigurationLoader()
    config_home = tmp_path / "config"
    default = config_home / "agentic-researcher" / "site.toml"
    default.parent.mkdir(parents=True)
    default.write_text("schema_version = 1\n", encoding="utf-8")
    missing = tmp_path / "missing-site.toml"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.setenv("AGENTIC_RESEARCHER_SITE_CONFIG", str(missing))

    selected = loader.discover_site(None)

    assert selected == missing
    with pytest.raises(ConfigurationIssue) as captured:
        loader.load_site(selected)
    assert captured.value.code == "reference.not-found"


def test_site_discovery_rejects_relative_xdg_config_home(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AGENTIC_RESEARCHER_SITE_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative-config")

    with pytest.raises(ConfigurationIssue) as captured:
        FilesystemConfigurationLoader().discover_site(None)

    assert captured.value.code == "input.path-invalid"
