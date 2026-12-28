# TokenLimits

A lightweight Python macOS menu bar app that displays AI usage limits at a glance across **Claude**, **Antigravity**, **Cursor (Grok Build)**, and **OpenAI (ChatGPT/Codex)**.

- One colour-coded ring gauge per enabled provider in the menu bar (with optional percentage text).
- Dropdown showing every limit window with a progress bar, percentage (used or remaining), reset countdown, and last refresh age.
- Read-only reuse of existing tool logins — never refreshes, modifies, copies, or logs credentials.
- Single-file provider interface for adding custom providers.

## Installation

### Option 1: Download `.dmg` (macOS App)

1. Download `TokenLimits-<version>-arm64.dmg` (Apple Silicon) or `TokenLimits-<version>-x86_64.dmg` (Intel) from [GitHub Releases](https://github.com/jkrajniak/token-limits/releases).
2. Open the `.dmg` and drag **TokenLimits.app** into **Applications**.
3. Launch **TokenLimits** from Applications.

> **Unsigned build note:** Until releases are signed and notarized with an Apple Developer ID, macOS Gatekeeper may block the first launch. Either right-click `TokenLimits.app` → **Open**, or run:
> ```bash
> xattr -cr /Applications/TokenLimits.app
> ```

### Option 2: Homebrew (Cask)

Once published to `jkrajniak/homebrew-tap`:

```bash
brew tap jkrajniak/tap
brew install --cask token-limits
```

To upgrade later:

```bash
brew upgrade --cask token-limits
```

### Option 3: Install via `uv` (CLI / from source)

Requires [`uv`](https://docs.astral.sh/uv/) (which manages Python 3.13 automatically):

```bash
uv tool install .
token-limits
```

To upgrade after local edits:

```bash
uv tool install --reinstall .
```

### Run from a checkout (development)

```bash
uv sync --python 3.13 --group dev
uv run token-limits
```

Try the UI with fake data (no accounts or Keychain prompts required):

```bash
uv run token-limits --demo
```

Run tests & linter:

```bash
uv run ruff check .
uv run pytest -v
```

Render ring gauges to a PNG preview sheet:

```bash
uv run python scripts/render_rings.py renders/rings_preview.png
```

## Sign-In per Provider

TokenLimits never signs in on your behalf and never refreshes tokens (to avoid invalidating the owning tool's session). Sign in using each tool's own login flow:

| Provider | Mark | How to sign in | Read-only source |
|---|---|---|---|
| **Claude** | `C` | Run `claude` and complete sign-in | Keychain `Claude Code-credentials` (fallback: `~/.claude/.credentials.json`) |
| **Antigravity** | `A` | Install `agy` and run `agy login` | `agy usage --json` |
| **Cursor (Grok Build)** | `G` | Sign in to the Cursor app or CLI | Keychain `cursor-access-token` (fallback: read-only `state.vscdb`) |
| **OpenAI** | `O` | Install Codex CLI (`npm i -g @openai/codex` or `brew install --cask codex`) and run `codex login` | `~/.codex/auth.json` (or `$CODEX_HOME/auth.json`) |

If a borrowed token expires while the owning tool is idle, TokenLimits keeps the last known values marked **Stale** and shows which command or app to open to refresh the session.

## macOS Keychain Prompts

For **Claude** and **Cursor**, TokenLimits reads existing tokens via `/usr/bin/security` in read-only mode.

- The first time TokenLimits fetches Claude or Cursor usage, macOS may prompt you to allow `security` to access `Claude Code-credentials` or `cursor-access-token`.
- Clicking **Allow** authorizes that single read; clicking **Always Allow** avoids future prompts.
- **Security note:** Choosing **Always Allow** for `/usr/bin/security` permits any local process running as your user that invokes `security` to read that Keychain item. If you prefer not to grant that, click **Allow** or disable that provider under **Providers**.

## Configuration

On first launch, TokenLimits auto-detects installed tools/logins and writes a commented TOML file at:

```
~/.config/token-limits/config.toml
```

You can edit this file directly (or open it via **Open Config…** in the menu). Changes made from the menu preserve your comments, and if the file has a syntax error the app runs with defaults, displays the error in the dropdown, and refuses to overwrite your file.

### Config Reference

```toml
# Refresh interval in seconds (minimum 60, default 300).
refresh_interval_seconds = 300

# Percentage display mode: "used" or "remaining".
# Warning and critical colours always follow the % used.
display_mode = "used"

# Show percentage text next to each ring in the menu bar.
show_percent = false

# Warning and critical thresholds (% used).
warning_threshold = 70.0
critical_threshold = 90.0

# Enabled provider IDs in menu bar order.
enabled_providers = ["claude", "antigravity", "cursor"]

# Opt-in user provider scripts in ~/.config/token-limits/providers/.
# Scripts in that directory are never executed unless explicitly listed here.
user_providers = []

# Optional headline window per provider (matches window id or label).
# By default, the ring shows the window with the highest % used.
[headline_windows]
# claude = "five_hour"
```

You can override the config path via `--config /path/to/config.toml` or `TOKEN_LIMITS_CONFIG`.

## Writing a Custom Provider

1. Create a Python file in `~/.config/token-limits/providers/` (for example, `~/.config/token-limits/providers/acme.py`):

```python
from datetime import datetime, timedelta, timezone

from token_limits.model import Snapshot, Window
from token_limits.providers.base import Provider


class AcmeProvider(Provider):
    id = "acme"
    name = "Acme AI"
    mark = "M"

    def detect(self) -> bool:
        return True

    def fetch(self) -> Snapshot:
        reset_at = datetime.now(timezone.utc) + timedelta(hours=4)
        return Snapshot(
            provider_id=self.id,
            windows=(
                Window(label="4-hour", used_percent=35.0, reset_at=reset_at),
                Window.from_remaining_fraction(label="Weekly", remaining_fraction=0.72),
            ),
        )
```

You may expose either a single `Provider` subclass, a `create_provider()` function, or a module-level `PROVIDER` instance.

2. Explicitly opt in by listing the file in `~/.config/token-limits/config.toml`:

```toml
user_providers = ["acme.py"]
```

3. Restart TokenLimits. Unlisted files in the `providers/` directory are never imported or executed. If a listed file fails to load, the rest of the app keeps running and the error is shown in the dropdown.

## Start at Login

Toggle **Start at Login** in the dropdown menu to write or remove:

```
~/Library/LaunchAgents/com.token-limits.app.plist
```

This works for both the bundled `TokenLimits.app` (from `.dmg` / Homebrew) and `uv tool install`, starting TokenLimits automatically at login with no terminal window or Dock icon.

## Building a `.dmg` & Releasing

### Build locally

```bash
uv sync --python 3.13 --group dev --group packaging
uv run python scripts/build_dmg.py
```

This generates `packaging/TokenLimits.icns` (if needed), builds `dist/TokenLimits.app` via PyInstaller, ad-hoc signs it, and packages `dist/TokenLimits-<version>-<arch>.dmg` with an `Applications` symlink.

### GitHub Release & Homebrew Tap Automation

Tagging a release triggers [`.github/workflows/release.yml`](.github/workflows/release.yml):

```bash
# 1. Bump version in pyproject.toml
# 2. Commit and push a semver tag:
git tag v0.1.0
git push origin v0.1.0
```

The workflow automatically:
1. Runs `ruff` and `pytest` on macOS.
2. Builds `TokenLimits-<version>-arm64.dmg` (Apple Silicon) and `TokenLimits-<version>-x86_64.dmg` (Intel).
3. Publishes a GitHub Release with both `.dmg` files, `SHA256SUMS.txt`, and a ready-to-use Homebrew Cask `token-limits.rb`.
4. *(Optional)* When `jkrajniak/homebrew-tap` is linked via a `HOMEBREW_TAP_DEPLOY_KEY` (write-enabled deploy key) or `HOMEBREW_TAP_TOKEN` repository secret, the release workflow automatically updates `Casks/token-limits.rb` in the tap.

## License

MIT — see [LICENSE](LICENSE).
