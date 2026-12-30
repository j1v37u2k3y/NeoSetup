#!/usr/bin/env python3
"""Tests for the jiveturkey dstop and drm aliases, run in real shells with a fake docker."""

# pylint: disable=import-error

import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
SHELLS = {"bash": ["--norc", "-i"], "zsh": ["-f", "-i"]}

# Each container is a file named after its id that holds its state.
FAKE_DOCKER = r"""#!/bin/sh
echo "$*" >> "$HOME/calls"
cd "$HOME/containers" || exit 1
command=$1
shift
case "$command" in
  ps)
    all='' wanted=''
    for arg; do
      case "$arg" in
        -aq) all=1 ;;
        status=*) wanted="$wanted ${arg#status=} " ;;
      esac
    done
    for id in *; do
      [ -f "$id" ] || continue
      read -r state < "$id"
      if [ -n "$wanted" ]; then
        case "$wanted" in *" $state "*) echo "$id" ;; esac
      elif [ -n "$all" ] || [ "$state" = running ]; then
        echo "$id"
      fi
    done
    ;;
  stop | rm)
    [ $# -gt 0 ] || { echo "docker $command requires at least 1 argument" >&2; exit 1; }
    for id; do
      read -r state < "$id" || exit 1
      if [ "$command" = stop ]; then
        echo exited > "$id"
      elif [ "$state" = running ]; then
        echo "cannot remove a running container" >&2
        exit 1
      else
        /bin/rm "$id"
      fi
    done
    ;;
esac
"""


def render_aliases():
    """Render the shared alias template with the aliases jiveturkey ships."""
    operator = yaml.safe_load((ROOT / "operators/jiveturkey/vars.yml").read_text(encoding="utf-8"))
    aliases = operator["shell_config"]["aliases"]
    env = Environment(loader=FileSystemLoader(ROOT / "roles/shell/templates"), trim_blocks=True)  # nosec B701
    return env.get_template("shared/aliases.j2").render(
        ansible_os_family="Debian",
        neosetup_operator="jiveturkey",
        operators={"jiveturkey": {"theme": "matrix"}},
        shell_aliases=[{"alias": name, "command": command} for name, command in aliases.items()],
    )


class TestDockerAliases(unittest.TestCase):
    """The aliases must look containers up when they are used."""

    def check(self, typed, before, after):
        """Load the aliases, type a line, and assert the containers left; return the docker calls."""
        calls = {}
        for shell, flags in SHELLS.items():
            if not shutil.which(shell):
                continue
            with self.subTest(interpreter=shell), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                (home / "aliases.sh").write_text(render_aliases(), encoding="utf-8")
                (home / "containers").mkdir()
                for name, state in before.items():
                    (home / "containers" / name).write_text(f"{state}\n", encoding="utf-8")
                (home / "bin").mkdir()
                (home / "bin/docker").write_text(FAKE_DOCKER, encoding="utf-8")
                (home / "bin/docker").chmod(0o755)
                (home / "bin/xargs").symlink_to(shutil.which("xargs"))
                result = subprocess.run(  # nosec B603
                    [shutil.which(shell), *flags],
                    env={"PATH": str(home / "bin"), "HOME": tmp, "TERM": "dumb"},
                    input=f". {home}/aliases.sh\n{typed}\n",
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                    timeout=30,
                )
                left = {path.name: path.read_text(encoding="utf-8").strip() for path in home.glob("containers/*")}
                self.assertEqual(left, after, result.stderr)
                self.assertNotIn("requires at least 1 argument", result.stderr)
                self.assertNotIn("cannot remove", result.stderr)
                log = home / "calls"
                calls[shell] = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return calls

    def test_starting_a_shell_runs_no_docker_command(self):
        """Defining the aliases must not look anything up."""
        state = {"web": "running", "old": "exited"}
        for shell, calls in self.check(":", state, state).items():
            with self.subTest(interpreter=shell):
                self.assertEqual(calls, [])

    def test_dstop_includes_container_started_later(self):
        """Every container running now is stopped, not those running at shell start."""
        self.check(
            'echo running > "$HOME/containers/later"\ndstop',
            {"web": "running", "old": "exited"},
            {"web": "exited", "old": "exited", "later": "exited"},
        )

    def test_drm_removes_only_stopped_containers(self):
        """Containers stopped since shell start go too; running and paused ones stay."""
        self.check(
            'echo exited > "$HOME/containers/later"\ndrm',
            {"web": "running", "held": "paused", "old": "exited", "new": "created", "bad": "dead"},
            {"web": "running", "held": "paused"},
        )

    def test_nothing_to_do(self):
        """With no matching container, stop and rm are never called."""
        for alias, state in (("dstop", {"old": "exited"}), ("drm", {"web": "running"}), ("dstop", {}), ("drm", {})):
            for shell, calls in self.check(alias, state, state).items():
                with self.subTest(interpreter=shell, alias=alias):
                    self.assertEqual([call.split()[0] for call in calls], ["ps"])


if __name__ == "__main__":
    unittest.main()
