# Changelog

## 0.2.4, 2026-11-30

Vendor names and licences.

- The Boston Dynamics SDK licence, which the fleet manager adapter's
  dependency falls under, forbids using that company's name to endorse
  or promote products without written consent. The Unitree SDK licence
  has a similar clause. Vendor and product names now appear only where
  they state a fact: in adapters/, in the README where it says what
  each adapter is written against, in SPEC.md section 2 and in this
  file. The specification itself is vendor-neutral and describes the
  kind of system: a fleet manager, a robot SDK.
- tools/validate.py fails when a vendor or product name appears outside
  those places.
- Notice of non-affiliation and trademark ownership in the README, in
  SPEC.md section 17 and in both adapter READMEs. Each adapter README
  names the vendor software it depends on and its licence.
- Demo data uses fictitious vendors. Robot ids are alpha-01 and
  bravo-01, adapter ids adapter-fleet-demo and adapter-edge-demo. The
  examples robot-spot, robot-unitree, capability-spot and
  capability-unitree are renamed to robot-alpha, robot-bravo,
  capability-alpha and capability-bravo.
- No verification rule changes. Vectors are regenerated with the new
  identifiers.
- The site has a changelog page, built from this file, and a navigation
  bar on both pages. tools/build_site.py builds and checks both.
- Naming. The protocol is the Physical Action Mandate Protocol, and PAM
  is its abbreviation: the same letters mean privileged access
  management in security and pneumatic artificial muscle in robotics.
  Titles and page titles now lead with the full name. The packages are
  renamed before their first publication: physical-action-mandate on
  PyPI and npm, Python module physical_action_mandate (was
  pam-protocol and pam_protocol). The command stays pam-verify and the
  document member stays pam_version.
- The packages are not published yet. The README now gives install
  instructions that work today, from the repository at the v0.2.4 tag.

## 0.2.3, 2026-11-30

One version number everywhere.

- Before this release the documents carried pam_version 0.2.0 while the
  packages and this file were at 0.2.2, and the REST binding said 0.2.0.
  Now the specification, this file, pam_version, the REST binding and
  both packages carry the same number, and tools/validate.py fails when
  any of them differs.
- SPEC.md section 16 states the model: compatibility is decided by
  MAJOR.MINOR, a patch never invalidates a document of the same minor,
  and a published schema changes within a minor only by adding optional
  members.
- New vector EV-009: a document produced under an earlier patch of a
  supported minor version verifies. 110 vectors in total.
- Correction to the 0.2.2 entry, which said the v0.2 schema directory
  "had not been published yet". That was not verified. What holds is
  that the change adds one optional member, which section 16 allows.
- No verification rule changes. Documents produced under 0.2.0 to 0.2.2
  still verify.

## 0.2.2, 2026-11-30

- Packages. The reference library moved from tools/ into the
  pam_protocol package (pyproject.toml, distribution name pam-protocol,
  no dependencies, command pam-verify). The Node.js verifier has a
  package.json under the same name. tools/pam.py, tools/ed25519.py and
  tools/mandate_checks.py remain as aliases. Neither package is
  published by this change.
- Trust anchor rotation, SPEC.md section 8.6: a profile signed by a new
  key and endorsed by the pinned one through previous_anchor_signature,
  an optional member of the Operator Profile. Ten new vectors, in
  both verifiers: 109 in total. The v0.2 schema directory gains this
  optional member (see the correction in 0.2.3).
- CONTRIBUTING.md.
- OpenSpec: openspec/specs/ is a requirement index of 36 requirements
  in 8 capabilities. Each names its SPEC.md section and the conformance
  vectors or tests that prove it. tools/validate.py fails when a vector
  is not cited or a citation does not exist. SPEC.md and the schemas
  remain normative. Changes to behavior now start under
  openspec/changes/.
- CI builds both packages, installs them into clean environments and
  runs the vectors from the installed copies.

## 0.2.1, 2026-11-30

No change to schemas or to the verification algorithm.

- adapters/unitree/: an adapter for the Unitree Go2 over the vendor's
  SDK2 for Python (commit 814556d) and real DDS. It verifies the bundle,
  runs a locally qualified routine through the vendor's Move and
  StopMove, checks measured speed, zones, expiry, revocation and
  supervision every control tick, and stops the robot itself. Tested
  against a stand-in Go2 built on the vendor's own RPC server class:
  20 of 20 checks. Not tested against a real Go2.
- SPEC.md section 10.1: telemetry_lost. An edge with no current
  telemetry does not continue blind. Section 13: a routine that commands
  more than the mandate allows is refused before it starts.
- SPEC.md section 2: Unitree SDK and Tesla Optimus entries added. No
  public Optimus SDK or API was found.
- CI runs the Unitree adapter test.

## 0.2.0, 2026-11-29

Enterprise hardening. The 0.1.1 edge verifier accepted a T3 mandate
signed twice by the same person, a signer entry relabelled as another
identity or as the agent itself, and a mandate whose window had not
started. It did not check skill, site, zone or which mission a mandate
was for. 0.2.0 closes those gaps in the specification first, then in
the schemas and the code.

Breaking for producers (allowed before 1.0.0, see SPEC.md section 16):
documents need new required members, listed below. No 0.1 mandate
verifies under 0.2: the 0.1 signature format was never specified.
Schemas are published under /schemas/v0.2/; /schemas/v0.1/ is unchanged.

Specification
- SPEC.md rewritten with normative language (RFC 2119) and renumbered:
  conventions, mission lifecycle as a transition table, tier floor,
  signatures and trust, edge verification as nine ordered steps with a
  registry of failure codes, continuous enforcement, evidence
  integrity, audit log, bindings, threat model, known limitations.
- Signatures: detached JWS (RFC 7515) with EdDSA (RFC 8037) over the
  RFC 8785 canonical form. The 0.1.1 canonical form (sorted keys) was
  not RFC 8785 and is retired.
- Chain of authority: the requester signs the mission request; the
  policy engine signs a PolicyDecision bound to the request digest, the
  robot and the Skill Release digest; the mandate is bound to the
  mission and to the decision digest. The edge verifies all three and
  that the identities differ.
- Tier floor by skill risk class, enforced at the edge independently of
  the policy engine.
- T1 standing mandates are signed by one human policy owner. T3
  requires two distinct humans, a named supervisor and at most 3600
  seconds of validity.
- Keys: purposes, validity period, maximum tier and site scope per key.
  The Operator Profile is signed, sequence-numbered and verified against
  a key pinned at the edge.
- Revocation: a signed, sequence-numbered Revocation List with a
  freshness bound. An edge without a fresh list does not start
  movement. Mandate status is informative and no longer signed.
- No silent model swaps is now enforced: model artifact digest in the
  Model Manifest, manifest digest in the Skill, skill digest in the
  mandate.
- Mission states rejected and cancelled added for missions that never
  move. Retrying a failed mission is a new mission.
- Evidence: per-artifact digests, adapter signature, claims carry their
  threshold, a claim below threshold needs a human review record to be
  accepted.
- Audit log: hash-chained, signed Audit Events.
- T3 active supervision is now enforceable: signed Supervision
  Heartbeats, a maximum age of 1 to 60 seconds set in the mandate, and
  the code supervision_lost before and during movement.
- Adapter rules: no stop, no start; vendor unreachable before dispatch
  consumes nothing; contact lost after dispatch ends in needs_recovery.
- Section 2 re-checked on 2026-11-29. Corrected: Boston Dynamics has
  announced an MCP layer with Spot 5.2 (none found to install); VDA
  5050 3.0 is not limited to wheeled AMRs. Each claim now says whether
  it was re-checked.
- REST binding defined (bindings/rest/openapi.yaml, OpenAPI 3.1). MCP
  binding rules: no tool signs, approves, revokes or overrides policy.

Schemas
- New: revocation-list, audit-event, supervision-heartbeat.
- New required members. mandate: pam_version, skill_digest, binding,
  issued_at (and the mission and policy decision bindings when binding
  is mission; supervision with heartbeat_max_age_s and two signers for
  T3); status is optional.
  mission: pam_version, request_signature. policy-decision:
  pam_version, mission_digest, robot_id, skill_digest, policy,
  signature. evidence: pam_version, signature, claims.threshold,
  provenance.adapter_id. operator-profile: sequence, issued_at,
  revocation, signature, and per key identity, purposes,
  public_key_jwk, not_before, not_after. model-manifest:
  artifact_digest. skill: model_manifests for perception and learned
  policy skills.
- Timestamps, digests and identities are pattern-checked.

Code
- tools/pam.py: reference library for sections 8 to 12.
- conformance/: 99 language-neutral vectors (canonical form, edge
  verification, continuous enforcement, audit chain) and a second
  verifier in Node.js with no shared code. Both implementations report
  identical failure codes on every vector.
- reference/server.py: a server for the REST binding, all 23
  operations. reference/test_rest.py plays every role over HTTP and
  checks that the server and the OpenAPI document describe the same
  API: 57 of 57 checks.
- adapters/orbit/: an adapter for Boston Dynamics Orbit that sends
  real requests through the vendor's client library (bosdyn-orbit
  5.2.0). Tested against a local stand-in for Orbit: 19 of 19 checks.
  Not tested against a real Orbit instance or a robot.
- tools/validate.py verifies every signature and digest binding of the
  worked example, not only shapes. tools/demo_flow.py: 31 of 31 checks.
- tools/make_fixtures.py generates examples and vectors reproducibly;
  tools/build_site.py builds site/index.html from SPEC.md.
- CI workflow runs all of the above.
- SECURITY.md and LICENSE-SPEC.md added.

Not done, stated in SPEC.md section 19: no field test against a real
Orbit or robot, no speed or zone enforcement in the Orbit adapter, no
independent third-party implementation, no spatial model, no
confidentiality profile.

## 0.1.1, 2026-11-29 (draft hardening)

- Reference flow signatures upgraded from HMAC demo to Ed25519
  (tools/ed25519.py, pure Python, RFC 8032) over canonical JSON.
- Edge verification now also checks: tier signer counts, revocation
  status at verification time, and single-use consumption (replay is
  rejected).
- Semantic validation added (tools/mandate_checks.py): mandate window
  order, expiry against window, tier signer minimums, positive speed
  limit. Wired into tools/validate.py and the reference flow.
- New negative tests: tampered mandate, revoked mandate, replayed
  mandate, T3 with a single signer. Reference flow: 14 of 14 checks.
- SPEC.md section 8: mandate integrity rules made normative.

## 0.1.0, 2026-11-29

Initial draft.

- SPEC.md v0.1: purpose, landscape basis, 9 core objects, mission
  lifecycle, Physical Action Mandate with tiers T0 to T3 and prohibited
  class, vendor adapters, model scenarios, conformance levels L0 to L3,
  security, publication and governance model, versioning and
  extensibility.
- JSON Schemas for all 9 core objects, published under
  https://pam.arananet.net/schemas/v0.1/
- Valid examples for every object, including the inspect_asset worked
  example across a Boston Dynamics style fleet adapter and a Unitree
  style edge adapter.
- tools/validate.py: example validation, 11 of 11 valid.
- tools/demo_flow.py: reference flow with policy gate, signed mandate,
  edge verification and fail-closed negative tests, 9 of 9 checks passed.
- Protocol name settled as PAM (Physical Action Mandate Protocol) on
  2026-11-29, after the working names RobOps and MANDATE were retired.
  Known ambiguity, declared openly: PAM also reads as Privileged Access
  Management in enterprise security.
