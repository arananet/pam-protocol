# evidence-and-claims Specification

## Purpose
Make evidence verifiable after the fact and keep model output in its place: raw artifacts are hashed and signed by the adapter, and a model claim is never recorded as fact on its own.

## Requirements

### Requirement: Evidence is signed and its artifacts are hashed
Evidence SHALL list every raw artifact with the digest of its exact bytes and SHALL be signed by the adapter that produced it. Normative text: SPEC.md section 11.1.

#### Scenario: Evidence altered after signing
- **WHEN** an artifact digest is changed after the adapter signed the evidence
- **THEN** the service refuses it. Verified by `reference/test_rest.py`

### Requirement: A claim below its threshold is not a fact
A claim with confidence below the skill threshold SHALL stay unverified, and SHALL become accepted only through a human review record. Normative text: SPEC.md section 11.2.

#### Scenario: Low-confidence claim
- **WHEN** a model returns a reading with confidence 0.82 against a threshold of 0.90
- **THEN** the claim is unverified, and recording it as accepted without a review is an error. Verified by `tools/demo_flow.py`
