# AGENTS.md

This file is the contract for any agent (human-supervised or autonomous)
working in this repository or consuming the PAM protocol. Read it fully
before proposing a mission, editing a schema or writing an adapter.

## What PAM is

PAM (Physical Action Mandate Protocol) is a domain protocol for governed
Physical AI. It standardizes how an enterprise talks to robot fleets from
multiple vendors: discovery, capabilities, skills, missions, evidence and
one authorization object, the Physical Action Mandate.

PAM is not a transport protocol and not an MCP profile. It has bindings:
REST (primary), MCP (agents), A2A (future). Real-time control loops,
joint-level commands and safety functions are out of scope and stay local
to the robot and its independent safety systems. Over PAM travel intent,
state and evidence. Never a control loop.

## The one rule that defines PAM

Separation of duties. Four different actors, no self-approval:

1. The agent proposes a mission.
2. A deterministic policy engine evaluates it and records a PolicyDecision.
3. A human signs the Physical Action Mandate when the tier requires it.
4. The adapter or robot verifies the mandate at the edge before movement.

An agent must never approve its own action, sign a mandate, act as the
policy engine, or treat a model output as authorization.

## Mandate tiers

- T0 read-only: no mandate.
- T1 low risk, deterministic: standing mandate by policy.
- T2 medium: one human signature.
- T3 high: dual signature, short window, active supervision.
- Prohibited: an agent never initiates these actions.

## Working with PAM documents

- Schemas are the normative source of truth. They live in `schemas/` and
  resolve at https://pam.arananet.net/schemas/v0.1/<object>.schema.json
- Validate before you send, sign or execute:
  `python3 tools/validate.py` (schema plus semantic checks;
  tools/mandate_checks.py is the shared semantic rule set)
- Mandate signatures are Ed25519 over canonical JSON. Verification
  checks revocation and single-use consumption, not just the signature.
- Run the reference flow before changing protocol behavior:
  `python3 tools/demo_flow.py` must print 14/14 checks passed.
- Unknown fields and unknown registry values are ignored, never an error
  (must-ignore rule). Extensions use reverse-domain namespaced keys and
  never redefine core fields.
- Extensions may add data, never authority. If a change would widen a
  mandate, lower a risk class or bypass the policy gate, it is not an
  extension: it needs a new major version and a spec change first.

## Models

Models are implementations, never interfaces. Call a skill, never a model.
A perception model returns a structured claim with a confidence, never an
action. A claim below the skill confidence threshold stays unverified and
escalates; it is never recorded as fact. Raw media is always preserved.
A model change is a new Skill Release and requires requalification: no
silent model swaps. Every model inside a release carries a Model Manifest.

## Missions and recovery

Lifecycle: proposed, approved, dispatched, running, blocked, then
completed, failed or needs_recovery. Physical recovery is not software
rollback: needs_recovery is terminal and requires a human-defined
recovery. Never auto-retry a failed physical mission.

## Repository rules

- Specs before implementation (OpenSpec). Protocol behavior changes start
  in SPEC.md and the schemas, then in code.
- Semantic versioning. Minor: additive, backward compatible. Major:
  breaking, negotiated via the Operator Profile.
- Every core object change updates: the schema, a valid example in
  `examples/`, and the CHANGELOG.
- Writing style for all documents in this repo: no em dashes. Use commas,
  colons or periods.
- Never commit credentials, real site data, real robot identifiers from a
  production environment, or anything belonging to an employer. Examples
  use demo data only.

## Conformance levels for adapters

- L0 read-only: robots, capabilities, status, evidence.
- L1 deterministic skills under mandate.
- L2 perception skills with Model Manifests.
- L3 learned policy skills (VLA), strictest qualification.

An adapter declares its level and never exposes vendor low-level
primitives (joint commands, raw velocity) to agents through PAM. It
composes them into qualified skills locally.
