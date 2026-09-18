"""Compatibility discovery is separate from locked scientific execution."""

import pytest

from scripts.check_dvc_profile import newest_admitted


def test_newest_patch_ignores_other_minors_prereleases_and_yanked_files():
    usable = [{"yanked": False}]
    releases = {
        version: usable
        for version in ("3.67.0", "3.67.1", "3.67.2", "3.68.0", "3.67.9rc1")
    }
    releases.update({"3.67.4": [{"yanked": True}], "3.67.3": []})
    assert newest_admitted(releases, "3.67.1") == "3.67.2"


def test_no_usable_patch_fails_closed():
    with pytest.raises(ValueError, match="No usable"):
        newest_admitted({"3.67.0": [{"yanked": False}]}, "3.67.1")
