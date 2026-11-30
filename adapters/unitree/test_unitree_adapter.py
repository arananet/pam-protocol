#!/usr/bin/env python3
"""Drive the Unitree adapter through the vendor's SDK over real DDS, against a stand-in Go2.

Needs: pip install cyclonedds, and the vendor SDK on the path:
  git clone https://github.com/unitreerobotics/unitree_sdk2_python
  UNITREE_SDK=/path/to/unitree_sdk2_python python3 adapters/unitree/test_unitree_adapter.py
"""
import json, os, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
if os.environ.get("UNITREE_SDK"):
    sys.path.insert(0, os.environ["UNITREE_SDK"])

import pam
import demo_world as w
from unitree_adapter import StateFeed, UnitreeAdapter, front_camera

from unitree_sdk2py.core.channel import ChannelFactoryInitialize
from unitree_sdk2py.go2.sport.sport_client import SportClient
from unitree_sdk2py.go2.video.video_client import VideoClient
from stub_go2 import StubGo2

ROUTINE = [{"move": [0.4, 0.0, 0.0], "seconds": 0.6}, {"capture": "photo"}, {"capture": "thermal"},
           {"move": [-0.4, 0.0, 0.0], "seconds": 0.6}]
CONFIG = {"adapter_id": "adapter-unitree-edge-demo", "robot_id": "go2-01", "tick_s": 0.05,
          "telemetry_max_age_s": 0.3, "routines": {"inspect_asset/PUMP-104": ROUTINE}}
THERMAL = b"\x89PNG stand-in thermal frame from a payload camera"

def main():
    results = []
    def check(label, cond, detail=""):
        results.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + label + (f"  ({detail})" if detail and not cond else ""))

    ChannelFactoryInitialize(int(os.environ.get("PAM_TEST_DDS_DOMAIN", "77")), "lo")
    robot = StubGo2()
    sport = SportClient(); sport.SetTimeout(3.0); sport.Init()      # the vendor's clients, unmodified
    video = VideoClient(); video.SetTimeout(3.0); video.Init()
    feed = StateFeed()
    deadline = time.monotonic() + 10
    while feed.read()[0] is None and time.monotonic() < deadline:
        time.sleep(0.05)

    offset = datetime.now(timezone.utc) - w.NOW        # the fixtures are signed for a fixed instant
    class Clock:
        skew = timedelta(0)
        def __call__(self):
            return datetime.now(timezone.utc) - offset + self.skew

    def adapter(config=CONFIG, refresh=None, store=None, zone_of=None, captures=None):
        robot.reset()
        time.sleep(0.15)
        clock = Clock()
        a = UnitreeAdapter(
            sport, feed, config,
            sign_evidence=lambda ev: w.sign("evidence", ev, "adapter-unitree-1", ev["provenance"]["timestamp"]),
            refresh=refresh or (lambda: {}),
            store_path=store or Path(tempfile.mkdtemp(prefix="pam-unitree-")) / "consumed.json",
            captures=captures or {"photo": front_camera(video), "thermal": lambda: THERMAL},
            zone_of=zone_of, clock=clock)
        return a, clock

    ctx = w.context(robot="go2-01")
    profile = ctx["operator_profile"]
    def bundle(mid, **kw):
        return w.bundle(mid=mid, robot="go2-01", **kw)

    print("-- a verified mission moves the robot")
    store = Path(tempfile.mkdtemp(prefix="pam-unitree-")) / "consumed.json"
    a, _ = adapter(store=store)
    b = bundle("msn-go2-1")
    out = a.dispatch(b, ctx)
    check("edge verification passed and the mission ran to completed",
          out["states"] == ["dispatched", "running", "completed"], str(out)[:300])
    check("the robot received the routine as vendor Move commands, then stops",
          set(robot.moves) == {(0.4, 0.0, 0.0), (-0.4, 0.0, 0.0)} and robot.stops == 2 and robot.damps == 0,
          f"{set(robot.moves)} stops={robot.stops}")
    ev = out["evidence"]
    kinds = {x["kind"]: x for x in ev["artifacts"]}
    check("the photo is the exact bytes the vendor VideoClient returned",
          kinds["photo"]["digest"] == pam.sha256_digest(StubGo2.IMAGE))
    from jsonschema import Draft202012Validator
    schema = json.loads((ROOT / "schemas" / "evidence.schema.json").read_text())
    check("evidence is schema-valid, signed by the adapter key, and closes the mandate",
          not list(Draft202012Validator(schema).iter_errors(ev))
          and not pam.evidence_errors(ev, profile, ctx["revocation_list"], ev["provenance"]["timestamp"], out["raw"])
          and not pam.closure_errors(b["mandate"], [ev]))

    print("-- nothing moves without a valid chain")
    robot.reset()
    out = a.dispatch(b, ctx)
    check("the same bundle again: replayed, no command sent", "replayed" in out["codes"] and robot.moves == [])
    a2, _ = adapter(store=store)
    out = a2.dispatch(b, ctx)
    check("after an adapter restart the mandate is still consumed", "replayed" in out["codes"] and robot.moves == [])
    t = bundle("msn-go2-2"); t["mandate"]["limits"]["max_speed_mps"] = 3.0
    out = a2.dispatch(t, ctx)
    check("a tampered mandate: no command sent", "signature_invalid" in out["codes"] and robot.moves == [])
    out = a2.dispatch(w.bundle(mid="msn-go2-3"), ctx)
    check("a bundle for the Spot: no command sent", "scope_mismatch" in out["codes"] and robot.moves == [])
    out = a2.dispatch(bundle("msn-go2-4", asset="PUMP-200"), ctx)
    check("a mission with no qualified local routine is refused, not improvised",
          out["states"] == ["rejected"] and robot.moves == [])
    fast = dict(CONFIG, routines={"inspect_asset/PUMP-104": [{"move": [1.5, 0.0, 0.0], "seconds": 0.5}]})
    a3, _ = adapter(config=fast)
    out = a3.dispatch(bundle("msn-go2-5"), ctx)
    check("a routine that commands more than the mandate limit is refused before it starts",
          out["codes"] == ["routine_exceeds_mandate"] and robot.moves == []
          and a3.store == {"consumed_mandates": [], "dispatched_missions": []})

    print("-- the envelope is enforced from telemetry")
    a4, _ = adapter()
    robot.gain = 3.0               # commanded 0.4 m/s, measured 1.2 m/s: over the 1.0 limit
    started = time.monotonic()
    out = a4.dispatch(bundle("msn-go2-6"), ctx)
    reaction = time.monotonic() - started
    check("measured speed above the mandate limit: stopped through the vendor StopMove, mission blocked",
          out["states"][-1] == "blocked" and out["codes"] == ["speed_limit"] and robot.stops == 1
          and robot.commanded == [0.0, 0.0, 0.0], str(out)[:200])
    check(f"the stop came within a few control ticks ({reaction:.2f} s)", reaction < 0.5)
    a5, _ = adapter(zone_of=lambda p: "bay-3" if p[0] < 0.1 else "bay-3/hot-loop")
    out = a5.dispatch(bundle("msn-go2-7"), ctx)
    check("the robot crosses into a no-go zone: stopped, mission blocked",
          out["states"][-1] == "blocked" and out["codes"] == ["no_go_zone"] and robot.stops == 1)
    a6, _ = adapter()
    def silence():
        if len(robot.moves) >= 3:
            robot.telemetry = False
        return {}
    a6.refresh = silence
    out = a6.dispatch(bundle("msn-go2-8"), ctx)
    check("telemetry stops arriving: the adapter stops the robot rather than drive blind",
          out["states"][-1] == "blocked" and out["codes"] == ["telemetry_lost"] and robot.stops == 1)
    b9 = bundle("msn-go2-9")
    revoked = w.revocation_list(sequence=42, mandates=[b9["mandate"]["id"]])
    a7, _ = adapter()
    a7.refresh = lambda: {"revocation_list": revoked} if len(robot.moves) >= 3 else {}
    out = a7.dispatch(b9, ctx)
    check("mandate revoked while moving: stopped, mission blocked",
          out["states"][-1] == "blocked" and out["codes"] == ["revoked"] and robot.stops == 1)
    a8, clock8 = adapter()
    def offline():
        if len(robot.moves) >= 3:
            clock8.skew = timedelta(minutes=11)
        return {}
    a8.refresh = offline
    out = a8.dispatch(bundle("msn-go2-10"), ctx)
    check("control plane lost past the freshness bound: stopped, not blind continuation",
          out["states"][-1] == "blocked" and "revocation_unavailable" in out["codes"] and robot.stops == 1)

    print("-- when things go wrong")
    a9, _ = adapter()
    robot.gain, robot.stop_code = 3.0, 3104
    out = a9.dispatch(bundle("msn-go2-11"), ctx)
    check("the robot does not acknowledge the stop: needs_recovery, no retry",
          out["states"][-1] == "needs_recovery" and robot.stops == 1 and robot.damps == 0)
    a10, _ = adapter(config=dict(CONFIG, stop_fallback="damp"))
    robot.gain, robot.stop_code = 3.0, 3104
    out = a10.dispatch(bundle("msn-go2-12"), ctx)
    check("with the damp fallback configured, an unacknowledged stop escalates to the vendor Damp",
          out["states"][-1] == "needs_recovery" and robot.damps == 1)
    a11, _ = adapter()
    robot.telemetry = False
    time.sleep(0.5)
    out = a11.dispatch(bundle("msn-go2-13"), ctx)
    check("no telemetry before start: nothing moves and the mandate is not consumed",
          out["codes"] == ["vendor_unavailable"] and robot.moves == []
          and a11.store == {"consumed_mandates": [], "dispatched_missions": []})
    a12, _ = adapter(captures={"photo": front_camera(video)})
    out = a12.dispatch(bundle("msn-go2-14"), ctx)
    check("no thermal source on this robot: the mission ends failed, not completed",
          out["states"][-1] == "failed" and out["detail"] == "missing evidence: thermal")

    robot.running = False
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1

if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)          # DDS threads from the vendor SDK do not always let the interpreter exit
