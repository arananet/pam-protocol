# Physical Action Mandate Protocol (PAM)

![JSON Schema](https://img.shields.io/badge/JSON%20Schema-2020--12-blue)
![Python](https://img.shields.io/badge/Python-3.x-green)
![OpenSpec](https://img.shields.io/badge/OpenSpec-2.2-orange)
![License](https://img.shields.io/badge/License-Apache%202.0-blue)

> "One skill model, one mission lifecycle, one evidence format, and one signed mandate for physical action, across every robot vendor."

The Physical Action Mandate Protocol (PAM) is a vendor-agnostic domain protocol for Physical AI in enterprise environments. Each robot vendor exposes its own SDK, API and, increasingly, its own MCP server. PAM defines the shared domain semantics that let an enterprise converge multiple vendors into one ecosystem, with governance built in: an agent proposes, a deterministic policy engine evaluates, a human signs, and the robot verifies before it moves.

## Why

No vendor-agnostic enterprise control plane with a canonical robot skill model and agent governance exists today. Fleet standards cover wheeled AMRs only. Device standards connect agents to single instruments, not to fleets. PAM sits at the fleet layer: intent, state and evidence travel over the protocol; real-time control and safety stay local to the robot.

## Core objects

| Object | Purpose |
| --- | --- |
| Operator Profile | Discovery: versions, services, bindings, signing keys |
| Robot | Identity, form factor, site, zone, state, adapter |
| Capability | What a robot is declared and qualified to do |
| Skill | The enterprise contract: bounded, versioned, risk-classed |
| Model Manifest | Binds a model (VLM, VLA, detector) to a Skill Release |
| Mission | The stateful transaction: proposed to completed or needs_recovery |
| Evidence | One format for all vendors, with full provenance |
| PolicyDecision | The deterministic policy gate record, signed by the policy engine |
| Physical Action Mandate | The signed authorization object for physical action |
| Revocation List | Signed, sequence-numbered revocations; bounds how long an edge may act offline |
| Supervision Heartbeat | Signed proof that the supervisor of a T3 mission is present |
| Audit Event | One entry of the hash-chained audit log |

## Quickstart

```bash
pip install jsonschema                 # the only dependency, used by the validator
python3 tools/validate.py              # examples: schemas, signatures, digest bindings
python3 tools/demo_flow.py             # one skill, two vendors, one chain of authority
python3 tools/conformance.py           # 110 conformance vectors, Python reference
node conformance/node/verify.mjs       # the same vectors, second implementation
python3 reference/test_rest.py         # the REST binding end to end over HTTP (needs pyyaml)
python3 adapters/orbit/test_orbit_adapter.py   # see adapters/orbit/README.md for what it needs
python3 adapters/unitree/test_unitree_adapter.py   # see adapters/unitree/README.md for what it needs
python3 reference/server.py --port 8080        # a server to try the API against
```

The reference flow runs end to end: an agent signs a request, the policy engine signs a decision bound to it, a human signs a mandate bound to both, and each vendor adapter verifies the whole chain at the edge before it moves. Then the negative tests: replayed, expired, tampered, revoked and misdirected mandates, a T3 mandate signed twice by the same person, an agent signing its own mandate, a policy engine going below the tier floor, an edge that has been offline too long, envelope violations, a T3 supervisor who stops responding, a silently swapped model, a low-confidence claim, missing evidence and a tampered audit log. 31 of 31 checks pass.

## Use it without cloning

The part an adapter or a robot needs, the decision to move or not, is packaged on its own with no dependencies:

```bash
# Python: installs the package and the pam-verify command
pip install "git+https://github.com/arananet/pam-protocol@main"

# Node.js: the verifier is one file with no dependencies
curl -O https://raw.githubusercontent.com/arananet/pam-protocol/main/conformance/node/verify.mjs
```

The packages are named `physical-action-mandate` and are built and tested on every change, but they are not on PyPI or npm yet. Until they are, install from this repository as shown. That installs the current state of `main`; once tagged releases exist, replace `@main` with a tag to pin a version. See [physical_action_mandate/README.md](physical_action_mandate/README.md) and [conformance/node/README.md](conformance/node/README.md) for how to call them.

## How authority is enforced

Four identities, four keys, checked at the edge (SPEC.md section 9):

1. The requester signs the mission request.
2. The policy engine signs a PolicyDecision that carries the digest of that request and of the exact Skill Release.
3. One or two humans sign a mandate that carries the digest of that decision, scope, limits and expiry.
4. The edge verifies all three against a signed Operator Profile it trusts through a pinned key, and a fresh signed Revocation List. It refuses if any identity repeats, any digest differs, the tier is below the floor for the skill, or the mandate was already used.

Signatures are standard detached JWS with EdDSA over RFC 8785 canonical JSON, so any JOSE library can produce and verify them. Nothing depends on a vendor, a cloud or a model provider.

## Status

Draft, version 0.2.4, one author.

| Piece | State |
| --- | --- |
| Authorization decision | Two implementations, Python and Node.js, agree on 110 vectors |
| REST binding | Reference server implements all 23 operations; tested over HTTP against the OpenAPI document |
| Boston Dynamics Orbit adapter ([adapters/orbit/](adapters/orbit/)) | Written against the vendor's own client library. Answered by a local stand-in, never by a real Orbit instance or a robot |
| Unitree Go2 adapter ([adapters/unitree/](adapters/unitree/)) | Written against the vendor's SDK, over real DDS; enforces the mandate speed limit from the robot's telemetry and stops it. Answered by a local stand-in, never by a real Go2 |

Neither vendor is involved in this project or has reviewed it. Both adapters need a field test that only someone with the hardware can run. See [adapters/orbit/README.md](adapters/orbit/README.md) and [adapters/unitree/README.md](adapters/unitree/README.md). SPEC.md section 19 lists every known limitation.

## Specification

The full draft specification is [SPEC.md](SPEC.md) and is published at [pam.arananet.net](https://pam.arananet.net). JSON Schemas are the normative source of truth and resolve at `https://pam.arananet.net/schemas/v0.2/<object>.schema.json`. Published versions are never changed in place; v0.1 stays available.

## Bindings

PAM is transport-agnostic. Bindings: HTTP/REST (primary, defined in [bindings/rest/openapi.yaml](bindings/rest/openapi.yaml)), MCP (for AI agents, SPEC.md section 14.2), A2A (future, agent-to-agent delegation). PAM is not a transport protocol and not an MCP profile. No binding offers an operation that signs a mandate.

## Versioning and extensibility

Semantic versioning for the protocol and every schema. Minor versions are additive and backward compatible; major versions are negotiated through the Operator Profile. Extensions live in namespaced fields, follow a must-ignore rule, and may add data but never authority. See SPEC.md section 16.

## Contributing

This project follows [OpenSpec](https://github.com/Fission-AI/OpenSpec): specs are written before implementation changes. [openspec/specs/](openspec/specs/) indexes every requirement with the SPEC.md section it comes from and the vector or test that proves it; changes to behavior start as proposals under `openspec/changes/`. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to propose a change and what must pass. Read [AGENTS.md](AGENTS.md) before working in this repository; it defines the protocol contract that humans and agents must both respect.

## Documentation

- [SPEC.md](SPEC.md): the v0.2 draft specification
- [schemas/](schemas/): normative JSON Schemas
- [examples/](examples/): valid, signed example documents for every core object
- [bindings/rest/openapi.yaml](bindings/rest/openapi.yaml): the REST binding, OpenAPI 3.1
- [conformance/](conformance/): language-neutral test vectors and the second verifier
- [reference/](reference/): reference server for the REST binding and its end-to-end test
- [adapters/orbit/](adapters/orbit/): adapter for Boston Dynamics Orbit
- [adapters/unitree/](adapters/unitree/): adapter for the Unitree Go2 SDK
- [tools/](tools/): reference library, validator, reference flow, fixture and site builders
- [openspec/](openspec/): requirement index and change proposals
- [physical_action_mandate/](physical_action_mandate/): the reference library, installable as `physical-action-mandate`
- [CONTRIBUTING.md](CONTRIBUTING.md): how to propose a change
- [SECURITY.md](SECURITY.md): how to report a vulnerability
- [CHANGELOG.md](CHANGELOG.md): release history, also published at pam.arananet.net/changelog.html

## Trademarks and affiliation

PAM is an independent project. It is not affiliated with, sponsored by or endorsed by any robot vendor. Company and product names are trademarks of their respective owners and appear only where they are needed to identify the system an adapter talks to.

The adapters depend on vendor software that is not part of this repository and is not redistributed here. Each adapter README names that software and its licence. Read the licence before you install it.

## License

Reference code is licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE). The specification text is published under CC BY 4.0. See [LICENSE-SPEC.md](LICENSE-SPEC.md).

Copyright Eduardo Arana

## Developer

Eduardo Arana

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/arananet)
