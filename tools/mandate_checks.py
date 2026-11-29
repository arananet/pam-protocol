"""Semantic checks for a Physical Action Mandate.

JSON Schema validates shape. These checks validate sense: field
relationships a schema cannot express. Shared by the validator and
the reference flow so both enforce exactly the same rules.
"""
from datetime import datetime

TIER_MIN_SIGNERS = {"T1": 0, "T2": 1, "T3": 2}

def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def semantic_errors(m):
    errs = []
    try:
        start, end = _t(m["limits"]["window"]["starts_at"]), _t(m["limits"]["window"]["ends_at"])
        if end <= start:
            errs.append("mandate window ends before it starts")
        if _t(m["expires_at"]) < end:
            errs.append("mandate expires before its window ends")
        if _t(m["expires_at"]) <= start:
            errs.append("mandate expires before its window starts")
    except Exception as e:
        errs.append(f"unparseable timestamps: {e}")
    need = TIER_MIN_SIGNERS.get(m.get("tier"), 0)
    have = len(m.get("signers", []))
    if have < need:
        errs.append(f"tier {m.get('tier')} requires {need} signer(s), mandate has {have}")
    if m["limits"].get("max_speed_mps", 0) <= 0:
        errs.append("max_speed_mps must be positive")
    return errs
