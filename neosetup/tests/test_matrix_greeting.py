#!/usr/bin/env python3
"""Tests for the Memory line of the rendered terminal greeting."""

# pylint: disable=import-error

import re
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parent.parent / "roles/shell/templates"
SHELLS = {"bash": ["--norc", "-i"], "zsh": ["-f", "-i"]}
REAL_COMMANDS = ("awk", "cat", "cut", "sed", "tr", "uname", "uptime", "xargs")

FREE = """cat <<'EOF'
               total        used        free      shared  buff/cache   available
Mem:            15Gi       3.2Gi       8.1Gi       120Mi       4.4Gi        12Gi
Swap:          2.0Gi          0B       2.0Gi
EOF"""
SYSCTL = '[ "$*" = "-n hw.memsize" ] && echo 17179869184'
VM_STAT = """cat <<'EOF'
Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               10000.
Pages active:                            300000.
Pages wired down:                        131072.
Pages purgeable:                          65536.
Anonymous pages:                         327680.
Pages stored in compressor:              500000.
Pages occupied by compressor:             65536.
EOF"""


class TestMemoryLine(unittest.TestCase):
    """The greeting is run for real, with only the memory tools faked."""

    def check(self, expected, **fakes):
        """Assert the Memory value printed by each available shell."""
        env = Environment(loader=FileSystemLoader(TEMPLATES), trim_blocks=True)  # nosec B701
        rendered = env.get_template("matrix_greeting.sh.j2").render(
            neosetup_operator="jiveturkey", ansible_user_id="neo"
        )
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "greeting.sh"
            script.write_text(rendered, encoding="utf-8")
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            for name in REAL_COMMANDS:
                if shutil.which(name):
                    (bin_dir / name).symlink_to(shutil.which(name))
            for name, body in fakes.items():
                (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                (bin_dir / name).chmod(0o755)
            for shell, flags in SHELLS.items():
                if not shutil.which(shell):
                    continue
                with self.subTest(interpreter=shell):
                    result = subprocess.run(  # nosec B603
                        [shutil.which(shell), *flags, "-c", f". '{script}'"],
                        env={"PATH": str(bin_dir), "HOME": tmp, "TERM": "dumb", "MATRIX_ANIMATE": "false"},
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        check=False,
                        timeout=30,
                    )
                    self.assertEqual(re.findall(r"Memory: (.*)", result.stdout), [expected], result.stderr)

    def test_linux_prints_free_output_unchanged(self):
        """Linux keeps the used/total columns of free, even if vm_stat exists."""
        self.check("3.2Gi/15Gi", free=FREE, sysctl=SYSCTL, vm_stat=VM_STAT)

    def test_macos_uses_reported_page_size(self):
        """(327680 - 65536 + 131072 + 65536) pages of 16384 bytes is 7 GiB."""
        self.check("7.0Gi/16Gi", sysctl=SYSCTL, vm_stat=VM_STAT)

    def test_no_memory_tool_prints_na(self):
        """The value is never blank."""
        self.check("N/A")

    def test_partial_macos_data_prints_na(self):
        """One macOS source without the other is not enough for used/total."""
        self.check("N/A", sysctl=SYSCTL)
        self.check("N/A", vm_stat=VM_STAT)


if __name__ == "__main__":
    unittest.main()
