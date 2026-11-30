# adapters Specification

## Purpose
Translate between the protocol and one vendor stack without leaking vendor primitives or weakening verification: an adapter verifies first, can always stop what it starts, and never improvises.

## Requirements

### Requirement: Nothing reaches the vendor without a valid chain
An adapter SHALL run edge verification before any vendor call that can move the robot, and SHALL record single use durably before that call. Normative text: SPEC.md sections 9 and 13.

#### Scenario: Refused bundle
- **WHEN** a tampered, replayed or misdirected bundle is dispatched, including after an adapter restart
- **THEN** no motion command is sent. Verified by `adapters/orbit/test_orbit_adapter.py` and `adapters/unitree/test_unitree_adapter.py`

### Requirement: No stop, no start
An adapter that cannot bring its robot to a safe state SHALL NOT start it. Normative text: SPEC.md section 13.

#### Scenario: Adapter built without a stop
- **WHEN** the fleet manager adapter is constructed without a safe stop function
- **THEN** construction fails. Verified by `adapters/orbit/test_orbit_adapter.py`

### Requirement: Vendor failures never become retries
If the vendor cannot be reached before dispatch, nothing SHALL be consumed. If contact is lost after dispatch, or the vendor reports failure, the mission SHALL end in needs_recovery. Normative text: SPEC.md section 13.

#### Scenario: Vendor unreachable before dispatch
- **WHEN** the vendor refuses the adapter's credential, or the robot sends no telemetry
- **THEN** nothing is dispatched and the mandate is not consumed. Verified by `adapters/orbit/test_orbit_adapter.py` and `adapters/unitree/test_unitree_adapter.py`

#### Scenario: Failure after dispatch
- **WHEN** the vendor reports a failed run, or the connection drops during dispatch
- **THEN** the mission ends in needs_recovery with exactly one dispatch. Verified by `adapters/orbit/test_orbit_adapter.py`

### Requirement: Vendor primitives stay inside the adapter
An adapter SHALL NOT expose vendor low-level primitives through the protocol, and SHALL refuse a local routine that commands more than the mandate allows. Normative text: SPEC.md section 13.

#### Scenario: Routine faster than the mandate
- **WHEN** a local routine commands a speed above the mandate limit
- **THEN** the adapter refuses before anything moves. Verified by `adapters/unitree/test_unitree_adapter.py`
