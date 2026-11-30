#!/usr/bin/env python3
"""Drive the Orbit adapter through Boston Dynamics' own client, against a local stand-in.

Needs: pip install bosdyn-orbit cryptography
"""
import copy, os, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1"
# requests lets a CA bundle from the environment override the one given to the client.
# The stand-in has its own certificate, so the test must be the one to name the CA.
for var in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
    os.environ.pop(var, None)
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pam
import demo_world as w
from orbit_adapter import OrbitAdapter
from stub_orbit import StubOrbit, TOKEN

from bosdyn.orbit.client import Client

WALK = {"uuid": "walk-pump-104", "name": "Inspect PUMP-104"}
CONFIG = {"adapter_id": "adapter-fleet-demo", "robots": {"alpha-01": "robot-alpha"},
          "walks": {"inspect_asset/PUMP-104": "walk-pump-104"},
          "channels": {"spot-cam-ptz": "photo", "spot-cam-ir": "thermal"},
          "driver_id": "pam-adapter", "poll_s": 0, "run_timeout_s": 20}
CAPTURES = {"spot-cam-ptz": b"\xff\xd8 jpeg bytes of PUMP-104", "spot-cam-ir": b"\x89PNG thermal bytes of PUMP-104"}

def main():
    results = []
    def check(label, cond, detail=""):
        results.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + label + (f"  ({detail})" if detail and not cond else ""))

    # The demo fixtures are signed for a fixed instant. The adapter runs on a clock that
    # starts there and advances in real time, so vendor timestamps and ours line up.
    offset = datetime.now(timezone.utc) - w.NOW
    class Clock:
        skew = timedelta(0)
        def __call__(self):
            return datetime.now(timezone.utc) - offset + self.skew

    def rig(outcome="SUCCESS", captures=CAPTURES, token=TOKEN, refresh=None, store=None):
        stub = StubOrbit({"walk-pump-104": WALK}, captures, outcome=outcome)
        client = Client(stub.hostname, verify=stub.cafile)       # the vendor's client, unmodified
        client.authenticate_with_api_token(token)
        stops, clock = [], Clock()
        adapter = OrbitAdapter(
            client, CONFIG,
            sign_evidence=lambda ev: w.sign("evidence", ev, "adapter-fleet-1", ev["provenance"]["timestamp"]),
            safe_stop=lambda nickname, codes: stops.append((nickname, codes)),
            refresh=refresh or (lambda: {}),
            store_path=store or Path(tempfile.mkdtemp(prefix="pam-orbit-")) / "consumed.json", clock=clock)
        return stub, adapter, stops, clock

    ctx = w.context()
    profile = ctx["operator_profile"]

    print("-- a verified mission reaches Orbit")
    store = Path(tempfile.mkdtemp(prefix="pam-orbit-")) / "consumed.json"
    stub, adapter, stops, clock = rig(store=store)
    bundle = w.bundle(mid="msn-orbit-1")
    out = adapter.dispatch(bundle, ctx)
    check("edge verification passed and the mission ran to completed",
          out["states"] == ["dispatched", "running", "completed"], str(out))
    check("the vendor client sent one dispatch, for the configured robot and walk",
          stub.dispatches == [{"nickname": "robot-alpha", "walk": WALK, "driver": "pam-adapter"}])
    check("the request sequence is the vendor's: session, authenticate, walk, dispatch, runs, captures, data",
          [p for _, p in stub.requests if not p.startswith("/api/v0/runs")][:5] == [
              "/", "/api/v0/api_token/authenticate", "/api/v0/site_walks/walk-pump-104/",
              "/api/v0/calendar/mission/dispatch/robot-alpha", "/api/v0/run_captures/"])
    ev = out["evidence"]
    by_kind = {a["kind"]: a for a in ev["artifacts"]}
    check("evidence carries the digest of the exact bytes Orbit served, mapped to PAM kinds",
          by_kind["photo"]["digest"] == pam.sha256_digest(CAPTURES["spot-cam-ptz"])
          and by_kind["thermal"]["digest"] == pam.sha256_digest(CAPTURES["spot-cam-ir"]))
    import json
    from jsonschema import Draft202012Validator
    schema = json.loads((ROOT / "schemas" / "evidence.schema.json").read_text())
    check("evidence is schema-valid, signed by the adapter key, and closes the mandate",
          not list(Draft202012Validator(schema).iter_errors(ev))
          and not pam.evidence_errors(ev, profile, ctx["revocation_list"], ev["provenance"]["timestamp"], out["raw"])
          and not pam.closure_errors(bundle["mandate"], [ev]))
    check("no safe stop was needed", stops == [])

    print("-- nothing reaches Orbit without a valid chain")
    n = len(stub.dispatches)
    out = adapter.dispatch(bundle, ctx)
    check("the same bundle again: replayed, no dispatch", "replayed" in out["codes"] and len(stub.dispatches) == n)
    stub2, restarted, _, _ = rig(store=store)
    out = restarted.dispatch(bundle, ctx)
    check("after an adapter restart the mandate is still consumed: no dispatch",
          "replayed" in out["codes"] and stub2.dispatches == [])
    tampered = w.bundle(mid="msn-orbit-2"); tampered["mandate"]["limits"]["max_speed_mps"] = 3.0
    out = restarted.dispatch(tampered, ctx)
    check("a tampered mandate: no dispatch", "signature_invalid" in out["codes"] and stub2.dispatches == [])
    other = w.bundle(mid="msn-orbit-3", robot="bravo-01")
    out = restarted.dispatch(other, ctx)
    check("a bundle for another robot: no dispatch", "scope_mismatch" in out["codes"] and stub2.dispatches == [])
    posts = [p for m, p in stub2.requests if m == "POST"]
    check("the stand-in saw no POST at all from the refused bundles", posts == [])
    unmapped = w.bundle(mid="msn-orbit-4", asset="PUMP-200")
    out = restarted.dispatch(unmapped, ctx)
    check("a mission with no configured walk is refused, not improvised",
          out["states"] == ["rejected"] and stub2.dispatches == [])

    print("-- failure is never retried")
    stub3, a3, stops3, _ = rig(outcome="FAILURE")
    out = a3.dispatch(w.bundle(mid="msn-orbit-5"), ctx)
    check("Orbit reports FAILURE: needs_recovery, exactly one dispatch, no retry",
          out["states"][-1] == "needs_recovery" and len(stub3.dispatches) == 1)
    stub4, a4, _, _ = rig(captures={"spot-cam-ptz": CAPTURES["spot-cam-ptz"]})
    out = a4.dispatch(w.bundle(mid="msn-orbit-6"), ctx)
    check("the run succeeds but the thermal capture is missing: failed, not completed",
          out["states"][-1] == "failed" and out["detail"] == "missing evidence: thermal")
    stub5, a5, _, _ = rig(token="wrong-token")
    out = a5.dispatch(w.bundle(mid="msn-orbit-7"), ctx)
    check("Orbit refuses the API token: nothing dispatched and the mandate is not consumed",
          out["codes"] == ["vendor_unavailable"] and stub5.dispatches == []
          and a5.store == {"consumed_mandates": [], "dispatched_missions": []})
    stub8, a8, stops8, _ = rig()
    real_post = a8.client.post_dispatch_mission_to_robot
    def dropped(*args, **kw):
        real_post(*args, **kw)
        raise ConnectionError("connection reset after the request was sent")
    a8.client.post_dispatch_mission_to_robot = dropped
    out = a8.dispatch(w.bundle(mid="msn-orbit-10"), ctx)
    check("connection lost during dispatch: outcome unknown, so safe stop and needs_recovery, no retry",
          out["states"] == ["dispatched", "needs_recovery"] and len(stub8.dispatches) == 1
          and stops8 == [("robot-alpha", ["dispatch_outcome_unknown"])])
    stub8.stop()

    print("-- the mandate still binds while Orbit runs")
    b = w.bundle(mid="msn-orbit-8")
    revoked = w.revocation_list(sequence=42, mandates=[b["mandate"]["id"]])
    stub6, a6, stops6, _ = rig(refresh=lambda: {"revocation_list": revoked})
    out = a6.dispatch(b, ctx)
    check("revoked while running: safe stop requested for the robot, mission blocked",
          out["states"][-1] == "blocked" and stops6 == [("robot-alpha", ["revoked"])])
    stub7, a7, stops7, clock7 = rig()
    calls = []
    def lose_control_plane():
        calls.append(1)
        if len(calls) == 2:
            clock7.skew = timedelta(minutes=11)     # no newer revocation list ever arrives
        return {}
    a7.refresh = lose_control_plane
    out = a7.dispatch(w.bundle(mid="msn-orbit-9"), ctx)
    check("control plane lost past the freshness bound: safe stop, not blind continuation",
          out["states"][-1] == "blocked" and stops7 == [("robot-alpha", ["revocation_unavailable"])])
    try:
        OrbitAdapter(None, CONFIG, None, None, None, "x")
        refused = False
    except ValueError:
        refused = True
    check("an adapter built without a safe stop refuses to exist", refused)

    for s in (stub, stub2, stub3, stub4, stub5, stub6, stub7):
        s.stop()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main())
