# Spec Delta

## Purpose

Defines how usage limits are gathered from providers, how new providers are added, and how failures are represented.

## ADDED Requirements

### Requirement: Common usage model
Every provider SHALL report zero or more limit windows, each with a label and a used percentage from 0 to 100, plus an optional reset time.

#### Scenario: Source reports remaining quota
- **WHEN** a source reports that 0.78 of a quota remains
- **THEN** the window shows 22% used

#### Scenario: Reset time is absent
- **WHEN** a source gives no reset time for a window
- **THEN** the window is shown without a countdown

### Requirement: Provider extension
The system SHALL allow a provider to be added as a single new file that implements the provider interface, without changing display or refresh code.

#### Scenario: User-supplied provider
- **WHEN** a valid provider file is placed in the user provider directory and enabled in the configuration
- **THEN** it appears in the menu bar and dropdown after restart

#### Scenario: Broken provider file
- **WHEN** a user provider file fails to load
- **THEN** the app starts, the other providers work, and the failure is listed in the dropdown

### Requirement: Periodic refresh
The system SHALL refresh enabled providers on a configurable interval, 5 minutes by default and never less than 1 minute, and on demand.

#### Scenario: Manual refresh
- **WHEN** the user chooses Refresh
- **THEN** all enabled providers are fetched immediately and the menu stays responsive

#### Scenario: Rate limited
- **WHEN** a provider's source answers that requests are rate limited
- **THEN** the system waits longer before the next automatic request to that provider

### Requirement: Failure isolation
A failure in one provider SHALL NOT delay or blank the results of another.

#### Scenario: One provider times out
- **WHEN** one provider does not answer within its time limit
- **THEN** the other providers still update

#### Scenario: Failure after success
- **WHEN** a refresh fails for a provider that previously had data
- **THEN** the last values remain, marked as stale with their age and the reason
