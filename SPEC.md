# Physical Action Mandate Protocol (PAM), Specification v0.2 (Draft)

Status: Draft proposal, version 0.2.4, 2026-11-30. Author: Eduardo Arana (Arananet).
License target: specification text CC BY 4.0, reference code Apache 2.0.
This is a proposal, not an adopted standard.

## 1. Purpose

The name of this protocol is the Physical Action Mandate Protocol. PAM is its
abbreviation. The same three letters mean other things in security and
in robotics, so the full name is used wherever the protocol is
introduced, and in every title and package name.

A vendor-agnostic domain protocol for Physical AI in enterprise
environments. Each robot vendor exposes its own SDK, API and, increasingly,
its own MCP server. This protocol defines the shared domain semantics that
let an enterprise converge multiple vendors into one ecosystem: one
discovery profile, one skill model, one mission lifecycle, one evidence
format and one authorization object for physical action.

It is NOT a transport protocol and NOT an MCP profile. It is a domain
protocol, transport-agnostic, with bindings:

- Binding 1: HTTP/REST (primary, for enterprise systems)
- Binding 2: MCP (for AI agents, as tools)
- Binding 3: A2A (future, for agent-to-agent delegation)

Out of scope, by design: real-time control loops, joint-level commands,
safety functions. Those remain local to the robot, its controller and
independent safety systems. Over this protocol travel intent, state and
evidence. Never a control loop.

## 2. Landscape basis (checked 2026-11-29)

Re-checked by web search on 2026-11-29. Statements that something does
not exist mean that none was found, not that none exists. Items marked
(not re-checked) are carried over from v0.1.

- No vendor-agnostic enterprise control plane with a canonical robot
  skill model, agent access and a human-signed authorization object was
  found.
- Closest platform, InOrbit: more than 30 robot brands in its Connect
  ecosystem, and a live federated demonstration of eight vendors on one
  floor at Automate, June 2026. No MCP interface, canonical skill model
  or agent governance was found in its public material.
- Boston Dynamics Orbit exposes a REST API; the official bosdyn-orbit
  client, version 5.2.0, was read for the adapter in this repository.
  With Spot 5.2 (September 2026) Boston Dynamics announced the
  foundation for an MCP layer. No installable vendor MCP server was
  found. The announcement is known here from search coverage only: the
  original post could not be retrieved.
- Unitree publishes its SDK2 for Python as open source; commit 814556d
  was read for the adapter in this repository. It offers high-level
  motion calls, a stop, and telemetry with velocity and position, and
  no fleet or mission layer.
- Tesla: no public Optimus SDK, API, simulator or fleet interface was
  found. Known here from secondary sources only.
- No vendor-official MCP server was found for Unitree, Agility, Figure
  or AMR OEMs (not re-checked).
- Standards: VDA 5050 3.0 (released 2026, adds freely navigating
  robots), ISO 21423:2026 (first edition), MassRobotics and Open-RMF
  address communication between mobile robots, fleet managers and other
  systems. VDA 5050 and ISO 21423 state that safety is out of their
  scope; ISO 21423 also excludes navigation. None defines agent access
  or an authorization object signed by a human.
- Robot MCP servers are fragmented community wrappers (17 catalogued on
  2026-11-25) with no common tool schema (not re-checked).
- Anthropic's Model Hardware Standard (gated research preview, opened
  2026-08-27) standardizes per-device drivers for lab and manufacturing
  instruments: a device layer, not a fleet layer. It has no fleet
  convergence, no mission lifecycle across vendors and no human-signed
  authorization object. This protocol sits above device layers; a
  standardized device driver is one possible adapter endpoint. Known
  here from secondary coverage.

## 3. Conventions

The key words MUST, MUST NOT, REQUIRED, SHOULD, SHOULD NOT and MAY are to
be interpreted as described in RFC 2119 and RFC 8174 when, and only when,
they appear in capitals.

- Documents are JSON (RFC 8259) restricted to I-JSON (RFC 7493): no
  duplicate member names, numbers within IEEE 754 double precision.
- Timestamps are RFC 3339 in UTC with the Z suffix. A verifier compares
  instants, never strings.
- Identities are strings of the form kind:name. Registered kinds: human,
  agent, service, adapter, robot, operator. The kind carries authority:
  only a human identity counts as a mandate signer.
- Digests are strings of the form algorithm:lowercase-hex. sha256 is
  mandatory to implement. A digest of a document is always the digest of
  its canonical signed view (section 8).
- Zone identifiers are opaque strings. The slash is the only structure:
  a zone a/b lies inside zone a. A no-go zone covers everything inside it.
- Every Mission, PolicyDecision, Mandate, Evidence item, Revocation List
  and Audit Event carries pam_version, the exact protocol version it was
  produced under. Closed records are never rewritten to a newer version.
- Unknown members and unknown registry values are ignored (section 16),
  with one exception: where an unknown value would have to be turned into
  an authorization decision, the verifier MUST choose the most
  restrictive outcome. An unknown risk class is treated as high.

## 4. Core objects

JSON Schemas are normative. This section is a guide to them.

### 4.1 Operator Profile (discovery and trust)
Published by a fleet operator at
https://OPERATOR-HOST/.well-known/pam/operator-profile.json.
Declares: protocol versions supported, services and endpoints, bindings,
adapters with their conformance level, the key registry (section 8.4)
and the revocation list location. It is signed and sequence-numbered.

### 4.2 Robot
id, vendor, model, form_factor (amr | quadruped | humanoid | arm | other),
site, zone, state, battery, health, adapter_id, capability_refs.

### 4.3 Capability
Declared, not assumed: locomotion, terrain, sensors, payloads, tools,
environments the robot is qualified for, and skills with exact versions
and the digest of the Skill document the qualification refers to.

### 4.4 Skill and Skill Release
The enterprise contract. A bounded capability with inputs, outputs,
preconditions, required evidence and a risk class. Examples:
inspect_asset, read_gauge, detect_anomaly, transfer_component.

A Skill document at one exact version is a Skill Release. Its digest,
the skill_digest, is what policy decisions and mandates bind to. Models
are implementations, never interfaces: an agent calls a skill, never a
VLM, a VLA or a custom model directly.

Three skill implementation types, one contract:
- A. Deterministic: e.g. a pre-recorded inspection mission run by a
  vendor's fleet manager.
- B. Perception: VLMs and custom detectors. Input is media, output is a
  structured claim, never an action (section 11.2).
- C. Learned policy (VLA): assigned a goal plus constraints, executed
  locally in real time. The control plane never sends joint commands.
  The local safety controller holds an independent veto.

### 4.5 Model Manifest
REQUIRED for every model inside a release: model_id, version, type
(vlm | vla | detector | classical), provider, artifact_digest, allowed
runtime placement (robot | edge | cloud) and the data classes it may
see, modalities, latency budget, hardware requirements, qualification
evidence, confidence calibration, mandatory fallback on abstention,
drift monitoring.

No silent model swaps, enforced by digests: the manifest carries the
digest of the deployed model artifact, the Skill pins the digest of each
manifest, and the mandate pins the digest of the Skill. A different
model artifact therefore yields a different skill_digest, and the edge
refuses to run it under a mandate signed for the old one
(skill_release_mismatch). A model change is a new Skill Release and
requires requalification.

### 4.6 Mission, PolicyDecision, Physical Action Mandate, Evidence
Sections 5, 6, 7 and 11.

### 4.7 Revocation List, Supervision Heartbeat and Audit Event
Sections 8.5, 10.3 and 12.

## 5. Missions

### 5.1 The request and the mission
A Mission is the stateful transaction of this protocol: created from a
skill request, bound to one robot, one site and, when action is
required, one mandate.

A mission has an immutable part and a mutable part. The request view is
the immutable part: pam_version, id, skill_id, skill_version, site,
zone, target_asset, inputs, requested_by, created_at. The requester
signs the request view (request_signature). Everything else, including
state, is maintained by the Mission service.

The requester names no vendor and no robot. The Fleet service selects a
qualified robot by capability, location and battery and records
robot_id. That assignment is bound by the PolicyDecision and by the
mandate, not by the requester.

### 5.2 Lifecycle

| From | To | Condition |
| --- | --- | --- |
| proposed | approved | PolicyDecision is allow, or allow_with_mandate and a valid mandate exists |
| proposed | rejected | PolicyDecision is deny, or no mandate is signed |
| proposed, approved | cancelled | Withdrawn before dispatch |
| approved | dispatched | The adapter accepted the bundle: edge verification passed |
| approved | rejected | Edge verification failed |
| dispatched | running | The robot started the skill |
| dispatched | cancelled, failed | No movement occurred |
| running | blocked | Paused to a safe state (section 10.1) or waiting on a precondition |
| blocked | running | The cause cleared and the mandate is still valid. After an envelope violation or a revocation, only a human may resume |
| running | completed | All required evidence is recorded (section 10.2) |
| running, blocked | failed | The skill did not complete; the robot is in a known safe state |
| running, blocked | needs_recovery | The physical state is not known to be safe or restorable |

completed, failed, needs_recovery, rejected and cancelled are terminal.
No other transition is valid, and an implementation MUST refuse it.

### 5.3 Recovery
Physical recovery is not software rollback. needs_recovery requires a
human-defined recovery. An implementation MUST NOT retry a mission that
ended in failed or needs_recovery: a retry is a new mission, with a new
request, a new PolicyDecision and, when required, a new mandate.

A closed mission is an immutable record, together with its evidence.

## 6. Policy

### 6.1 PolicyDecision
The deterministic policy engine evaluation of one mission request: risk
class, mandate tier required, rules matched, decision and reasons. It
names the exact rule set that produced it (policy id, version, digest),
binds the request it evaluated (mission_digest), the robot assigned
(robot_id) and the Skill Release evaluated (skill_digest), and is signed
by the policy engine.

No language model takes part in the evaluation. The same inputs and the
same policy digest MUST produce the same decision.

### 6.2 Tier floor
A policy may be stricter than this table. It MUST NOT be weaker, and the
edge enforces the floor independently (section 9, step 5), so a
misconfigured or compromised policy engine cannot lower it.

| Skill risk class | Deterministic | Perception or learned policy |
| --- | --- | --- |
| read_only | none (T0) | none (T0) |
| low | T1 | T2 |
| medium | T2 | T2 |
| high, or unknown | T3 | T3 |
| prohibited | deny | deny |

## 7. Physical Action Mandate

The authorization object for physical action, the digital counterpart of
a plant Permit to Work.

Fields: issuer, authorized agent identity, robot_id, skill and exact
skill version, skill_digest, site and zone, target asset, limits (max
speed, payload, no-go zones, time window), evidence required to close,
tier, binding, issued_at, expires_at, supervision, signers.

### 7.1 Tiers

| Tier | Meaning | Signers | Binding |
| --- | --- | --- | --- |
| T0 | Read-only | No mandate. A signed PolicyDecision is still required | none |
| T1 | Low risk, deterministic | One human, once: the policy owner signs a standing mandate | standing |
| T2 | Medium | One human, per mission | mission |
| T3 | High | Two distinct humans, per mission, validity of at most 3600 seconds, and a named supervisor who proves presence at least every 60 seconds (section 10.3) | mission |
| Prohibited | An agent never initiates these actions | Not applicable | Not applicable |

### 7.2 Binding
- A mission-bound mandate carries mission_id, mission_digest,
  policy_decision_id and policy_decision_digest. It authorizes exactly
  that request as evaluated by exactly that decision, once. Dispatch
  consumes it.
- A standing mandate is T1 only. It authorizes any mission that falls
  inside its scope (robot, skill release, site, zone, agent, limits,
  window) and whose signed PolicyDecision requires T1. Each mission is
  still dispatched at most once.

### 7.3 Properties
1. Verified at the edge. The adapter or the robot runs section 9 before
   any movement. Loss of the control plane means a safe state, never
   blind continuation. Fail-safe, not fail-open.
2. Continuous. Telemetry during the mission is checked against the
   mandate envelope (section 10.1).
3. Tiered (section 7.1), with a floor no policy can lower (section 6.2).
4. Separation of duties: the agent proposes, the policy engine
   evaluates, a human signs, the edge verifies. These are four distinct
   identities with four distinct keys, and the edge checks that they are
   distinct. No actor self-approves.
5. Immutable. Every member except signers and status is covered by every
   signature. status is an informative view kept by the service. A
   verifier MUST NOT rely on it: validity comes from the signatures, the
   clock and the revocation list.

## 8. Signatures and trust

### 8.1 Canonical form
The canonical form of a JSON value is defined by RFC 8785 (JSON
Canonicalization Scheme). The signed view of a document is the document
without its unsigned members:

| Object | Unsigned members | JWS typ |
| --- | --- | --- |
| Mission | everything outside the request view (section 5.1) | pam-mission-request+jws |
| PolicyDecision | signature | pam-policy-decision+jws |
| Mandate | signers, status | pam-mandate+jws |
| Evidence | signature | pam-evidence+jws |
| Operator Profile | signature, previous_anchor_signature | pam-operator-profile+jws |
| Revocation List | signature | pam-revocation-list+jws |
| Audit Event | signature | pam-audit-event+jws |
| Supervision Heartbeat | signature | pam-supervision-heartbeat+jws |

Extension members (section 16) are part of the signed view, except on a
Mission, where only the request view is signed.

### 8.2 Signature format
A signature is a JWS (RFC 7515) in compact serialization with a detached
payload: BASE64URL(protected header), two dots, BASE64URL(signature).
The payload is the canonical form of the signed view. The protected
header carries exactly:

- alg: EdDSA with Ed25519 (RFC 8037, RFC 8032) is mandatory to
  implement. Other JWS algorithms may be registered. A verifier MUST
  reject an algorithm it does not implement and MUST NOT accept none.
- typ: the value from the table above. It prevents a signature over one
  object type from being presented as another.
- kid: the key identifier in the Operator Profile.
- identity and signed_at: the same values as in the signature entry.

A signature entry is the object identity, kid, signed_at, signature. It
is valid only if the header matches the entry, the entry identity is the
identity registered for that key, and the JWS verifies.

Any conforming JOSE library can produce and verify these signatures.
The protocol defines no cryptography of its own.

### 8.3 Digests
The digest of a document is sha256 over the canonical form of its signed
view. Bindings between objects (mission_digest, policy_decision_digest,
skill_digest, the audit chain) use this digest.

### 8.4 Keys and the Operator Profile
The Operator Profile is the key registry. Each key declares: kid, alg,
the public key as a JWK (RFC 7517), the single identity it belongs to,
its purposes, a validity period (not_before, not_after) and a status.
A mandate signing key also declares max_tier, the highest tier it may
sign, and MAY be restricted to a list of sites.

Purposes: profile_signing, revocation_signing, mission_request_signing,
policy_decision_signing, mandate_signing, evidence_signing,
audit_signing, supervision. A verifier MUST reject a signature made with a key that
does not hold the purpose the signature needs, that is outside its
validity period at signed_at, or that is revoked.

Trust anchor: the Operator Profile is signed with a profile_signing key
that every edge verifier pins out of band, at commissioning. A verifier
MUST reject a profile whose signature does not verify under the pinned
key, whose sequence is lower than the highest it has accepted, or that
has expired. The profile MUST be served over TLS, but TLS is not the
trust mechanism: the signature is.

Key custody (non-normative): the protocol fixes the verification
contract, not the key store. Human signing keys belong in hardware
authenticators or an enterprise PKI bound to the identity provider;
service keys in an HSM or a vault; the profile signing key offline. An
agent runtime MUST NOT be able to reach a mandate signing key.

### 8.5 Revocation
The operator publishes a Revocation List: sequence-numbered, signed with
a revocation_signing key, listing revoked mandates and revoked keys,
with issued_at and next_update. next_update minus issued_at MUST NOT
exceed revocation.max_age_s of the Operator Profile.

A verifier MUST hold a list that verifies, whose sequence is not lower
than the highest it has accepted, and with issued_at <= now <
next_update. Otherwise it has no revocation information and MUST refuse
to start movement. next_update is therefore the precise meaning of loss
of the control plane: it bounds how long an edge may act on its own.

### 8.6 Trust anchor rotation
The pinned profile_signing key is replaced without visiting every
robot, by a profile that both keys sign.

A rotation profile is an Operator Profile whose signature is made with
a new key. It MUST:

- list the new key in signing_keys, active, with the profile_signing
  purpose and a validity period that covers signed_at;
- carry previous_anchor_signature, a signature by the currently pinned
  key over the same signed view (the profile without signature and
  without previous_anchor_signature);
- carry the same operator identity in both signatures;
- have a sequence strictly higher than the highest the verifier has
  accepted.

A verifier that accepts a rotation profile pins the new key, durably,
before it accepts anything else. From then on the old key no longer
vouches for a profile. Rotations are followed one at a time: a verifier
that missed one must obtain the intermediate profile, so an operator
MUST keep every rotation profile available.

Rotation is for planned replacement. It does not recover from a
compromised anchor: whoever holds the pinned key can rotate to a key of
their own. A compromised anchor is replaced out of band, at the robot.

## 9. Edge verification

Before any movement, the adapter or the robot receives a dispatch
bundle: the Mission, its PolicyDecision and, unless the required tier is
none, the Mandate. It MUST run the steps below and MUST NOT move unless
every step passes. A verifier MAY stop at the first failure or report
all of them; it MUST report at least one code. Any error while
processing the bundle is a failure (malformed).

1. Trust material. The clock is synchronized (clock_untrusted). The
   Operator Profile verifies under the pinned anchor, or is a valid
   rotation from it (profile_untrusted, sections 8.4 and 8.6).
   A fresh Revocation List verifies (revocation_unavailable).
2. Versions. Every document was produced under a supported
   major.minor version (unsupported_version).
3. Request. request_signature is valid, made with a
   mission_request_signing key, by the identity in requested_by. The
   mission names this robot and this site (scope_mismatch) and has not
   been dispatched before (replayed).
4. Policy decision. The signature is valid, made with a
   policy_decision_signing key, by the identity in evaluator, which is
   not the requester (self_approval). mission_id and mission_digest
   match the request (binding_mismatch). robot_id matches. decision is
   not deny (policy_denied).
5. Skill release. The Skill installed at the edge for this skill id and
   version has the digest in the decision (skill_release_mismatch), and
   the required tier is not below the floor of section 6.2 for that
   skill (tier_insufficient). If the required tier is none, verification
   ends here.
6. Mandate. It is semantically valid (mandate_invalid): window ordered,
   expiry not before the window ends, T3 validity within 3600 seconds
   with a supervisor and a heartbeat age of 1 to 60 seconds, standing
   only for T1. Its tier is not below
   the required tier (tier_insufficient). A mission-bound mandate
   matches mission_id, mission_digest, policy_decision_id and
   policy_decision_digest (binding_mismatch). issuer, robot, skill,
   skill version, site, zone, authorized agent and target asset match
   the mission and this robot (scope_mismatch). skill_digest matches.
7. Signers. Every signature entry is valid, made with a mandate_signing
   key whose max_tier covers the mandate tier and whose sites, if any,
   include the mandate site (key_unknown, key_revoked,
   key_not_authorized, signature_invalid). An invalid entry fails the
   mandate; it is not skipped. No signer is the requester, the
   authorized agent or the policy evaluator (self_approval). The number
   of distinct human identities with a valid signature meets the tier
   (signer_count).
8. Time. issued_at and the window start are not in the future
   (not_yet_valid). now is before expires_at and before the window end
   (expired). There is no tolerance: the edge clock is authoritative.
   For T3, the edge holds a valid Supervision Heartbeat no older than
   the mandate allows (supervision_lost, section 10.3).
9. Revocation and single use. The mandate is not on the revocation list
   (revoked). A mission-bound mandate has not been consumed (replayed).

On success the edge records the mission as dispatched and a
mission-bound mandate as consumed, durably, before it moves.

Failure codes are a registry. An implementation MUST use these codes in
the REST binding, the MCP binding and the audit log:

clock_untrusted, profile_untrusted, revocation_unavailable,
unsupported_version, malformed, key_unknown, key_revoked,
key_not_authorized, signature_invalid, self_approval, signer_count,
binding_mismatch, policy_denied, tier_insufficient, mandate_invalid,
scope_mismatch, skill_release_mismatch, not_yet_valid, expired,
supervision_lost, revoked, replayed.

## 10. During and after the mission

### 10.1 Continuous enforcement
While the mission runs, the edge MUST pause to a safe state when any of
these holds, and report the code:

- speed_limit, payload_limit: telemetry exceeds a mandate limit.
- no_go_zone: the robot is inside a no-go zone.
- zone_left: the robot is outside the mandate zone.
- expired: the mandate or its window ended.
- revoked: a newer Revocation List revokes the mandate.
- revocation_unavailable: the list held by the edge passed next_update
  and no newer one arrived.
- supervision_lost: T3 only, no valid heartbeat within the allowed age.
- telemetry_lost: the edge has no current telemetry to check the limits
  against. It MUST NOT continue blind.

A pause moves the mission to blocked. Resuming after any of these codes
requires a human decision. The safe state itself is defined by the
robot and its independent safety systems, outside this protocol.

### 10.2 Closure
A mission MUST NOT move to completed unless evidence of every kind in
the mandate evidence_required list is recorded. Otherwise it closes as
failed or needs_recovery.

### 10.3 Active supervision (T3)
A T3 mandate names a supervisor and heartbeat_max_age_s, between 1 and
60. While the mission may move, the supervisor sends Supervision
Heartbeats: mandate_id, supervisor, at, signed with a key that holds the
supervision purpose.

A heartbeat is valid when its signature verifies, its supervisor is the
one named in the mandate, its mandate_id is this mandate, its signed_at
equals at, and at is not in the future. The edge MUST hold a valid
heartbeat no older than heartbeat_max_age_s before it starts movement
and at every moment while it moves. Otherwise: supervision_lost, and a
pause to a safe state.

A heartbeat is evidence that a human is present. It is not a command
and carries nothing the robot acts on, so it does not bring a control
loop into the protocol. The supervisor MAY be one of the signers. It
MUST NOT be the authorized agent.

## 11. Evidence and models

### 11.1 Evidence integrity
One format for all vendors: media references, sensor readings,
structured claims, telemetry summary. Every evidence item carries
provenance: robot_id, sensor, skill release, adapter, model id and
version when a model produced it, and a timestamp.

- Every raw artifact is listed in artifacts with the sha256 digest of
  its exact bytes. Every entry of media_refs MUST have an artifact.
  provenance.artifact_hash is the digest of the canonical form of the
  artifacts array.
- The adapter that produced the evidence signs it with its
  evidence_signing key. The signer identity MUST be adapter: followed by
  provenance.adapter_id.
- Raw media is always preserved. Derived data never replaces it.

### 11.2 Claims
A model output is a claim, not a fact. A claim records its confidence
and the threshold of the skill that produced it.

- confidence at or above threshold: status accepted.
- confidence below threshold: status unverified. The capture is retaken
  or the claim is escalated to a human. It MUST NOT be recorded as
  accepted.
- An unverified claim becomes accepted or rejected only through a human
  review record (reviewer, reviewed_at, decision) inside the claim.

### 11.3 Model scenarios
1. Quadruped + VLM gauge reading: the VLM returns a reading with confidence
   0.82 against a skill threshold of 0.90. The claim stays unverified:
   the capture is retaken or escalated to a human. Raw photo kept.
2. Edge-managed robot + custom detector: a site-specific thermal anomaly model
   runs on an edge gateway, offline. Evidence syncs when connectivity
   returns. The mandate can only start while the revocation list held at
   the edge is fresh (section 8.5).
3. Arm or humanoid + VLA: transfer_component is assigned with
   constraints; the VLA executes locally; safety is independent of the
   model; failure ends in needs_recovery.
4. Model chain: a custom detector flags an anomaly, a VLM describes and
   contextualizes it, the agent proposes the next skill, the policy gate
   decides whether a mandate is required.

## 12. Audit log

Every mission request, PolicyDecision, mandate signature, edge
verification result, revocation, state change, envelope violation and
evidence record MUST be appended to an audit log as an Audit Event:
seq, at, type, actor, subject (kind, id, digest), prev, signature.

- seq starts at 0 and increases by one.
- prev is the digest of the canonical form of the previous event,
  signature included. For seq 0 it is sha256 followed by 64 zeros.
- Each event is signed with an audit_signing key.

Editing, removing or reordering events breaks the chain at a position
any verifier can compute from the log alone. The operator SHOULD export
the digest of the latest event at regular intervals to a system outside
its own control, so that truncating the tail of the log is also
detectable. Events are never deleted or rewritten; retention periods
are a deployment decision.

## 13. Vendor adapters and conformance

An adapter translates between this protocol and one vendor stack, and
declares which conformance level it meets.

- L0: read-only (robots, capabilities, status, evidence).
- L1: deterministic skills under mandate.
- L2: perception skills (VLM / custom models) with Model Manifests.
- L3: learned policy skills (VLA), strictest qualification.

An adapter at L1 or above MUST implement sections 8 to 12 and MUST pass
every vector in conformance/vectors/ (canonical form, edge verification,
continuous enforcement, audit chain). The vectors are language-neutral
JSON. Two verifiers in this repository pass them: tools/pam.py (Python)
and conformance/node/verify.mjs (Node.js), with no shared code.

An adapter that cannot bring its robot to a safe state MUST NOT start
it. If the vendor interface offers no stop, the adapter obtains one
below it (for example at the robot SDK) or stays at L0.

If the vendor system cannot be reached before dispatch, nothing is
consumed and the mission stays approved. If contact is lost after the
dispatch request was sent, the outcome is unknown and the mission ends
in needs_recovery.

An adapter MUST refuse, before it starts, a local routine that commands
more than the mandate allows.

In this repository there are two adapters, each named after the system
it talks to: adapters/orbit/ drives a vendor's fleet manager through
that vendor's own client library, and adapters/unitree/ drives a
quadruped through its vendor's SDK over DDS, enforcing the speed limit
from the robot's own telemetry. Both are tested against local stand-ins,
not real systems. reference/server.py implements the REST binding of
section 14.1.

An adapter MUST NOT expose vendor low-level primitives (joint commands,
raw velocity) to agents through this protocol. It composes them into
qualified skills locally.

Two shapes of vendor stack, and the adapter each one needs:
- Fleet-first (top-down): the vendor offers a fleet manager with an API
  for missions, fleet state and captured data. The canonical skill maps
  to a mission pre-recorded in that fleet manager.
- Robot-first (bottom-up): the vendor offers a robot SDK and no fleet
  manager. The adapter is an edge agent over that SDK. Low-level
  primitives such as stand_up, walk_with_velocity or move_joints must
  never be exposed to agents through this protocol.

Worked example, skill inspect_asset(asset, captures=[photo, thermal]):
the agent names no vendor. The registry selects a qualified robot by
capability, location and battery. One robot executes through its
vendor's fleet manager; another through its edge adapter. Both return
the same Evidence object, under the same mandate rules and the same
audit trail.

## 14. Bindings

The protocol is transport-agnostic. Transport authentication identifies
the caller; it never replaces an object signature.

### 14.1 REST (primary)
Defined in bindings/rest/openapi.yaml (OpenAPI 3.1). Summary:

- Discovery: the well-known Operator Profile, the Revocation List.
- Fleet: robots, capabilities, skills. Read-only.
- Missions: propose (a signed request, idempotent on the mission id),
  read, cancel, read the PolicyDecision, read the dispatch bundle.
- Mandates: submit a mandate that was signed on the device of the
  human, read, revoke.
- Adapters: report state transitions with verification codes, submit
  signed evidence, read the latest supervision heartbeat.
- Supervision: the named supervisor of a T3 mission posts heartbeats.
- Audit: read events in sequence.

Errors use application/problem+json (RFC 9457) with a code member from
the registry of section 9 where one applies.

A service MUST NOT offer an operation that creates a mandate signature
on behalf of a human, and MUST reject a mandate, a revocation, a
heartbeat, a review or the resumption of a blocked mission submitted
with an agent credential.

reference/server.py implements every operation of the document, and
reference/test_rest.py checks, over HTTP, that the server and the
document describe the same API.

### 14.2 MCP (agents)
An MCP server that exposes this protocol to agents offers tools for
exactly these operations: list robots, read capabilities, list skills,
propose a mission, read a mission and its PolicyDecision, read
evidence, cancel a mission the agent proposed. It acts with the
credential of the agent.

It MUST NOT offer a tool that signs or submits a mandate, evaluates or
overrides policy, revokes, reviews a claim, resumes a blocked mission
or reaches a vendor primitive. A model output is never an
authorization.

### 14.3 A2A (future)
Agent-to-agent delegation. A delegated agent proposes under its own
identity; delegation never transfers the ability to sign.

## 15. Threat model

| Threat | What the protocol does | What remains |
| --- | --- | --- |
| Agent compromised or prompt-injected | It can only propose. It holds no key that signs a decision or a mandate, and the edge rejects self-approval | Plausible but harmful proposals that a human then signs |
| Control plane compromised | It cannot forge a request, a decision or a mandate. Replays are rejected by single use and sequence numbers | It can withhold or delay: availability, not safety |
| Policy engine compromised | The edge enforces the tier floor. T2 and T3 still need human signatures | T1 standing mandates and T0 reads inside their scope |
| One human signing key compromised | Revocation List. Keys are limited by tier and site. T3 needs a second human | T2 missions until the key is revoked |
| Stolen or copied mandate | Bound to robot, skill release, mission and policy decision. Single use. Short validity | None known |
| Silent model swap | Digest chain from model artifact to mandate | A swap by whoever also controls the adapter |
| Evidence altered after capture | Artifact digests, adapter signature, audit chain | Capture-time deception of the sensor itself |
| Audit log rewritten | Hash chain and signatures locate the change | Tail truncation unless the head is anchored outside the operator |
| Clock manipulation at the edge | Verification refuses an untrusted clock | A trusted but wrong time source |
| Adapter or edge compromised | Nothing. It is the enforcement point | Independent safety systems, adapter qualification |
| Operator root key compromised | Nothing. It is the trust anchor, and rotation (section 8.6) only serves planned replacement | Offline custody, re-commissioning of anchors at the robot |
| Approval fatigue | The mandate states scope, limits and the decision it rests on | A human who signs without reading |

This protocol is not a safety function and makes no functional safety
claim. Safety-rated behavior stays in the robot and its independent
safety systems.

## 16. Versioning and extensibility

Versioning:
- There is one version number, MAJOR.MINOR.PATCH. The specification, the
  CHANGELOG, the pam_version written into documents, the REST binding
  and both packages carry the same one. Schema $id URIs carry
  MAJOR.MINOR: https://pam.arananet.net/schemas/vMAJOR.MINOR/
- Compatibility is decided by MAJOR.MINOR. A verifier that supports 0.2
  accepts documents produced under any 0.2 patch, and compares nothing
  else.
- A patch release adds optional members, clarifications and tooling. A
  document valid under one patch stays valid under every later patch of
  the same minor version.
- Within a minor version a published schema changes only by adding
  optional members. Anything else is a new MAJOR.MINOR directory.
- From 1.0.0, minor versions are additive and backward compatible: new
  optional fields, new registry values, new extension points. Before
  1.0.0 a minor version may add required members when an authorization
  gap demands it; the CHANGELOG states every such change.
- Major versions may break compatibility and are negotiated, never
  assumed: the Operator Profile declares every protocol version it
  supports, and peers agree on one before exchanging missions.
- A verifier MUST reject a document produced under a MAJOR.MINOR it
  does not support. It never guesses.

Extensibility (by design, at defined points only):
- Namespaced extension fields: any core object may carry extension
  objects under a reverse-domain key (e.g. "net.vendor.example": {...}).
  Extensions never redefine core fields.
- Must-ignore rule: a consumer that meets an unknown extension or an
  unknown registry value ignores it and processes the rest. Unknown
  content never fails a document by itself.
- Open registries, not closed enums: form factors, evidence kinds,
  sensor types, key purposes, audit event types and failure codes are
  registry values. New values are added by proposal, without a protocol
  release. Values that carry authority (tier, decision, mission state,
  binding) are closed and change only with a protocol version.
- Capability-driven growth: a vendor exposes a new ability by declaring
  a new Capability or Skill, not by changing the protocol.
- Safety boundary: extensions may add data, never authority. No
  extension can widen a mandate, lower a risk class or bypass the
  policy gate. If an extension would change an authorization decision,
  it belongs in a new major version, not in an extension.

## 17. Publication and governance model

Published as a community JSON standard: a vendor-neutral JSON format,
developed in public, with JSON Schemas as the canonical source of truth.
The adapter/consumer translation model reduces integration effort from
sources x consumers to adapters + consumers: each vendor translates once
into the canonical schema, and each consumer integrates once against it.

- Normative source of truth: JSON Schemas with stable $id URIs for every
  core object.
- Specification text under CC BY 4.0; reference tooling and code under
  Apache 2.0.
- Built only on open standards (JSON Schema, RFC 8785, JOSE, OpenAPI).
  No component requires a specific vendor, cloud or model provider.
- Validators, conformance vectors and a public changelog from day one.
- Security reports follow SECURITY.md. Contributions follow
  CONTRIBUTING.md.
- openspec/specs/ indexes each requirement of this document with the
  conformance vectors or tests that prove it. This document and the
  schemas remain normative.
- The verifiers are packaged for use without this repository:
  physical-action-mandate for Python and for Node.js.
- This is an independent project, not affiliated with, sponsored by or
  endorsed by any vendor. Company and product names are trademarks of
  their owners. They appear in section 2, to describe the landscape, and
  in the documentation of each adapter, to identify the system it talks
  to.
- Governance: public issues and proposals, maintainer review, semantic
  versioning. Formal standardization (foundation or SDO) is a later step
  that follows adoption, not a prerequisite.

## 18. Non-goals

- Replacing ROS 2, DDS, VDA 5050 or any vendor API.
- Real-time or safety-rated communication.
- A robot app store or skill marketplace (possible future layer).

## 19. Known limitations and open questions

Stated plainly, so that nobody mistakes this draft for more than it is.

- No field test. Both adapters send real requests through the vendors'
  own client code, but only local stand-ins have answered them. Nothing
  here has driven a real fleet manager or a real robot.
- The robot SDK adapter (adapters/unitree/) enforces speed from
  telemetry and, given a zone_of function, zones. Payload is not
  measured. Its reaction time was measured against a stand-in on one
  machine, not on a real link.
- The fleet manager API used by adapters/orbit/, as far as the vendor
  client shows, offers neither telemetry during a run nor a stop. That
  adapter therefore enforces the time, revocation and supervision
  limits only, delegates
  the stop to the integrator, and is below L1 until speed and zone are
  enforced at the robot.
- One author. The second verifier covers sections 8, 9, 10 and 12, and
  was written by the same author from the same text. It removes
  ambiguity from the specification; it is not independent adoption.
- The reference server keeps everything in memory and uses a static
  token table in place of an identity provider.
- Heartbeats and revocation lists are polled. There is no push or
  streaming binding yet.
- Trust anchor rotation is defined, but no binding yet serves the
  intermediate rotation profiles to a verifier that missed one.
- Spatial model: zones are opaque strings with a slash hierarchy. No
  coordinate frames, no geometry.
- Confidentiality: evidence is signed, not encrypted. Access control,
  retention and personal data in imagery are left to the deployment.
- Audit anchoring to an external transparency service is recommended,
  not specified.
- Binding of human keys to an identity provider or to hardware
  authenticators is a deployment matter, not a protocol feature.
- Only EdDSA is defined. The algorithm member allows post-quantum
  signatures to be registered; none is.
- No mapping to functional safety or AI regulation has been made.
- Relationship mapping to ISO 21423 fleets for AMR-only deployments.
