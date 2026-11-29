"""PAM adapter for Boston Dynamics Orbit.

Unlike the adapters in tools/demo_flow.py, this one makes real calls: it
drives Orbit through Boston Dynamics' own client library (bosdyn-orbit),
so the HTTP requests it sends are the vendor's, not ours.

What is taken from the vendor client, version 5.2.0, and nothing else:
  - authenticate_with_api_token            GET  /api/v0/api_token/authenticate
  - get_site_walk_by_id                    GET  /api/v0/site_walks/{uuid}/
  - post_dispatch_mission_to_robot(walk=)  POST /api/v0/calendar/mission/dispatch/{nickname}
  - get_runs(limit, orderBy=newest)        resources[0]["missionStatus"], terminal values
                                           SUCCESS FAILURE ERROR STOPPED NONE UNKNOWN
  - get_run_captures(orderBy=-created_at)  resources[]: dataUrl, channelName, createdAt
  - get_image_response(url)                the raw capture bytes

Status: tested against a local stand-in for Orbit (stub_orbit.py), never
against a real Orbit instance or a robot. Two points need confirmation on
a live system and are marked ASSUMPTION below.

What this adapter cannot do through the Orbit web API: read speed or
position during a run, or stop a run. So it enforces the time-based part
of SPEC.md section 10.1 (expiry, revocation, revocation freshness, T3
supervision) and delegates the stop itself to a safe_stop callable that
the integrator MUST supply, typically the Spot SDK at the robot. There is
no default: an adapter that cannot stop the robot must not start it.
Until speed and zone are enforced too, this adapter is below level L1.
"""
import json, os, time
from datetime import datetime, timezone
from pathlib import Path

import pam

TERMINAL = ("SUCCESS", "FAILURE", "ERROR", "STOPPED", "NONE", "UNKNOWN")   # bosdyn.orbit.utils

class OrbitAdapter:
    ENFORCES = ("expired", "revoked", "revocation_unavailable", "supervision_lost")

    def __init__(self, client, config, sign_evidence, safe_stop, refresh, store_path,
                 clock=None, sleep=time.sleep):
        """
        client         an authenticated bosdyn.orbit.client.Client
        config         adapter_id, robots {pam robot id: Orbit nickname},
                       walks {"skill_id/target_asset": SiteWalk uuid},
                       channels {Orbit channelName: PAM evidence kind},
                       driver_id, poll_s, run_timeout_s
        sign_evidence  callable(evidence) -> signature entry, made with the adapter key
        safe_stop      callable(nickname, codes): brings the robot to a safe state
        refresh        callable() -> {"revocation_list": ..., "supervision_heartbeat": ...},
                       the latest the edge could obtain from the PAM service
        store_path     file that durably records consumed mandates and dispatched missions
        """
        if not callable(safe_stop):
            raise ValueError("safe_stop is required: an adapter that cannot stop must not start")
        self.client, self.config, self.sign_evidence = client, config, sign_evidence
        self.safe_stop, self.refresh, self.sleep = safe_stop, refresh, sleep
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

    def _newest_run(self):
        resources = self.client.get_runs(params={"limit": 1, "orderBy": "newest"}).json()["resources"]
        return resources[0] if resources else None

    def dispatch(self, bundle, ctx):
        """Verify, then and only then call Orbit. Returns the states reached and why."""
        mission, mandate = bundle["mission"], bundle.get("mandate")
        ctx = {**ctx, "now": self._now(), **self.store}
        codes = pam.edge_verify(bundle, ctx)
        if codes:
            return {"states": ["rejected"], "codes": codes}

        walk_uuid = self.config["walks"].get(f"{mission['skill_id']}/{mission.get('target_asset')}")
        nickname = self.config["robots"].get(mission["robot_id"])
        if walk_uuid is None or nickname is None:
            return {"states": ["rejected"], "codes": ["skill_release_mismatch"],
                    "detail": "no Orbit walk or robot is configured for this mission"}

        # Read-only checks first. They cannot move anything, so if Orbit is unreachable the
        # mandate is not consumed and the mission simply stays approved.
        try:
            before = self._newest_run()
            walk = self.client.get_site_walk_by_id(walk_uuid)
            if not walk.ok:
                raise RuntimeError(f"walk lookup returned HTTP {walk.status_code}")
            walk = walk.json()
        except Exception as e:
            return {"states": [], "codes": ["vendor_unavailable"], "detail": f"Orbit: {e}"}

        # Single use is recorded durably before anything can move (SPEC.md section 9).
        self.store["dispatched_missions"].append(mission["id"])
        if mandate and mandate["binding"] == "mission":
            self.store["consumed_mandates"].append(mandate["id"])
        self._persist()

        started = self.clock()
        try:
            sent = self.client.post_dispatch_mission_to_robot(nickname, self.config["driver_id"], walk=walk)
        except Exception as e:
            # The request may or may not have arrived. Whether the robot moves is unknown.
            self.safe_stop(nickname, ["dispatch_outcome_unknown"])
            return {"states": ["dispatched", "needs_recovery"], "codes": [], "detail": f"Orbit dispatch: {e}"}
        if not sent.ok:
            return {"states": ["dispatched", "failed"], "codes": [], "detail": f"Orbit dispatch: HTTP {sent.status_code}"}

        states = ["dispatched", "running"]
        deadline = time.monotonic() + self.config.get("run_timeout_s", 3600)
        state = {"operator_profile": ctx["operator_profile"], "revocation_list": ctx["revocation_list"],
                 "supervision_heartbeat": ctx.get("supervision_heartbeat")}
        while True:
            if mandate:
                state.update(self.refresh() or {})
                violations = pam.envelope_violations(mandate, {"at": self._now()}, state)
                if violations:
                    self.safe_stop(nickname, violations)
                    return {"states": states + ["blocked"], "codes": violations}
            run = self._newest_run()
            # ASSUMPTION: a run resource carries "uuid" (get_run_by_id takes one). The run we
            # started is the newest run that is not the one seen before dispatch.
            ours = run is not None and (before is None or run.get("uuid") != before.get("uuid"))
            if ours and run["missionStatus"] in TERMINAL:
                break
            if time.monotonic() > deadline:
                self.safe_stop(nickname, ["run_timeout"])
                return {"states": states + ["needs_recovery"], "codes": [], "detail": "Orbit run did not end in time"}
            self.sleep(self.config.get("poll_s", 2))

        if run["missionStatus"] != "SUCCESS":
            # The adapter cannot know where the robot stopped. That is a human's call, never a retry.
            return {"states": states + ["needs_recovery"], "codes": [],
                    "detail": f"Orbit missionStatus {run['missionStatus']}"}

        evidence, raw = self._collect(mission, mandate, run, started)
        missing = pam.closure_errors(mandate, [evidence]) if mandate else []
        return {"states": states + (["failed"] if missing else ["completed"]), "codes": [],
                "detail": "; ".join(missing), "evidence": evidence, "raw": raw}

    def _collect(self, mission, mandate, run, started):
        from bosdyn.orbit.utils import datetime_from_isostring
        captures = self.client.get_run_captures(params={"orderBy": "-created_at"}).json()["resources"]
        artifacts, raw = [], {}
        for cap in captures:
            # ASSUMPTION: createdAt is UTC, as the trailing Z in the vendor's own parser implies.
            if datetime_from_isostring(cap["createdAt"]).replace(tzinfo=timezone.utc) < started:
                continue
            data = self.client.get_image_response(f"https://{self.client._hostname}{cap['dataUrl']}").content
            raw[cap["dataUrl"]] = data
            artifacts.append({"ref": cap["dataUrl"],
                              "kind": self.config["channels"].get(cap["channelName"], "unmapped"),
                              "digest": pam.sha256_digest(data), "size_bytes": len(data),
                              "com.bostondynamics.orbit": {"channelName": cap["channelName"]}})
        artifacts.sort(key=lambda a: a["ref"])
        evidence = {
            "id": f"ev-{mission['id']}", "pam_version": pam.PAM_VERSION, "mission_id": mission["id"],
            "mandate_id": mandate["id"] if mandate else None, "robot_id": mission["robot_id"],
            "kind": "inspection_capture_set", "media_refs": [a["ref"] for a in artifacts],
            "artifacts": artifacts, "claims": [],
            "provenance": {"sensor": "orbit run captures",
                           "skill_release": f"{mission['skill_id']}@{mission['skill_version']}",
                           "adapter_id": self.config["adapter_id"], "timestamp": self._now(),
                           "artifact_hash": pam.sha256_digest(pam.jcs(artifacts))},
            "com.bostondynamics.orbit": {"missionStatus": run["missionStatus"]}}
        evidence["signature"] = self.sign_evidence(evidence)
        return evidence, raw
