# Security Policy

## Credential Handling Design

TokenLimits is designed around strict read-only reuse of existing tool logins:

- **No token mutation or refresh:** TokenLimits never refreshes OAuth tokens, modifies Keychain entries, writes to `state.vscdb`, or edits `~/.codex/auth.json`.
- **Vendor-only HTTPS:** Each credential is sent only to its owning vendor's HTTPS endpoint (`api.anthropic.com`, `cursor.com`, `chatgpt.com`). Requests to unexpected hosts or non-HTTPS schemes are rejected.
- **No secrets in output:** Tokens and session cookies are never written to logs, error messages, `config.toml`, or caches. Automated tests (`tests/test_secret_safety.py`) verify every provider's failure paths with a marker token.
- **Opt-in user providers:** Scripts placed in `~/.config/token-limits/providers/` are never imported or executed unless explicitly listed in `user_providers` in `config.toml`.

## Reporting a Vulnerability

If you discover a security issue (such as credential leakage, path traversal, or unintended Keychain access), please report it privately via GitHub Security Advisories instead of opening a public issue.
