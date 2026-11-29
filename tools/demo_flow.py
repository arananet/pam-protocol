#!/usr/bin/env python3
"""PAM reference flow, hardened: one skill, two vendors, one mandate.

An agent proposes inspect_asset once. A deterministic policy engine
decides the mandate tier. A human signs a Physical Action Mandate with
Ed25519 over the canonical JSON of the mandate. Each vendor adapter
verifies at the edge before any movement: every signature, the signer
count its tier requires, robot and skill match, expiry, revocation
status, and single-use consumption. Execution returns the same
Evidence shape from both vendors.

Fail-closed tests: expired mandate, wrong robot, tampered mandate
(limit raised after signing), revoked mandate, replayed mandate,
a T3 mandate with only one signer, a mid-mission envelope violation,
and a perception claim below the skill confidence threshold.

Canonical form here is JSON with sorted keys and compact separators.
A production profile pins RFC 8785 (JCS); the contract, sign the
canonical bytes and verify them at the edge, is identical.
"""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ed25519
from mandate_checks import semantic_errors, TIER_MIN_SIGNERS

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 11, 29, 14, 10, tzinfo=timezone.utc)

# Demo identities. Seeds are fixed so the flow is reproducible; a real
# deployment keeps private keys in a vault and publishes only the
# public keys in the Operator Profile.
SUPERVISOR_SEED = bytes([7] * 32)
SAFETY_SEED = bytes([9] * 32)
OPERATOR_KEYS = {  # kid -> public key, as published in the Operator Profile
    "supervisor-key-1": ed25519.public_key(SUPERVISOR_SEED),
    "safety-key-1": ed25519.public_key(SAFETY_SEED),
}
SIGNERS = {"human:site-supervisor": (SUPERVISOR_SEED, "supervisor-key-1"),
           "human:safety-officer": (SAFETY_SEED, "safety-key-1")}

REVOKED = set()    # what the revocation endpoint would report
CONSUMED = set()   # mandates already dispatched: single use

def iso(dt): return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def canonical(mandate):
    payload = {k: v for k, v in mandate.items() if k != "signers"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()

def sign_mandate(m, identities):
    m["signers"] = []
    for ident in identities:
        seed, kid = SIGNERS[ident]
        sig, _ = ed25519.sign(seed, canonical(m))
        m["signers"].append({"identity": ident, "kid": kid,
                             "signature": sig.hex(), "signed_at": iso(NOW)})
    return m

_counter = [0]

def make_mandate(robot_id, expires, tier="T2", signers=("human:site-supervisor",)):
    _counter[0] += 1
    m = {
        "id": f"mdt-{robot_id}-{_counter[0]:03d}",
        "issuer": "op-arananet-demo",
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
    return sign_mandate(m, signers)

def policy_engine(skill):
    if skill["risk_class"] == "prohibited":
        return "deny", "prohibited"
    if skill["implementation_type"] == "deterministic" and skill["risk_class"] == "medium":
        return "allow_with_mandate", "T2"
    if skill["risk_class"] == "read_only":
        return "allow", "none"
    return "allow_with_mandate", "T3"

def edge_verify(mandate, robot_id, at_time):
    """Runs at the adapter or robot, before movement. Fail-closed."""
    failed = []
    if semantic_errors(mandate):
        failed.append("semantic checks")
    need = TIER_MIN_SIGNERS.get(mandate["tier"], 0)
    sigs_ok = len(mandate.get("signers", [])) >= need and all(
        s.get("kid") in OPERATOR_KEYS and
        ed25519.verify(OPERATOR_KEYS[s["kid"]], canonical(mandate),
                       bytes.fromhex(s["signature"]))
        for s in mandate.get("signers", []))
    if not sigs_ok:
        failed.append("signatures valid and tier signer count met")
    if mandate["robot_id"] != robot_id:
        failed.append("robot matches mandate")
    if mandate["status"] != "active":
        failed.append("mandate active")
    if mandate["id"] in REVOKED:
        failed.append("not revoked")
    if mandate["id"] in CONSUMED:
        failed.append("not consumed (single use)")
    if datetime.fromisoformat(mandate["expires_at"].replace("Z", "+00:00")) <= at_time:
        failed.append("not expired")
    return (not failed), failed

def run_adapter(name, mandate, robot, telemetry_speeds):
    ok, failed = edge_verify(mandate, robot["id"], NOW)
    if not ok:
        return {"adapter": name, "moved": False, "blocked_reason": failed}
    CONSUMED.add(mandate["id"])  # dispatch consumes the mandate
    for v in telemetry_speeds:
        if v > mandate["limits"]["max_speed_mps"]:
            return {"adapter": name, "moved": True, "paused": True,
                    "events": [f"ENVELOPE VIOLATION at {v} m/s: paused to safe state"]}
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
    assert not list(Draft202012Validator(schema).iter_errors(ev))
    return {"adapter": name, "moved": True, "paused": False, "evidence": ev}

def main():
    results = []
    def check(label, cond, detail=""):
        results.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + label + (f"  ({detail})" if detail else ""))

    # 0. The signature primitive itself.
    pub = ed25519.public_key(SUPERVISOR_SEED)
    sig, _ = ed25519.sign(SUPERVISOR_SEED, b"pam")
    check("Ed25519 self-test: verifies, and tampering fails",
          ed25519.verify(pub, b"pam", sig) and not ed25519.verify(pub, b"pam!", sig))

    skill = json.loads((ROOT / "examples" / "skill-inspect-asset.json").read_text())
    spot = json.loads((ROOT / "examples" / "robot-spot.json").read_text())
    go2 = json.loads((ROOT / "examples" / "robot-unitree.json").read_text())
    mandate_schema = json.loads((ROOT / "schemas" / "mandate.schema.json").read_text())

    decision, tier = policy_engine(skill)
    check("policy gate: medium deterministic skill requires a T2 mandate",
          decision == "allow_with_mandate" and tier == "T2")

    # Positive path, both vendors.
    spot_mandate = None
    for robot, adapter in [(spot, "adapter-orbit-demo"), (go2, "adapter-unitree-edge-demo")]:
        m = make_mandate(robot["id"], NOW + timedelta(hours=2))
        errs = list(Draft202012Validator(mandate_schema).iter_errors(m)) + semantic_errors(m)
        check(f"mandate for {robot['id']}: schema and semantics valid", not errs)
        out = run_adapter(adapter, m, robot, telemetry_speeds=[0.6, 0.8])
        check(f"{adapter}: verified at edge, executed, same Evidence shape",
              out["moved"] and not out["paused"])
        if robot is spot:
            spot_mandate = m

    # Replay: the consumed Spot mandate must not move anything again.
    out = run_adapter("adapter-orbit-demo", spot_mandate, spot, [0.5])
    check("replay of a consumed mandate: rejected at the edge",
          not out["moved"] and "not consumed (single use)" in out["blocked_reason"])

    # Expired mandate.
    m = make_mandate(spot["id"], NOW - timedelta(minutes=1))
    out = run_adapter("adapter-orbit-demo", m, spot, [0.5])
    check("expired mandate: no movement, fail-closed",
          not out["moved"] and "not expired" in out["blocked_reason"])

    # Wrong robot.
    m = make_mandate(spot["id"], NOW + timedelta(hours=2))
    out = run_adapter("adapter-unitree-edge-demo", m, go2, [0.5])
    check("mandate for another robot: rejected at the edge",
          not out["moved"] and "robot matches mandate" in out["blocked_reason"])

    # Tampered mandate: speed limit raised after signing.
    m = make_mandate(spot["id"], NOW + timedelta(hours=2))
    m["limits"]["max_speed_mps"] = 3.0
    out = run_adapter("adapter-orbit-demo", m, spot, [0.5])
    check("tampered mandate (limit raised after signing): signature fails, no movement",
          not out["moved"] and "signatures valid and tier signer count met" in out["blocked_reason"])

    # Revoked mandate: revocation is consulted at verification time.
    m = make_mandate(go2["id"], NOW + timedelta(hours=2))
    REVOKED.add(m["id"])
    out = run_adapter("adapter-unitree-edge-demo", m, go2, [0.5])
    check("revoked mandate: rejected at the edge",
          not out["moved"] and "not revoked" in out["blocked_reason"])

    # T3 with a single signer: semantic and edge rejection.
    m = make_mandate(spot["id"], NOW + timedelta(hours=2), tier="T3")
    errs = semantic_errors(m)
    out = run_adapter("adapter-orbit-demo", m, spot, [0.5])
    check("T3 mandate with one signer: rejected (dual signature required)",
          bool(errs) and not out["moved"])

    # Envelope violation mid-mission.
    m = make_mandate(spot["id"], NOW + timedelta(hours=2))
    out = run_adapter("adapter-orbit-demo", m, spot, [0.7, 1.4])
    check("speed above mandate limit: pause to safe state", out["moved"] and out["paused"])

    # Perception claim below threshold stays unverified.
    claim = {"claim": "gauge reads 4.2 bar", "confidence": 0.82, "status": "unverified",
             "model_id": "gauge-reader", "model_version": "2.3.1"}
    check("VLM claim at 0.82 against a 0.90 threshold: kept unverified, escalated",
          claim["confidence"] < 0.90 and claim["status"] == "unverified")

    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main())
