# Changelog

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
