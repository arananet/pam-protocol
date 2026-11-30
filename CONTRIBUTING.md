# Contributing to the Physical Action Mandate Protocol

The Physical Action Mandate Protocol (PAM) authorizes physical action, so changes are
held to a simple rule:
the specification says it first, both verifiers agree on it, and a
vector proves it.

## Before you start

- Read [AGENTS.md](AGENTS.md). It is short and it is the contract for
  everyone working here, human or agent.
- Open an issue for anything that changes protocol behavior. Describe
  the problem before the solution. Typos and clarifications can go
  straight to a pull request.
- Security problems do not go in public issues. See
  [SECURITY.md](SECURITY.md).

## The order of a change

0. A proposal under `openspec/changes/<change-id>/`: why, what changes,
   and the requirements added or modified. See
   [openspec/README.md](openspec/README.md).
1. SPEC.md, in normative language (MUST, SHOULD, MAY).
2. The JSON Schema, if an object changes. A published schema version
   under site/schemas/ is never edited: add a version directory.
3. A conformance vector that fails without the change.
4. Both verifiers: `physical_action_mandate/` and `conformance/node/verify.mjs`.
   They must report the same codes.
5. Fixtures, regenerated, never edited by hand:
   `python3 tools/make_fixtures.py`.
6. The requirement in `openspec/specs/`, citing the new vector.
7. CHANGELOG.md, and `python3 tools/build_site.py` if SPEC.md changed.

A release changes the one version number in every place it appears
(listed in AGENTS.md), regenerates the fixtures, and is tagged in git as
`vMAJOR.MINOR.PATCH` on the merge commit.

A change to the REST binding touches `bindings/rest/openapi.yaml` and
`reference/server.py` together.

## What must pass

```bash
pip install jsonschema pyyaml
python3 tools/validate.py
python3 tools/demo_flow.py
python3 tools/conformance.py
node conformance/node/verify.mjs
python3 reference/test_rest.py
python3 tools/build_site.py --check
```

CI runs these, the adapter tests, and installs both packages into clean
environments. A pull request with a red check is not reviewed.

## What will not be accepted

- Anything that lets an agent approve, sign, revoke, resume or send a
  heartbeat, or that gives an agent a signing key.
- An extension that widens a mandate, lowers a risk class or bypasses
  the policy gate. Extensions add data, never authority.
- A verification rule in one verifier only, or without a vector.
- A dependency in `physical_action_mandate/` or in the Node.js verifier. Both use
  their standard library only, so that a robot vendor can audit them.
- Vendor endpoints or field names that do not come from the vendor's own
  client or documentation, with the version named.
- A claim of a field test that did not happen.
- A vendor or product name outside `adapters/`, the README, the landscape
  section of SPEC.md and the CHANGELOG. The specification stays
  vendor-neutral. `python3 tools/validate.py` enforces this.
- A vendor named with more than what was done. "Written against its SDK,
  tested against a stand-in" is not "tested with its robots".
- A dependency on vendor software whose licence you have not read. Name
  the software and its licence in the adapter README.
- Credentials, real site data, real robot identifiers, or anything that
  belongs to an employer. Examples use demo data and public test keys.
- Em dashes. Use commas, colons or periods.

## Adapters

An adapter for another vendor is the most useful contribution there is.
Follow `adapters/orbit/` or `adapters/unitree/`: verify the bundle
first, keep vendor primitives inside the adapter, refuse to start a
robot you cannot stop, and say in the README exactly what was tested
and against what.

If you can run an existing adapter against real hardware, the field
test checklists in the adapter READMEs say what to report.

## Licensing of contributions

By contributing you agree that your code is licensed under the Apache
License 2.0 and your specification text under CC BY 4.0, as the rest of
the repository. See [LICENSE](LICENSE) and
[LICENSE-SPEC.md](LICENSE-SPEC.md).

## Decisions

This is a draft with one maintainer, who decides. Decisions and their
reasons are recorded in the issue and in the CHANGELOG. That will
change if the protocol is adopted: see SPEC.md section 17.
