#!/usr/bin/env python3
"""
Binary Validation Script for NeoSetup
Validates that all expected tools are installed and executable for each operator.
"""

import argparse
import os
import subprocess  # nosec B404
import sys
from pathlib import Path

import yaml

# Mapping of tool names to their actual binary names
# Some packages install binaries with different names
BINARY_NAME_MAP = {
    "ripgrep": "rg",
    "httpie": "http",
    "netcat": "nc",
    "mc": "mc",  # midnight-commander on macOS installs as mc
    "pre-commit": "pre-commit",
    "docker-compose": "docker-compose",
    "build-essential": "gcc",  # Check for gcc as indicator
    "python3-pip": "pip3",
    "awscli": "aws",
    "azure-cli": "az",
    "impacket": "smbserver.py",  # pipx/pip expose impacket examples by their real names
    "golang-go": "go",
    "ligolo-ng": "ligolo-proxy",
    "wireguard-tools": "wg",
}

# Platform-specific binary name overrides
PLATFORM_BINARY_MAP = {
    # Debian/Ubuntu rename these binaries to avoid package collisions.
    "debian": {"fd": "fdfind", "bat": "batcat"},
    "ubuntu": {"fd": "fdfind", "bat": "batcat"},
    # Kali's impacket-scripts package prefixes each script.
    "kali": {"fd": "fdfind", "bat": "batcat", "impacket": "impacket-smbserver"},
    # macOS and RHEL use 'fd' / 'bat' directly
}

# Tools that require special handling or should be skipped in container tests
SKIP_IN_CONTAINER = {
    # macOS-only tools
    "duti",
    "mas",
    "mackup",
    "stats",
    "rectangle",
    # WSL-only tools
    "wslu",
    "powershell",
    # GUI or special tools
    "jupyter",  # Requires display
}

# Genuinely unavailable on specific distros — skip in verify rather than fake it
# (honest coverage). Verified: cmatrix/grc are not in EPEL 9. (neofetch was retired
# upstream and replaced by fastfetch, which installs on every platform via a custom
# installer — see #156 — so it no longer needs an availability skip.)
UNAVAILABLE_ON = {
    "cmatrix": {"centos-stream-9", "rocky-9", "almalinux-9"},
    "grc": {"centos-stream-9", "rocky-9", "almalinux-9"},
}

# Custom installation tools that may not be in PATH without shell init
CUSTOM_INSTALL_TOOLS = {
    "pyenv",
    "poetry",
    "kubectl",
    "helm",
    "azure-cli",
    "act",
}

# macOS GUI apps installed outside Homebrew: verified by their .app bundle, since
# they put no binary on PATH and `brew list` does not know them.
APP_BUNDLES = {
    "flameshot": "/Applications/Flameshot.app",
}


def load_tool_registry(registry_path: Path) -> dict:
    """Load the tool registry YAML file."""
    with open(registry_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_binary_name(tool_name: str, platform: str = "") -> str:
    """Get the actual binary name for a tool, considering platform-specific overrides."""
    # Check platform-specific overrides first
    if platform in PLATFORM_BINARY_MAP:
        if tool_name in PLATFORM_BINARY_MAP[platform]:
            return PLATFORM_BINARY_MAP[platform][tool_name]
    # Fall back to general mapping
    return BINARY_NAME_MAP.get(tool_name, tool_name)


def operator_categories(op_vars: dict, platform: str) -> list:
    """Categories an operator opts into for a platform: the flat ``tool_categories``
    (all platforms) plus ``tool_categories_by_platform`` entries for ``all`` and the
    platform family (``darwin``, else ``linux`` -- wsl counts as ``linux``), and
    those for ``kali`` on Kali. Mirrors the installer's resolution."""
    categories = list(op_vars.get("tool_categories") or [])
    by_platform = op_vars.get("tool_categories_by_platform") or {}
    if by_platform:
        family = "darwin" if platform == "darwin" else "linux"
        categories += list(by_platform.get("all") or [])
        categories += list(by_platform.get(family) or [])
        if platform == "kali":
            categories += list(by_platform.get("kali") or [])
    return categories


def get_operator_tools(  # pylint: disable=too-many-locals
    registry: dict,
    operator: str,
    group_vars_path: Path | None = None,
    operators_dir: Path | None = None,
    platform: str = "",
) -> set:
    """Compose an operator's expected tools exactly like install_tools_unified.yml:
    the union of tool_sets categories opted into across the inheritance spine
    (via group_vars/all/operators.yml:operator_tool_categories) plus leaf-only
    opt-ins (via the operator's vars.yml:tool_categories /
    tool_categories_by_platform) plus tools_config.additional_tools.

    Reads inheritance and the spine category-map from group_vars so it stays
    correct as operators are added. Platform-family resolution mirrors the
    installer: ``darwin`` for macOS; ``linux`` otherwise (``wsl`` counts as
    linux)."""
    tool_sets = registry.get("tool_sets", {})

    inheritance: dict = {}
    operator_tool_categories: dict = {}
    if group_vars_path and group_vars_path.exists():
        with open(group_vars_path, encoding="utf-8") as f:
            gv = yaml.safe_load(f) or {}
        inheritance = gv.get("operator_inheritance", {}) or {}
        operator_tool_categories = gv.get("operator_tool_categories", {}) or {}

    categories: list = []
    for op in (inheritance.get(operator, []) or []) + [operator]:
        categories += list(operator_tool_categories.get(op, []) or [])

    tools: set = set()
    if operators_dir:
        op_vars_path = operators_dir / operator / "vars.yml"
        if op_vars_path.exists():
            with open(op_vars_path, encoding="utf-8") as f:
                ov = yaml.safe_load(f) or {}
            categories += operator_categories(ov, platform)
            tools |= set((ov.get("tools_config") or {}).get("additional_tools") or [])

    for category in categories:
        tools |= set(tool_sets.get(category, []))

    return tools


def get_platform(os_name: str) -> str:
    """Map OS name to registry platform."""
    platform_map = {
        "ubuntu-22.04": "ubuntu",
        "ubuntu-24.04": "ubuntu",
        "debian-12": "debian",
        "kali-rolling": "kali",
        "parrot-security": "debian",
        "centos-stream-9": "redhat",
        "rocky-9": "redhat",
        "almalinux-9": "redhat",
        "fedora-40": "redhat",
    }
    return platform_map.get(os_name, os_name)


def check_binary(binary_name: str) -> tuple[bool, str]:
    """Check if a binary is available in PATH."""
    try:
        env = {**os.environ, "PATH": os.environ.get("PATH", "") + ":/usr/games:/usr/local/games"}
        result = subprocess.run(  # nosec B607 B602 - command -v requires shell
            f"command -v {binary_name}",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=env,
        )
        if result.returncode == 0:
            path = result.stdout.strip()
            return True, path
        return False, ""
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, str(e)


def check_cask(cask_name: str) -> tuple[bool, str]:
    """Check if a Homebrew cask (GUI app) is installed.

    GUI casks install an .app bundle rather than a binary on PATH, so
    `command -v` can never find them — query Homebrew directly instead."""
    try:
        result = subprocess.run(  # nosec B607 B602 - fixed `brew list --cask` subcommand
            f"brew list --cask {cask_name}",
            shell=True,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode == 0:
            return True, f"cask:{cask_name}"
        return False, ""
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, str(e)


def should_skip_tool(tool: str, packages: dict, platform: str, has_custom: bool = False) -> str | None:
    """Check if a tool should be skipped. Returns skip reason or None."""
    if tool in SKIP_IN_CONTAINER:
        return "platform-specific"
    # Tools with a custom installer (e.g. github_binary_installer, pyenv, gh)
    # install on every platform (usually to /usr/local/bin) — verify them, don't
    # skip just because they carry no distro-package name.
    if has_custom or tool in CUSTOM_INSTALL_TOOLS:
        return None
    if not packages:
        return f"no package for {platform}"
    has_platform_pkg = platform in packages or "pip" in packages
    # Kali installs a tool's Debian package when the registry names no Kali one.
    has_platform_pkg = has_platform_pkg or (platform == "kali" and "debian" in packages)
    if not has_platform_pkg:
        return f"not available on {platform}"
    return None


def validate_single_tool(tool: str, platform: str, tool_registry: dict, verbose: bool) -> str:
    """Validate a single tool. Returns 'pass', 'fail', 'skip', or 'custom'."""
    tool_info = tool_registry.get(tool, {})
    packages = tool_info.get("packages", {})

    skip_reason = should_skip_tool(tool, packages, platform, has_custom="custom_install" in tool_info)
    if skip_reason:
        if verbose:
            print(f"⏭️  {tool}: Skipped ({skip_reason})")
        return "skip"

    # macOS GUI casks install an .app bundle, not a PATH binary — `command -v`
    # can never see them (it would false-fail an installed app, and false-fail a
    # cask that legitimately needs a manual/interactive install). Verify via brew
    # instead, and treat a missing cask as a soft warning like a custom install.
    if platform == "darwin" and tool_info.get("install_method") == "cask":
        cask = packages.get("darwin", tool)
        found, where = check_cask(cask)
        if found:
            print(f"✅ {tool} (cask {cask}): {where}" if verbose else f"✅ {tool}")
            return "pass"
        if verbose:
            print(f"⚠️  {tool} (cask {cask}): not installed (GUI cask — may need manual install)")
        return "custom"

    if platform == "darwin" and tool in APP_BUNDLES:
        binary = path = APP_BUNDLES[tool]
        found = Path(path).is_dir()
    else:
        binary = get_binary_name(tool, platform)
        found, path = check_binary(binary)

    if found:
        print(f"✅ {tool} ({binary}): {path}" if verbose else f"✅ {tool}")
        return "pass"

    if tool in CUSTOM_INSTALL_TOOLS:
        if verbose:
            print(f"⚠️  {tool} ({binary}): Not in PATH (custom install)")
        return "custom"

    print(f"❌ {tool} ({binary}): NOT FOUND")
    return "fail"


def validate_operator_tools(
    registry: dict,
    operator: str,
    os_name: str,
    verbose: bool = False,
    source_paths: tuple[Path | None, Path | None] = (None, None),
) -> tuple[int, int, list]:
    """Validate all tools for an operator are installed."""
    group_vars_path, operators_dir = source_paths
    tool_registry = registry.get("tool_registry", {})
    platform = get_platform(os_name)
    tools = get_operator_tools(registry, operator, group_vars_path, operators_dir, platform)

    print(f"\n{'=' * 60}")
    print(f"Validating {operator} operator ({len(tools)} tools)")
    print(f"{'=' * 60}\n")

    passed, failed, failures = 0, 0, []
    for tool in sorted(tools):
        if os_name in UNAVAILABLE_ON.get(tool, set()):
            if verbose:
                print(f"skip {tool}: not packaged on {os_name}")
            continue
        result = validate_single_tool(tool, platform, tool_registry, verbose)
        if result == "pass":
            passed += 1
        elif result == "fail":
            failed += 1
            failures.append(tool)

    return passed, failed, failures


def main():
    """Main function to validate operator tool installations."""
    parser = argparse.ArgumentParser(description="Validate NeoSetup operator tool installations")
    parser.add_argument(
        "--operator",
        required=True,
        choices=["base", "matrix", "jiveturkey", "macos", "windows_wsl", "python_dev", "nodejs_dev", "go_dev"],
        help="Operator to validate",
    )
    parser.add_argument(
        "--os",
        required=True,
        help="OS name (e.g., ubuntu-22.04, debian-12)",
    )
    parser.add_argument(
        "--registry",
        default=None,
        help="Path to tool_registry.yml",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose output",
    )

    args = parser.parse_args()

    # Find registry file
    if args.registry:
        registry_path = Path(args.registry)
    else:
        # Try common locations
        possible_paths = [
            Path("neosetup/roles/tools/vars/tool_registry.yml"),
            Path("/neosetup/neosetup/roles/tools/vars/tool_registry.yml"),
            Path(__file__).parent.parent.parent / "neosetup/roles/tools/vars/tool_registry.yml",
        ]
        registry_path = None
        for p in possible_paths:
            if p.exists():
                registry_path = p
                break

        if not registry_path:
            print("❌ Could not find tool_registry.yml")
            sys.exit(1)

    print(f"📋 Loading registry from {registry_path}")
    registry = load_tool_registry(registry_path)

    # Derive group_vars + operators dir from the registry location
    # (.../neosetup/roles/tools/vars/tool_registry.yml -> neosetup root is parents[3]).
    neosetup_root = registry_path.resolve().parents[3]
    group_vars_path = neosetup_root / "group_vars" / "all" / "operators.yml"
    operators_dir = neosetup_root / "operators"

    passed, failed, failures = validate_operator_tools(
        registry, args.operator, args.os, args.verbose, (group_vars_path, operators_dir)
    )

    # Summary
    print(f"\n{'=' * 60}")
    print("VALIDATION SUMMARY")
    print(f"{'=' * 60}")
    print(f"Operator: {args.operator}")
    print(f"OS: {args.os}")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")

    if failures:
        print(f"\nMissing tools: {', '.join(failures)}")
        sys.exit(1)

    print("\n✅ All expected tools validated successfully!")
    sys.exit(0)


if __name__ == "__main__":
    main()
