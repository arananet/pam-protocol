"""Deterministic demo fixtures shared by the examples, the conformance
vectors and the reference flow.

Every key here is derived from a public string. They are test vectors,
not secrets: never reuse them. A real deployment keeps private keys in
an HSM, a vault or a hardware authenticator, and publishes only the
public keys in the Operator Profile.
"""
import copy, hashlib
from datetime import datetime, timedelta, timezone

import pam

V = pam.PAM_VERSION
OPERATOR = "op-arananet-demo"
NOW = datetime(2026, 11, 29, 14, 10, tzinfo=timezone.utc)

def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def at(**delta):
    return iso(NOW + timedelta(**delta))

def seed(kid):
    return hashlib.sha256(("pam-demo-seed:" + kid).encode()).digest()

# kid -> (identity, purposes, extra key attributes)
KEYS = {
    "op-root-2026": ("operator:" + OPERATOR, ["profile_signing", "revocation_signing"], {}),
    "op-root-2027": ("operator:" + OPERATOR, ["profile_signing", "revocation_signing"], {}),
    "agent-planner-1": ("agent:planner-1", ["mission_request_signing"], {}),
    "policy-engine-1": ("service:policy-engine", ["policy_decision_signing"], {}),
    "supervisor-1": ("human:site-supervisor", ["mandate_signing", "mission_request_signing", "supervision"],
                     {"max_tier": "T3", "sites": ["plant-demo"]}),
    "safety-officer-1": ("human:safety-officer", ["mandate_signing", "supervision"], {"max_tier": "T3"}),
    "shift-lead-1": ("human:shift-lead", ["mandate_signing"], {"max_tier": "T2"}),
    "contractor-2025": ("human:contractor", ["mandate_signing"], {"max_tier": "T2"}),
    "adapter-fleet-1": ("adapter:adapter-fleet-demo", ["evidence_signing"], {}),
    "adapter-edge-1": ("adapter:adapter-edge-demo", ["evidence_signing"], {}),
    "audit-log-1": ("service:audit-log", ["audit_signing"], {}),
}
KID_OF = {identity: kid for kid, (identity, _, _) in reversed(KEYS.items())}

def sign(kind, doc, kid, signed_at=None, identity=None):
    return pam.sign(kind, doc, seed(kid), kid, identity or KEYS[kid][0], signed_at or at())

def trust_anchor():
    return {"kid": "op-root-2026", "public_key_jwk": pam.jwk(seed("op-root-2026"))}

def rotated_profile(sequence=8, endorse_with="op-root-2026", new_root="op-root-2027", mutate=None):
    """The profile that moves the trust anchor from op-root-2026 to op-root-2027."""
    p = operator_profile(issued="2026-11-29T12:00:00Z", sign_with=None)
    p["sequence"] = sequence
    if mutate:
        mutate(p)
    p["signature"] = sign("operator-profile", p, new_root, p["issued_at"], "operator:" + OPERATOR)
    if endorse_with:
        p["previous_anchor_signature"] = sign("operator-profile", p, endorse_with, p["issued_at"],
                                              "operator:" + OPERATOR)
    return p

def operator_profile(issued="2026-11-28T00:00:00Z", expires="2026-12-28T00:00:00Z",
                     sign_with="op-root-2026"):
    keys = []
    for kid, (identity, purposes, extra) in KEYS.items():
        key = {"kid": kid, "alg": "EdDSA", "identity": identity, "purposes": purposes,
               "public_key_jwk": pam.jwk(seed(kid)),
               "not_before": "2026-11-01T00:00:00Z", "not_after": "2027-11-01T00:00:00Z",
               "status": "active", **extra}
        if kid == "contractor-2025":
            key.update(not_before="2025-01-01T00:00:00Z", not_after="2026-01-01T00:00:00Z")
        keys.append(key)
    p = {"operator_id": OPERATOR, "pam_version": V, "supported_versions": [V], "sequence": 7,
         "issued_at": issued, "expires_at": expires,
         "services": [{"name": n, "endpoint": f"https://pam.arananet.net/demo/v0.2/{p_}"}
                      for n, p_ in [("Fleet", "robots"), ("Mission", "missions"),
                                    ("Evidence", "evidence"), ("Audit", "audit/events")]],
         "bindings": ["rest", "mcp"],
         "adapters": [{"adapter_id": "adapter-fleet-demo", "vendor": "Example Fleet Robotics",
                       "conformance_level": "L1"},
                      {"adapter_id": "adapter-edge-demo", "vendor": "Example Edge Robotics",
                       "conformance_level": "L1"}],
         "signing_keys": keys,
         "revocation": {"list_endpoint": "https://pam.arananet.net/demo/v0.2/revocations",
                        "max_age_s": 900}}
    if sign_with:
        p["signature"] = sign("operator-profile", p, sign_with, issued)
    return p

def revocation_list(sequence=41, mandates=(), keys=(), issued=None, next_update=None):
    rl = {"pam_version": V, "operator_id": OPERATOR, "sequence": sequence,
          "issued_at": issued or at(minutes=-5), "next_update": next_update or at(minutes=10),
          "revoked_mandates": [{"mandate_id": m, "revoked_at": at(minutes=-6),
                                "revoked_by": "human:safety-officer",
                                "reason": "area closed for maintenance"} for m in mandates],
          "revoked_keys": [{"kid": k, "revoked_at": at(minutes=-6),
                            "reason": "authenticator reported lost"} for k in keys]}
    rl["signature"] = sign("revocation-list", rl, "op-root-2026", rl["issued_at"])
    return rl

GAUGE_MANIFEST = {
    "model_id": "gauge-reader", "pam_version": V, "version": "2.3.1", "type": "vlm",
    "provider": "site-models",
    "artifact_digest": pam.sha256_digest(b"demo gauge-reader 2.3.1 weights"),
    "runtime_placement": "edge", "data_classes": ["site imagery", "no personal data"],
    "input_modalities": ["image"], "output_modalities": ["structured claim"],
    "latency_budget_ms": 4000, "hardware_requirements": "edge GPU gateway",
    "qualification": {"scenarios": ["gauge reading, 40 gauge types, glare and occlusion"],
                      "scores": {"exact_read_rate": 0.94}},
    "confidence_calibration": "Platt scaling, recalibrated 2026-10-15",
    "fallback_on_abstention": "retake capture once, then escalate to human",
    "drift_monitoring": "weekly score on labelled holdout set"}

def _skill(id_, version, name, description, impl, risk, evidence, **extra):
    return {"id": id_, "pam_version": V, "version": version, "name": name,
            "description": description, "implementation_type": impl, "risk_class": risk,
            "required_evidence": evidence, **extra}

SKILLS = {
    "inspect_asset": _skill(
        "inspect_asset", "1.2.0", "Inspect asset",
        "Navigate to a named asset, capture photo and thermal evidence, return to dock.",
        "deterministic", "medium", ["photo", "thermal"],
        inputs={"asset_id": "string", "captures": "array of capture kinds"},
        outputs={"evidence": "Evidence object with photo and thermal captures"},
        preconditions=["robot state idle", "battery_percent >= 30", "asset in robot zone"],
        confidence_threshold=None, model_manifest_ref=None),
    "read_gauge": _skill(
        "read_gauge", "1.0.0", "Read gauge",
        "Capture a photo of an analog gauge and return its reading as a structured claim.",
        "perception", "low", ["photo"],
        inputs={"asset_id": "string"},
        outputs={"evidence": "Evidence object with the raw photo and one reading claim"},
        preconditions=["robot state idle", "asset in robot zone"],
        confidence_threshold=0.9, model_manifest_ref="gauge-reader@2.3.1",
        model_manifests=[{"model_id": "gauge-reader", "version": "2.3.1",
                          "digest": pam.sha256_digest(pam.jcs(GAUGE_MANIFEST))}]),
    "return_to_dock": _skill(
        "return_to_dock", "1.0.0", "Return to dock",
        "Follow the pre-recorded route back to the charging dock.",
        "deterministic", "low", []),
    "report_status": _skill(
        "report_status", "1.0.0", "Report status",
        "Report battery, health and position. No movement.",
        "deterministic", "read_only", []),
    "transfer_component": _skill(
        "transfer_component", "0.9.0", "Transfer component",
        "Move a component between two fixtures inside a guarded cell.",
        "deterministic", "high", ["photo"]),
}

def skill_digest(skill_id):
    return pam.sha256_digest(pam.jcs(SKILLS[skill_id]))

ROBOTS = {
    "alpha-01": {"id": "alpha-01", "pam_version": V, "vendor": "Example Fleet Robotics", "model": "QF-1",
                "form_factor": "quadruped", "site": "plant-demo", "zone": "bay-3",
                "state": "idle", "battery_percent": 87, "health": "ok",
                "adapter_id": "adapter-fleet-demo", "capability_refs": ["cap-alpha-01"],
                "updated_at": at(minutes=-1)},
    "bravo-01": {"id": "bravo-01", "pam_version": V, "vendor": "Example Edge Robotics", "model": "QE-1",
               "form_factor": "quadruped", "site": "plant-demo", "zone": "bay-3",
               "state": "idle", "battery_percent": 64, "health": "ok",
               "adapter_id": "adapter-edge-demo", "capability_refs": ["cap-bravo-01"],
               "updated_at": at(minutes=-1)},
}

def mission(mid="msn-2026-0001", skill="inspect_asset", robot="alpha-01",
            requester="agent:planner-1", asset="PUMP-104", **over):
    m = {"id": mid, "pam_version": V, "skill_id": skill,
         "skill_version": SKILLS[skill]["version"], "robot_id": robot, "site": "plant-demo",
         "zone": "bay-3", "target_asset": asset, "inputs": {"asset_id": asset},
         "state": "approved", "policy_decision_id": None, "mandate_id": None,
         "requested_by": requester, "created_at": at(minutes=-12), "closed_at": None,
         "evidence_refs": []}
    m.update(over)
    m["request_signature"] = sign("mission-request", m, KID_OF[requester], m["created_at"])
    return m

def decide(m, tier=None, decision=None, skill_dig=None, **over):
    """The demo policy engine: the floor of section 6.2, nothing more."""
    skill = SKILLS[m["skill_id"]]
    tier = tier or pam.tier_floor(skill)
    decision = decision or {"none": "allow", "prohibited": "deny"}.get(tier, "allow_with_mandate")
    pd = {"id": "pd-" + m["id"][4:], "pam_version": V, "mission_id": m["id"],
          "mission_digest": pam.digest("mission-request", m), "robot_id": m["robot_id"],
          "skill_digest": skill_dig or skill_digest(m["skill_id"]),
          "risk_class": skill["risk_class"], "mandate_tier_required": tier,
          "rules_matched": [f"floor: {skill['implementation_type']} skill, risk class {skill['risk_class']}"],
          "decision": decision,
          "reasons": [f"Tier {tier} is the floor for this skill; site policy adds nothing."],
          "policy": {"id": "site-policy-plant-demo", "version": "2026.11.2",
                     "digest": pam.sha256_digest(b"demo policy rule set 2026.11.2")},
          "evaluated_at": at(minutes=-11), "evaluator": "service:policy-engine"}
    pd.update(over)
    pd["signature"] = sign("policy-decision", pd, "policy-engine-1", pd["evaluated_at"])
    return pd

def mandate(m, pd, tier=None, signers=("human:site-supervisor",), binding="mission",
            issued=None, starts=None, ends=None, mutate=None, **over):
    tier = tier or pd["mandate_tier_required"]
    issued = issued or at(minutes=-10)
    ends = ends or at(minutes=40)
    md = {"id": "mdt-" + m["id"][4:], "pam_version": V, "issuer": OPERATOR,
          "authorized_agent": m["requested_by"], "robot_id": m["robot_id"],
          "skill_id": m["skill_id"], "skill_version": m["skill_version"],
          "skill_digest": pd["skill_digest"], "site": m["site"], "zone": m["zone"],
          "target_asset": m["target_asset"],
          "limits": {"max_speed_mps": 1.0, "max_payload_kg": 0,
                     "no_go_zones": ["bay-3/hot-loop"],
                     "window": {"starts_at": starts or at(minutes=-5), "ends_at": ends}},
          "evidence_required": list(SKILLS[m["skill_id"]]["required_evidence"]),
          "tier": tier, "binding": binding, "issued_at": issued, "expires_at": ends,
          "revocation_endpoint": f"https://pam.arananet.net/demo/v0.2/mandates/mdt-{m['id'][4:]}/revoke",
          "status": "active"}
    if binding == "mission":
        md.update(mission_id=m["id"], mission_digest=pd["mission_digest"],
                  policy_decision_id=pd["id"],
                  policy_decision_digest=pam.digest("policy-decision", pd))
    else:
        del md["target_asset"]
    if tier == "T3":
        md["supervision"] = {"supervisor": "human:safety-officer", "heartbeat_max_age_s": 15}
    md.update(over)
    if mutate:
        mutate(md)
    md["signers"] = [sign("mandate", md, KID_OF[s], at(minutes=-9)) for s in signers]
    return md

def heartbeat(md, seconds=-5, supervisor=None, kid=None, **over):
    """A sign of life from the supervisor of a T3 mandate."""
    supervisor = supervisor or md["supervision"]["supervisor"]
    hb = {"pam_version": V, "mandate_id": md["id"], "mission_id": md.get("mission_id"),
          "supervisor": supervisor, "at": at(seconds=seconds)}
    hb.update(over)
    hb["signature"] = sign("supervision-heartbeat", hb, kid or KID_OF[supervisor], hb["at"], supervisor)
    return hb

def bundle(tier_signers=None, **kw):
    """A complete, valid dispatch bundle: request, decision, mandate."""
    m = mission(**kw)
    pd = decide(m)
    req = pd["mandate_tier_required"]
    if req == "none":
        return {"mission": m, "policy_decision": pd, "mandate": None}
    signers = tier_signers or {"T3": ("human:site-supervisor", "human:safety-officer")}.get(
        req, ("human:site-supervisor",))
    md = mandate(m, pd, signers=signers, binding="standing" if req == "T1" else "mission")
    return {"mission": m, "policy_decision": pd, "mandate": md}

def context(robot="alpha-01", **over):
    ctx = {"now": at(), "clock_trusted": True, "robot_id": robot, "site": "plant-demo",
           "supported_versions": ["0.2"], "trust_anchor": trust_anchor(),
           "operator_profile": operator_profile(), "revocation_list": revocation_list(),
           "min_profile_sequence": 7, "min_revocation_sequence": 41,
           "installed_skills": copy.deepcopy(list(SKILLS.values())),
           "consumed_mandates": [], "dispatched_missions": []}
    ctx.update(over)
    return ctx
