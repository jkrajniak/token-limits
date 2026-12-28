<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.png">
    <img alt="TokenLimits" src="docs/assets/banner-light.png" width="640">
  </picture>
</p>

<p align="center">
  <strong>Know how close you are to your AI usage limits. Right from your menu bar.</strong>
</p>

<p align="center">
  <a href="https://github.com/jkrajniak/token-limits/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/jkrajniak/token-limits/ci.yml?branch=main&style=for-the-badge&label=CI" alt="CI"></a>
  <a href="https://github.com/jkrajniak/token-limits/releases"><img src="https://img.shields.io/github/v/release/jkrajniak/token-limits?style=for-the-badge&color=blue" alt="Release"></a>
  <a href="https://github.com/jkrajniak/token-limits/blob/main/LICENSE"><img src="https://img.shields.io/github/license/jkrajniak/token-limits?style=for-the-badge" alt="License"></a>
  <img src="https://img.shields.io/badge/macOS-13%2B-000000?style=for-the-badge&logo=apple&logoColor=white" alt="macOS 13+">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13">
</p>

---

TokenLimits is a lightweight macOS menu bar app that shows your AI usage limits at a glance across **Claude**, **Antigravity**, **Cursor (Grok Build)**, and **OpenAI (ChatGPT/Codex)**. It auto-detects installed tools on first launch, draws native Retina ring gauges in the menu bar, and reuses existing tool logins in strict read-only mode.

<p align="center">
  <img src="docs/assets/preview.png" alt="TokenLimits light and dark menu bar preview" width="660">
</p>

## Features

- **Native menu bar rings** — one colour-coded Retina ring gauge per enabled provider with crisp marks (`C`, `A`, `G`, `O`), optional percentage text, and automatic light/dark appearance switching
- **Used or remaining mode** — toggle between `% used` and `% left` while keeping warning (70%) and critical (90%) colours tied to quota consumed
- **Zero-config first launch** — auto-detects signed-in tools and writes a commented TOML config you can edit from the menu or by hand
- **Strict read-only credentials** — reuses existing sessions without ever refreshing, modifying, copying, or logging tokens; credentials are only ever sent over HTTPS to their owning vendor
- **Failure isolation & stale state** — background worker threads with per-provider timeouts and rate-limit backoff keep the menu responsive and preserve last known values with their age and reason if a provider fails
- **Single-file custom providers** — drop an opt-in Python file into `~/.config/token-limits/providers/` without touching display or refresh code
- **Small Python + PyObjC codebase** — no Electron, no web views, no Swift toolchain required

## Supported Providers

| Provider | Mark | Windows tracked | Read-only source | Sign in via |
|---|---|---|---|---|
| **Claude** | `C` | 5-hour, Weekly, model-specific weekly (Opus/Sonnet) | Keychain `Claude Code-credentials` (fallback: `~/.claude/.credentials.json`) | `claude` |
| **Antigravity** | `A` | 5-hour & Weekly per model group (Gemini, Claude/GPT) | `agy usage --json` | `agy login` |
| **Cursor (Grok Build)** | `G` | Included plan (Auto/API breakdown) & on-demand when limited | Keychain `cursor-access-token` (fallback: read-only `state.vscdb`) | Cursor app / CLI |
| **OpenAI** | `O` | ChatGPT/Codex 5-hour, Weekly, and code review limits | `~/.codex/auth.json` (or `$CODEX_HOME/auth.json`) | `codex login` |

<details>
<summary><strong>macOS Keychain prompts & credential safety</strong></summary>

For **Claude** and **Cursor**, TokenLimits reads existing tokens via `/usr/bin/security` in read-only mode and never refreshes or modifies them.

- The first time TokenLimits fetches Claude or Cursor usage, macOS may ask whether to allow `security` to read `Claude Code-credentials` or `cursor-access-token`.
- Clicking **Allow** authorizes that read; clicking **Always Allow** avoids future prompts.
- **Security note:** Choosing **Always Allow** for `/usr/bin/security` allows any local process running as your user that invokes `security` to read that Keychain item. If you prefer not to grant that, click **Allow** or untick that provider under **Providers**.
- If a borrowed token expires while its owning tool is idle, TokenLimits keeps the last known values marked **Stale** and shows which tool to open to sign in again.

See [SECURITY.md](SECURITY.md) for full details.

</details>

## Install

### Homebrew (recommended)

```bash
brew tap jkrajniak/tap
brew install --cask token-limits
```

Upgrade later with `brew upgrade --cask token-limits`.

### Download `.dmg`

1. Download `TokenLimits-<version>-arm64.dmg` (Apple Silicon) or `TokenLimits-<version>-x86_64.dmg` (Intel) from [GitHub Releases](https://github.com/jkrajniak/token-limits/releases).
2. Open the `.dmg` and drag **TokenLimits.app** into **Applications**.
3. Launch **TokenLimits** from Applications.

<details>
<summary><strong>Unsigned app / Gatekeeper note</strong></summary>

Until releases are signed and notarized with an Apple Developer ID, macOS Gatekeeper may block the first launch. Either right-click `TokenLimits.app` → **Open**, or run:

```bash
xattr -cr /Applications/TokenLimits.app
```

</details>

### Install via `uv` (CLI / from source)

Requires [`uv`](https://docs.astral.sh/uv/) (manages Python 3.13 automatically):

```bash
git clone https://github.com/jkrajniak/token-limits.git
cd token-limits
uv tool install .
token-limits
```

### Development

```bash
uv sync --python 3.13 --group dev
uv run token-limits --demo     # try UI with sample data (no logins needed)
uv run ruff check .            # lint
uv run pytest -v               # run test suite
```

## How It Works

```text
┌────────────────────────────────────────────────────────────────┐
│                        macOS Menu Bar                          │
│                    [ (C) (A) (G) (O) ]  ← TokenLimits          │
├────────────────────────────────────────────────────────────────┤
│                             │                                  │
│         ┌───────────────────▼───────────────────┐              │
│         │          MenuBarController            │              │
│         │  NSStatusItem rings, custom NSMenu    │              │
│         │  views, light/dark KVO, settings      │              │
│         └───────────────────▲───────────────────┘              │
│                             │ main-thread dispatch             │
│         ┌───────────────────┴───────────────────┐              │
│         │              Scheduler                │              │
│         │  worker threads, per-provider timeout,│              │
│         │  rate-limit backoff, stale retention  │              │
│         └────┬──────────┬──────────┬─────────┬──┘              │
│              │          │          │         │                 │
│       ┌──────▼──┐ ┌─────▼─────┐ ┌──▼─────┐ ┌─▼──────┐          │
│       │ Claude  │ │Antigravity│ │ Cursor │ │ OpenAI │  + user  │
│       └────┬────┘ └─────┬─────┘ └──┬─────┘ └─┬──────┘ providers│
│            │            │          │         │                 │
│       ┌────▼────────────▼──────────▼─────────▼──────────┐      │
│       │       Read-Only Local Logins & Vendor HTTPS     │      │
│       │  Keychain · agy CLI · state.vscdb · auth.json   │      │
│       └─────────────────────────────────────────────────┘      │
│                                                                │
│       ┌─────────────────────────────────────────────────┐      │
│       │  ~/.config/token-limits/config.toml (tomlkit)   │      │
│       │  ~/Library/LaunchAgents/com.token-limits.app    │      │
│       └─────────────────────────────────────────────────┘      │
└────────────────────────────────────────────────────────────────┘
```

## Configuration

Open **Settings…** (`⌘,`) from the menu bar dropdown to configure providers, headline ring windows, display mode, warning/critical thresholds, refresh interval, and **Start at Login** in a native macOS Settings window (with an **Open config.toml…** button for advanced edits).

All changes save automatically to `~/.config/token-limits/config.toml` while preserving your comments. If the file ever has a syntax error, TokenLimits runs with defaults, shows the error in the dropdown, and refuses to overwrite your file.

```toml
# Refresh interval in seconds (minimum 60, default 300).
refresh_interval_seconds = 300

# Percentage display mode: "used" or "remaining".
display_mode = "used"

# Show percentage text next to each ring in the menu bar.
show_percent = false

# Warning and critical thresholds (always measured by % used).
warning_threshold = 70.0
critical_threshold = 90.0

# Enabled providers in menu bar order (auto-detected on first launch).
enabled_providers = ["claude", "antigravity", "cursor"]

# Opt-in user provider scripts in ~/.config/token-limits/providers/.
user_providers = []

# Optional headline window per provider (window id or label).
[headline_windows]
# claude = "five_hour"
```

Override the config location with `--config /path/to/config.toml` or `TOKEN_LIMITS_CONFIG`.

<details>
<summary><strong>Writing a custom provider</strong></summary>

1. Create a Python file in `~/.config/token-limits/providers/` (for example, `acme.py`):

```python
from datetime import UTC, datetime, timedelta

from token_limits.model import Snapshot, Window
from token_limits.providers.base import Provider


class AcmeProvider(Provider):
    id = "acme"
    name = "Acme AI"
    mark = "M"

    def detect(self) -> bool:
        return True

    def fetch(self) -> Snapshot:
        reset_at = datetime.now(UTC) + timedelta(hours=4)
        return Snapshot(
            provider_id=self.id,
            windows=(
                Window(label="4-hour", used_percent=35.0, reset_at=reset_at),
                Window.from_remaining_fraction(label="Weekly", remaining_fraction=0.72),
            ),
        )
```

Expose either a single `Provider` subclass, a `create_provider()` function, or a module-level `PROVIDER` instance.

2. Explicitly opt in inside `~/.config/token-limits/config.toml`:

```toml
user_providers = ["acme.py"]
```

3. Restart TokenLimits. Unlisted files in `providers/` are never executed, and broken provider files are reported in the dropdown without stopping other providers.

</details>

## Project Structure

```text
token_limits/
├── model.py                 # Window, Snapshot, severity, safe error hierarchy
├── scheduler.py             # Background worker polling, timeouts, backoff, stale state
├── config.py                # First-launch detection & comment-preserving TOML config
├── launch_agent.py          # Start-at-login LaunchAgent plist management
├── providers/
│   ├── base.py              # Provider interface
│   ├── _common.py           # Read-only Keychain & vendor-locked HTTPS helpers
│   ├── claude.py            # Claude Code OAuth usage
│   ├── antigravity.py       # Antigravity `agy usage --json`
│   ├── cursor.py            # Cursor (Grok Build) usage summary
│   ├── openai.py            # OpenAI ChatGPT/Codex plan limits
│   └── loader.py            # Opt-in user provider loader
└── ui/
    ├── rings.py             # Retina ring gauge drawing (AppKit)
    ├── menu.py              # Custom NSMenu bar & notice views
    ├── settings.py          # Native macOS Settings window
    └── app.py               # NSStatusItem controller & CLI entrypoint
packaging/
├── entry.py                 # PyInstaller app bundle entry
├── TokenLimits.icns         # Multi-resolution macOS app icon
└── homebrew/Casks/          # Homebrew Cask template
scripts/
├── build_dmg.py             # Build TokenLimits.app & drag-to-Applications .dmg
├── generate_icon.py         # Render TokenLimits.icns via AppKit + iconutil
├── generate_readme_assets.py# Render README light/dark banners & UI preview
├── render_homebrew_cask.py  # Stamp release SHA256s into Homebrew Cask
└── render_rings.py          # Render ring states contact sheet for visual review
tests/                       # Unit, fixture, secret-safety, and AppKit UI tests
```

## Building & Releasing

Build `TokenLimits.app` and a `.dmg` locally:

```bash
uv sync --python 3.13 --group dev --group packaging
uv run python scripts/build_dmg.py
```

Pushing a version tag (`git tag v1.0.0 && git push origin v1.0.0`) triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which builds both Apple Silicon (`arm64`) and Intel (`x86_64`) `.dmg` images, publishes a GitHub Release with `SHA256SUMS.txt` and `token-limits.rb`, and updates [`jkrajniak/homebrew-tap`](https://github.com/jkrajniak/homebrew-tap) automatically.

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, testing, and guidelines for adding a new provider.

## License

MIT — see [LICENSE](LICENSE) for details.
