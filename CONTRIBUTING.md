# Contributing to TokenLimits

Contributions, bug reports, and new provider implementations are welcome.

## Development Setup

```bash
uv sync --python 3.13 --group dev
uv run pytest -v
uv run ruff check .
```

Run the menu bar app with sample data (no accounts or Keychain access required):

```bash
uv run token-limits --demo
```

Render all ring gauge states (light/dark, normal/warning/critical, stale, no-data) to a PNG contact sheet:

```bash
uv run python scripts/render_rings.py renders/rings_preview.png
```

## Building a macOS `.app` and `.dmg` Locally

```bash
uv sync --python 3.13 --group dev --group packaging
uv run python scripts/build_dmg.py
```

Outputs are written to `dist/TokenLimits.app` and `dist/TokenLimits-<version>-<arch>.dmg`.

## Adding a Built-in Provider

1. Add a single module under `token_limits/providers/<name>.py` subclassing `Provider`.
2. Separate I/O (`fetch()`) from a pure `parse_*()` function.
3. Never refresh, mutate, copy, or log credentials; send credentials only to the owning vendor over HTTPS.
4. Add redacted fixture tests under `tests/fixtures/` and `tests/test_provider_<name>.py`, plus failure-path coverage in `tests/test_secret_safety.py`.
5. Register the provider in `token_limits/providers/__init__.py`.
