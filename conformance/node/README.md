# pam-protocol (Node.js)

Verifier for PAM, the Physical Action Mandate Protocol. It decides
whether a robot may move, and whether it must stop. No dependencies:
only `node:crypto`.

It was written from the specification, not ported from the Python
reference, and both must agree on every conformance vector.

```bash
npm install pam-protocol
```

```js
import { edgeVerify, envelopeViolations, profileSignedBy, auditBroken, canonical } from "pam-protocol";

const codes = edgeVerify({ mission, policy_decision, mandate }, context);
if (codes.length) refuse(codes);      // an empty list is the only result that permits movement

const violations = envelopeViolations(mandate, { at: now, speed_mps: 0.8, zone: "bay-3" }, state);
if (violations.length) stop(violations);
```

```bash
npx pam-verify path/to/conformance/vectors      # run the conformance vectors
```

Status: alpha, one author, protocol draft v0.2. Not reviewed by a third
party.

Specification, schemas and vectors:
https://github.com/arananet/pam-protocol
