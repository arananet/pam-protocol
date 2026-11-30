# continuous-enforcement Specification

## Purpose
Keep a running mission inside its mandate: the edge checks the robot against the limits while it moves and pauses to a safe state the moment one is broken.

## Requirements

### Requirement: Speed and payload limits
While a mission runs the edge SHALL pause to a safe state when measured speed or payload exceeds a mandate limit. Normative text: SPEC.md section 10.1.

#### Scenario: Inside the limits
- **WHEN** telemetry is inside every limit, or exactly at the speed limit
- **THEN** no violation is reported (ENV-001, ENV-002)

#### Scenario: Limit exceeded
- **WHEN** speed or payload is above its limit
- **THEN** `speed_limit` or `payload_limit` is reported (ENV-003, ENV-004)

#### Scenario: Several limits at once
- **WHEN** two limits are broken in one sample
- **THEN** both codes are reported (ENV-013)

### Requirement: Zones
The edge SHALL pause when the robot is inside a no-go zone or outside the mandate zone, where a zone a/b lies inside zone a and a shared name prefix is not containment. Normative text: SPEC.md sections 3 and 10.1.

#### Scenario: Inside the mandate zone
- **WHEN** the robot is in a sub-zone of the mandate zone, or in a zone that only shares a name prefix with a no-go zone
- **THEN** no violation is reported (ENV-005, ENV-014)

#### Scenario: No-go zone
- **WHEN** the robot is inside a no-go zone or one of its sub-zones
- **THEN** `no_go_zone` is reported (ENV-006, ENV-007)

#### Scenario: Outside the mandate zone
- **WHEN** the robot is in another zone, including one that only shares a name prefix with the mandate zone
- **THEN** `zone_left` is reported (ENV-008, ENV-009)

### Requirement: Expiry and revocation during the mission
The edge SHALL pause when the mandate expires, when a newer Revocation List revokes it, and when the list it holds passes its freshness period. Normative text: SPEC.md sections 8.5 and 10.1.

#### Scenario: Window ended
- **WHEN** the mandate window ends while the mission runs
- **THEN** `expired` is reported (ENV-010)

#### Scenario: Revoked mid-mission
- **WHEN** a newer Revocation List revokes the mandate
- **THEN** `revoked` is reported (ENV-011)

#### Scenario: Control plane lost
- **WHEN** no newer list arrives before next_update
- **THEN** `revocation_unavailable` is reported (ENV-012)

### Requirement: Active supervision of T3
For T3 the edge SHALL pause when it holds no valid heartbeat within the age the mandate allows. Other tiers SHALL NOT require one. Normative text: SPEC.md section 10.3.

#### Scenario: Live supervisor
- **WHEN** a heartbeat is within the allowed age, including exactly at it
- **THEN** no violation is reported (ENV-020, ENV-021)

#### Scenario: Supervisor lost
- **WHEN** the heartbeat is one second too old, or there is none
- **THEN** `supervision_lost` is reported (ENV-022, ENV-023)

#### Scenario: Heartbeat that does not prove the supervisor is present
- **WHEN** the heartbeat comes from another human, was altered after signing, carries a signature time different from its own, or names another human
- **THEN** `supervision_lost` is reported (ENV-024, ENV-025, ENV-027, ENV-028)

#### Scenario: Lower tiers
- **WHEN** a T2 mission runs with no heartbeat
- **THEN** no violation is reported (ENV-026)

### Requirement: No telemetry, no movement
An edge with no current telemetry SHALL NOT continue: it stops the robot. Normative text: SPEC.md section 10.1.

#### Scenario: Telemetry stops arriving
- **WHEN** the robot goes silent while it moves
- **THEN** the adapter stops it and reports `telemetry_lost`. Verified by `adapters/unitree/test_unitree_adapter.py`
