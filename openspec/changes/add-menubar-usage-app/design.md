# Design

## Context

A new project with no code. See proposal.md for motivation and specs/ for behaviour.

Observed on the target Mac: `agy` 1.6.4 has `usage --json` and returns two model groups with weekly and 5-hour buckets (`remaining_fraction`, `reset_time`). Claude Code's login is in the Keychain item `Claude Code-credentials`. Cursor has a Keychain item `cursor-access-token` and a `state.vscdb`. Codex CLI is not installed and `~/.codex` does not exist.

Taken from CodexBar's documentation and not yet verified here: the OpenAI and Cursor endpoints, and the renaming of Cursor to Grok Build.

## Goals / Non-Goals

**Goals:** a small codebase; parsers testable without a network or a login; one file per provider.

**Non-Goals:** sharing code with TokenBar; signing in on the user's behalf; the exclusions in proposal.md.

## Decisions

### PyObjC, used directly
`NSStatusItem` with images drawn in code for the rings, and an `NSMenu` with custom views for the bars.
- `rumps`: less code, but custom views and drawing need PyObjC anyway.
- PySide6: large dependency and a less native menu.
- SwiftBar plugin script: least code, but limited graphics and settings.

### Python 3.13 managed by uv
The system Python is 3.15, which is new enough that PyObjC support should not be assumed. Pinning avoids that.

### Layout
```
token_limits/
  model.py       Window, Snapshot, errors
  providers/     base.py, claude.py, antigravity.py, cursor.py, openai.py
  scheduler.py   background refresh, backoff, stale state
  config.py      TOML via tomlkit (keeps comments)
  ui/            rings.py, menu.py, app.py
```
A provider declares `id`, `name`, `mark` and implements `detect()` and `fetch()`. Each separates I/O from a pure `parse()` tested with recorded, redacted responses. Fetches run on worker threads; UI updates are dispatched to the main thread.

User providers load from `~/.config/token-limits/providers/` only when named in the config. This runs arbitrary Python with the app's access, so presence of a file alone must not execute it.

### Data sources

| Provider | Login | Source |
|---|---|---|
| Claude | Keychain `Claude Code-credentials`, else `~/.claude/.credentials.json` | `GET api.anthropic.com/api/oauth/usage` |
| Antigravity | handled by `agy` | `agy usage --json` |
| Cursor | Keychain `cursor-access-token`, else `state.vscdb` (read-only) | `GET cursor.com/api/usage-summary` |
| OpenAI | `~/.codex/auth.json` | `GET chatgpt.com/backend-api/wham/usage` |

The Antigravity CLI is used instead of Google's endpoints because it is supported, and CodexBar notes that Google's terms restrict direct access. The binary path is resolved explicitly, since a login-launched app has a minimal `PATH` and `agy` is also a shell alias.

### Never refresh tokens
Refreshing can rotate the refresh token and sign the owning tool out. Stale data with a sign-in hint is the safer failure.

### Start at login with a LaunchAgent
Installed with `uv tool install`; the menu toggle writes or removes the plist. A `.app` bundle can come later.

## Risks / Trade-offs

- [Undocumented endpoints change] → isolated parsers, fixtures, stale state with a clear reason.
- [Vendor terms may not allow third-party use of these logins] → personal use, low request rate; review before distributing.
- [Reading Keychain items prompts the user] → read through `/usr/bin/security` and document the prompt. "Always Allow" there lets any process using `security` read the item.
- [Claude token expires while Claude Code is idle] → stale values until Claude Code next runs.
- [Too many rings crowd a notched menu bar] → percentage text off by default, providers can be disabled.

## Open Questions

- ~~Final project name.~~ Resolved: **TokenLimits** (package/CLI/config slug `token-limits`).
