# Spec Delta

## Purpose

Defines how users choose providers and display options, and how the app starts.

## ADDED Requirements

### Requirement: Works without configuration
On first launch the system SHALL enable the built-in providers whose tool or login is found and write a commented configuration file.

#### Scenario: First launch
- **WHEN** no configuration file exists
- **THEN** detected providers are enabled and the file is created

### Requirement: Settings from the menu
The menu SHALL let the user enable providers, toggle percentage text, choose used or remaining, and open the configuration file.

#### Scenario: Disable a provider
- **WHEN** the user unticks a provider
- **THEN** its ring disappears immediately, it is no longer fetched, and the choice survives restart

### Requirement: Safe configuration handling
The system SHALL keep user comments when it updates the file, and SHALL NOT overwrite a file it cannot parse.

#### Scenario: Invalid file
- **WHEN** the configuration file has a syntax error
- **THEN** the app runs with defaults, reports the error in the dropdown, and leaves the file unchanged

### Requirement: Start at login
The system SHALL let the user turn start at login on and off.

#### Scenario: Enabled
- **WHEN** start at login is on and the user logs in
- **THEN** the app appears in the menu bar without a terminal window
