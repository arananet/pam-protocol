# edge-verification Specification

## Purpose
Decide, at the adapter or the robot and before any movement, whether a mission may start: the whole chain of request, policy decision and mandate must hold, or nothing moves.

## Requirements

### Requirement: Movement requires the whole chain
The edge SHALL permit movement only when the signed request, the signed PolicyDecision and, where a tier requires it, the mandate all verify and bind to each other. Normative text: SPEC.md section 9.

#### Scenario: Valid bundles at every tier
- **WHEN** a complete bundle is presented for T0, T1, T2 or T3, on either vendor, including a perception skill
- **THEN** the verifier reports no failure code (EV-001, EV-002, EV-003, EV-004, EV-005, EV-006)

### Requirement: Fail closed on anything unexpected
The edge SHALL refuse a bundle it cannot process, a document from an unsupported major or minor version, and any verification made with an untrusted clock. Normative text: SPEC.md sections 9, steps 1 and 2, and 16.

#### Scenario: Malformed document
- **WHEN** a mandate lacks a required member
- **THEN** the verifier reports `malformed` (EV-105)

#### Scenario: Earlier patch of a supported version
- **WHEN** a mandate was produced under an earlier patch of a minor version the verifier supports
- **THEN** the bundle verifies, because compatibility is decided by major and minor only (EV-009)

#### Scenario: Unsupported version
- **WHEN** a mandate was produced under an unsupported major version
- **THEN** the verifier reports `unsupported_version` (EV-163)

#### Scenario: Untrusted clock
- **WHEN** the edge clock is not synchronized
- **THEN** the verifier reports `clock_untrusted` (EV-160)

### Requirement: Separation of duties
The edge SHALL require the number of distinct human signers the tier demands, and SHALL reject a mandate signed by the requester, the authorized agent or the policy evaluator. Normative text: SPEC.md sections 7.3 and 9, step 7.

#### Scenario: Too few distinct humans
- **WHEN** a T3 mandate has one signer, or is signed twice by the same human
- **THEN** the verifier reports `signer_count` (EV-110, EV-111)

#### Scenario: Self-approval
- **WHEN** the proposing agent, a human who proposed the mission, or the policy engine signs the mandate
- **THEN** the verifier reports `self_approval` (EV-112, EV-113, EV-114)

### Requirement: A mandate authorizes one request and one decision
The edge SHALL reject a mission-bound mandate whose mission or policy decision digests differ from the documents presented. Normative text: SPEC.md sections 7.2 and 9, steps 4 and 6.

#### Scenario: Mandate for another mission, or request changed afterwards
- **WHEN** a mandate signed for another mission is presented, or the request is re-signed with different inputs after the decision
- **THEN** the verifier reports `binding_mismatch` (EV-130, EV-131)

### Requirement: Policy decides, and the floor holds
The edge SHALL refuse a denied mission whatever mandate accompanies it, SHALL require a mandate of at least the tier the decision demands, and SHALL enforce the tier floor of the skill independently of the policy engine. Normative text: SPEC.md sections 6.2 and 9, steps 4 and 5.

#### Scenario: Denied by policy
- **WHEN** the policy decision is deny, with or without naming a tier, and a signed mandate is presented
- **THEN** the verifier reports `policy_denied` (EV-132, EV-139)

#### Scenario: Tier too low or mandate missing
- **WHEN** the mandate tier is below the required tier, no mandate is presented, or a standing mandate is used for a T2 mission
- **THEN** the verifier reports `tier_insufficient` (EV-133, EV-135, EV-136)

#### Scenario: Policy engine below the floor
- **WHEN** a signed decision assigns no mandate to a medium risk skill
- **THEN** the verifier reports `tier_insufficient` (EV-134)

### Requirement: Mandate semantic validity
The edge SHALL reject a mandate that is standing above T1, a T3 mandate valid for more than 3600 seconds, and a T3 mandate that allows a heartbeat age above 60 seconds. Normative text: SPEC.md sections 7.1 and 9, step 6.

#### Scenario: Invalid mandate
- **WHEN** a standing mandate claims T2, a T3 mandate lasts more than one hour, or a T3 mandate allows a heartbeat age of 600 seconds
- **THEN** the verifier reports `mandate_invalid` (EV-137, EV-138, EV-176)

### Requirement: Scope
The edge SHALL reject a bundle that names another robot, skill version, zone, agent, target asset or operator than the mission and the robot verifying it. Normative text: SPEC.md section 9, steps 3 and 6.

#### Scenario: Wrong robot
- **WHEN** a bundle for another robot is presented, or the mandate names another robot
- **THEN** the verifier reports `scope_mismatch` (EV-140, EV-141)

#### Scenario: Wrong skill version, zone, agent, asset or operator
- **WHEN** the mandate names another skill version, zone, agent, target asset or issuer
- **THEN** the verifier reports `scope_mismatch` (EV-142, EV-143, EV-144, EV-145, EV-146)

### Requirement: The installed Skill Release is the one that was evaluated
The edge SHALL refuse to run a skill whose installed release has a different digest from the one in the policy decision and the mandate. Normative text: SPEC.md sections 4.5 and 9, step 5.

#### Scenario: Silent model swap
- **WHEN** a model is swapped at the edge without a new Skill Release
- **THEN** the verifier reports `skill_release_mismatch` (EV-147)

### Requirement: Time
The edge SHALL refuse a mandate whose window has not started or that has expired, with no tolerance. Normative text: SPEC.md section 9, step 8.

#### Scenario: Expired or not yet valid
- **WHEN** the mandate has expired, or its window starts in the future
- **THEN** the verifier reports `expired` or `not_yet_valid` (EV-150, EV-151)

### Requirement: Revocation and single use
The edge SHALL refuse a revoked mandate, a mission-bound mandate that was already consumed, and a mission that was already dispatched. Normative text: SPEC.md section 9, step 9.

#### Scenario: Revoked
- **WHEN** the mandate is on the Revocation List
- **THEN** the verifier reports `revoked` (EV-152)

#### Scenario: Replayed
- **WHEN** a consumed mandate, or a mission already dispatched under a standing mandate, is presented again
- **THEN** the verifier reports `replayed` (EV-157, EV-158)

### Requirement: A T3 mission starts only with a live supervisor
For T3 the edge SHALL hold a valid Supervision Heartbeat from the named supervisor, for this mandate, no older than the mandate allows, before it starts movement. Normative text: SPEC.md sections 9, step 8, and 10.3.

#### Scenario: No heartbeat or a stale one
- **WHEN** no heartbeat is held, or it is older than the mandate allows
- **THEN** the verifier reports `supervision_lost` (EV-170, EV-171)

#### Scenario: Heartbeat from the wrong human or for another mandate
- **WHEN** the heartbeat is signed by another human, signed with another key, or issued for another mandate
- **THEN** the verifier reports `supervision_lost` (EV-172, EV-173, EV-174)

#### Scenario: Heartbeat dated in the future
- **WHEN** the heartbeat carries a time later than the edge clock
- **THEN** the verifier reports `supervision_lost` (EV-175)
