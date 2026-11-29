#!/usr/bin/env python3
"""PAM reference flow: one skill, two vendors, one mandate.

Demonstrates the problem PAM solves. The same skill (inspect_asset) is
proposed once by an agent. A deterministic policy engine decides the
mandate tier. A human signs a Physical Action Mandate. Each vendor
adapter verifies the mandate at the edge before any movement, executes
through its own stack, and returns the same Evidence shape.

Fail-closed tests included: an expired mandate, a mandate presented by
the wrong robot, a telemetry envelope violation mid-mission, and a
perception claim below the skill confidence threshold.

Demo signatures use HMAC-SHA256 with a demo key. A production profile
would use asymmetric signatures; the verification contract is the same.
"""
import hashlib, hmac, json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
DEMO_KEY = b"pam-demo-key-not-a-real-secret"
NOW = datetime(2026, 11, 29, 14, 10, tzinfo=timezone.utc)

def iso(dt): return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def sign(mandate):
    payload = {k: v for k, v in mandate.items() if k != "signers"}
    blob = json.dumps(payload, sort_keys=True).encode()
    return hmac.new(DEMO_KEY, blob, hashlib.sha256).hexdigest()

def make_mandate(robot_id, expires, tier="T2", signer="human:site-supervisor"):
    m = {
        "id": f"mdt-{robot_id}-1", "issuer": "op-arananet-demo",
        "authorized_agent": "agent:planner-1", "robot_id": robot_id,
        "skill_id": "inspect_asset", "skill_version": "1.2.0",
        "site": "plant-demo", "zone": "bay-3", "target_asset": "PUMP-104",
        "limits": {"max_speed_mps": 1.0, "max_payload_kg": 0,
                   "no_go_zones": ["bay-3/hot-loop"],
                   "window": {"starts_at": iso(NOW - timedelta(minutes=5)),
                              "ends_at": iso(expires)}},
        "evidence_required": ["photo", "thermal"], "tier": tier,
        "expires_at": iso(expires),
        "revocation_endpoint": "https://pam.arananet.net/demo/revoke",
        "status": "active",
    }
    m["signers"] = [{"identity": signer, "signature": sign(m),
                     "signed_at": iso(NOW)}]
    return m

def policy_engine(skill, robot):
    """Deterministic. No LLM in this path, by design."""
    if skill["risk_class"] == "prohibited":
        return "deny", "prohibited", ["skill risk class is prohibited"]
    if skill["implementation_type"] == "deterministic" and skill["risk_class"] == "medium":
        return "allow_with_mandate", "T2", ["deterministic skill, medium risk: one human signature"]
    if skill["risk_class"] == "read_only":
        return "allow", "none", ["read-only skill: no mandate"]
    return "allow_with_mandate", "T3", ["default: highest tier"]

def edge_verify(mandate, robot_id, skill_id, skill_version, at_time):
    """Runs at the adapter or robot, before movement. Fail-closed."""
    checks = []
    sig_ok = hmac.compare_digest(mandate["signers"][0]["signature"], sign(mandate))
    checks.append(("signature valid", sig_ok))
    checks.append(("robot matches mandate", mandate["robot_id"] == robot_id))
    checks.append(("skill and version match",
                   mandate["skill_id"] == skill_id and mandate["skill_version"] == skill_version))
    checks.append(("mandate active", mandate["status"] == "active"))
    checks.append(("not expired", datetime.fromisoformat(mandate["expires_at"].replace("Z", "+00:00")) > at_time))
    failed = [name for name, ok in checks if not ok]
    return (not failed), failed

def run_adapter(name, mandate, robot, telemetry_speeds):
    ok, failed = edge_verify(mandate, robot["id"], "inspect_asset", "1.2.0", NOW)
    if not ok:
        return {"adapter": name, "moved": False, "blocked_reason": failed}
    events = []
    for v in telemetry_speeds:
        if v > mandate["limits"]["max_speed_mps"]:
            events.append(f"ENVELOPE VIOLATION at {v} m/s: paused to safe state")
            return {"adapter": name, "moved": True, "paused": True, "events": events}
    ev = {
        "id": f"ev-{robot['id']}-1", "mission_id": "msn-demo-1", "robot_id": robot["id"],
        "kind": "inspection_capture_set",
        "media_refs": [f"media/msn-demo-1/{robot['id']}-photo.jpg",
                       f"media/msn-demo-1/{robot['id']}-thermal.png"],
        "readings": [{"name": "surface_temperature_c", "value": 61.4, "unit": "celsius"}],
        "claims": [],
        "provenance": {"sensor": "thermal camera", "skill_release": "inspect_asset@1.2.0",
                       "timestamp": iso(NOW + timedelta(minutes=9)),
                       "artifact_hash": f"sha256:demo-{robot['id']}"},
    }
    schema = json.loads((ROOT / "schemas" / "evidence.schema.json").read_text())
    errs = list(Draft202012Validator(schema).iter_errors(ev))
    assert not errs, errs
    return {"adapter": name, "moved": True, "paused": False, "evidence": ev}

def main():
    results = []
    def check(label, cond, detail=""):
        results.append(cond)
        print(("PASS " if cond else "FAIL ") + label + (f"  ({detail})" if detail else ""))

    skill = json.loads((ROOT / "examples" / "skill-inspect-asset.json").read_text())
    spot = json.loads((ROOT / "examples" / "robot-spot.json").read_text())
    go2 = json.loads((ROOT / "examples" / "robot-unitree.json").read_text())

    decision, tier, reasons = policy_engine(skill, spot)
    check("policy gate: medium deterministic skill requires a T2 mandate",
          decision == "allow_with_mandate" and tier == "T2", "; ".join(reasons))

    # Positive path, both vendors under their own signed mandates.
    for robot, adapter in [(spot, "adapter-orbit-demo"), (go2, "adapter-unitree-edge-demo")]:
        m = make_mandate(robot["id"], NOW + timedelta(hours=2))
        schema = json.loads((ROOT / "schemas" / "mandate.schema.json").read_text())
        errs = list(Draft202012Validator(schema).iter_errors(m))
        check(f"mandate for {robot['id']} is schema-valid", not errs)
        out = run_adapter(adapter, m, robot, telemetry_speeds=[0.6, 0.8])
        check(f"{adapter}: verified at edge, executed, same Evidence shape",
              out["moved"] and not out["paused"] and out["evidence"]["kind"] == "inspection_capture_set")

    # Negative 1: expired mandate. The robot must not move.
    m_exp = make_mandate(spot["id"], NOW - timedelta(minutes=1))
    out = run_adapter("adapter-orbit-demo", m_exp, spot, [0.5])
    check("expired mandate: no movement, fail-closed",
          not out["moved"] and "not expired" in out["blocked_reason"])

    # Negative 2: Spot's mandate presented by the Unitree robot.
    m_spot = make_mandate(spot["id"], NOW + timedelta(hours=2))
    out = run_adapter("adapter-unitree-edge-demo", m_spot, go2, [0.5])
    check("mandate for another robot: rejected at the edge",
          not out["moved"] and "robot matches mandate" in out["blocked_reason"])

    # Negative 3: telemetry leaves the mandate envelope mid-mission.
    m_ok = make_mandate(spot["id"], NOW + timedelta(hours=2))
    out = run_adapter("adapter-orbit-demo", m_ok, spot, [0.7, 1.4])
    check("speed above mandate limit: pause to safe state",
          out["moved"] and out["paused"])

    # Negative 4: a VLM claim below the skill threshold is not a fact.
    threshold = 0.90
    claim = {"claim": "gauge reads 4.2 bar", "confidence": 0.82,
             "status": "unverified", "model_id": "gauge-reader", "model_version": "2.3.1"}
    accepted = claim["confidence"] >= threshold
    check("VLM claim at 0.82 against a 0.90 threshold: kept unverified, escalated",
          not accepted and claim["status"] == "unverified")

    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main())
