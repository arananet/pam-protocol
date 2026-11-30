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
    write(ex / "operator-profile-rotation.json", w.rotated_profile())
    write(ex / "revocation-list.json", w.revocation_list(mandates=["mdt-2026-0000"]))
    write(ex / "robot-alpha.json", w.ROBOTS["alpha-01"])
    write(ex / "robot-bravo.json", w.ROBOTS["bravo-01"])
    for name, rid, loco, terrain in [("alpha", "alpha-01", "quadruped walk, stairs", ["indoor", "concrete", "gravel"]),
                                     ("bravo", "bravo-01", "quadruped walk", ["indoor", "concrete"])]:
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
    ev = evidence("ev-2026-0001", m, md["id"], "adapter-fleet-1",
                  [("media/msn-2026-0001/photo-01.jpg", "photo", "image/jpeg"),
                   ("media/msn-2026-0001/thermal-01.png", "thermal", "image/png")],
                  readings=[{"name": "surface_temperature_c", "value": 61.4, "unit": "celsius"}])
    steps = [("proposed", -12, "agent:planner-1", "mission proposed"),
             ("approved", -9, "service:policy-engine", "policy decision allow_with_mandate, T2 mandate signed"),
             ("dispatched", 0, "adapter:adapter-fleet-demo", "edge verification passed"),
             ("running", 1, "adapter:adapter-fleet-demo", "robot left dock"),
             ("completed", 11, "adapter:adapter-fleet-demo", "all required evidence recorded")]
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
    write(ex / "supervision-heartbeat.json", w.heartbeat(b3["mandate"]))

    # A perception claim below its threshold: recorded, unverified, raw photo kept.
    g = w.bundle(mid="msn-2026-0002", skill="read_gauge", asset="GAUGE-12")
    gm = g["mission"]
    write(ex / "evidence-read-gauge.json", evidence(
        "ev-2026-0002", gm, g["mandate"]["id"], "adapter-fleet-1",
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
    audit(0, "mandate.verified", "adapter:adapter-fleet-demo", "mandate", md["id"],
          pam.digest("mandate", md), {"result": "allowed", "robot_id": "alpha-01"})
    audit(9, "evidence.recorded", "adapter:adapter-fleet-demo", "evidence", ev["id"], pam.digest("evidence", ev))
    audit(11, "mission.state_changed", "adapter:adapter-fleet-demo", "mission", m["id"], None,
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
    case("EV-001", "T2 mandate, one human signer, fleet manager adapter", w.bundle())
    case("EV-002", "T2 mandate, same skill, edge agent adapter", w.bundle(robot="bravo-01"), robot_id="bravo-01")
    t3 = w.bundle(skill="transfer_component", asset="FIXTURE-7")
    hb = w.heartbeat(t3["mandate"])
    case("EV-003", "T3 mandate, two distinct human signers, supervisor heartbeat 5 seconds old", t3,
         supervision_heartbeat=hb)
    case("EV-004", "T1 standing mandate for a low risk deterministic skill", w.bundle(skill="return_to_dock"))
    case("EV-005", "T0 read-only skill: signed policy decision, no mandate", w.bundle(skill="report_status"))
    case("EV-006", "perception skill with a pinned Model Manifest, T2", w.bundle(skill="read_gauge", asset="GAUGE-12"))
    case("EV-007", "unsigned status member rewritten after signing: ignored, revocation comes from the list",
         custom(after=setter(status="revoked")))
    case("EV-009", "mandate produced under an earlier patch of the same minor version",
         custom(mutate=setter(pam_version="0.2.0")))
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
    case("EV-115", "mandate signed with an adapter key", custom(signers=("adapter:adapter-fleet-demo",)), "key_not_authorized")
    case("EV-116", "T3 co-signed by a key limited to T2",
         custom(skill="transfer_component", signers=("human:site-supervisor", "human:shift-lead")), "key_not_authorized")
    case("EV-117", "mandate signed outside the validity period of the key",
         custom(signers=("human:contractor",)), "key_not_authorized")
    m = w.mission(site="plant-north", robot="alpha-01"); pd = w.decide(m)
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
    case("EV-140", "bundle for another robot presented to this one", w.bundle(), "scope_mismatch", robot_id="bravo-01")
    case("EV-141", "mandate names another robot", custom(mutate=setter(robot_id="bravo-01")), "scope_mismatch")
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

    # ---- T3 supervision
    md3 = t3["mandate"]
    case("EV-170", "T3 with no supervision heartbeat", t3, "supervision_lost")
    case("EV-171", "T3 heartbeat older than the mandate allows", t3, "supervision_lost",
         supervision_heartbeat=w.heartbeat(md3, seconds=-16))
    case("EV-172", "T3 heartbeat signed by a human who is not the named supervisor", t3, "supervision_lost",
         supervision_heartbeat=w.heartbeat(md3, supervisor="human:site-supervisor"))
    case("EV-173", "T3 heartbeat issued for another mandate", t3, "supervision_lost",
         supervision_heartbeat=w.heartbeat(md3, mandate_id="mdt-2026-9999"))
    case("EV-174", "T3 heartbeat claims the supervisor but is signed with another key", t3, "supervision_lost",
         supervision_heartbeat=w.heartbeat(md3, kid="supervisor-1"))
    case("EV-175", "T3 heartbeat dated in the future", t3, "supervision_lost",
         supervision_heartbeat=w.heartbeat(md3, seconds=20))
    case("EV-176", "T3 mandate that allows a heartbeat age above 60 seconds",
         custom(skill="transfer_component", signers=both,
                mutate=lambda md: md["supervision"].update(heartbeat_max_age_s=600)),
         "mandate_invalid")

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
    # ---- trust anchor rotation
    case("EV-180", "profile rotates the anchor: signed by the new key and endorsed by the pinned one",
         w.bundle(), operator_profile=w.rotated_profile())
    case("EV-181", "rotation not endorsed by the pinned anchor", w.bundle(), "profile_untrusted",
         operator_profile=w.rotated_profile(endorse_with=None))
    case("EV-182", "rotation endorsed by a key that is not the pinned anchor", w.bundle(), "profile_untrusted",
         operator_profile=w.rotated_profile(endorse_with="op-root-2027"))
    case("EV-183", "rotation to a key that does not hold the profile_signing purpose", w.bundle(),
         "profile_untrusted", operator_profile=w.rotated_profile(new_root="policy-engine-1"))
    case("EV-184", "rotation that does not raise the sequence", w.bundle(), "profile_untrusted",
         operator_profile=w.rotated_profile(sequence=7))
    stale = w.rotated_profile()
    stale["signing_keys"][3]["max_tier"] = "T1"
    case("EV-185", "rotation profile altered after both keys signed", w.bundle(), "profile_untrusted",
         operator_profile=stale)
    def retire(p):
        next(k for k in p["signing_keys"] if k["kid"] == "op-root-2027")["status"] = "retired"
    case("EV-186", "rotation to a key the profile itself marks retired", w.bundle(), "profile_untrusted",
         operator_profile=w.rotated_profile(mutate=retire))
    def no_purpose(p):
        next(k for k in p["signing_keys"] if k["kid"] == "op-root-2027")["purposes"] = ["revocation_signing"]
    case("EV-187", "rotation to an operator key without the profile_signing purpose", w.bundle(),
         "profile_untrusted", operator_profile=w.rotated_profile(mutate=no_purpose))
    op = "operator:" + w.OPERATOR
    forged = w.rotated_profile()
    forged["previous_anchor_signature"] = pam.sign("operator-profile", forged, w.seed("op-root-2027"),
                                                   "op-root-2026", op, forged["issued_at"])
    case("EV-188", "rotation whose endorsement names the pinned key but was made with another",
         w.bundle(), "profile_untrusted", operator_profile=forged)
    forged = w.rotated_profile()
    forged["signature"] = pam.sign("operator-profile", forged, w.seed("ghost-1"),
                                   "op-root-2027", op, forged["issued_at"])
    case("EV-189", "rotation endorsed by the pinned key but not actually signed by the new key",
         w.bundle(), "profile_untrusted", operator_profile=forged)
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

def envelope_vectors():
    t2 = w.bundle()["mandate"]
    t3 = w.bundle(skill="transfer_component", asset="FIXTURE-7")["mandate"]
    cases = []
    def case(cid, title, md, sample, violations, **state):
        cases.append({"id": cid, "title": title, "mandate": md,
                      "sample": {"at": w.at(minutes=2), **sample}, "state": state,
                      "expect": {"violations": sorted(violations)}})
    ok = {"speed_mps": 0.6, "payload_kg": 0, "zone": "bay-3"}
    case("ENV-001", "inside every limit", t2, ok, [])
    case("ENV-002", "speed exactly at the limit is allowed", t2, {**ok, "speed_mps": 1.0}, [])
    case("ENV-003", "speed above the limit", t2, {**ok, "speed_mps": 1.4}, ["speed_limit"])
    case("ENV-004", "payload above the limit", t2, {**ok, "payload_kg": 2.5}, ["payload_limit"])
    case("ENV-005", "inside a sub-zone of the mandate zone", t2, {**ok, "zone": "bay-3/aisle-2"}, [])
    case("ENV-006", "inside a no-go zone", t2, {**ok, "zone": "bay-3/hot-loop"}, ["no_go_zone"])
    case("ENV-007", "inside a sub-zone of a no-go zone", t2, {**ok, "zone": "bay-3/hot-loop/valve-2"}, ["no_go_zone"])
    case("ENV-008", "outside the mandate zone", t2, {**ok, "zone": "bay-4"}, ["zone_left"])
    case("ENV-009", "a zone that only shares a name prefix is outside", t2, {**ok, "zone": "bay-30"}, ["zone_left"])
    case("ENV-014", "a zone that only shares a name prefix with a no-go zone is allowed", t2,
         {**ok, "zone": "bay-3/hot-loop-annex"}, [])
    case("ENV-010", "mandate window ended during the mission", t2, {**ok, "at": w.at(minutes=40)}, ["expired"],
         revocation_list=w.revocation_list(issued=w.at(minutes=35), next_update=w.at(minutes=50)))
    case("ENV-011", "a newer revocation list revokes the mandate", t2, ok, ["revoked"],
         revocation_list=w.revocation_list(sequence=42, mandates=[t2["id"]]))
    case("ENV-012", "no newer revocation list arrived before next_update", t2, {**ok, "at": w.at(minutes=10)},
         ["revocation_unavailable"])
    case("ENV-013", "two limits broken at once", t2, {**ok, "speed_mps": 2.0, "zone": "bay-4"},
         ["speed_limit", "zone_left"])
    fresh = {"at": w.at(seconds=30)}
    case("ENV-020", "T3 with a heartbeat 10 seconds old", t3, {**ok, **fresh}, [],
         supervision_heartbeat=w.heartbeat(t3, seconds=20))
    case("ENV-021", "T3 heartbeat exactly at the allowed age", t3, {**ok, **fresh}, [],
         supervision_heartbeat=w.heartbeat(t3, seconds=15))
    case("ENV-022", "T3 heartbeat one second too old: supervisor lost", t3, {**ok, **fresh}, ["supervision_lost"],
         supervision_heartbeat=w.heartbeat(t3, seconds=14))
    case("ENV-023", "T3 with no heartbeat at all", t3, {**ok, **fresh}, ["supervision_lost"])
    case("ENV-024", "T3 heartbeat from a human who is not the named supervisor", t3, {**ok, **fresh},
         ["supervision_lost"], supervision_heartbeat=w.heartbeat(t3, seconds=20, supervisor="human:site-supervisor"))
    case("ENV-025", "T3 heartbeat altered after signing", t3, {**ok, **fresh}, ["supervision_lost"],
         supervision_heartbeat={**w.heartbeat(t3, seconds=-60), "at": w.at(seconds=25)})
    case("ENV-026", "T2 needs no heartbeat", t2, {**ok, **fresh}, [])
    late = w.heartbeat(t3, seconds=20)
    late["signature"] = w.sign("supervision-heartbeat", late, "safety-officer-1", w.at(seconds=-60))
    case("ENV-027", "T3 heartbeat whose signature time differs from its own time", t3, {**ok, **fresh},
         ["supervision_lost"], supervision_heartbeat=late)
    other = w.heartbeat(t3, seconds=20)
    other["supervisor"] = "human:site-supervisor"
    other["signature"] = w.sign("supervision-heartbeat", other, "safety-officer-1", other["at"])
    case("ENV-028", "T3 heartbeat signed by the supervisor but naming another human", t3, {**ok, **fresh},
         ["supervision_lost"], supervision_heartbeat=other)
    return {"description": "Continuous enforcement vectors, SPEC.md sections 10.1 and 10.3. Merge "
                           "case.state over the top-level state: that is what the edge holds. "
                           "expect.violations is the exact sorted list of codes. Any code means "
                           "pause to a safe state.",
            "state": {"operator_profile": w.operator_profile(), "revocation_list": w.revocation_list()},
            "cases": cases}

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
    write(vec / "envelope.json", envelope_vectors())
    write(vec / "jcs.json", jcs_vectors())
    write(vec / "audit-chain.json", audit_vectors(profile, log))
    print("examples/ and conformance/vectors/ regenerated")

if __name__ == "__main__":
    main()
