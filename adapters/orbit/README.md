# Physical Action Mandate Protocol: adapter for Boston Dynamics Orbit

> PAM is an independent project. It is not affiliated with, sponsored by
> or endorsed by any robot vendor. Company and product names are
> trademarks of their respective owners and appear only where they are
> needed to identify the system an adapter talks to.

## Vendor software and its licence

This adapter uses `bosdyn-orbit`, published by Boston Dynamics under
the Boston Dynamics Software Development Kit License
(20191101-BDSDK-SL). It is not open source and it is not redistributed
here: you install it yourself, and downloading it means accepting that
licence. Read it first. Among other things it:

- licenses the SDK software solely for use with products sold by Boston
  Dynamics, and allows software-based simulation or emulation. The test
  in this directory is a software emulation.
- forbids using the Boston Dynamics name or trademarks to endorse or
  promote products without prior written consent. Keep that in mind in
  anything you publish about work built on this adapter.

Licence text: https://github.com/boston-dynamics/spot-sdk/blob/master/LICENSE

This adapter verifies a PAM dispatch bundle at the edge and only then
asks Orbit to run a pre-recorded walk. It reads the captures the run
produced, hashes the exact bytes, and returns signed PAM Evidence.

It talks to Orbit through Boston Dynamics' own client library,
`bosdyn-orbit`. Endpoints and field names come from version 5.2.0 of
that client and from nowhere else. They are listed at the top of
[orbit_adapter.py](orbit_adapter.py).

## What has and has not been tested

```bash
pip install bosdyn-orbit cryptography jsonschema
python3 adapters/orbit/test_orbit_adapter.py     # 19 of 19 checks
```

The test runs the unmodified vendor client over TLS against
[stub_orbit.py](stub_orbit.py), a local stand-in that answers the
requests that client sends. That shows the adapter logic and the
requests leaving it. It shows nothing about a real Orbit instance:
**this adapter has never been run against one, or against a robot.**

## Field test checklist

For whoever has an Orbit instance and a robot in a safe test area:

1. Confirm the two points marked ASSUMPTION in the code: that a run
   resource carries `uuid`, and that `createdAt` on a run capture is UTC.
2. Fill the configuration: robot nickname, the SiteWalk uuid for each
   skill and asset, and the channel names your captures use.
3. Supply `safe_stop`. The Orbit web API, as far as the vendor client
   shows, has no call that stops a run, so this must act at the robot,
   for example through the Spot SDK. The adapter refuses to be built
   without it.
4. Supply `refresh`, which returns the latest Revocation List and, for
   T3, the latest supervision heartbeat from your PAM service.
5. Run one T2 inspection, then revoke a mandate mid-run and confirm the
   robot stops.

## Limits

- No speed, payload or zone enforcement: Orbit does not expose them to
  this client during a run. The adapter enforces expiry, revocation,
  revocation freshness and T3 supervision. It is therefore below
  conformance level L1 (SPEC.md section 13).
- One run at a time per Orbit instance: the adapter identifies its run
  as the newest one that appeared after its dispatch.
- Adapter-level codes outside the protocol registry: vendor_unavailable,
  dispatch_outcome_unknown, run_timeout.
