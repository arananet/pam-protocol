# audit-log Specification

## Purpose
Record every authorization event in a signed, hash-chained log, so that an edit, a removal or a reordering can be located by any verifier from the log alone.

## Requirements

### Requirement: Hash-chained, signed events
Every audit event SHALL carry the digest of the previous event and a signature, and a verifier SHALL report the positions where the chain breaks. Normative text: SPEC.md section 12.

#### Scenario: Intact chain
- **WHEN** an unaltered log is verified
- **THEN** no position is reported (AUD-001)

#### Scenario: Edited, removed or reordered events
- **WHEN** one event is edited, one is removed, or two are reordered
- **THEN** the broken positions are reported (AUD-002, AUD-003, AUD-004)

#### Scenario: Rewritten by an insider
- **WHEN** one event is rewritten and re-signed with the log key
- **THEN** the next link is reported as broken (AUD-005)
