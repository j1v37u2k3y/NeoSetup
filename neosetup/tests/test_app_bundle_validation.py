#!/usr/bin/env python3
"""Tests for the installed-tool checker's handling of macOS app bundles (Flameshot)."""

# pylint: disable=wrong-import-position,import-error

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

NEOSETUP_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(NEOSETUP_ROOT.parent / ".github" / "scripts"))
import test_binary_validation as checker  # noqa: E402

REGISTRY = checker.load_tool_registry(NEOSETUP_ROOT / "roles/tools/vars/tool_registry.yml")


def jiveturkey_tools(platform):
    """Tools the shipped jiveturkey operator resolves to on a platform."""
    return checker.get_operator_tools(
        REGISTRY,
        "jiveturkey",
        NEOSETUP_ROOT / "group_vars/all/operators.yml",
        NEOSETUP_ROOT / "operators",
        platform,
    )


class TestFlameshotCoverage(unittest.TestCase):
    """Flameshot ships to macOS only and is verified by its app bundle."""

    def validate(self, bundle_path):
        """Validate flameshot on macOS with its expected bundle path replaced."""
        with mock.patch.dict(checker.APP_BUNDLES, {"flameshot": str(bundle_path)}):
            return checker.validate_single_tool("flameshot", "darwin", REGISTRY["tool_registry"], False)

    def test_jiveturkey_installs_flameshot_on_macos_only(self):
        """The darwin category must not leak into the Linux tool list."""
        self.assertIn("flameshot", jiveturkey_tools("darwin"))
        self.assertNotIn("flameshot", jiveturkey_tools("ubuntu"))

    def test_passes_when_app_bundle_exists(self):
        """A GUI app is found through its bundle, not PATH."""
        with tempfile.TemporaryDirectory() as bundle:
            self.assertEqual(self.validate(bundle), "pass")

    def test_fails_when_app_bundle_is_missing(self):
        """A failed install must not be reported as success."""
        with tempfile.TemporaryDirectory() as parent:
            self.assertEqual(self.validate(Path(parent) / "Flameshot.app"), "fail")


if __name__ == "__main__":
    unittest.main(verbosity=2)
