#!/usr/bin/env python3
"""The Docker step must leave ~/.docker to the user, not to root.

Only the tasks that handle ~/.docker are taken from the role and run as they are,
against a throwaway HOME. Changing owners needs root, so run this in a container.
"""

# pylint: disable=import-error

import os
import re
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "roles/docker/tasks/configure_docker.yml"
USER = 12345
CAN_RUN = sys.platform == "linux" and os.geteuid() == 0 and shutil.which("ansible-playbook")


@unittest.skipUnless(CAN_RUN, "needs Linux, root and ansible-playbook")
class TestDockerUserDir(unittest.TestCase):
    """Each test gets its own home directory, owned by USER unless it says otherwise."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        os.chown(self.home, USER, USER)
        self.docker = self.home / ".docker"

    def run_tasks(self):
        """Run the ~/.docker tasks and return how many of them changed something."""
        tasks = yaml.safe_load(TASKS.read_text(encoding="utf-8"))
        tasks = [task for task in tasks if "HOME }}/.docker" in yaml.safe_dump(task, width=1000)]
        playbook = self.tmp / "play.yml"
        playbook.write_text(yaml.safe_dump([{"hosts": "all", "tasks": tasks}]), encoding="utf-8")
        result = subprocess.run(  # nosec B603 B607
            ["ansible-playbook", "-i", "localhost,", "-c", "local", "-e", "ansible_become=false", str(playbook)],
            env={**os.environ, "HOME": str(self.home), "ANSIBLE_FORCE_COLOR": "0", "ANSIBLE_NOCOLOR": "1"},
            cwd=self.tmp,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return int(re.search(r"changed=(\d+)", result.stdout).group(1))

    def assert_owner(self, path, owner):
        """Assert the owner and group of the path itself, not of what it links to."""
        info = path.lstat()
        self.assertEqual((info.st_uid, info.st_gid), (owner, owner), path)

    def test_fresh_home(self):
        """The folder is created for the user, and a second run changes nothing."""
        self.assertEqual(self.run_tasks(), 1)
        self.assert_owner(self.docker, USER)
        self.assertEqual(self.run_tasks(), 0)

    def test_root_owned_folder_is_repaired(self):
        """Owners are repaired; modes and the targets of links are left alone."""
        system_file = self.tmp / "docker-compose"
        system_file.touch()
        (self.docker / "buildx").mkdir(parents=True)
        (self.docker / "buildx").chmod(0o700)
        config = self.docker / "config.json"
        config.write_text("{}", encoding="utf-8")
        config.chmod(0o600)
        link = self.docker / "link"
        link.symlink_to(system_file)

        self.assertGreater(self.run_tasks(), 0)
        for path in (self.docker, self.docker / "buildx", config, link):
            self.assert_owner(path, USER)
        self.assert_owner(system_file, 0)
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.docker / "buildx").stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.run_tasks(), 0)

    def test_root_home(self):
        """Root's own folder stays root's."""
        os.chown(self.home, 0, 0)
        self.run_tasks()
        self.assert_owner(self.docker, 0)
        self.assertEqual(self.run_tasks(), 0)


if __name__ == "__main__":
    unittest.main()
