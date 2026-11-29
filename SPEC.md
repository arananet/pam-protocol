# PAM: Physical Action Mandate Protocol, Specification v0.1 (Draft)

Status: Draft proposal, 2026-11-29. Author: Eduardo Arana (Arananet).
License target: specification text CC BY 4.0, reference code Apache 2.0.
This is a proposal, not an adopted standard.

## 1. Purpose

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

## 2. Landscape basis (verified 2026-11-29)

- No vendor-agnostic, MCP-native enterprise control plane with a canonical
  robot skill model and governance exists as of late 2026.
- Closest platform, InOrbit (30+ brands, federated 8 vendors in June 2026),
  exposes no MCP in public docs and has no canonical skill model or agent
  governance.
- Boston Dynamics Orbit is REST only. No vendor-official MCP server was
  found for Boston Dynamics, Unitree, Agility, Figure or AMR OEMs.
- Standards (VDA 5050 3.0, MassRobotics, ISO 21423:2026, Open-RMF) cover
  wheeled AMRs only, exclude safety and navigation, and say nothing about
  legged/humanoid/inspection robots or agent access.
- Robot MCP servers are fragmented community wrappers (17 catalogued on
  2026-11-25) with no common tool schema.
- Anthropic's Model Hardware Standard (research preview, August 2026)
  standardizes per-device drivers for lab and manufacturing instruments:
  a device layer, not a fleet layer. It has no fleet convergence, no
  mission lifecycle across vendors and no human-signed authorization
  object. This protocol sits above device layers; a standardized device
  driver is one possible adapter endpoint.

## 3. Core objects

### 3.1 Operator Profile (discovery)
Published by a fleet operator at a well-known location.
Declares: protocol version and supported versions, services (Fleet,
Mission, Evidence), skill capabilities offered, bindings and endpoints,
signing keys.

### 3.2 Robot
id, vendor, model, form_factor (amr | quadruped | humanoid | arm | other),
site, zone, state, battery, health, adapter_id, capability_refs.

### 3.3 Capability
Declared, not assumed: locomotion, terrain, sensors, payloads, tools,
environments the robot is qualified for, skills with exact versions.

### 3.4 Skill
The enterprise contract. A bounded capability with inputs, outputs,
preconditions, required evidence and a risk class. Examples:
inspect_asset, read_gauge, detect_anomaly, transfer_component.
A skill is implemented by exactly one Skill Release (see 3.5).

### 3.5 Skill Release and Model Manifest
Models are implementations, never interfaces. An agent calls a skill,
never a VLM, a VLA or a custom model directly.

Three skill implementation types, one contract:
- A. Deterministic: e.g. a Spot Autowalk mission executed via Orbit.
- B. Perception: VLMs and custom detectors/models. Input is media, output
  is a structured claim (value, confidence, bounding evidence), never an
  action. Raw media is always preserved. Model output is a claim, not a
  fact.
- C. Learned policy (VLA): assigned a goal plus constraints, executed
  locally in real time. The control plane never sends joint commands.
  The local safety controller holds an independent veto.

Model Manifest (required for types B and C, and for any model inside a
release): model_id, version, type (vlm | vla | detector | classical),
provider, allowed runtime placement (robot | edge | cloud) and the data
classes it may see, input/output modalities, latency budget, hardware
requirements, qualification evidence (evaluation scenarios and scores),
confidence calibration, mandatory fallback on abstention, drift
monitoring.

Hard rule: a model change is a new Skill Release and requires
requalification. No silent model swaps.

### 3.6 Mission
The stateful transaction of this protocol. Created from a skill request,
bound to one
robot, one site and one Physical Action Mandate (when action is required).
Immutable record once closed, together with its evidence.

Lifecycle:
proposed -> approved -> dispatched -> running -> blocked ->
completed | failed | needs_recovery

Physical recovery is not software rollback. needs_recovery is a terminal
state requiring a human-defined recovery, not an automatic retry.

### 3.7 Evidence
One format for all vendors: media references, sensor readings, structured
claims, telemetry summary. Every evidence item carries provenance:
robot_id, sensor, skill_release version, model_id and model version (when
a model produced it), confidence (when applicable), timestamp, and a hash
of the raw artifact.

### 3.8 PolicyDecision
The deterministic policy engine evaluation of a mission proposal:
risk class, mandate tier required, rules matched, decision and reasons.
The LLM proposes; the policy engine evaluates; neither approves its own
action.

## 4. Physical Action Mandate

The authorization object for physical action, the digital counterpart of
a plant Permit to Work.

Fields: issuer, signer(s), authorized agent identity, robot_id, skill and
exact skill version, site and zone, target asset, limits (max speed,
payload, no-go zones, time window), evidence required to close, expiry,
revocation endpoint, signature(s).

Properties:
1. Verified at the edge. The vendor adapter or the robot checks the
   signature, scope match and expiry before any movement. Loss of the
   control plane means a safe state, never blind continuation.
   Fail-safe, not fail-open.
2. Continuous. Telemetry during the mission is checked against the
   mandate envelope. Envelope violation or revocation means pause to a
   safe state.
3. Tiered.
   - T0 read-only: no mandate.
   - T1 low-risk deterministic: standing mandate by policy.
   - T2 medium: one human signature.
   - T3 high: dual signature, short window, active supervision.
   - Prohibited: actions an agent never initiates.
4. Separation of duties: agent proposes, policy engine evaluates, human
   signs, robot verifies. No actor self-approves.

## 5. Vendor adapters

An adapter translates between this protocol and one vendor stack, and
declares which conformance level it meets.

Reference pair:
- Boston Dynamics (top-down, fleet-first): Orbit REST API for missions,
  fleet state and captured data; Spot SDK at the robot. The canonical
  skill maps to a pre-recorded Autowalk mission in Orbit.
- Unitree (bottom-up, robot-first): no Orbit-equivalent fleet manager.
  Adapter is an edge agent over SDK2/DDS or ROS 2. Low-level primitives
  exposed by community MCPs (stand_up, walk_with_velocity, move_joints)
  must never be exposed to agents through this protocol; the adapter
  composes them into qualified skills locally.

Worked example, skill inspect_asset(asset, captures=[photo, thermal]):
the agent names no vendor. The registry selects a qualified robot by
capability, location and battery. A Spot executes via Orbit; a Unitree
executes via its edge adapter. Both return the same Evidence object,
under the same mandate and audit trail.

## 6. Model scenarios

1. Spot + VLM gauge reading: the VLM returns a reading with confidence
   0.82 against a skill threshold of 0.90. The claim is not recorded as
   fact: the capture is retaken or escalated to a human. Raw photo kept.
2. Unitree + custom edge detector: a site-specific thermal anomaly model
   runs on an edge gateway, offline. Evidence syncs when connectivity
   returns.
3. Arm or humanoid + VLA: transfer_component is assigned with
   constraints; the VLA executes locally; safety is independent of the
   model; failure ends in needs_recovery.
4. Model chain: a custom detector flags an anomaly, a VLM describes and
   contextualizes it, the agent proposes the next skill, the policy gate
   decides whether a Physical Action Mandate is required.

## 7. Conformance levels

- L0: read-only (robots, capabilities, status, evidence).
- L1: deterministic skills under mandate.
- L2: perception skills (VLM / custom models) with Model Manifests.
- L3: learned policy skills (VLA), strictest qualification.

## 8. Security

Signed mission requests and signed evidence provenance. Operator, agent
and robot identities are distinct and delegable with scoped, expiring
credentials. Every PolicyDecision and mandate event is appended to a
tamper-evident audit log.

Mandate integrity rules (normative):
- Signatures are Ed25519 over the canonical JSON form of the mandate
  (production profiles pin RFC 8785, JCS). Any change to a signed field
  invalidates every signature.
- Verification at the edge checks, in order: semantic validity, every
  signature and the signer count the tier requires, robot and skill
  match, expiry, revocation status, and single-use consumption.
- Revocation is consulted at verification time, not only at issuance.
- A mandate is consumed on dispatch. Presenting the same mandate again
  is a replay and is rejected.

## 9. Publication and governance model

Published as a community JSON standard: a vendor-neutral JSON format,
developed in public, with JSON Schemas as the canonical source of truth.
The adapter/consumer translation model reduces integration effort from
sources x consumers to adapters + consumers: each vendor translates once
into the canonical schema, and each consumer integrates once against it.

- Normative source of truth: JSON Schemas with stable $id URIs for every
  core object (Operator Profile, Robot, Capability, Skill, Model
  Manifest, Mission, Evidence, Physical Action Mandate).
- Specification text under CC BY 4.0; reference tooling and code under
  Apache 2.0.
- Vendor adapters translate into the protocol; agent frameworks, control
  planes and enterprise systems consume it.
- Validators, conformance examples and a public changelog from day one.
- Governance: public issues and proposals, maintainer review, semantic
  versioning. Formal standardization (foundation or SDO) is a later step
  that follows adoption, not a prerequisite.

## 10. Open questions for v0.2

- Spatial model: shared site/zone and coordinate-frame conventions.
- Streaming telemetry binding (events) without entering the control loop.
- Conformance test suite for third-party adapters.
- Relationship mapping to ISO 21423 fleets for AMR-only deployments.

## 11. Versioning and extensibility

Versioning:
- The protocol and every JSON Schema carry semantic versions. Schema
  $id URIs are versioned: https://pam.arananet.net/schemas/vMAJOR.MINOR/
- Minor versions are additive and backward compatible: new optional
  fields, new registry values, new extension points. A consumer built
  for v0.1 reads v0.2 documents.
- Major versions may break compatibility and are negotiated, never
  assumed: the Operator Profile declares every protocol version it
  supports, and peers agree on one before exchanging missions.
- Every Mission, Evidence item and Mandate records the exact protocol
  and schema versions it was produced under. Closed records are never
  rewritten to a newer version.

Extensibility (by design, at defined points only):
- Namespaced extension fields: any core object may carry extension
  objects under a reverse-domain key (e.g. "net.vendor.example": {...}).
  Extensions never redefine core fields.
- Must-ignore rule: a consumer that meets an unknown extension or an
  unknown registry value ignores it and processes the rest. Unknown
  content never fails a document by itself.
- Open registries, not closed enums: form factors, skill types,
  evidence kinds, sensor types and risk classes are registry values.
  New values are added by proposal, without a protocol release.
- Capability-driven growth: a vendor exposes a new ability by declaring
  a new Capability or Skill, not by changing the protocol.
- Safety boundary: extensions may add data, never authority. No
  extension can widen a mandate, lower a risk class or bypass the
  policy gate. If an extension would change an authorization decision,
  it belongs in a new major version, not in an extension.

## 12. Non-goals

- Replacing ROS 2, DDS, VDA 5050 or any vendor API.
- Real-time or safety-rated communication.
- A robot app store or skill marketplace (possible future layer).
