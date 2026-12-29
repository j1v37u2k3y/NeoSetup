#!/usr/bin/env python3
"""The shell step must keep the rc lines that the tools and Docker steps add.

Each step runs with Ansible against a throwaway HOME. The shell step is the real
site.yml. Installing tools is out of reach here, so for the other steps only the
tasks that write the rc file are taken from the roles and run as they are.
"""

# pylint: disable=import-error

import os
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "roles/tools/tasks"
INSTALLERS = TOOLS / "custom_installs"
WRITERS = {
    "tools": TOOLS / "configure_tools.yml",
    "wsl": TOOLS / "configure_wsl.yml",
    "docker": ROOT / "roles/docker/tasks/configure_docker.yml",
    "go": INSTALLERS / "go_installer.yml",
    "nvm": INSTALLERS / "nvm_installer.yml",
    "pyenv": INSTALLERS / "pyenv_installer.yml",
    "poetry": INSTALLERS / "poetry_installer.yml",
}
SHELLS = [shell for shell in ("zsh", "bash") if shutil.which(shell)]
FZF = "export FZF_DEFAULT_COMMAND='fd --type f --hidden --follow --exclude .git'"
BUILDKIT = "export DOCKER_BUILDKIT=1"
JIVETURKEY_LINES = ("export RIPGREP_CONFIG_PATH=", FZF, "export FZF_DEFAULT_OPTS=", BUILDKIT)

# What a newly started shell shows for each feature: an expression, and text in its value.
FEATURES = {
    "ripgrep": ("$RIPGREP_CONFIG_PATH", "{home}/.ripgreprc"),
    "fzf command": ("$FZF_DEFAULT_COMMAND", "fd --type f --hidden"),
    "fzf options": ("$FZF_DEFAULT_OPTS", "--height 40%"),
    "buildkit": ("$DOCKER_BUILDKIT", "1"),
    "pyenv": ("$PYENV_LOADED", "1"),
    "poetry": ("$POETRY_LOADED", "1"),
    "nvm": ("$NVM_LOADED", "1"),
    "go": ("$PATH", "/usr/local/go/bin:{home}/go/bin"),
    "wsl path": ("$PATH", "/mnt/c/Windows/System32:/mnt/c/Program Files/Git/cmd"),
    "wsl alias": ("$(alias clip)", "clip.exe"),
    "wsl browser": ("$BROWSER", "/mnt/c/Program Files/Google/Chrome/"),
}


def rc_tasks(tasks):
    """Yield the tasks, at any depth, that look for or write a shell rc file."""
    for task in tasks or []:
        yield from rc_tasks(task.get("block"))
        for module in ("lineinfile", "blockinfile", "stat"):
            if str((task.get(module) or {}).get("path", "")).endswith("rc"):
                yield task


class Home:
    """A throwaway home directory that NeoSetup steps run against."""

    def __init__(self, path, shell, operator):
        self.path, self.shell, self.operator = Path(path), shell, operator
        self.rc_file = self.path / f".{shell}rc"
        framework = self.path / ".oh-my-zsh/oh-my-zsh.sh"
        framework.parent.mkdir()
        framework.touch()

    def env(self):
        """Return an environment in which only this home is visible."""
        return {
            "HOME": str(self.path),
            "SHELL": shutil.which(self.shell),
            "PATH": os.environ["PATH"],
            "TERM": "dumb",
            "LC_ALL": "en_US.UTF-8" if os.uname().sysname == "Darwin" else "C.UTF-8",
            "MATRIX_EFFECT_SHOWN": "1",
            "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            # Gathering facts is most of the run time, so do it once per home.
            "ANSIBLE_GATHERING": "smart",
            "ANSIBLE_CACHE_PLUGIN": "jsonfile",
            "ANSIBLE_CACHE_PLUGIN_CONNECTION": str(self.path / "facts"),
        }

    def run(self, *steps, **extra):
        """Run the shell step, or the rc file tasks of one or more other steps."""
        variables = {
            "neosetup_operator": self.operator,
            "neosetup_preferred_shell": self.shell,
            "neosetup_install_frameworks": False,
            "neosetup_set_default_shell": False,
            "shell_theme": "none",
            "poetry_check": {"rc": 1},
            **extra,
        }
        playbook = ROOT / "playbooks/site.yml"
        if steps != ("shell",):
            sources = [yaml.safe_load(WRITERS[step].read_text(encoding="utf-8")) for step in steps]
            tasks = [task for source in sources for task in rc_tasks(source)]
            # The common role is only here for its defaults.
            roles = [{"role": "common", "when": False}]
            play = {"hosts": "all", "roles": roles, "tasks": tasks}
            playbook = self.path / "steps.yml"
            playbook.write_text(yaml.safe_dump([play]), encoding="utf-8")
        command = ["ansible-playbook", "-i", str(ROOT / "inventories/local/hosts.yml")]
        command += [str(playbook), "-e", yaml.safe_dump(variables, default_flow_style=True)]
        if steps == ("shell",):
            command += ["--tags", "shell"]
        result = subprocess.run(  # nosec B603
            command, env=self.env(), cwd=ROOT, capture_output=True, text=True, check=False
        )
        if result.returncode:
            raise AssertionError(f"{steps} failed:\n{result.stdout}\n{result.stderr}")

    def text(self):
        """Return the rc file without its 'Generated' timestamp."""
        lines = self.rc_file.read_text(encoding="utf-8").splitlines()
        return "\n".join(line for line in lines if "Generated:" not in line)

    def value(self, expression):
        """Return an expression's value in a newly started interactive shell."""
        result = subprocess.run(  # nosec B603
            [shutil.which(self.shell), "-ic", f'printf "\\n<%s>" "{expression}"'],
            env=self.env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.rpartition("\n<")[2][:-1]

    def features(self):
        """Return the features that are active in a newly started shell."""
        values = self.value("|".join(expression for expression, _ in FEATURES.values())).split("|")
        return {
            name for (name, (_, text)), value in zip(FEATURES.items(), values) if text.format(home=self.path) in value
        }


@unittest.skipUnless(shutil.which("ansible-playbook"), "needs ansible-playbook")
class TestShellRcLines(unittest.TestCase):
    """Every scenario runs for zsh and for bash."""

    def each_shell(self, scenario, operator="jiveturkey"):
        """Run scenario(home) for each shell in parallel."""

        def run(shell):
            with tempfile.TemporaryDirectory() as tmp:
                scenario(Home(tmp, shell, operator))

        with ThreadPoolExecutor() as pool:
            for shell, future in [(shell, pool.submit(run, shell)) for shell in SHELLS]:
                with self.subTest(interpreter=shell):
                    future.result()

    def assert_once(self, home, *lines):
        """Assert that each line starts exactly one line of the rc file."""
        for line in lines:
            found = [text for text in home.text().splitlines() if text.startswith(line)]
            self.assertEqual(len(found), 1, f"{line!r} in {home.rc_file.name}: {found}")

    def test_shell_alone_after_full_setup(self):
        """The reported bug, plus a repeated run of every step."""

        def scenario(home):
            local = home.path / f".{home.shell}rc.local"
            local.write_text("export EDITOR=mine\nexport LOCAL_LOADED=1\n", encoding="utf-8")
            home.run("shell")
            home.run("tools", "docker")
            full = home.text()
            for steps in (("shell",), ("tools", "docker"), ("shell",)):
                home.run(*steps)
                self.assertEqual(home.text(), full, f"{steps} changed the file")
            self.assert_once(home, *JIVETURKEY_LINES)
            self.assertEqual(home.value("$DOCKER_BUILDKIT"), "1")
            self.assertEqual(home.value("$RIPGREP_CONFIG_PATH"), f"{home.path}/.ripgreprc")
            self.assertTrue(home.value("$FZF_DEFAULT_OPTS").startswith("--height 40%"))
            self.assertEqual(home.value("$EDITOR"), "mine")
            self.assertEqual(home.value("$LOCAL_LOADED"), "1")
            self.assertIn("LOCAL_LOADED", local.read_text(encoding="utf-8"))

        self.each_shell(scenario)

    def test_tools_before_shell(self):
        """Added lines survive; the rest of the file is the template's."""

        def scenario(home):
            home.rc_file.write_text("export OLD_CONTENT=1\n", encoding="utf-8")
            home.run("tools", "docker")
            home.run("shell")
            self.assert_once(home, *JIVETURKEY_LINES)
            self.assertNotIn("OLD_CONTENT", home.text())

        self.each_shell(scenario)

    def test_nothing_is_added_for_what_is_absent(self):
        """Lines are only kept, never introduced."""

        def scenario(home):
            home.run("shell")
            for name in ("RIPGREP_CONFIG_PATH", "FZF_DEFAULT", "DOCKER_BUILDKIT"):
                self.assertNotIn(name, home.text())

        self.each_shell(scenario)

    def add_all_lines(self, home):
        """Run every step that adds lines, and check that a new shell shows them all."""
        stubs = {
            ".pyenv/bin/pyenv": "#!/bin/sh\necho PYENV_LOADED=1\n",
            ".poetry_completion": "POETRY_LOADED=1\n",
            ".nvm/nvm.sh": "NVM_LOADED=1\n",
        }
        for name, content in stubs.items():
            stub = home.path / name
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text(content, encoding="utf-8")
            stub.chmod(0o755)
        home.run("shell")
        self.assertEqual(home.features(), set())
        home.run(*WRITERS)
        self.assertEqual(home.features(), set(FEATURES))

    def test_kept_for_another_operator_or_skipped_steps(self):
        """Leaving a tool or a step out of a run does not remove its lines."""

        def scenario(home):
            self.add_all_lines(home)
            for extra in (
                {"neosetup_operator": "base"},
                {"neosetup_install_packages": False, "neosetup_install_docker": False},
            ):
                home.run("shell", **extra)
                self.assertEqual(home.features(), set(FEATURES), extra)

        self.each_shell(scenario)

    def test_dropped_when_the_feature_is_off(self):
        """A feature's own setting removes its lines, and only those."""
        cases = (
            (
                {
                    "neosetup_set_env_vars": False,
                    "wsl_config": {"enable_windows_path_integration": False},
                },
                {"ripgrep", "fzf command", "fzf options", "wsl path"},
            ),
            (
                {
                    "docker_buildkit": {"enabled": False},
                    "wsl_config": {"configure_windows_integration": False},
                },
                {"buildkit", "wsl alias", "wsl browser"},
            ),
        )

        def scenario(home):
            self.add_all_lines(home)
            full = home.rc_file.read_text(encoding="utf-8")
            for extra, dropped in cases:
                home.rc_file.write_text(full, encoding="utf-8")
                home.run("shell", **extra)
                self.assertEqual(home.features(), set(FEATURES) - dropped, extra)

        self.each_shell(scenario)

    def check_operator(self, operator, steps, *lines, **extra):
        """Assert that another operator's lines survive the shell step."""

        def scenario(home):
            home.run("shell", **extra)
            home.run(*steps, **extra)
            self.assert_once(home, *lines)
            full = home.text()
            for again in (("shell",), steps):
                home.run(*again, **extra)
                self.assertEqual(home.text(), full, f"{again} changed the file")

        self.each_shell(scenario, operator)

    def test_custom_installers(self):
        """The Go, nvm, pyenv and Poetry lines."""
        tools = ("pyenv", "poetry", "nvm", "go")
        lines = (
            "export PYENV_ROOT=",
            "command -v pyenv",
            'eval "$(pyenv init -)"',
            'export PATH="$HOME/.local/bin:$PATH"',
            "source ~/.poetry_completion",
            "# BEGIN NEOSETUP NVM",
            "export NVM_DIR=",
            "# END NEOSETUP NVM",
            "# BEGIN NEOSETUP GO",
            'export PATH="$PATH:/usr/local/go/bin',
            "# END NEOSETUP GO",
        )
        self.check_operator("matrix", tools, *lines)

    def test_windows_wsl(self):
        """The WSL2 step's lines."""
        aliases = [f"alias {name}=" for name in ("cmd", "powershell", "explorer", "clip", "notepad")]
        lines = ('export PATH="$PATH:/mnt/c/', "export BROWSER='/mnt/c/")
        # This operator lists its aliases in a form that the shell role cannot read,
        # so a real run stops early. Replace them to test what comes after.
        extra = {"shell_config": {"aliases": {}, "oh_my_zsh_theme": "robbyrussell"}}
        self.check_operator("windows_wsl", ("wsl",), *lines, *aliases, **extra)


if __name__ == "__main__":
    unittest.main()
