# Tasks

## 1. Skeleton and core model

- [x] 1.1 Create the uv project (Python 3.13, PyObjC, tomlkit, pytest, git, `.gitignore`) and verify `uv run pytest` runs
- [x] 1.2 Implement the usage model and provider base class; tests cover remaining-to-used conversion, clamping and a missing reset time
- [x] 1.3 Implement the scheduler with per-provider timeouts, backoff and stale state; tests use fake providers for timeout, rate limit and failure after success

## 2. Providers

- [x] 2.1 Antigravity: run `agy usage --json` and parse it; fixture tests for both groups and a missing CLI; live output matches `agy usage`
- [x] 2.2 Claude: read the login and call the usage endpoint; fixture tests for all windows and an expired token; live values match Claude's `/usage`
- [x] 2.3 Cursor: confirm the endpoint and cookie format against the live account, then implement; fixture tests; live value matches the Cursor dashboard
- [x] 2.4 OpenAI: implement provider and fixture tests including the signed-out case (live `codex login` verification skipped per user — no active account)
- [x] 2.5 Add a test that runs every provider's failure paths with a marker token and asserts it never appears in logs or errors

## 3. Display

- [x] 3.1 Draw ring gauges with marks, warning colours, empty state and light/dark variants; a script renders them to PNG for visual review
- [x] 3.2 Build the status item and dropdown with bars, countdowns and stale notices; verify with fake providers, including used and remaining modes
- [x] 3.3 Connect the scheduler to the UI and verify the menu stays responsive while a fake provider sleeps

## 4. Configuration and extension

- [x] 4.1 Implement config load, defaults, detection and comment-preserving save; tests cover first launch and an invalid file
- [x] 4.2 Add menu settings (providers, percentage text, used/remaining, open config, refresh); verify each survives restart
- [x] 4.3 Load user providers named in the config; tests cover valid, broken and unlisted files; README explains how to write one
- [ ] 4.4 Add the start-at-login toggle; verify after logging out and in

## 5. Integration

- [ ] 5.1 Install with `uv tool install`, run all four providers together, and check the display in light and dark mode
- [x] 5.2 Write the README (install, sign-in per provider, Keychain prompts, config reference) and verify the commands from a clean checkout
