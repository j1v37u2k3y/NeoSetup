#!/usr/bin/env python3
"""Tests for the installed-tool checker's handling of macOS app bundles (Flameshot)."""

# pylint: disable=wrong-import-position,import-error

import json
import os
import plistlib
import shutil
import subprocess  # nosec B404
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


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("ansible-playbook"), "needs macOS and ansible-playbook")
class TestFlameshotUpgradeDecision(unittest.TestCase):
    """Dry-run the real installer tasks against an app that is already installed."""

    def dry_run(self, installed_version):
        """Return the dry-run output for an existing bundle reporting installed_version."""
        with tempfile.TemporaryDirectory() as tmp:
            contents = Path(tmp) / "Flameshot.app" / "Contents"
            contents.mkdir(parents=True)
            with open(contents / "Info.plist", "wb") as plist:
                plistlib.dump({"CFBundleShortVersionString": installed_version}, plist)
            installer = NEOSETUP_ROOT / "roles/tools/tasks/custom_installs/flameshot_installer.yml"
            play = {
                "hosts": "localhost",
                "connection": "local",
                "gather_facts": False,
                "vars": {
                    "ansible_os_family": "Darwin",
                    "ansible_architecture": "x86_64",
                    "tool_registry": {"flameshot": {}},
                },
                "tasks": [{"include_tasks": str(installer)}],
            }
            playbook = Path(tmp) / "play.yml"
            playbook.write_text(json.dumps([play]), encoding="utf-8")
            result = subprocess.run(  # nosec B603 B607 - fixed argv, no shell
                ["ansible-playbook", "--check", "-e", f"flameshot_app_dir={tmp}", str(playbook)],
                cwd=tmp,
                env={**os.environ, "ANSIBLE_STDOUT_CALLBACK": "default"},
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_app_with_empty_version_is_upgraded(self):
        """The official 12.1.0 bundle ships an empty CFBundleShortVersionString."""
        self.assertIn("Would install Flameshot", self.dry_run(""))

    def test_older_app_is_upgraded(self):
        """A readable older version is replaced."""
        self.assertIn("Would install Flameshot", self.dry_run("12.1.0"))

    def test_newer_app_is_kept(self):
        """A newer copy is never downgraded."""
        self.assertNotIn("Would install Flameshot", self.dry_run("99.0.0"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
