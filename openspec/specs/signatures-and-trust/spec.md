# signatures-and-trust Specification

## Purpose
Define the canonical form, the signature container and the chain of keys that every PAM verifier relies on, so that two implementations agree on what was signed and by whom.

## Requirements

### Requirement: Canonical form
A verifier SHALL compute signatures and digests over the RFC 8785 canonical form of a document's signed view. Normative text: SPEC.md sections 8.1 and 8.3.

#### Scenario: Numbers, strings and member order
- **WHEN** a JSON value is canonicalized
- **THEN** the output is byte for byte the RFC 8785 form and its sha256 digest matches (JCS-001, JCS-002, JCS-003, JCS-004, JCS-005, JCS-006)

### Requirement: Signatures cover the signed view and nothing else
A signature SHALL be valid only when it verifies over the signed view of the document, its protected header names the object type, and its identity is the one registered for the key. Normative text: SPEC.md section 8.2.

#### Scenario: A signed member is changed after signing
- **WHEN** a mandate limit, a mission target or a policy decision tier is changed after it was signed
- **THEN** the verifier reports `signature_invalid` (EV-101, EV-102, EV-103)

#### Scenario: A signer entry claims another identity
- **WHEN** a signature entry is relabelled, or made with one key under the identity of another human
- **THEN** the verifier reports `signature_invalid` (EV-104, EV-106)

#### Scenario: A signature declared for another object type
- **WHEN** the protected header of a signature names another object type
- **THEN** the verifier reports `signature_invalid` (EV-107)

#### Scenario: The unsigned status member is rewritten
- **WHEN** the mandate `status` member is changed after signing
- **THEN** the mandate still verifies, because validity never comes from that member (EV-007)

#### Scenario: Extension members
- **WHEN** a mandate carries a signed extension member and a mission carries an unsigned one
- **THEN** the bundle verifies and the unknown members are ignored (EV-008)

### Requirement: Keys are authorized for one purpose, tier, site and period
A verifier SHALL reject a signature made with a key that is unknown, revoked, outside its validity period, without the required purpose, above its maximum tier or outside its sites. Normative text: SPEC.md section 8.4.

#### Scenario: Key without the purpose
- **WHEN** a mandate is signed with an adapter key
- **THEN** the verifier reports `key_not_authorized` (EV-115)

#### Scenario: Key limited to a lower tier
- **WHEN** a T3 mandate is co-signed by a key limited to T2
- **THEN** the verifier reports `key_not_authorized` (EV-116)

#### Scenario: Key outside its validity period or its sites
- **WHEN** a mandate is signed outside the validity period of the key, or for a site the key is not scoped to
- **THEN** the verifier reports `key_not_authorized` (EV-117, EV-118)

#### Scenario: Unknown or revoked key
- **WHEN** the signer key is absent from the Operator Profile, or is on the Revocation List
- **THEN** the verifier reports `key_unknown` or `key_revoked` (EV-119, EV-120)

### Requirement: The Operator Profile is trusted through a pinned anchor
A verifier SHALL accept an Operator Profile only when it verifies under the pinned key and its sequence is not lower than the highest accepted. Normative text: SPEC.md section 8.4.

#### Scenario: Profile altered or replayed
- **WHEN** a profile is altered to add a signer key, or an older profile is presented
- **THEN** the verifier reports `profile_untrusted` (EV-161, EV-162)

### Requirement: Trust anchor rotation
A verifier SHALL accept a profile signed by a new key only when the pinned key endorses the same signed view, the new key is listed active with the profile_signing purpose, and the sequence is strictly higher. Normative text: SPEC.md section 8.6.

#### Scenario: Valid rotation
- **WHEN** a profile is signed by a new key and endorsed by the pinned one
- **THEN** the bundle verifies (EV-180)

#### Scenario: Rotation without a valid endorsement
- **WHEN** the endorsement is missing, made by a key that is not the pinned anchor, or names the pinned key without being made by it
- **THEN** the verifier reports `profile_untrusted` (EV-181, EV-182, EV-188)

#### Scenario: Rotation to a key that may not sign profiles
- **WHEN** the new key lacks the profile_signing purpose, belongs to another identity, or is marked retired
- **THEN** the verifier reports `profile_untrusted` (EV-183, EV-186, EV-187)

#### Scenario: Rotation that is replayed, altered or not signed by the new key
- **WHEN** the sequence is not raised, the profile is altered after signing, or the new key did not sign it
- **THEN** the verifier reports `profile_untrusted` (EV-184, EV-185, EV-189)

### Requirement: A fresh Revocation List is required
A verifier SHALL refuse to start movement unless it holds a Revocation List that verifies, is not older than one it has accepted, and is inside its freshness period. Normative text: SPEC.md section 8.5.

#### Scenario: List missing, stale or replayed
- **WHEN** no list is available, the list is past its next_update, or an older list is presented
- **THEN** the verifier reports `revocation_unavailable` (EV-153, EV-154, EV-156)

#### Scenario: List not signed for that purpose or claiming too long a period
- **WHEN** the list is signed by a key without the revocation_signing purpose, or its freshness period exceeds what the profile allows
- **THEN** the verifier reports `revocation_unavailable` (EV-155, EV-159)
