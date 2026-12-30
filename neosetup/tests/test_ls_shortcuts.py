#!/usr/bin/env python3
"""Tests for the eza-backed ls shortcuts, run in real shells with a fake eza."""

# pylint: disable=import-error

import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
SHELLS = {"bash": ["--norc", "-O", "expand_aliases", "-c"], "zsh": ["-f", "-c"]}

# Like eza, read a word following a bare --icons as its value. Print the arguments one per line.
FAKE_EZA = r"""#!/bin/sh
previous=''
for arg; do
  if [ "$previous" = --icons ]; then
    case "$arg" in
      -* | always | auto | never) ;;
      *) echo "error: invalid value '$arg' for '--icons [<WHEN>]'" >&2; exit 2 ;;
    esac
  fi
  previous=$arg
done
printf '%s\n' "$@"
"""

GROUPED = ["--color=always", "--group-directories-first", "--icons=auto"]
SHORTCUTS = {
    "ls": GROUPED,
    "ll": ["-l", *GROUPED],
    "la": ["-la", *GROUPED],
    "l": [*GROUPED, "-lah"],
    "lsa": [*GROUPED, "-lah"],
    "tree": ["--tree", "--icons=auto"],
    "lt": ["-T", *GROUPED],
    "l.": ["-d", "--color=always", "--icons=auto"],
}
ARGUMENTS = [[], ["folder"], ["my folder"], ["file.txt"], ["folder", "my folder"], ["-a"], ["-a", "folder"]]


def render_aliases(os_family):
    """Render the shared alias template for one OS family, with the role's default aliases."""
    defaults = yaml.safe_load((ROOT / "roles/shell/defaults/main.yml").read_text(encoding="utf-8"))
    env = Environment(loader=FileSystemLoader(ROOT / "roles/shell/templates"), trim_blocks=True)  # nosec B701
    return env.get_template("shared/aliases.j2").render(
        ansible_os_family=os_family,
        neosetup_operator="base",
        operators={"base": {"theme": "base"}},
        shell_aliases=defaults["shell_aliases"],
    )


class TestLsShortcuts(unittest.TestCase):
    """Every shortcut must hand its arguments to eza as files and options."""

    def test_arguments_reach_eza(self):
        """No argument, folders, a file and options all get through unchanged."""
        for os_family in ("Darwin", "Debian"):
            for shell, flags in SHELLS.items():
                if not shutil.which(shell):
                    continue
                with tempfile.TemporaryDirectory() as tmp:
                    home = Path(tmp)
                    (home / "aliases.sh").write_text(render_aliases(os_family), encoding="utf-8")
                    (home / "bin").mkdir()
                    (home / "bin/eza").write_text(FAKE_EZA, encoding="utf-8")
                    (home / "bin/eza").chmod(0o755)
                    (home / "work").mkdir()
                    (home / "work/.hidden").touch()
                    # eval parses the shortcut after the aliases load, so they expand as they do when typed
                    script = '. "$HOME/aliases.sh"\neval "$0 \\"\\$@\\""'
                    for name, options in SHORTCUTS.items():
                        for arguments in ARGUMENTS:
                            with self.subTest(os=os_family, interpreter=shell, shortcut=name, arguments=arguments):
                                result = subprocess.run(  # nosec B603
                                    [shutil.which(shell), *flags, script, name, *arguments],
                                    cwd=home / "work",
                                    env={"PATH": str(home / "bin"), "HOME": tmp, "TERM": "dumb"},
                                    capture_output=True,
                                    text=True,
                                    encoding="utf-8",
                                    check=False,
                                    timeout=30,
                                )
                                self.assertEqual(result.returncode, 0, result.stderr)
                                received = result.stdout.splitlines()
                                if name == "l.":
                                    self.assertIn(".hidden", received)
                                    # bash also expands .* to . and ..
                                    received = [arg for arg in received if arg not in (".", "..", ".hidden")]
                                self.assertEqual(received, options + arguments)


if __name__ == "__main__":
    unittest.main()
