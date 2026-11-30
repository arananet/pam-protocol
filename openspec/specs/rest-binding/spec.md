# rest-binding Specification

## Purpose
Carry the protocol over HTTP for enterprise systems without weakening it: the API transports signed objects and never creates authority on behalf of a human.

## Requirements

### Requirement: The server and the OpenAPI document describe the same API
An implementation of the REST binding SHALL serve every operation of bindings/rest/openapi.yaml and answer with a status that document declares. Normative text: SPEC.md section 14.1.

#### Scenario: Coverage
- **WHEN** the reference server is exercised through every operation
- **THEN** the set of operations and statuses matches the document. Verified by `reference/test_rest.py`

### Requirement: No operation creates authority for a human
A service SHALL NOT sign a mandate, and SHALL reject a mandate, a revocation, a heartbeat or the resumption of a blocked mission submitted with an agent credential. Normative text: SPEC.md section 14.1.

#### Scenario: Agent submits a validly signed mandate
- **WHEN** an agent credential submits a mandate that a human signed
- **THEN** the service answers 403. Verified by `reference/test_rest.py`

#### Scenario: Agent revokes or sends a heartbeat
- **WHEN** an agent credential calls revoke or posts a heartbeat
- **THEN** the service answers 403. Verified by `reference/test_rest.py`

### Requirement: Proposals are idempotent on the mission id
Repeating the same signed request SHALL return the existing mission, and a different request under the same id SHALL be refused. Normative text: SPEC.md section 14.1.

#### Scenario: Same request twice
- **WHEN** the same signed request is posted twice
- **THEN** the second call returns the existing mission. Verified by `reference/test_rest.py`
