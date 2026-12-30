"""Shared helper for tests that run rendered shell code in real shells."""

import subprocess  # nosec B404


def run_shell(command, **options):
    """Run a fixed argv and return the finished process with its output captured as text."""
    return subprocess.run(  # nosec B603
        command, capture_output=True, encoding="utf-8", check=False, timeout=30, **options
    )
