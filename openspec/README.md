# OpenSpec in the Physical Action Mandate Protocol repository

This directory holds two things, in the format of
[OpenSpec](https://github.com/Fission-AI/OpenSpec).

**`specs/`: the requirement index.** One file per capability. Each
requirement restates one rule of the protocol, names the SPEC.md section
it comes from, and cites the conformance vectors or the test that prove
it. It answers two questions quickly: what does PAM require here, and
which vector shows it.

It is an index, not a second specification. SPEC.md and the JSON Schemas
are normative. Where the index disagrees with them, they win and the
index is corrected.

**`changes/`: proposals.** A change to protocol behavior starts here, as
a proposal with the requirements it adds or modifies, before any code.
When the change is merged it is archived and its requirements move into
`specs/`.

## Working with it

```bash
npm install -g @fission-ai/openspec@2.2.0
openspec list --specs                 # the capabilities
openspec show edge-verification --type spec
openspec validate --specs --strict    # format
python3 tools/validate.py             # traceability: every vector is cited, every citation exists
```

To propose a change, create `changes/<change-id>/` with `proposal.md`,
`tasks.md` and the requirement deltas, following the rules in
[config.yaml](config.yaml). An assistant that supports OpenSpec can do
this from a prompt after `openspec init --tools <your tool>`; that step
writes tool-specific files and is left to each contributor.

## Capabilities

| Capability | SPEC.md | Proven by |
| --- | --- | --- |
| signatures-and-trust | 8 | conformance vectors |
| edge-verification | 9 | conformance vectors |
| continuous-enforcement | 10 | conformance vectors, robot SDK adapter test |
| audit-log | 12 | conformance vectors |
| mission-lifecycle | 5 | reference flow, REST test |
| evidence-and-claims | 11 | reference flow, REST test |
| rest-binding | 14.1 | REST test |
| adapters | 13 | the two adapter tests |
