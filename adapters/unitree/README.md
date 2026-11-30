# Physical Action Mandate Protocol: adapter for Unitree Go2

> PAM is an independent project. It is not affiliated with, sponsored by
> or endorsed by any robot vendor. Company and product names are
> trademarks of their respective owners and appear only where they are
> needed to identify the system an adapter talks to.

## Vendor software and its licence

This adapter uses `unitree_sdk2_python`, published by Unitree Robotics
under the BSD 3-Clause licence. It is not redistributed here: you clone
it yourself. That licence forbids using the name of the copyright holder
to endorse or promote products derived from the software without prior
written permission.

Unitree has no fleet manager, so this adapter is the edge agent. It
verifies a PAM dispatch bundle, then composes the vendor's high-level
primitives into a qualified skill locally, watches the robot's own
telemetry against the mandate, and stops the robot itself when a limit
is broken. `Move` and `StopMove` stay inside the adapter. PAM never
exposes them to an agent.

It uses Unitree's SDK2 for Python (`unitree_sdk2_python`, commit
814556d, package version 1.0.1). The calls and message fields it relies
on are listed at the top of [unitree_adapter.py](unitree_adapter.py).

## What it enforces

| Limit | How |
| --- | --- |
| Speed | Measured velocity from `SportModeState_`, every control tick |
| No-go zones, leaving the zone | From measured position, if you supply `zone_of(position)` |
| Expiry, revocation, revocation freshness, T3 supervision | Every control tick |
| Telemetry lost | Stops: the limits cannot be checked blind |
| Routine faster than the mandate allows | Refused before anything moves |

A stop is the vendor `StopMove`. If the robot does not acknowledge it,
the mission ends in needs_recovery. `stop_fallback: "damp"` escalates to
the vendor `Damp`, which cuts the legs' drive: whether that is safe
where your robot stands is your decision, so it is off by default.

## What has and has not been tested

```bash
pip install cyclonedds jsonschema numpy
git clone https://github.com/unitreerobotics/unitree_sdk2_python
UNITREE_SDK=$PWD/unitree_sdk2_python python3 adapters/unitree/test_unitree_adapter.py   # 20 of 20
```

The test runs the unmodified vendor clients (`SportClient`,
`VideoClient`) over real DDS on one machine. The other end is
[stub_go2.py](stub_go2.py), a stand-in built on the vendor's own RPC
server class that reports the velocity it was commanded, times a gain.
**This adapter has never been run against a real Go2.**

## Field test checklist

For whoever has a Go2 in a safe test area:

1. Confirm the state topic. The adapter assumes `rt/sportmodestate`.
   The SDK at this commit names the topic only for other models
   (`rt/lf/sportmodestate` for A2 and AS2).
2. Check the control tick against your network. The test stops the
   stand-in within about 0.1 s of an overspeed. A real link and a real
   robot will be slower: measure it.
3. Replace the routine with one qualified for your site, and supply
   `zone_of` if you want zones enforced.
4. Supply a thermal source. The SDK offers the front camera only, so
   the `inspect_asset` skill (photo and thermal) cannot close on a bare
   Go2: the mission ends failed with "missing evidence: thermal".
5. Run one T2 inspection, then revoke the mandate mid-run and confirm
   the robot stops.

## Notes

- The SDK pins cyclonedds 0.10.2, which has no build for current Python
  versions. The tests ran with cyclonedds 11.1.0.
- The SDK's `Server` class cannot register a binary handler at this
  commit (it calls `.add` on a dict). Only the stand-in uses that class,
  and works around it. The client side is unaffected.
- Adapter-level codes outside the protocol registry: vendor_unavailable,
  routine_exceeds_mandate.
- Speed is the planar speed, from the first two components of velocity.
