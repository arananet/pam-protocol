# Security policy

The Physical Action Mandate Protocol (PAM) authorizes physical action. A flaw in the specification, the schemas
or the reference verifiers can become a robot that moves when it should
not. Reports are welcome and taken seriously.

## Reporting

Use GitHub private vulnerability reporting on this repository (Security
tab, "Report a vulnerability"). If that is not available to you, open an
issue that says only that you have a security report, with no details,
and a maintainer will arrange a private channel.

Please include the section of SPEC.md or the file concerned, and a
document or conformance vector that shows the problem when you can.

## In scope

- Any input that makes a conforming edge verifier permit movement it
  should refuse (SPEC.md section 9), in the text or in either verifier.
- Signature, canonical form, digest binding, revocation or audit chain
  weaknesses.
- Ways for an agent, a policy engine or a single human to exceed the
  authority the protocol gives them.

## Not a vulnerability

- The keys under tools/demo_world.py and every signature in examples/
  and conformance/. They are derived from public strings on purpose, as
  test vectors. Never reuse them.
- The limitations listed in SPEC.md section 19.

## What to expect

This is a draft maintained by one author. There is no service level.
Accepted reports are fixed in the specification first, then in the
schemas, the vectors and the code, and credited in the CHANGELOG unless
you prefer otherwise.
