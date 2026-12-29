# 🐇 NeoSetup - Follow the White Rabbit

> *"This is your last chance. After this, there is no turning back."*

![Matrix](https://img.shields.io/badge/Matrix-Themed-00ff00?style=for-the-badge&logo=matrix&logoColor=white)
![Ansible](https://img.shields.io/badge/Ansible-Ready-EE0000?style=for-the-badge&logo=ansible&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Terminal](https://img.shields.io/badge/Terminal-Hacker-000000?style=for-the-badge&logo=gnu-bash&logoColor=00ff00)

[![CI/CD Pipeline](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/ci.yml/badge.svg)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/ci.yml)
[![Container Tests](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml/badge.svg)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml)

**Matrix-themed development environment automation that transforms your terminal into a cyberpunk powerhouse.**

<details>
<summary>🐳 <b>Container Test Matrix</b> (27 test combinations)</summary>
<br>

**Operators Tested**

| Operator | Description | Status |
|----------|-------------|--------|
| ![base](https://img.shields.io/badge/base-essential_tools-blue) | Minimal essentials | [![base](https://img.shields.io/github/actions/workflow/status/j1v37u2k3y/NeoSetup/container-tests.yml?label=tests)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml) |
| ![matrix](https://img.shields.io/badge/matrix-cyberpunk-00ff00) | Matrix-themed | [![matrix](https://img.shields.io/github/actions/workflow/status/j1v37u2k3y/NeoSetup/container-tests.yml?label=tests)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml) |
| ![jiveturkey](https://img.shields.io/badge/jiveturkey-power_user-red) | Full power-user | [![jiveturkey](https://img.shields.io/github/actions/workflow/status/j1v37u2k3y/NeoSetup/container-tests.yml?label=tests)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml) |

**Distributions Tested**

| Family | Distribution | Status |
|--------|--------------|--------|
| ![Debian](https://img.shields.io/badge/Debian-based-A81D33?logo=debian) | Ubuntu 22.04, Ubuntu 24.04, Debian 12 | [![debian](https://img.shields.io/github/actions/workflow/status/j1v37u2k3y/NeoSetup/container-tests.yml?label=passing)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml) |
| ![Security](https://img.shields.io/badge/Security-distros-557C94?logo=kalilinux) | Kali Rolling, Parrot Security | [![security](https://img.shields.io/github/actions/workflow/status/j1v37u2k3y/NeoSetup/container-tests.yml?label=passing)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml) |
| ![RHEL](https://img.shields.io/badge/RHEL-based-EE0000?logo=redhat) | CentOS Stream 9, Rocky 9, AlmaLinux 9, Fedora 40 | [![rhel](https://img.shields.io/github/actions/workflow/status/j1v37u2k3y/NeoSetup/container-tests.yml?label=passing)](https://github.com/j1v37u2k3y/NeoSetup/actions/workflows/container-tests.yml) |

</details>

## 🚀 Quick Start

```bash
# Clone and enter the Matrix
git clone https://github.com/j1v37u2k3y/NeoSetup.git
cd NeoSetup

# One command setup - Interactive Matrix interface
./setup
```

That's it! The setup script guides you through everything.

## 💊 Choose Your Pill

| Pill | Command | What You Get |
|------|---------|--------------|
| 🔴 **Red Pill** | `./setup install jiveturkey` | Full power-user setup with security tooling |
| 🔵 **Blue Pill** | `./setup install base` | Minimal essentials only |
| 🟢 **Matrix Pill** | `./setup install matrix` | Cyberpunk theme with style |

## 🎭 Operators

Eight operators ship with NeoSetup. `jiveturkey` extends `matrix`, which extends `base`; every other operator
extends `base` directly.

| Operator | Extends | Best for |
|----------|---------|----------|
| `base` | - | Minimal essentials and a clean config |
| `matrix` | `base` | The full Matrix theme + cyberpunk shell functions |
| `jiveturkey` | `matrix` | Power users — productivity + networking tools on top of matrix |
| `python_dev` | `base` | Python development (pyenv, poetry, pipx, linters, jupyter) |
| `nodejs_dev` | `base` | Node.js development (nvm) |
| `go_dev` | `base` | Go development (Go toolchain) |
| `macos` | `base` | macOS integration (Homebrew, window management) |
| `windows_wsl` | `base` | Windows WSL2 integration |

The `./setup` shortcut accepts any registered operator (it reads `available_operators` from
`group_vars/all/operators.yml`); `make` works too:

```bash
cd neosetup
make install OPERATOR=python_dev
```

## ✨ What's Included

- **🎯 Matrix-themed terminal** with Oh My Zsh + Powerlevel10k
- **🛠️ Modern CLI tools** (eza, bat, ripgrep, btop, fzf)
- **🖥️ Customized tmux** with cyberpunk aesthetics, or
  [Oh My Tmux](docs/guides/configuration.md#tmux-configuration) for `jiveturkey`
- **🐳 Docker setup** (BuildKit, Compose v2)
- **🔒 Security tools** (nmap, impacket, custom functions)

### 📸 Flameshot on macOS

The `jiveturkey` operator installs [Flameshot](https://flameshot.org) 15.0.0 on macOS 14 or later. Homebrew disabled
its `flameshot` cask, so NeoSetup downloads the official release, checks its SHA-256 and copies the app to
`/Applications`.

Apple has not notarized Flameshot, and NeoSetup does not bypass Gatekeeper. If macOS blocks the first launch:

1. Open Flameshot once and dismiss the warning.
2. Open **System Settings > Privacy & Security**.
3. Scroll to **Security** and click **Open Anyway** next to Flameshot.

Flameshot also needs permission under **Privacy & Security > Screen & System Audio Recording** to take screenshots.

## 📚 Documentation

- **[📖 Complete Documentation](./docs/README.md)** - All guides and references
- **[⚙️ Installation Guide](./docs/guides/installation.md)** - Detailed setup options
- **[🎛️ Configuration Guide](./docs/guides/configuration.md)** - Operators and customization
- **[🔧 Troubleshooting](./docs/guides/troubleshooting.md)** - Common issues and fixes
- **[❓ FAQ](./docs/guides/faq.md)** - Frequently asked questions

## 🚨 Help & Support

- **Issues**: [Report bugs or request features](https://github.com/j1v37u2k3y/NeoSetup/issues)
- **Contributing**: See [Contributing Guide](./docs/development/contributing.md)
- **Roadmap**: Check [GitHub Issues](https://github.com/j1v37u2k3y/NeoSetup/issues) for planned features

---

## The Choice

> "Unfortunately, no one can be told what the Matrix is. You have to see it for yourself."

**🔴 Take the red pill**: `./setup install jiveturkey`  
**🔵 Take the blue pill**: Close this README and forget everything  

**Choose wisely, Neo.**
