# physical-action-mandate

Reference verifier for the Physical Action Mandate Protocol (PAM): a
vendor-neutral protocol for governed Physical AI in which an agent
proposes, a deterministic policy engine evaluates, a human signs, and
the robot verifies before it moves.

This package is the part an adapter or a robot needs: the decision to
move or not. It has no dependencies beyond the Python standard library.

```bash
pip install physical-action-mandate
```

Not on PyPI yet. Until the first release is published there, install it
from the repository:

```bash
pip install "git+https://github.com/arananet/pam-protocol@v0.2.4"
```

```python
from physical_action_mandate import edge_verify, envelope_violations

codes = edge_verify({"mission": mission, "policy_decision": decision, "mandate": mandate}, context)
if codes:            # an empty list is the only result that permits movement
    refuse(codes)

# while the robot moves
violations = envelope_violations(mandate, {"at": now, "speed_mps": 0.8, "zone": "bay-3"}, state)
if violations:
    stop(violations)
```

`context` is what the edge holds: its clock, the pinned trust anchor, the
signed Operator Profile, a fresh Revocation List, the installed skill
releases, and the mandates and missions it has already consumed. The
exact members are in the conformance vectors and in SPEC.md section 9.

Command line:

```bash
pam-verify verify bundle.json context.json      # exit 0 only when movement is permitted
pam-verify vectors conformance/vectors          # run the conformance vectors
```

Status: alpha, one author, protocol draft v0.2. It passes every vector in
the repository, and so does an independent verifier written in Node.js.
It has not been reviewed by a third party. Ed25519 here is pure Python:
correct against the vectors, but slow, and its signing code is not
constant time. Verification handles public data only. For production,
and for any signing, use a maintained cryptography library: the
signatures are standard detached JWS, so any JOSE library works.

Specification, schemas and vectors:
https://github.com/arananet/pam-protocol
