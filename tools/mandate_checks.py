"""Semantic checks for a Physical Action Mandate.

JSON Schema validates shape. These checks validate sense: field
relationships a schema cannot express. Shared by the validator, the
reference library and the reference flow so all enforce the same rules.
"""
from datetime import datetime

TIER_MIN_SIGNERS = {"T1": 1, "T2": 1, "T3": 2}
T3_MAX_VALIDITY_S = 3600
T3_MAX_HEARTBEAT_AGE_S = 60

def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def semantic_errors(m):
    errs = []
    tier = m.get("tier")
    try:
        start, end = _t(m["limits"]["window"]["starts_at"]), _t(m["limits"]["window"]["ends_at"])
        issued, expires = _t(m["issued_at"]), _t(m["expires_at"])
        if end <= start:
            errs.append("mandate window ends before it starts")
        if expires < end:
            errs.append("mandate expires before its window ends")
        if expires <= start:
            errs.append("mandate expires before its window starts")
        if expires <= issued:
            errs.append("mandate expires before it is issued")
        if tier == "T3" and (expires - issued).total_seconds() > T3_MAX_VALIDITY_S:
            errs.append(f"T3 mandate is valid for more than {T3_MAX_VALIDITY_S} seconds")
    except Exception as e:
        errs.append(f"unparseable timestamps: {e}")
    signers = [s.get("identity") for s in m.get("signers", [])]
    need = TIER_MIN_SIGNERS.get(tier, 1)
    if len(set(signers)) < need:
        errs.append(f"tier {tier} requires {need} distinct signer(s), mandate has {len(set(signers))}")
    if m.get("authorized_agent") in signers:
        errs.append("the authorized agent is listed as a signer of its own mandate")
    if m.get("binding") == "standing" and tier != "T1":
        errs.append("only a T1 mandate may be standing")
    if tier == "T3":
        supervisor = m.get("supervision", {}).get("supervisor")
        if not supervisor:
            errs.append("T3 mandate names no active supervisor")
        elif supervisor == m.get("authorized_agent"):
            errs.append("the authorized agent cannot supervise its own mission")
        age = m.get("supervision", {}).get("heartbeat_max_age_s")
        if not isinstance(age, int) or not 1 <= age <= T3_MAX_HEARTBEAT_AGE_S:
            errs.append(f"T3 heartbeat_max_age_s must be between 1 and {T3_MAX_HEARTBEAT_AGE_S}")
    if m["limits"].get("max_speed_mps", 0) <= 0:
        errs.append("max_speed_mps must be positive")
    return errs
