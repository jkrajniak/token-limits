# Spec Delta

## Purpose

Defines what each built-in provider shows and how the app treats the logins it borrows from other tools.

## ADDED Requirements

### Requirement: Read-only use of credentials
The system SHALL reuse existing logins without modifying, refreshing or copying them, and SHALL send each credential only to its own vendor over HTTPS.

#### Scenario: Expired token
- **WHEN** a borrowed token is expired or rejected
- **THEN** the provider shows which command or app to use to sign in again, and the credential store is unchanged

### Requirement: No secrets in output
The system MUST NOT write tokens or cookies to logs, error messages, the configuration file or any cache.

#### Scenario: Request fails
- **WHEN** an authenticated request fails and the error is logged
- **THEN** the log contains the provider and status but no credential

### Requirement: Claude limits
The Claude provider SHALL show the 5-hour and weekly windows of the signed-in Claude Code account, and model-specific weekly windows when they are reported.

#### Scenario: Signed in
- **WHEN** Claude Code is signed in on this Mac
- **THEN** the 5-hour and weekly percentages are shown with reset countdowns

### Requirement: Antigravity limits
The Antigravity provider SHALL obtain quota through the official Antigravity CLI and show the 5-hour and weekly windows of each model group.

#### Scenario: Two model groups
- **WHEN** the CLI reports Gemini and third-party model groups
- **THEN** all four windows are shown, labelled by group

#### Scenario: CLI missing or too old
- **WHEN** the CLI is not found or cannot report usage as JSON
- **THEN** the provider shows an install or update instruction

### Requirement: Cursor limits
The Cursor provider SHALL show included plan usage for the current billing cycle, and on-demand usage when a limit for it exists.

#### Scenario: Signed in
- **WHEN** Cursor or its CLI is signed in on this Mac
- **THEN** plan usage is shown with the cycle end as reset time

### Requirement: OpenAI plan limits
The OpenAI provider SHALL show the ChatGPT/Codex plan windows of the account signed in through the Codex CLI.

#### Scenario: Never signed in
- **WHEN** no Codex login exists
- **THEN** the provider shows that `codex login` is needed and reports no percentages
