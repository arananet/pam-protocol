# PAM Protocol

![JSON Schema](https://img.shields.io/badge/JSON%20Schema-2020--12-blue)
![Python](https://img.shields.io/badge/Python-3.x-green)
![OpenSpec](https://img.shields.io/badge/OpenSpec-template-orange)
![License](https://img.shields.io/badge/License-Apache%202.0-blue)

> "One skill model, one mission lifecycle, one evidence format, and one signed mandate for physical action, across every robot vendor."

PAM (Physical Action Mandate Protocol) is a vendor-agnostic domain protocol for Physical AI in enterprise environments. Each robot vendor exposes its own SDK, API and, increasingly, its own MCP server. PAM defines the shared domain semantics that let an enterprise converge multiple vendors into one ecosystem, with governance built in: an agent proposes, a deterministic policy engine evaluates, a human signs, and the robot verifies before it moves.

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
| PolicyDecision | The deterministic policy gate record |
| Physical Action Mandate | The signed authorization object for physical action |

## Quickstart

```bash
python3 tools/validate.py    # every example against its JSON Schema
python3 tools/demo_flow.py   # one skill, two vendors, one mandate, fail-closed tests
```

The demo runs the reference flow end to end: policy gate, human-signed mandate, edge verification at each vendor adapter, execution, identical Evidence from a Boston Dynamics style adapter and a Unitree style adapter, plus negative tests: expired, wrong robot, tampered, revoked and replayed mandates, a T3 mandate with one signer, an envelope violation and a low-confidence perception claim. Mandates are signed with Ed25519 and verified at the edge. 14 of 14 checks pass.

## Specification

The full draft specification is [SPEC.md](SPEC.md) and is published at [pam.arananet.net](https://pam.arananet.net). JSON Schemas are the normative source of truth and resolve at `https://pam.arananet.net/schemas/v0.1/<object>.schema.json`.

## Bindings

PAM is transport-agnostic. Bindings: HTTP/REST (primary), MCP (for AI agents), A2A (future, agent-to-agent delegation). PAM is not a transport protocol and not an MCP profile.

## Versioning and extensibility

Semantic versioning for the protocol and every schema. Minor versions are additive and backward compatible; major versions are negotiated through the Operator Profile. Extensions live in namespaced fields, follow a must-ignore rule, and may add data but never authority. See SPEC.md section 11.

## Contributing

This project follows OpenSpec: specs are written before implementation changes. Proposals start as public issues. Read [AGENTS.md](AGENTS.md) before working in this repository; it defines the protocol contract that humans and agents must both respect.

## Documentation

- [SPEC.md](SPEC.md): the v0.1 draft specification
- [schemas/](schemas/): normative JSON Schemas
- [examples/](examples/): valid example documents for every core object
- [tools/](tools/): validator and reference flow
- [CHANGELOG.md](CHANGELOG.md): release history

## License

Reference code is licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE). The specification text is published under CC BY 4.0.

Copyright Eduardo Arana

## Developer

Eduardo Arana

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/arananet)
