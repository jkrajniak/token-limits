# Spec Delta

## Purpose

Defines how limits appear in the menu bar and dropdown so that the state of every provider is readable at a glance.

## ADDED Requirements

### Requirement: Ring per provider
The menu bar SHALL show one ring gauge for each enabled provider, identifiable by a provider mark, filled according to its headline window.

#### Scenario: Default headline
- **WHEN** a provider has several windows and none is configured as headline
- **THEN** the ring shows the window with the highest used percentage

#### Scenario: Configured headline
- **WHEN** the user has chosen a headline window
- **THEN** the ring shows that window

#### Scenario: No data
- **WHEN** a provider has never returned data
- **THEN** its ring is drawn empty and dimmed with an error mark, not as 0%

### Requirement: Warning levels
Gauges SHALL indicate normal, warning and critical levels, by default at 70% and 90% used.

#### Scenario: Critical limit
- **WHEN** a headline window reaches 90% used
- **THEN** its ring uses the critical colour

### Requirement: Used or remaining
The system SHALL show used percentages by default and SHALL offer remaining percentages, keeping warning levels tied to the amount used.

#### Scenario: Remaining mode
- **WHEN** remaining mode is on and a window is 95% used
- **THEN** it reads 5% left in the critical colour

### Requirement: Dropdown detail
The dropdown SHALL list every window of every enabled provider with a label, percentage, bar and time until reset, and the time of the last successful refresh.

#### Scenario: Open dropdown
- **WHEN** the user clicks the menu bar item
- **THEN** all windows are listed, grouped by provider

### Requirement: System appearance
Text, ring tracks and marks SHALL remain legible in light and dark menu bars.

#### Scenario: Appearance changes
- **WHEN** macOS switches between light and dark
- **THEN** the menu bar item is redrawn to match
