<div align="center">

<img src="logo.png" alt="Mana-Agent logo" width="240" />

# Mana-Agent

### Your code. Your models. Your AI execution workspace.

**An open-source, multi-model AI coding agent that builds, debugs, and verifies software — in your terminal or on your desktop.**

One goal. Multiple agents. Real tools. Verified results.

[![Latest release](https://img.shields.io/github/v/release/manaplatform/mana-agent?style=flat-square&color=334155&label=release)](https://github.com/manaplatform/mana-agent/releases/latest)
[![PyPI](https://img.shields.io/pypi/v/mana-agent?style=flat-square&logo=pypi&logoColor=white&color=334155)](https://pypi.org/project/mana-agent/)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.14-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/github/license/manaplatform/mana-agent?style=flat-square&color=334155)](LICENSE)

[![Stars](https://img.shields.io/github/stars/manaplatform/mana-agent?style=social)](https://github.com/manaplatform/mana-agent/stargazers)
[![Forks](https://img.shields.io/github/forks/manaplatform/mana-agent?style=social)](https://github.com/manaplatform/mana-agent/forks)

[**Download Desktop / TUI**](https://github.com/manaplatform/mana-agent/releases) · [**Quick Start**](#quick-start) · [**Documentation**](docs/) · [**Report a Bug**](https://github.com/manaplatform/mana-agent/issues)

</div>

<details>
<summary>🌐 Read this README in another language</summary>

<p align="center">
<a href="README.md" lang="en">English</a> · <a href="README.ar.md" lang="ar" dir="rtl">العربية</a> · <a href="README.bn.md" lang="bn">বাংলা</a> · <a href="README.br.md" lang="br">Brezhoneg</a> · <a href="README.bs.md" lang="bs">Bosanski</a> · <a href="README.da.md" lang="da">Dansk</a> · <a href="README.de.md" lang="de">Deutsch</a> · <a href="README.es.md" lang="es">Español</a> · <a href="README.fa.md" lang="fa" dir="rtl">فارسی</a> · <a href="README.fr.md" lang="fr">Français</a> · <a href="README.gr.md" lang="el">Ελληνικά</a> · <a href="README.it.md" lang="it">Italiano</a> · <a href="README.ja.md" lang="ja">日本語</a> · <a href="README.ko.md" lang="ko">한국어</a> · <a href="README.no.md" lang="no">Norsk</a> · <a href="README.pl.md" lang="pl">Polski</a> · <a href="README.ru.md" lang="ru">Русский</a> · <a href="README.th.md" lang="th">ไทย</a> · <a href="README.tr.md" lang="tr">Türkçe</a> · <a href="README.uk.md" lang="uk">Українська</a> · <a href="README.vi.md" lang="vi">Tiếng Việt</a> · <a href="README.zh.md" lang="zh-Hans">简体中文</a> · <a href="README.zht.md" lang="zh-Hant">繁體中文</a>
</p>

</details>

---

## Why Mana-Agent?

AI should do more than suggest the next line of code. It should help you understand a codebase, implement a change, run the right tools, and check whether the result actually works.

Mana-Agent is a Python-based, open-source agent orchestration platform designed to carry work from intention to execution, with observable activity and explicit verification.

| | What makes Mana-Agent different |
| :--- | :--- |
| 🧠 **Adaptive coding** | Investigate when needed, implement changes, verify results, and recover from failures without treating investigation as a mandatory first stage. |
| 🔀 **Multi-model inference** | Configure your own model providers and preferences using native OpenAI Responses, Chat Completions, and Anthropic Messages adapters. |
| 🤝 **Agent coordination** | MainAgent and CodingAgent coordinate repository tasks through a deterministic ToolRunner. |
| 🗂️ **Persistent repository knowledge** | Reuse validated findings through the Repository Evidence Board and track work through the TaskBoard. |
| 🛠️ **Real tool execution** | Work with repository tools, shell commands, Git, browser automation, APIs, and supported integrations. |
| 🔍 **Observable verification** | Inspect execution activity, redacted commands, output, diffs, provenance, and recorded verification results. |
| 🎛️ **Human control** | Steer active execution, review plans, and choose how tool approvals are handled. |
| 💻 **Multiple interfaces** | Use the Desktop application, portable TUI, or Python Core package. |

> Mana-Agent records verification separately from backend completion. A finished tool call alone does not establish that a task succeeded.

**Explore:** [Quick Start](#quick-start) · [Try It](#try-it) · [Coding Modes](#coding-modes) · [Architecture](#architecture) · [Safety & Controls](#safety--controls) · [Contributing](#contributing)

## Quick Start

Choose the interface that fits your workflow.

| 🖥️ Desktop | ⌨️ Terminal (TUI) | 🐍 Python Core |
| :--- | :--- | :--- |
| Graphical execution workspace | Portable terminal experience | Python API and CLI |
| Bundled Python | Bundled Python | Python 3.10–3.15.2 |
| [Download installer](https://github.com/manaplatform/mana-agent/releases) | [Download archive](https://github.com/manaplatform/mana-agent/releases) | [Install from PyPI](https://pypi.org/project/mana-agent/) |

### Install, configure, run

```bash
pip install mana-agent
mana-agent --configure
mana-agent
```

Configure your preferred provider, credentials, model preferences, and supported capabilities when prompted. Run `mana-agent` from the directory of the project you want to work on.

In Desktop, use **Settings → Integrations** to manage MCP servers, API tokens,
and GitHub authentication. [Desktop integrations guide](docs/electron-desktop.md#integrations)

<details>
<summary><b>Install Core from GitHub with pipx</b></summary>

```bash
pipx install git+https://github.com/manaplatform/mana-agent.git
mana-agent --configure
```

</details>

<details>
<summary><b>Install from source for development</b></summary>

```bash
git clone https://github.com/manaplatform/mana-agent.git
cd mana-agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
mana-agent --configure
```

The activation command above is for macOS/Linux shells. Consult the installation guide for other environments.

</details>

<details>
<summary><b>Download Desktop or the portable TUI</b></summary>

1. Open [GitHub Releases](https://github.com/manaplatform/mana-agent/releases).
2. Choose a completed release and find its **Verified downloads** table.
3. Download the installer or archive matching your operating system and architecture.
4. Install Desktop, or extract the TUI archive and run its `mana-agent` launcher.

See [installation and download verification](docs/02-installation.md), [Desktop development](docs/electron-desktop.md), and the [release runbook](docs/14-release.md).

</details>

## Try It

Start with a real task rather than learning a new set of commands.

<details open>
<summary><b>🐛 Debug a real bug</b></summary>

```text
The login endpoint returns an unexpected error.
Find the root cause, implement a minimal fix, and run the relevant tests.
Report what changed and any remaining issues.
```

Mana-Agent can investigate relevant evidence, apply a fix, and check the result. For unresolved coding bugs, the Main Model can select bounded, version-aware web or GitHub research after local investigation and feed sourced findings back into the same task.

[How coding research works](docs/regressions/coding-bug-research.md)

</details>

<details>
<summary><b>🚀 Build a feature</b></summary>

```text
Add a user settings page to this application.
Follow the existing architecture and UI conventions.
Implement the feature and run the relevant tests.
```

</details>

<details>
<summary><b>🔎 Understand an unfamiliar repository</b></summary>

```text
Explain how authentication works in this repository.
Identify the main components, dependencies, and potential risks.
Reference the relevant files.
```

</details>

<details>
<summary><b>📋 Review a plan before making changes</b></summary>

```text
/plan
```

Then describe your intended change. Review the plan and approve its exact revision before implementation.

</details>

<details>
<summary><b>⚡ Research and automate a workflow</b></summary>

```text
Read this API documentation and identify the correct endpoint.
Validate the request and explain how to automate this workflow.
```

Supported integrations include browser, Git, SSH, email, Telegram, external services, and Teach Mode for repeatable actions. Availability depends on configuration and granted permissions.

</details>

## Coding Modes

Mana-Agent supports different approaches to repository work. These are not a mandatory linear sequence.

| Mode | Designed for | Behavior |
| :--- | :--- | :--- |
| **AUTO** | Features and implementation | Adapt to the task, gather evidence where needed, implement, and verify. |
| **DEBUG** | Bugs and regressions | Investigate the failure, narrow the cause, apply a targeted fix, and verify. |
| **PLAN** | Changes requiring prior review | Use `/plan` to prepare and review the exact revision before approving execution. |

Native Internal Coding offers scoped text and structural navigation, exact
patches, retained verification diagnostics, and concurrent independent
operations in the same supervised assignment. Python navigation uses the
standard library. Other supported grammars and isolated language servers
are optional.

[Coding modes](docs/plan-and-act-modes.md) · [Adaptive runtime](docs/adaptive-coding-runtime.md) · [Repository intelligence](docs/repository-intelligence.md)

## Architecture

```mermaid
flowchart TD
    U[User goal] --> M[MainAgent]
    M --> C[CodingAgent]
    C --> T[Deterministic ToolRunner]
    T --> R[Repository and supported tools]
    R --> T
    T --> C
    C --> M
    M <--> B[TaskBoard]
    C <--> E[Repository Evidence Board]
    M --> V[Verification and result]
    V -->|Further work needed| M
    V -->|Report outcome| U
```

<sub>Conceptual overview of native repository execution; external Codex retains its own tool loop.</sub>

<details>
<summary><b>Repository knowledge and execution</b></summary>

Repository execution uses MainAgent → CodingAgent → deterministic ToolRunner. Investigation and understanding are TaskBoard tasks that use the selected coding engine, not a required standalone preliminary stage. The persistent Repository Evidence Board shares validated repository knowledge for reuse.

Execution activity exposes commands, working directories, live output, observed diffs, and retained operation details. External Codex keeps its own tool loop with explicit backend provenance. Both coding engines use the existing Coding Activity stream.

- [Repository Evidence Board](docs/regressions/repository-evidence-orchestration.md)
- [Execution and verification contract](docs/regressions/hierarchical-tool-execution.md)

</details>

<details>
<summary><b>Model providers and native inference</b></summary>

Mana uses native adapters for OpenAI Responses, Chat Completions, and Anthropic Messages. Model capabilities come from scoped evidence and explicit user overrides. Repository search needs no vector index or embedding credential.

Use `mana-agent --configure` to set up credentials, models, and supported capabilities. OpenAI-compatible providers such as xAI (Grok) are supported through configuration.

- [Native LLM engine and user-owned acceptance](docs/native-llm-engine.md)
- [Provider configuration](docs/05-configuration.md)
- [xAI (Grok) setup](docs/05-configuration.md#xai-grok)

</details>

## Live Activity & Steering

Stay involved while your agent works. Textual chat, Rich terminal chat, and Desktop expose observable operations, agent explanations when provided, and supported public provider summaries.

- Expand operations to inspect available redacted commands, output, diffs, and provenance.
- Steer an active TUI or Desktop execution by submitting text; pending delivery and acknowledgement are tracked.
- Desktop groups general and coding activity; concurrent agents retain task, attempt, and operation identities.

<details>
<summary><b>Commands and keyboard shortcuts</b></summary>

| Command / shortcut | Action |
| :--- | :--- |
| `/activity` | View recent recorded activity |
| `/activity minimal` | Reduce activity detail |
| `/activity normal` | Restore default activity detail |
| `/activity verbose` | Show additional activity detail |
| `/plan` | Review a proposed repository change |
| `Ctrl+End` | Jump to latest output (Textual) |
| `Ctrl+O` | Attach a file (Textual) |
| `Ctrl+G` | Focus execution approval choices (Textual) |
| `Esc` | Request interruption of active execution (Textual) |
| `/` then `Tab` | Discover and insert a selected slash command (Textual) |

Activity visibility persists through `MANA_ACTIVITY_VISIBILITY` using the existing configuration. Textual shows one inline execution stream per turn and supports Copy mode for Markdown replies. Desktop steering is text-only and requires the same runtime to own the live session. Plan Mode uses the existing clarification and revision review workflow.

Public activity excludes private reasoning, credentials, prompts, and raw invocation arguments.

</details>

[Activity architecture, limitations, and verification](docs/regressions/agent-activity-visibility.md)

## Safety & Controls

Choose the approval policy that matches your environment.

| Approval mode | Behavior |
| :--- | :--- |
| `default` | Interactive approval for mutating or consequential operations. |
| `auto_approve_safe` | Auto-approve explicitly classified safe operations; prompt for destructive actions. |
| `full_access` | Auto-approve all supported operations without interactive confirmation, within operating-system and security boundaries. |

<details>
<summary><b>Advanced: Full Access Mode</b></summary>

> **Warning:** Full Access bypasses interactive confirmation for supported operations. Use only in a trusted, suitably isolated environment. Prefer the default approval policy for unfamiliar repositories.

```bash
mana-agent --full-access
# Alternatively:
mana-agent --approval-mode full_access
```

Or set the environment variable:

```bash
export MANA_AGENT_APPROVAL_MODE=full_access
```

Or configure `~/.mana/config.toml`:

```toml
[execution]
approval_mode = "full_access"
```

</details>

## Documentation

| Guide | Description |
| :--- | :--- |
| [Installation](docs/02-installation.md) | Setup and verified downloads |
| [Configuration](docs/05-configuration.md) | Providers, models, and preferences |
| [Desktop](docs/electron-desktop.md) | Graphical application development |
| [Coding modes](docs/plan-and-act-modes.md) | AUTO, DEBUG, and PLAN workflows |
| [Native LLM engine](docs/native-llm-engine.md) | Inference and model capabilities |
| [Repository evidence](docs/regressions/repository-evidence-orchestration.md) | Persistent repository knowledge |
| [Release runbook](docs/14-release.md) | Distribution and release process |

[Browse all documentation →](docs/)

## Contributing

Mana-Agent is open source under the MIT license. Help improve the project by trying it on a real repository, reporting reproducible failures, suggesting improvements, or submitting a pull request.

When reporting a bug, include the Mana-Agent version, interface, model provider, expected behavior, actual behavior, and relevant redacted logs. Never include API keys or credentials.

[![Report an issue](https://img.shields.io/badge/Report_an_issue-GitHub-334155?style=for-the-badge&logo=github)](https://github.com/manaplatform/mana-agent/issues/new)
[![Pull requests](https://img.shields.io/badge/Pull_requests-Welcome-334155?style=for-the-badge&logo=github)](https://github.com/manaplatform/mana-agent/pulls)

## License

Distributed under the [MIT License](LICENSE).

---

<div align="center">

### Think beyond prompts. Build beyond boundaries.

If Mana-Agent helps you build something, consider giving it a star. ⭐

[![Star Mana-Agent](https://img.shields.io/badge/Star-Mana--Agent-334155?style=for-the-badge&logo=github&logoColor=white)](https://github.com/manaplatform/mana-agent)

[Get Started](#quick-start) · [Releases](https://github.com/manaplatform/mana-agent/releases) · [Documentation](docs/) · [Issues](https://github.com/manaplatform/mana-agent/issues)

<sub>From intention to execution. From execution to evidence.</sub>

</div>
