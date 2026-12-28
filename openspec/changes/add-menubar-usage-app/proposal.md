# Proposal

## Why

Usage limits for Claude, Antigravity, Cursor and OpenAI are spread over four tools, each with its own way of showing them, so a limit is usually noticed only after it is hit. A small Python menu bar app can show all of them at a glance, with no Swift toolchain to maintain.

## What Changes

- New Python macOS menu bar app (working name `token-limits`), written from scratch.
- One ring gauge per provider in the menu bar, with an optional percentage.
- A dropdown with every limit window of each provider: percentage, coloured bar, reset countdown.
- Four built-in providers: Claude, Antigravity, Cursor (shown as "Cursor (Grok Build)"), and OpenAI (ChatGPT/Codex plan limits).
- Configuration from the menu and from one TOML file.
- A small provider interface, so a new provider is one file.

Out of scope: API spend and budgets, a standalone xAI Grok account, usage history and charts, notifications, multiple accounts per provider, a signed `.app` bundle, Linux and Windows.

## Capabilities

### New Capabilities
- `usage-collection`: the provider contract, adding providers, refresh, and failure states.
- `provider-connections`: how each built-in provider obtains its limits and treats existing credentials.
- `menubar-display`: ring gauges, percentages, colours, and the dropdown.
- `app-configuration`: config file, menu settings, and start at login.

### Modified Capabilities

None. This is a new project.

## Impact

- New code in `token-limits/`. No existing project changes.
- Dependencies: Python 3.13, PyObjC, `uv`.
- Reads logins belonging to other tools (Claude Code, Cursor, Codex) and runs the `agy` CLI.
- Three of the four data sources are undocumented endpoints that can change without notice.
- Alternative considered: [CodexBar](https://github.com/steipete/CodexBar) is an existing open-source app that already covers these providers. Building our own is justified by wanting a small Python codebase that is easy to change.
