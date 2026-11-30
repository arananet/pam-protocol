#!/usr/bin/env python3
"""PAM v0.2 reference flow: one skill, two vendors, one chain of authority.

An agent signs a mission request. A deterministic policy engine signs a
PolicyDecision bound to that request. A human signs a Physical Action
Mandate bound to both. Each vendor adapter verifies the whole chain at
the edge before any movement (SPEC.md section 9), enforces the mandate
envelope during the mission, signs its evidence, and the audit log
chains every step.

The two adapters are simulated: they print the vendor call they would
make. Everything else, canonical form, signatures, digests, the
verification algorithm, the revocation list and the audit chain, is
real and is the same code the conformance vectors exercise.
"""
import copy, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ed25519, pam
import demo_world as w

BOTH = ("human:site-supervisor", "human:safety-officer")

class Adapter:
    """What every adapter does, whatever the vendor: verify, then translate."""
    def __init__(self, adapter_id, kid, robot_id, vendor_call):
        self.adapter_id, self.kid, self.robot_id, self.vendor_call = adapter_id, kid, robot_id, vendor_call
        self.consumed, self.dispatched = [], []

    def context(self, **over):
        return w.context(robot=self.robot_id, consumed_mandates=list(self.consumed),
                         dispatched_missions=list(self.dispatched), **over)

    def dispatch(self, bundle, telemetry=(), **ctx_over):
        codes = pam.edge_verify(bundle, self.context(**ctx_over))
        if codes:
            return {"moved": False, "codes": codes}
        mission, mandate = bundle["mission"], bundle["mandate"]
        self.dispatched.append(mission["id"])
        if mandate and mandate["binding"] == "mission":
            self.consumed.append(mandate["id"])
        self.vendor_call(mission)
        for sample in telemetry:
            violations = pam.envelope_violations(mandate, sample, {
                "operator_profile": w.operator_profile(),
                "revocation_list": sample.get("revocations"),
                "supervision_heartbeat": sample.get("heartbeat")})
            if violations:
                return {"moved": True, "paused": True, "violations": violations}
        return {"moved": True, "paused": False, "evidence": self.capture(mission, mandate)}

    def capture(self, mission, mandate, kinds=("photo", "thermal")):
        raw = {f"media/{mission['id']}/{self.robot_id}-{k}": f"raw {k} of {mission['target_asset']}".encode()
               for k in kinds}
        arts = [{"ref": ref, "kind": ref.rsplit("-", 1)[1], "digest": pam.sha256_digest(data),
                 "size_bytes": len(data)} for ref, data in raw.items()]
        ev = {"id": f"ev-{mission['id'][4:]}-{self.robot_id}", "pam_version": w.V,
              "mission_id": mission["id"], "mandate_id": mandate["id"], "robot_id": self.robot_id,
              "kind": "inspection_capture_set", "media_refs": list(raw), "artifacts": arts,
              "readings": [{"name": "surface_temperature_c", "value": 61.4, "unit": "celsius"}],
              "claims": [],
              "provenance": {"sensor": "inspection gimbal",
                             "skill_release": f"{mission['skill_id']}@{mission['skill_version']}",
                             "adapter_id": self.adapter_id, "timestamp": w.at(minutes=9),
                             "artifact_hash": pam.sha256_digest(pam.jcs(arts))}}
        ev["signature"] = w.sign("evidence", ev, self.kid, w.at(minutes=9))
        return ev, raw

def fleet_call(m):      # fleet-first vendor: a pre-recorded mission in its fleet manager
    print(f"     [simulated] fleet manager REST: run pre-recorded mission '{m['skill_id']}/{m['target_asset']}'")

def edge_call(m):       # robot-first vendor: the edge agent composes SDK primitives locally
    print(f"     [simulated] edge agent over the robot SDK: execute local routine '{m['skill_id']}/{m['target_asset']}'")

def main():
    results = []
    def check(label, cond, detail=""):
        results.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + label + (f"  ({detail})" if detail else ""))
    def rejected(out, code):
        return (not out["moved"]) and code in out["codes"]

    alpha = Adapter("adapter-fleet-demo", "adapter-fleet-1", "alpha-01", fleet_call)
    bravo = Adapter("adapter-edge-demo", "adapter-edge-1", "bravo-01", edge_call)
    profile, rl = w.operator_profile(), w.revocation_list()

    print("-- primitives")
    pub = ed25519.public_key(w.seed("supervisor-1"))
    sig, _ = ed25519.sign(w.seed("supervisor-1"), b"pam")
    check("Ed25519: verifies, and tampering fails",
          ed25519.verify(pub, b"pam", sig) and not ed25519.verify(pub, b"pam!", sig))
    check("canonical form is RFC 8785: 1.0 is 1, 1e21 is 1e+21, keys sorted",
          pam.jcs({"b": 1e21, "a": 1.0}) == b'{"a":1,"b":1e+21}')

    print("-- policy gate")
    floors = {s: pam.tier_floor(w.SKILLS[s]) for s in w.SKILLS}
    check("policy floor is deterministic: read-only none, low T1, perception T2, medium T2, high T3",
          floors == {"report_status": "none", "return_to_dock": "T1", "read_gauge": "T2",
                     "inspect_asset": "T2", "transfer_component": "T3"})

    print("-- one skill, two vendors")
    evidence = {}
    for adapter, mid in [(alpha, "msn-demo-alpha"), (bravo, "msn-demo-bravo")]:
        b = w.bundle(mid=mid, robot=adapter.robot_id)
        out = adapter.dispatch(b, telemetry=[{"at": w.at(minutes=m), "speed_mps": v, "zone": "bay-3"}
                                             for m, v in [(1, 0.6), (4, 0.8)]])
        ok = out["moved"] and not out["paused"]
        ev, raw = out["evidence"] if ok else (None, None)
        check(f"{adapter.adapter_id}: request, decision and mandate verified at the edge, executed", ok)
        check(f"{adapter.adapter_id}: evidence signed, every artifact digest matches the raw bytes",
              ok and not pam.evidence_errors(ev, profile, rl, w.at(minutes=10), raw)
              and not pam.closure_errors(b["mandate"], [ev]))
        evidence[adapter.robot_id] = (b, ev)
    check("both vendors return the same Evidence shape",
          set(evidence["alpha-01"][1]) == set(evidence["bravo-01"][1]))
    alpha_bundle = evidence["alpha-01"][0]

    print("-- the mandate cannot be stretched")
    check("replay of a consumed mandate: rejected", rejected(alpha.dispatch(alpha_bundle), "replayed"))
    check("expired mandate: no movement",
          rejected(alpha.dispatch(w.bundle(mid="msn-demo-exp"), now=w.at(minutes=41),
                                 revocation_list=w.revocation_list(issued=w.at(minutes=40),
                                                                   next_update=w.at(minutes=55))), "expired"))
    check("bundle for one robot presented to another: rejected",
          rejected(bravo.dispatch(w.bundle(mid="msn-demo-wrong")), "scope_mismatch"))
    b = w.bundle(mid="msn-demo-tamper"); b["mandate"]["limits"]["max_speed_mps"] = 3.0
    check("speed limit raised after signing: signature fails", rejected(alpha.dispatch(b), "signature_invalid"))
    a, c = w.bundle(mid="msn-demo-a"), w.bundle(mid="msn-demo-c")
    c["mandate"] = a["mandate"]
    check("mandate signed for one mission presented with another: rejected",
          rejected(alpha.dispatch(c), "binding_mismatch"))
    m = w.mission(mid="msn-demo-low"); pd = w.decide(m, tier="none")
    check("policy engine goes below the floor (no mandate for a medium risk skill): edge refuses",
          rejected(alpha.dispatch({"mission": m, "policy_decision": pd, "mandate": None}), "tier_insufficient"))

    print("-- separation of duties")
    def t3(mid, signers):
        mm = w.mission(mid=mid, skill="transfer_component", asset="FIXTURE-7")
        pd_ = w.decide(mm)
        return {"mission": mm, "policy_decision": pd_, "mandate": w.mandate(mm, pd_, signers=signers)}
    check("T3 with one signer: rejected", rejected(alpha.dispatch(t3("msn-demo-t3a", BOTH[:1])), "signer_count"))
    check("T3 signed twice by the same human: rejected (accepted by the 0.1.1 verifier)",
          rejected(alpha.dispatch(t3("msn-demo-t3b", (BOTH[0], BOTH[0]))), "signer_count"))
    b3 = t3("msn-demo-t3c", BOTH)
    check("T3 with two humans but no sign of life from the supervisor: rejected",
          rejected(alpha.dispatch(b3), "supervision_lost"))
    md3 = b3["mandate"]
    out = alpha.dispatch(b3, supervision_heartbeat=w.heartbeat(md3), telemetry=[
        {"at": w.at(seconds=10), "speed_mps": 0.3, "heartbeat": w.heartbeat(md3, seconds=5)},
        {"at": w.at(seconds=40), "speed_mps": 0.3, "heartbeat": w.heartbeat(md3, seconds=5)}])
    check("T3 with two distinct humans and a live supervisor: accepted, then paused when heartbeats stop",
          out["moved"] and out.get("violations") == ["supervision_lost"])
    m = w.mission(mid="msn-demo-self"); pd = w.decide(m)
    check("agent signs its own mandate: rejected",
          rejected(alpha.dispatch({"mission": m, "policy_decision": pd,
                                  "mandate": w.mandate(m, pd, signers=("agent:planner-1",))}), "self_approval"))

    print("-- revocation and loss of the control plane")
    b = w.bundle(mid="msn-demo-rev", robot="bravo-01")
    revoked = w.revocation_list(sequence=42, mandates=[b["mandate"]["id"]])
    check("mandate on the signed revocation list: rejected",
          rejected(bravo.dispatch(b, revocation_list=revoked), "revoked"))
    check("older revocation list replayed to hide the revocation: rejected",
          rejected(bravo.dispatch(b, revocation_list=w.revocation_list(sequence=41),
                                min_revocation_sequence=42), "revocation_unavailable"))
    check("edge offline past the revocation freshness bound: fail closed, no movement",
          rejected(bravo.dispatch(b, now=w.at(minutes=11)), "revocation_unavailable"))

    print("-- continuous enforcement")
    def run(mid, samples):
        return alpha.dispatch(w.bundle(mid=mid), telemetry=samples)
    out = run("msn-demo-speed", [{"at": w.at(minutes=1), "speed_mps": 0.7}, {"at": w.at(minutes=2), "speed_mps": 1.4}])
    check("speed above the mandate limit: pause to safe state", out.get("violations") == ["speed_limit"])
    out = run("msn-demo-zone", [{"at": w.at(minutes=1), "speed_mps": 0.5, "zone": "bay-3/hot-loop/valve-2"}])
    check("robot enters a no-go zone: pause to safe state", out.get("violations") == ["no_go_zone"])
    b = w.bundle(mid="msn-demo-midrev")
    mid_rl = w.revocation_list(sequence=43, mandates=[b["mandate"]["id"]])
    out = alpha.dispatch(b, telemetry=[{"at": w.at(minutes=1), "speed_mps": 0.5, "revocations": mid_rl}])
    check("mandate revoked mid-mission: pause to safe state", out.get("violations") == ["revoked"])

    print("-- models are claims, releases are pinned")
    skills = copy.deepcopy(list(w.SKILLS.values()))
    next(s for s in skills if s["id"] == "read_gauge")["model_manifests"][0]["digest"] = \
        pam.sha256_digest(b"a different model")
    check("model swapped without a new Skill Release: rejected at the edge",
          rejected(alpha.dispatch(w.bundle(mid="msn-demo-swap", skill="read_gauge", asset="GAUGE-12"),
                                 installed_skills=skills), "skill_release_mismatch"))
    threshold = w.SKILLS["read_gauge"]["confidence_threshold"]
    check("VLM claim at 0.82 against a 0.90 threshold: stays unverified, escalated",
          pam.claim_status(0.82, threshold) == "unverified" and pam.claim_status(0.93, threshold) == "accepted")
    b, ev = evidence["alpha-01"]
    forged = copy.deepcopy(ev)
    forged["claims"] = [{"claim": "gauge reads 4.2 bar", "confidence": 0.82, "threshold": threshold, "status": "accepted"}]
    forged["signature"] = w.sign("evidence", forged, "adapter-fleet-1", w.at(minutes=9))
    reviewed = copy.deepcopy(forged)
    reviewed["claims"][0]["review"] = {"reviewer": "human:site-supervisor", "reviewed_at": w.at(minutes=20),
                                       "decision": "accepted"}
    reviewed["signature"] = w.sign("evidence", reviewed, "adapter-fleet-1", w.at(minutes=9))
    check("a claim below threshold recorded as accepted is an error unless a human reviewed it",
          "claim_accepted_below_threshold" in pam.evidence_errors(forged, profile, rl, w.at(minutes=10))
          and not pam.evidence_errors(reviewed, profile, rl, w.at(minutes=21)))

    print("-- closing and recovery")
    partial, _ = alpha.capture(b["mission"], b["mandate"], kinds=("photo",))
    check("required evidence missing: the mission cannot close as completed",
          pam.closure_errors(b["mandate"], [partial]) == ["missing evidence: thermal"])
    check("needs_recovery and failed are terminal: no transition back to running, a retry is a new mission",
          not pam.transition_allowed("needs_recovery", "running")
          and not pam.transition_allowed("failed", "dispatched")
          and pam.transition_allowed("running", "needs_recovery")
          and not pam.transition_allowed("proposed", "dispatched"))

    print("-- audit")
    log = []
    for minute, type_, actor, kind, doc in [
            (-12, "mission.proposed", "agent:planner-1", "mission-request", b["mission"]),
            (-11, "policy.decided", "service:policy-engine", "policy-decision", b["policy_decision"]),
            (-9, "mandate.signed", "human:site-supervisor", "mandate", b["mandate"]),
            (0, "mandate.verified", "adapter:adapter-fleet-demo", "mandate", b["mandate"]),
            (9, "evidence.recorded", "adapter:adapter-fleet-demo", "evidence", ev)]:
        pam.audit_append(log, w.seed("audit-log-1"), "audit-log-1", "service:audit-log", w.at(minutes=minute),
                         type_, actor, {"kind": kind, "id": doc["id"], "digest": pam.digest(kind, doc)})
    edited = copy.deepcopy(log); edited[2]["actor"] = "human:safety-officer"
    removed = log[:3] + log[4:]
    check("audit log: chain verifies; an edited event and a removed event are both detected",
          pam.audit_errors(log, profile, w.at(minutes=30)) == []
          and pam.audit_errors(edited, profile, w.at(minutes=30)) == [2, 3]
          and pam.audit_errors(removed, profile, w.at(minutes=30)) == [3])

    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main())
