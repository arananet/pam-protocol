# AGENTS.md

This file is the contract for any agent (human-supervised or autonomous)
working in this repository or consuming the PAM protocol. Read it fully
before proposing a mission, editing a schema or writing an adapter.

## What PAM is

The Physical Action Mandate Protocol (PAM) is a domain protocol for governed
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
policy engine, or treat a model output as authorization. An agent must
never hold, request or be given a key with the mandate_signing or
policy_decision_signing purpose.

## Mandate tiers

- T0 read-only: no mandate.
- T1 low risk, deterministic: standing mandate, signed once by a human
  policy owner.
- T2 medium: one human signature, bound to one mission, single use.
- T3 high: two distinct humans, at most one hour, and a named supervisor
  who sends signed heartbeats. An agent never sends a heartbeat.
- Prohibited: an agent never initiates these actions.

Policy may raise a tier above the floor of SPEC.md section 6.2, never
lower it. The edge enforces the floor on its own.

## Working with PAM documents

- Schemas are the normative source of truth. They live in `schemas/` and
  resolve at https://pam.arananet.net/schemas/v0.2/<object>.schema.json
  A published schema version under `site/schemas/` is frozen: never edit
  it, publish a new version directory instead.
- Validate before you send, sign or execute:
  `python3 tools/validate.py` (schemas, semantic rules, every signature
  and digest binding of the worked example, repository rules;
  physical_action_mandate/mandate_checks.py is the shared semantic rule set)
- The reference library is the `physical_action_mandate/` package. `tools/pam.py`,
  `tools/ed25519.py` and `tools/mandate_checks.py` are aliases of its
  modules: change the package, never the aliases. The package has no
  dependencies and must stay that way.
- Signatures are detached JWS with EdDSA over the RFC 8785 canonical form
  (SPEC.md section 8). Never invent another canonical form or signature
  container.
- Edge verification is the algorithm of SPEC.md section 9, all nine
  steps: trust material, versions, the signed request, the signed
  PolicyDecision, the pinned Skill Release and tier floor, the mandate
  and its bindings, the signers, time and T3 supervision, revocation and
  single use. Never move on a partial check, and never trust the mandate
  `status` member.
- A change to the REST binding changes `bindings/rest/openapi.yaml` and
  `reference/server.py` together: `python3 reference/test_rest.py`
  fails when they differ.
- Run the reference flow before changing protocol behavior:
  `python3 tools/demo_flow.py` must print 31/31 checks passed.
- Run the conformance vectors in both implementations. They must agree:
  `python3 tools/conformance.py` and `node conformance/node/verify.mjs`
- Examples and vectors are generated, never edited by hand:
  `python3 tools/make_fixtures.py`. The keys in tools/demo_world.py are
  public test keys.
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
completed, failed or needs_recovery. A mission that never moves ends in
rejected or cancelled. Only the transitions in SPEC.md section 5.2 are
valid. Physical recovery is not software rollback: needs_recovery is
terminal and requires a human-defined recovery. Never auto-retry a
failed physical mission: a retry is a new mission with a new request, a
new PolicyDecision and a new mandate.

## Repository rules

- Specs before implementation (OpenSpec). Protocol behavior changes start
  as a proposal under `openspec/changes/`, then in SPEC.md and the
  schemas, then in code.
- `openspec/specs/` is the requirement index: each requirement names its
  SPEC.md section and the vectors or tests that prove it. SPEC.md and the
  schemas stay normative. A new vector must be cited by a requirement and
  a new rule needs a requirement: `python3 tools/validate.py` fails
  otherwise.
- Semantic versioning. Minor: additive, backward compatible. Major:
  breaking, negotiated via the Operator Profile.
- One version number everywhere: `PAM_VERSION` in `physical_action_mandate/core.py`,
  the SPEC.md status line, the latest CHANGELOG entry, `pyproject.toml`,
  `conformance/node/package.json` and the OpenAPI document. Change them
  together; `python3 tools/validate.py` fails when one differs.
- Every core object change updates: the schema, a valid example in
  `examples/`, and the CHANGELOG. Every change to a verification rule
  also adds a conformance vector and updates both verifiers.
- The site is built, never edited by hand: `site/index.html` from SPEC.md
  and `site/changelog.html` from CHANGELOG.md, with
  `python3 tools/build_site.py`.
- Writing style for all documents in this repo: no em dashes. Use commas,
  colons or periods.
- The name is the Physical Action Mandate Protocol. PAM is the abbreviation,
  for running text and for identifiers such as `pam_version`. Titles,
  page titles, package names and anything that introduces the protocol
  use the full name. `python3 tools/validate.py` checks the titles and
  the package names.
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

An adapter that cannot stop its robot must not start it. In adapter code,
take vendor endpoints and field names only from the vendor's own client
or documentation, name the version, and mark anything inferred as an
assumption. Never claim a field test that did not happen.

Vendor and product names belong in `adapters/`, in the README where it
states what each adapter is written against, in SPEC.md section 2 and in
the CHANGELOG. The specification itself stays vendor-neutral: elsewhere
describe the kind of system (a fleet manager, a robot SDK).
`python3 tools/validate.py` fails otherwise. When you name a vendor, say
exactly what was done: written against its client code and tested against
a stand-in is not "tested with" its robots. Never put a vendor's name in
a headline or use it to promote PAM. Before depending on vendor software,
read its licence and record it in the adapter README.
