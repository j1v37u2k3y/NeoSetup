#!/usr/bin/env python3
"""Tests for the tools that only Kali gets, and for how their data is prepared.

The installer's own tasks are run with Ansible for each system, with the modules that
would install something replaced by ones that report what they were asked to install.
"""

# pylint: disable=wrong-import-position,import-error

import gzip
import json
import os
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent / ".github" / "scripts"))
import test_binary_validation as checker  # noqa: E402

TASKS = ROOT / "roles/tools/tasks"
REGISTRY = checker.load_tool_registry(ROOT / "roles/tools/vars/tool_registry.yml")
KALI_ONLY = {
    "seclists",
    "neo4j",
    "chisel",
    "ligolo-ng",
    "rlwrap",
    "enum4linux-ng",
    "subfinder",
    "golang-go",
    "ghidra",
    "wireguard-tools",
}
SYSTEMS = {"Kali": "Debian", "Debian": "Debian", "Parrot": "Debian", "Ubuntu": "Debian", "Fedora": "RedHat"}

# A nuclei that behaves like the real one: it exits 0 whether or not the download works.
FAKE_NUCLEI = """#!/bin/sh
echo "$*" >> "$HOME/calls"
mkdir -p "$HOME/.config/nuclei" "$HOME/templates"
version=''
[ -e "$HOME/offline" ] || version='"nuclei-templates-version":"v1",'
echo "{$version\\"nuclei-templates-directory\\":\\"$HOME/templates\\"}" > "$HOME/.config/nuclei/.templates-config.json"
"""


def expected_tools(operator, platform):
    """Tools the installed-tool checker expects for an operator on a platform."""
    return checker.get_operator_tools(
        REGISTRY, operator, ROOT / "group_vars/all/operators.yml", ROOT / "operators", platform
    )


def find_task(tasks, name):
    """Return the task, at any depth, whose name ends with the given text."""
    for task in tasks:
        if task.get("name", "").endswith(name):
            return task
        found = find_task(task.get("block", []), name)
        if found:
            return found
    return None


def resolve(operator, distribution):  # pylint: disable=too-many-locals
    """Return the tool list, distribution packages and pip packages the installer picks."""
    tasks = yaml.safe_load((TASKS / "install_tools_unified.yml").read_text(encoding="utf-8"))
    apt = find_task(tasks, "Install tools via package manager")
    pip = find_task(tasks, "Install Python CLI tools via pipx (scripts -> /usr/local/bin)")
    steps = [task for task in tasks if "set_fact" in task and "failures" not in str(task["set_fact"])]
    for name, task, value in (
        ("apt", apt, apt["package"]["name"]),
        ("pip", pip, "{{ tool_registry[item].packages.pip | default(tool_registry[item].packages.pipx) }}"),
    ):
        steps.append(
            {"debug": {"msg": value}, "loop": task["loop"], "when": task["when"], "register": f"_{name}"},
        )
    picked = "{{ %s.results | rejectattr('skipped', 'defined') | map(attribute='msg') | map('trim') | list }}"
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        result = {"tools": "{{ tools_to_install | unique }}", "apt": picked % "_apt", "pip": picked % "_pip"}
        steps.append({"copy": {"dest": str(report), "content": "{{ result | to_json }}"}, "vars": {"result": result}})
        play = {
            "hosts": "localhost",
            "gather_facts": False,
            "vars": {
                "neosetup_operator": operator,
                "ansible_distribution": distribution,
                "ansible_os_family": SYSTEMS[distribution],
                "proc_version_exists": {"stat": {"exists": False}},
            },
            "vars_files": [
                str(ROOT / "roles/tools/vars/tool_registry.yml"),
                str(ROOT / "group_vars/all/operators.yml"),
                str(ROOT / f"operators/{operator}/vars.yml"),
            ],
            "tasks": steps,
        }
        playbook = Path(tmp) / "play.yml"
        playbook.write_text(yaml.safe_dump([play]), encoding="utf-8")
        run = subprocess.run(  # nosec B603 B607
            ["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook)],
            env={**os.environ, "HOME": tmp, "ANSIBLE_LOCALHOST_WARNING": "false"},
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        if run.returncode:
            raise AssertionError(run.stdout + run.stderr)
        return json.loads(report.read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("ansible-playbook"), "needs Ansible")
class TestInstallerResolution(unittest.TestCase):
    """What the installer's tasks select on each system."""

    @classmethod
    def setUpClass(cls):
        cases = [("jiveturkey", name) for name in SYSTEMS] + [("matrix", "Kali"), ("base", "Kali")]
        with ThreadPoolExecutor(4) as pool:
            cls.picked = dict(zip(cases, pool.map(lambda case: resolve(*case), cases)))

    def test_kali_gets_its_packages(self):
        """Every Kali-only tool, and nuclei, BloodHound and Impacket, come from apt."""
        kali = self.picked["jiveturkey", "Kali"]
        wanted = KALI_ONLY | {"nuclei", "bloodhound", "impacket-scripts"}
        self.assertLessEqual(wanted, set(kali["apt"]))
        self.assertNotIn("impacket", kali["pip"])

    def test_other_systems_are_unchanged(self):
        """No other system sees a Kali package, and Impacket still comes from pip there."""
        for name in set(SYSTEMS) - {"Kali"}:
            with self.subTest(system=name):
                picked = self.picked["jiveturkey", name]
                self.assertFalse(KALI_ONLY & set(picked["tools"]))
                self.assertFalse((KALI_ONLY | {"nuclei", "bloodhound", "impacket-scripts"}) & set(picked["apt"]))
                self.assertIn("impacket", picked["pip"])

    def test_kali_adds_to_the_debian_set(self):
        """Kali installs everything Debian does, apart from the pip Impacket."""
        kali, debian = self.picked["jiveturkey", "Kali"], self.picked["jiveturkey", "Debian"]
        self.assertEqual(set(kali["tools"]) - set(debian["tools"]), KALI_ONLY)
        self.assertLessEqual(set(debian["apt"]), set(kali["apt"]))
        self.assertEqual(set(debian["pip"]) - set(kali["pip"]), {"impacket"})

    def test_other_operators_on_kali_get_none(self):
        """Only jiveturkey opts into the Kali set."""
        for operator in ("matrix", "base"):
            self.assertFalse(KALI_ONLY & set(self.picked[operator, "Kali"]["tools"]))

    def test_checker_expects_what_the_installer_installs(self):
        """The installed-tool checker composes the same lists as the installer."""
        for (operator, name), picked in self.picked.items():
            platform = {"Kali": "kali", "Ubuntu": "ubuntu", "Fedora": "redhat"}.get(name, "debian")
            with self.subTest(operator=operator, system=name):
                self.assertEqual(expected_tools(operator, platform), set(picked["tools"]))


class TestChecker(unittest.TestCase):
    """The installed-tool checker verifies the Kali tools on Kali only."""

    def test_kali_tools_are_checked_on_kali_only(self):
        """Kali tools are verified there, and skipped as unavailable elsewhere."""
        for tool in KALI_ONLY | {"nuclei", "bloodhound"}:
            packages = REGISTRY["tool_registry"][tool]["packages"]
            self.assertIsNone(checker.should_skip_tool(tool, packages, checker.get_platform("kali-rolling")))
            self.assertIsNotNone(checker.should_skip_tool(tool, packages, checker.get_platform("parrot-security")))

    def test_debian_packages_still_checked_on_kali(self):
        """Tools that Kali installs under their Debian package name are not skipped."""
        self.assertIsNone(checker.should_skip_tool("sqlmap", {"debian": "sqlmap"}, "kali"))


class TestRockyou(unittest.TestCase):
    """The script that unpacks rockyou, run in a throwaway folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.archive = gzip.compress(os.urandom(200_000))
        tasks = yaml.safe_load((TASKS / "prepare_kali.yml").read_text(encoding="utf-8"))
        self.script = find_task(tasks, "Unpack rockyou, keeping the original archive")["shell"]["cmd"]

    def unpack(self, archive):
        """Run the script on an archive; return its exit code and the files left behind."""
        (self.folder / "rockyou.txt.gz").write_bytes(archive)
        code = subprocess.run(  # nosec B603
            ["/bin/sh", "-c", self.script], cwd=self.folder, capture_output=True, check=False, timeout=30
        ).returncode
        return code, {path.name for path in self.folder.iterdir()}

    def test_unpacks_and_keeps_the_archive(self):
        """The wordlist appears next to its archive, readable by every user."""
        self.assertEqual(self.unpack(self.archive), (0, {"rockyou.txt", "rockyou.txt.gz"}))
        wordlist = self.folder / "rockyou.txt"
        self.assertEqual(wordlist.read_bytes(), gzip.decompress(self.archive))
        self.assertEqual(wordlist.stat().st_mode & 0o777, 0o644)

    def test_damaged_archive_leaves_no_partial_wordlist(self):
        """A failure shows and leaves nothing that would make the next run skip the step."""
        code, files = self.unpack(self.archive[:100_000])
        self.assertNotEqual(code, 0)
        self.assertEqual(files, {"rockyou.txt.gz"})
        self.assertEqual(self.unpack(self.archive)[0], 0)


@unittest.skipUnless(shutil.which("jq"), "needs jq")
class TestNucleiTemplates(unittest.TestCase):
    """The script that fetches nuclei templates, run in a throwaway home."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "bin").mkdir()
        for name, text in (("nuclei", FAKE_NUCLEI), ("timeout", '#!/bin/sh\nshift\nexec "$@"\n')):
            (self.home / "bin" / name).write_text(text, encoding="utf-8")
            (self.home / "bin" / name).chmod(0o755)
        tasks = yaml.safe_load((TASKS / "prepare_kali.yml").read_text(encoding="utf-8"))
        self.script = find_task(tasks, "Fetch nuclei templates")["shell"]

    def fetch(self):
        """Run the script; return its exit code and how often nuclei has been called."""
        path = f"{self.home}/bin:{os.environ['PATH']}"
        env = {"HOME": str(self.home), "PATH": path}
        code = subprocess.run(  # nosec B603
            ["/bin/sh", "-c", self.script], env=env, capture_output=True, check=False, timeout=30
        ).returncode
        calls = self.home / "calls"
        return code, len(calls.read_text(encoding="utf-8").splitlines()) if calls.exists() else 0

    def test_fetches_once(self):
        """Templates are fetched when absent, then left alone."""
        self.assertEqual(self.fetch(), (0, 1))
        self.assertEqual(self.fetch(), (0, 1))

    def test_failed_download_is_reported_and_retried(self):
        """A failure shows although nuclei exits 0 and leaves a folder; the next run retries."""
        (self.home / "offline").touch()
        code, calls = self.fetch()
        self.assertNotEqual(code, 0)
        self.assertEqual(calls, 1)
        (self.home / "offline").unlink()
        self.assertEqual(self.fetch(), (0, 2))

    def test_deleted_templates_are_fetched_again(self):
        """A recorded version is not enough when the folder is gone."""
        self.fetch()
        (self.home / "templates").rmdir()
        self.assertEqual(self.fetch(), (0, 2))


if __name__ == "__main__":
    unittest.main()
