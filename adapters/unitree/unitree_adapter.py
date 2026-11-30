"""PAM adapter for Unitree Go2, over the vendor's SDK2 for Python.

Unitree has no fleet manager like Orbit, so this adapter is the edge
agent: it verifies the dispatch bundle, then composes the vendor's
high-level primitives into a qualified skill locally. Those primitives
(Move, StopMove) never leave this file. Nothing here is exposed to an
agent through PAM.

What is taken from unitree_sdk2_python, commit 814556d (2026-09-21),
package version 1.0.1, and nothing else:
  - core.channel: ChannelFactoryInitialize, ChannelSubscriber
  - go2.sport.SportClient: Move(vx, vy, vyaw), StopMove(), Damp()
    (API ids 1008, 1003, 1001), each returning 0 on success
  - go2.video.VideoClient: GetImageSample() -> (code, image bytes)
  - idl.unitree_go.msg.dds_.SportModeState_: velocity[3], position[3]

Because the SDK gives both measured velocity and a stop call, this
adapter enforces the speed limit of the mandate from telemetry and
stops the robot itself. With a zone_of function it also enforces zones.

Status: tested over real DDS on one machine, with the vendor's client
on one side and a stand-in robot built on the vendor's own RPC server
class on the other (stub_go2.py). Never run against a real Go2.

ASSUMPTION, to confirm on a robot: the Go2 publishes SportModeState_ on
"rt/sportmodestate". The SDK at this commit names the topic only for
other models ("rt/lf/sportmodestate" for A2 and AS2), so it is a
configuration value here.

The SDK pins cyclonedds 0.10.2, which has no build for current Python
versions. The tests ran with cyclonedds 11.1.0.
"""
import json, math, os, time
from datetime import datetime, timezone
from pathlib import Path

import pam

DEFAULT_STATE_TOPIC = "rt/sportmodestate"

class StateFeed:
    """Latest SportModeState_ from the robot, and how old it is."""
    def __init__(self, topic=DEFAULT_STATE_TOPIC):
        from unitree_sdk2py.core.channel import ChannelSubscriber
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import SportModeState_
        self.latest, self.at = None, None
        self.sub = ChannelSubscriber(topic, SportModeState_)
        self.sub.Init(self._on_state, 10)

    def _on_state(self, msg):
        self.latest, self.at = msg, time.monotonic()

    def read(self):
        if self.latest is None:
            return None, math.inf
        return self.latest, time.monotonic() - self.at

def front_camera(video_client):
    """Evidence source for kind photo: the Go2 front camera through the vendor's VideoClient."""
    def capture():
        code, data = video_client.GetImageSample()
        return bytes(data) if code == 0 and data else None
    return capture

class UnitreeAdapter:
    ENFORCES = ("speed_limit", "no_go_zone", "zone_left", "expired", "revoked",
                "revocation_unavailable", "supervision_lost")

    def __init__(self, sport, state, config, sign_evidence, refresh, store_path, captures,
                 zone_of=None, clock=None, sleep=time.sleep):
        """
        sport          an initialised unitree_sdk2py SportClient
        state          a StateFeed
        config         adapter_id, robot_id, routines {"skill_id/target_asset": [steps]},
                       tick_s, telemetry_max_age_s, stop_fallback (None or "damp")
                       step: {"move": [vx, vy, vyaw], "seconds": s} or {"capture": kind}
        sign_evidence  callable(evidence) -> signature entry, made with the adapter key
        refresh        callable() -> {"revocation_list": ..., "supervision_heartbeat": ...}
        store_path     file that durably records consumed mandates and dispatched missions
        captures       {evidence kind: callable() -> bytes or None}
        zone_of        optional callable(position) -> zone id. Without it zones are not enforced.
        """
        self.sport, self.state, self.config = sport, state, config
        self.sign_evidence, self.refresh, self.captures = sign_evidence, refresh, captures
        self.zone_of, self.sleep = zone_of, sleep
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.store_path = Path(store_path)
        self.store = (json.loads(self.store_path.read_text()) if self.store_path.exists()
                      else {"consumed_mandates": [], "dispatched_missions": []})

    def _now(self):
        return self.clock().strftime("%Y-%m-%dT%H:%M:%SZ")

    def _persist(self):
        tmp = self.store_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.store))
        with open(tmp) as f:
            os.fsync(f.fileno())
        os.replace(tmp, self.store_path)

    def _stop(self):
        """True when the robot acknowledged the stop."""
        try:
            if self.sport.StopMove() == 0:
                return True
        except Exception:
            pass
        if self.config.get("stop_fallback") == "damp":
            try:
                self.sport.Damp()
            except Exception:
                pass
        return False

    def _violations(self, mandate, edge_state):
        """One look at the robot. Returns the codes that require a stop, now."""
        msg, age = self.state.read()
        if age > self.config.get("telemetry_max_age_s", 0.5):
            return ["telemetry_lost"]         # the envelope cannot be checked blind
        if mandate is None:
            return []
        sample = {"at": self._now(), "speed_mps": math.hypot(msg.velocity[0], msg.velocity[1])}
        if self.zone_of is not None:
            sample["zone"] = self.zone_of(list(msg.position))
        edge_state.update(self.refresh() or {})
        return pam.envelope_violations(mandate, sample, edge_state)

    def dispatch(self, bundle, ctx):
        """Verify, then and only then command the robot. Returns the states reached and why."""
        mission, mandate = bundle["mission"], bundle.get("mandate")
        ctx = {**ctx, "now": self._now(), **self.store}
        codes = pam.edge_verify(bundle, ctx)
        if codes:
            return {"states": ["rejected"], "codes": codes}

        routine = self.config["routines"].get(f"{mission['skill_id']}/{mission.get('target_asset')}")
        if routine is None or mission["robot_id"] != self.config["robot_id"]:
            return {"states": ["rejected"], "codes": ["skill_release_mismatch"],
                    "detail": "no local routine is qualified for this mission"}
        if mandate:
            limit = mandate["limits"]["max_speed_mps"]
            if any(math.hypot(s["move"][0], s["move"][1]) > limit for s in routine if "move" in s):
                return {"states": ["rejected"], "codes": ["routine_exceeds_mandate"],
                        "detail": "the routine commands a speed above the mandate limit"}

        # Nothing has moved and nothing is consumed until the robot is seen alive.
        if self.state.read()[1] > self.config.get("telemetry_max_age_s", 0.5):
            return {"states": [], "codes": ["vendor_unavailable"], "detail": "no telemetry from the robot"}

        # Single use is recorded durably before anything can move (SPEC.md section 9).
        self.store["dispatched_missions"].append(mission["id"])
        if mandate and mandate["binding"] == "mission":
            self.store["consumed_mandates"].append(mandate["id"])
        self._persist()

        states, raw = ["dispatched", "running"], {}
        edge_state = {"operator_profile": ctx["operator_profile"], "revocation_list": ctx["revocation_list"],
                      "supervision_heartbeat": ctx.get("supervision_heartbeat")}
        tick = self.config.get("tick_s", 0.1)
        try:
            for step in routine:
                if "capture" in step:
                    source = self.captures.get(step["capture"])
                    data = source() if source else None
                    if data:
                        raw[f"media/{mission['id']}/{step['capture']}"] = data
                    continue
                end = time.monotonic() + step["seconds"]
                while time.monotonic() < end:
                    violations = self._violations(mandate, edge_state)
                    if violations:
                        stopped = self._stop()
                        return {"states": states + (["blocked"] if stopped else ["needs_recovery"]),
                                "codes": violations, "detail": "" if stopped else "the robot did not acknowledge the stop"}
                    if self.sport.Move(*step["move"]) != 0:
                        raise RuntimeError("Move was not accepted")
                    self.sleep(tick)
                if not self._stop():
                    return {"states": states + ["needs_recovery"], "codes": [],
                            "detail": "the robot did not acknowledge the stop"}
        except Exception as e:
            # Contact or control was lost mid-motion. Where the robot is now is a human's call.
            self._stop()
            return {"states": states + ["needs_recovery"], "codes": [], "detail": f"Unitree SDK: {e}"}

        evidence = self._evidence(mission, mandate, raw)
        missing = pam.closure_errors(mandate, [evidence]) if mandate else []
        return {"states": states + (["failed"] if missing else ["completed"]), "codes": [],
                "detail": "; ".join(missing), "evidence": evidence, "raw": raw}

    def _evidence(self, mission, mandate, raw):
        artifacts = [{"ref": ref, "kind": ref.rsplit("/", 1)[1], "digest": pam.sha256_digest(data),
                      "size_bytes": len(data)} for ref, data in sorted(raw.items())]
        evidence = {
            "id": f"ev-{mission['id']}", "pam_version": pam.PAM_VERSION, "mission_id": mission["id"],
            "mandate_id": mandate["id"] if mandate else None, "robot_id": mission["robot_id"],
            "kind": "inspection_capture_set", "media_refs": [a["ref"] for a in artifacts],
            "artifacts": artifacts, "claims": [],
            "provenance": {"sensor": "go2 front camera and payloads",
                           "skill_release": f"{mission['skill_id']}@{mission['skill_version']}",
                           "adapter_id": self.config["adapter_id"], "timestamp": self._now(),
                           "artifact_hash": pam.sha256_digest(pam.jcs(artifacts))}}
        evidence["signature"] = self.sign_evidence(evidence)
        return evidence
