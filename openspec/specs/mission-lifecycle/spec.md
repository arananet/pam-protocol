# mission-lifecycle Specification

## Purpose
Govern the states a mission moves through and how it ends, so that a mission never skips verification, never closes without its evidence and is never retried after a physical failure.

## Requirements

### Requirement: Only the listed transitions are valid
An implementation SHALL refuse any state transition outside the table of SPEC.md section 5.2.

#### Scenario: Skipping a state
- **WHEN** an adapter reports running for a mission that was never dispatched
- **THEN** the service refuses with `invalid_transition`. Verified by `reference/test_rest.py`

### Requirement: Terminal states have no way out
A mission in completed, failed, needs_recovery, rejected or cancelled SHALL NOT change state, and a failed physical mission SHALL NOT be retried: a retry is a new mission. Normative text: SPEC.md section 5.3.

#### Scenario: Retry after failure
- **WHEN** a transition back to running is requested for a mission in needs_recovery or completed
- **THEN** it is refused. Verified by `tools/demo_flow.py` and `reference/test_rest.py`

### Requirement: Closure requires the evidence the mandate names
A mission SHALL NOT move to completed unless evidence of every required kind is recorded. Normative text: SPEC.md section 10.2.

#### Scenario: Missing evidence
- **WHEN** an adapter reports completed while a required capture is missing
- **THEN** the service refuses with `evidence_incomplete`. Verified by `reference/test_rest.py`

### Requirement: Only a human resumes a blocked mission
After an envelope violation or a revocation, a blocked mission SHALL be resumed only by a human. Normative text: SPEC.md section 5.2.

#### Scenario: Adapter or agent tries to resume
- **WHEN** an adapter or an agent reports blocked to running
- **THEN** the service refuses. Verified by `reference/test_rest.py`
