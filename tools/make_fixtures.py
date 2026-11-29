#!/usr/bin/env python3
"""Regenerate examples/ and conformance/vectors/ from the demo fixtures.

Output is byte-stable: fixed clock, deterministic keys, deterministic
Ed25519. CI runs this and fails when the committed files differ.
"""
import copy, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ed25519, pam
import demo_world as w

ROOT = Path(__file__).resolve().parent.parent

def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")

RAW = {  # stand-ins for raw media bytes; a real adapter hashes the real files
    "media/msn-2026-0001/photo-01.jpg": b"demo raw photo bytes, PUMP-104",
    "media/msn-2026-0001/thermal-01.png": b"demo raw thermal bytes, PUMP-104",
    "media/msn-2026-0002/photo-01.jpg": b"demo raw photo bytes, GAUGE-12",
}

def evidence(eid, mission, mandate_id, adapter_kid, artifacts, **extra):
    arts = [{"ref": ref, "kind": kind, "media_type": mt,
             "digest": pam.sha256_digest(RAW[ref]), "size_bytes": len(RAW[ref])}
            for ref, kind, mt in artifacts]
    ev = {"id": eid, "pam_version": w.V, "mission_id": mission["id"], "mandate_id": mandate_id,
          "robot_id": mission["robot_id"], "kind": "inspection_capture_set",
          "media_refs": [a["ref"] for a in arts], "artifacts": arts, "readings": [],
          "claims": [],
          "provenance": {"sensor": "inspection gimbal",
                         "skill_release": f"{mission['skill_id']}@{mission['skill_version']}",
                         "adapter_id": w.KEYS[adapter_kid][0].split(":", 1)[1],
                         "timestamp": w.at(minutes=9),
                         "artifact_hash": pam.sha256_digest(pam.jcs(arts))}}
    ev.update(extra)
    ev["signature"] = w.sign("evidence", ev, adapter_kid, w.at(minutes=9))
    return ev

def examples():
    ex = ROOT / "examples"
    profile = w.operator_profile()
    write(ex / "operator-profile.json", profile)
    write(ex / "revocation-list.json", w.revocation_list(mandates=["mdt-2026-0000"]))
    write(ex / "robot-spot.json", w.ROBOTS["spot-01"])
    write(ex / "robot-unitree.json", w.ROBOTS["go2-01"])
    for name, rid, loco, terrain in [("spot", "spot-01", "quadruped walk, stairs", ["indoor", "concrete", "gravel"]),
                                     ("unitree", "go2-01", "quadruped walk", ["indoor", "concrete"])]:
        write(ex / f"capability-{name}.json", {
            "id": f"cap-{rid}", "pam_version": w.V, "robot_id": rid, "locomotion": loco,
            "terrain": terrain, "sensors": ["rgb camera", "thermal camera", "lidar"],
            "payloads": ["inspection gimbal"], "tools": [], "environments": ["industrial indoor"],
            "skills": [{"skill_id": s, "version": w.SKILLS[s]["version"],
                        "skill_digest": w.skill_digest(s), "qualified_until": "2027-05-01T00:00:00Z"}
                       for s in ("inspect_asset", "read_gauge")]})
    write(ex / "skill-inspect-asset.json", w.SKILLS["inspect_asset"])
    write(ex / "skill-read-gauge.json", w.SKILLS["read_gauge"])
    write(ex / "model-manifest-gauge-vlm.json", w.GAUGE_MANIFEST)

    # The worked example: inspect PUMP-104 under a T2 mandate, closed with evidence.
    b = w.bundle()
    m, pd, md = b["mission"], b["policy_decision"], b["mandate"]
    ev = evidence("ev-2026-0001", m, md["id"], "adapter-orbit-1",
                  [("media/msn-2026-0001/photo-01.jpg", "photo", "image/jpeg"),
                   ("media/msn-2026-0001/thermal-01.png", "thermal", "image/png")],
                  readings=[{"name": "surface_temperature_c", "value": 61.4, "unit": "celsius"}])
    steps = [("proposed", -12, "agent:planner-1", "mission proposed"),
             ("approved", -9, "service:policy-engine", "policy decision allow_with_mandate, T2 mandate signed"),
             ("dispatched", 0, "adapter:adapter-orbit-demo", "edge verification passed"),
             ("running", 1, "adapter:adapter-orbit-demo", "robot left dock"),
             ("completed", 11, "adapter:adapter-orbit-demo", "all required evidence recorded")]
    m.update(state="completed", policy_decision_id=pd["id"], mandate_id=md["id"],
             closed_at=w.at(minutes=11), evidence_refs=[ev["id"]],
             state_history=[{"state": s, "at": w.at(minutes=t), "actor": a, "reason": r}
                            for s, t, a, r in steps])
    md["status"] = "consumed"
    write(ex / "mission-inspect-pump.json", m)
    write(ex / "policy-decision-inspect-pump.json", pd)
    write(ex / "mandate-inspect-pump.json", md)
    write(ex / "evidence-inspect-pump.json", ev)

    # A T3 mandate: two distinct humans, a named supervisor, validity under one hour.
    b3 = w.bundle(mid="msn-2026-0003", skill="transfer_component", asset="FIXTURE-7")
    write(ex / "mandate-transfer-component-t3.json", b3["mandate"])

    # A perception claim below its threshold: recorded, unverified, raw photo kept.
    g = w.bundle(mid="msn-2026-0002", skill="read_gauge", asset="GAUGE-12")
    gm = g["mission"]
    write(ex / "evidence-read-gauge.json", evidence(
        "ev-2026-0002", gm, g["mandate"]["id"], "adapter-orbit-1",
        [("media/msn-2026-0002/photo-01.jpg", "photo", "image/jpeg")],
        kind="gauge_reading",
        claims=[{"claim": "gauge reads 4.2 bar", "confidence": 0.82, "threshold": 0.9,
                 "status": "unverified", "model_id": "gauge-reader", "model_version": "2.3.1"}]))

    log = []
    def audit(minute, type_, actor, kind, id_, dig=None, detail=None):
        subject = {"kind": kind, "id": id_}
        if dig:
            subject["digest"] = dig
        pam.audit_append(log, w.seed("audit-log-1"), "audit-log-1", "service:audit-log",
                         w.at(minutes=minute), type_, actor, subject, detail)
    audit(-12, "mission.proposed", "agent:planner-1", "mission", m["id"], pam.digest("mission-request", m))
    audit(-11, "policy.decided", "service:policy-engine", "policy-decision", pd["id"],
          pam.digest("policy-decision", pd), {"decision": pd["decision"], "tier": "T2"})
    audit(-9, "mandate.signed", "human:site-supervisor", "mandate", md["id"], pam.digest("mandate", md))
    audit(0, "mandate.verified", "adapter:adapter-orbit-demo", "mandate", md["id"],
          pam.digest("mandate", md), {"result": "allowed", "robot_id": "spot-01"})
    audit(9, "evidence.recorded", "adapter:adapter-orbit-demo", "evidence", ev["id"], pam.digest("evidence", ev))
    audit(11, "mission.state_changed", "adapter:adapter-orbit-demo", "mission", m["id"], None,
          {"from": "running", "to": "completed"})
    write(ex / "audit-log-inspect-pump.json", log)
    return profile, log

def edge_vectors():
    cases = []
    def case(cid, title, b, expect=None, **ctx):
        cases.append({"id": cid, "title": title, "mission": b["mission"],
                      "policy_decision": b["policy_decision"], "mandate": b.get("mandate"),
                      "context": ctx,
                      "expect": {"allowed": True} if expect is None
                      else {"allowed": False, "code": expect}})
    def custom(mutate=None, after=None, signers=("human:site-supervisor",), tier=None,
               pd_kw=None, md_kw=None, **mission_kw):
        m = w.mission(**mission_kw)
        pd = w.decide(m, **(pd_kw or {}))
        md = w.mandate(m, pd, tier=tier or ("T2" if pd["mandate_tier_required"] in ("none", "prohibited") else None),
                       signers=signers, mutate=mutate, **(md_kw or {}))
        if after:
            after(md)
        return {"mission": m, "policy_decision": pd, "mandate": md}
    def setter(**kv):
        return lambda d: d.update(kv)
    both = ("human:site-supervisor", "human:safety-officer")

    # ---- accepted
    case("EV-001", "T2 mandate, one human signer, Boston Dynamics style adapter", w.bundle())
    case("EV-002", "T2 mandate, same skill, Unitree style adapter", w.bundle(robot="go2-01"), robot_id="go2-01")
    case("EV-003", "T3 mandate, two distinct human signers, named supervisor",
         w.bundle(skill="transfer_component", asset="FIXTURE-7"))
    case("EV-004", "T1 standing mandate for a low risk deterministic skill", w.bundle(skill="return_to_dock"))
    case("EV-005", "T0 read-only skill: signed policy decision, no mandate", w.bundle(skill="report_status"))
    case("EV-006", "perception skill with a pinned Model Manifest, T2", w.bundle(skill="read_gauge", asset="GAUGE-12"))
    case("EV-007", "unsigned status member rewritten after signing: ignored, revocation comes from the list",
         custom(after=setter(status="revoked")))
    b = custom(mutate=setter(**{"net.example.fleet": {"cost_center": "CC-104"}}))
    b["mission"]["net.example.scheduler"] = {"priority": 3}
    case("EV-008", "extension members: signed inside the mandate, ignored on the mission", b)

    # ---- integrity
    def raise_limit(md): md["limits"]["max_speed_mps"] = 3.0
    case("EV-101", "speed limit raised after signing", custom(after=raise_limit), "signature_invalid")
    b = w.bundle(); b["mission"]["target_asset"] = "PUMP-999"
    b["policy_decision"] = w.decide(b["mission"])
    b["mandate"] = w.mandate(b["mission"], b["policy_decision"])
    case("EV-102", "mission target changed after the requester signed", b, "signature_invalid")
    m = w.mission(); pd = w.decide(m, tier="T3"); pd["mandate_tier_required"] = "T2"
    case("EV-103", "policy decision tier lowered after the policy engine signed",
         {"mission": m, "policy_decision": pd, "mandate": w.mandate(m, pd, tier="T2")}, "signature_invalid")
    def relabel(md): md["signers"][1].update(identity="human:safety-officer")
    case("EV-104", "T3 signed twice with one key, second entry relabelled as another human",
         custom(skill="transfer_component", after=relabel,
                signers=("human:site-supervisor", "human:site-supervisor")), "signature_invalid")
    def impersonate(md):   # a valid key signs, but claims the identity of another human
        md["signers"][1] = pam.sign("mandate", md, w.seed("supervisor-1"), "supervisor-1",
                                    "human:safety-officer", w.at(minutes=-9))
    case("EV-106", "T3 second signature made with one key under the identity of another human",
         custom(skill="transfer_component", after=impersonate, signers=both), "signature_invalid")
    def wrong_type(md):    # a real signature by the right key, declared for another object type
        header = {"alg": "EdDSA", "typ": "pam-evidence+jws", "kid": "supervisor-1",
                  "identity": "human:site-supervisor", "signed_at": w.at(minutes=-9)}
        h = pam.b64u(pam.jcs(header))
        sig, _ = ed25519.sign(w.seed("supervisor-1"),
                              (h + "." + pam.b64u(pam.jcs(pam.signed_view("mandate", md)))).encode())
        md["signers"][0]["signature"] = h + ".." + pam.b64u(sig)
    case("EV-107", "signature whose protected header declares another object type",
         custom(after=wrong_type), "signature_invalid")
    def drop_limits(md): del md["limits"]
    case("EV-105", "mandate without a limits member", custom(after=drop_limits), "malformed")

    # ---- signers and keys
    case("EV-110", "T3 with a single signer", custom(skill="transfer_component"), "signer_count")
    case("EV-111", "T3 signed twice by the same human",
         custom(skill="transfer_component", signers=("human:site-supervisor", "human:site-supervisor")), "signer_count")
    case("EV-112", "the proposing agent signs its own mandate", custom(signers=("agent:planner-1",)), "self_approval")
    case("EV-113", "a human proposes a mission and signs its mandate",
         custom(requester="human:site-supervisor"), "self_approval")
    case("EV-114", "the policy engine signs the mandate", custom(signers=("service:policy-engine",)), "self_approval")
    case("EV-115", "mandate signed with an adapter key", custom(signers=("adapter:adapter-orbit-demo",)), "key_not_authorized")
    case("EV-116", "T3 co-signed by a key limited to T2",
         custom(skill="transfer_component", signers=("human:site-supervisor", "human:shift-lead")), "key_not_authorized")
    case("EV-117", "mandate signed outside the validity period of the key",
         custom(signers=("human:contractor",)), "key_not_authorized")
    m = w.mission(site="plant-north", robot="spot-01"); pd = w.decide(m)
    case("EV-118", "signer key is scoped to another site",
         {"mission": m, "policy_decision": pd, "mandate": w.mandate(m, pd)}, "key_not_authorized", site="plant-north")
    def ghost(md):
        md["signers"] = [pam.sign("mandate", md, w.seed("ghost-1"), "ghost-1", "human:ghost", w.at(minutes=-9))]
    case("EV-119", "signer key is not in the Operator Profile", custom(after=ghost), "key_unknown")
    b = w.bundle()
    case("EV-120", "signer key is on the revocation list", b, "key_revoked",
         revocation_list=w.revocation_list(sequence=42, keys=["supervisor-1"]))

    # ---- bindings and policy
    a, b2 = w.bundle(mid="msn-2026-0101"), w.bundle(mid="msn-2026-0102")
    case("EV-130", "mandate signed for another mission",
         {"mission": b2["mission"], "policy_decision": b2["policy_decision"], "mandate": a["mandate"]}, "binding_mismatch")
    b = w.bundle()
    b["mission"] = w.mission(inputs={"asset_id": "PUMP-104", "captures": ["photo", "thermal", "video"]})
    case("EV-131", "request re-signed with different inputs after the policy decision", b, "binding_mismatch")
    case("EV-132", "policy decision is deny, a signed mandate does not override it",
         custom(pd_kw={"tier": "prohibited"}), "policy_denied")
    case("EV-139", "policy decision is deny while naming a tier, with a mandate signed for that tier",
         custom(pd_kw={"tier": "T2", "decision": "deny"}), "policy_denied")
    case("EV-133", "policy requires T3, mandate is T2", custom(pd_kw={"tier": "T3"}, tier="T2"), "tier_insufficient")
    m = w.mission()
    case("EV-134", "policy engine assigns no mandate to a medium risk skill: below the floor",
         {"mission": m, "policy_decision": w.decide(m, tier="none"), "mandate": None}, "tier_insufficient")
    case("EV-135", "T2 required and no mandate presented",
         {"mission": m, "policy_decision": w.decide(m), "mandate": None}, "tier_insufficient")
    case("EV-136", "T1 standing mandate presented for a T2 mission",
         custom(tier="T1", md_kw={"binding": "standing"}), "tier_insufficient")
    case("EV-137", "standing mandate that claims tier T2", custom(md_kw={"binding": "standing"}), "mandate_invalid")
    case("EV-138", "T3 mandate valid for more than one hour",
         custom(skill="transfer_component", signers=both, md_kw={"ends": w.at(minutes=90)}), "mandate_invalid")

    # ---- scope
    case("EV-140", "bundle for another robot presented to this one", w.bundle(), "scope_mismatch", robot_id="go2-01")
    case("EV-141", "mandate names another robot", custom(mutate=setter(robot_id="go2-01")), "scope_mismatch")
    case("EV-142", "mandate names another skill version", custom(mutate=setter(skill_version="1.1.0")), "scope_mismatch")
    case("EV-143", "mandate names another zone", custom(mutate=setter(zone="bay-7")), "scope_mismatch")
    case("EV-144", "mandate authorizes another agent", custom(mutate=setter(authorized_agent="agent:planner-2")), "scope_mismatch")
    case("EV-145", "mandate names another target asset", custom(mutate=setter(target_asset="PUMP-200")), "scope_mismatch")
    case("EV-146", "mandate issued by another operator", custom(mutate=setter(issuer="op-other")), "scope_mismatch")
    skills = copy.deepcopy(list(w.SKILLS.values()))
    next(s for s in skills if s["id"] == "read_gauge")["model_manifests"][0]["digest"] = \
        pam.sha256_digest(b"a different model, same skill version")
    case("EV-147", "model swapped at the edge without a new Skill Release",
         w.bundle(skill="read_gauge", asset="GAUGE-12"), "skill_release_mismatch", installed_skills=skills)

    # ---- time, revocation, replay
    case("EV-150", "mandate expired", w.bundle(), "expired", now=w.at(minutes=41),
         revocation_list=w.revocation_list(issued=w.at(minutes=40), next_update=w.at(minutes=55)))
    case("EV-151", "mandate window has not started", custom(md_kw={"starts": w.at(minutes=30)}), "not_yet_valid")
    b = w.bundle()
    case("EV-152", "mandate is on the revocation list", b, "revoked",
         revocation_list=w.revocation_list(sequence=42, mandates=[b["mandate"]["id"]]))
    case("EV-153", "revocation list is past its next_update: the edge has been offline too long", w.bundle(),
         "revocation_unavailable",
         revocation_list=w.revocation_list(issued=w.at(minutes=-30), next_update=w.at(minutes=-15)))
    case("EV-154", "older revocation list replayed to hide a revocation", w.bundle(),
         "revocation_unavailable", revocation_list=w.revocation_list(sequence=40))
    rl = w.revocation_list(); rl["signature"] = w.sign("revocation-list", rl, "policy-engine-1", rl["issued_at"])
    case("EV-155", "revocation list signed by a key without that purpose", w.bundle(),
         "revocation_unavailable", revocation_list=rl)
    case("EV-156", "no revocation list available", w.bundle(), "revocation_unavailable", revocation_list=None)
    case("EV-159", "revocation list claims a freshness period longer than the profile allows", w.bundle(),
         "revocation_unavailable", revocation_list=w.revocation_list(next_update=w.at(hours=24)))
    b = w.bundle()
    case("EV-157", "mandate already consumed by an earlier dispatch", b, "replayed",
         consumed_mandates=[b["mandate"]["id"]])
    b = w.bundle(skill="return_to_dock")
    case("EV-158", "mission already dispatched once, standing mandate", b, "replayed",
         dispatched_missions=[b["mission"]["id"]])

    # ---- environment
    case("EV-160", "edge clock is not synchronized", w.bundle(), "clock_untrusted", clock_trusted=False)
    forged = copy.deepcopy(w.operator_profile())
    forged["signing_keys"].append({"kid": "ghost-1", "alg": "EdDSA", "identity": "human:ghost",
                                   "purposes": ["mandate_signing"], "max_tier": "T3",
                                   "public_key_jwk": pam.jwk(w.seed("ghost-1")),
                                   "not_before": "2026-11-01T00:00:00Z", "not_after": "2027-11-01T00:00:00Z"})
    case("EV-161", "Operator Profile altered to add a signer key", custom(after=ghost), "profile_untrusted",
         operator_profile=forged)
    case("EV-162", "older Operator Profile replayed", w.bundle(), "profile_untrusted", min_profile_sequence=8)
    case("EV-163", "mandate produced under an unsupported major version",
         custom(mutate=setter(pam_version="1.0.0")), "unsupported_version")

    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    return {"pam_version": w.V,
            "description": "Edge verification vectors, SPEC.md section 9. For each case, merge "
                           "case.context over the top-level context and verify the bundle. "
                           "expect.allowed true means no failure code. Otherwise the reported "
                           "codes must include expect.code.",
            "context": w.context(), "cases": cases}

def jcs_vectors():
    samples = [
        {"numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 1e-27], "literals": [None, True, False],
         "string": "€$\u000f\nA'B\"\\\\\"/"},
        {"€": "Euro Sign", "\r": "Carriage Return", "דּ": "Hebrew Letter Dalet With Dagesh",
         "1": "One", "\U0001f600": "Emoji: Grinning Face", "\u0080": "Control",
         "ö": "Latin Small Letter O With Diaeresis"},
        [0.0, -0.0, 1.0, 100.0, 1e21, 1e-7, 0.000001, 5e-324, 1.7976931348623157e308,
         9007199254740992, 295147905179352830000.0, 9.999999999999997e22, 0.1, 61.4, 0.82],
        {"b": {"z": [], "a": {}}, "a": "", "A": None, "aa": [[]], "": 0},
        {"limits": {"max_speed_mps": 1.0, "max_payload_kg": 0, "window": {"starts_at": "2026-11-29T14:05:00Z"}}},
        "café üñí 日本語 \u007f \u001f",
    ]
    return {"description": "RFC 8785 canonical form. canonical is the exact UTF-8 text an "
                           "implementation must produce for input; sha256 is the digest of those bytes.",
            "cases": [{"id": f"JCS-{i + 1:03d}", "input": s, "canonical": pam.jcs(s).decode(),
                       "sha256": pam.sha256_digest(pam.jcs(s))} for i, s in enumerate(samples)]}

def audit_vectors(profile, log):
    def variant(fn):
        v = copy.deepcopy(log); fn(v); return v
    def edit(v): v[2]["actor"] = "human:safety-officer"
    def drop(v): del v[3]
    def swap(v): v[1], v[2] = v[2], v[1]
    def resign(v):   # an insider rewrites one event and re-signs it: the next link breaks
        v[2]["at"] = w.at(minutes=-8)
        v[2]["signature"] = w.sign("audit-event", v[2], "audit-log-1", v[2]["at"])
    return {"description": "Audit chain vectors, SPEC.md section 12. expect.broken lists the "
                           "sequence positions an implementation must report as invalid.",
            "operator_profile": profile, "now": w.at(minutes=30),
            "cases": [{"id": "AUD-001", "title": "intact chain", "log": log, "expect": {"broken": []}},
                      {"id": "AUD-002", "title": "one event edited", "log": variant(edit), "expect": {"broken": [2, 3]}},
                      {"id": "AUD-003", "title": "one event removed", "log": variant(drop), "expect": {"broken": [3, 4]}},
                      {"id": "AUD-004", "title": "two events reordered", "log": variant(swap), "expect": {"broken": [1, 2, 3]}},
                      {"id": "AUD-005", "title": "one event rewritten and re-signed with the log key",
                       "log": variant(resign), "expect": {"broken": [3]}}]}

def main():
    profile, log = examples()
    vec = ROOT / "conformance" / "vectors"
    write(vec / "edge-verification.json", edge_vectors())
    write(vec / "jcs.json", jcs_vectors())
    write(vec / "audit-chain.json", audit_vectors(profile, log))
    print("examples/ and conformance/vectors/ regenerated")

if __name__ == "__main__":
    main()
