"""PAM v0.2 reference library. Standard library only. Installable as physical-action-mandate.

Implements the normative algorithms of SPEC.md:
  section 8   canonical form (RFC 8785, JCS), digests, signatures (JWS, EdDSA)
  section 9   edge verification of a dispatch bundle
  section 10  continuous enforcement and evidence closure
  section 12  hash-chained audit log

This module is one implementation. conformance/node/verify.mjs is a second,
independent one. Both must agree on every vector in conformance/vectors/.

tools/pam.py, tools/ed25519.py and tools/mandate_checks.py are aliases of
the modules in this package, kept so that the tools import them as before.
"""
import base64, hashlib, json, math, re
from datetime import datetime, timezone

from . import ed25519
from .mandate_checks import semantic_errors

PAM_VERSION = "0.2.4"     # the one version of this project, see SPEC.md section 16
TIER_RANK = {"none": 0, "T1": 1, "T2": 2, "T3": 3}
TIER_MIN_SIGNERS = {"T1": 1, "T2": 1, "T3": 2}
T3_MAX_VALIDITY_S = 3600
ZERO_DIGEST = "sha256:" + "0" * 64

# Members that are never part of the signed payload, per object type.
UNSIGNED = {
    "mandate": ("signers", "status"),
    "policy-decision": ("signature",),
    "evidence": ("signature",),
    "operator-profile": ("signature", "previous_anchor_signature"),
    "revocation-list": ("signature",),
    "audit-event": ("signature",),
    "supervision-heartbeat": ("signature",),
}
# A mission is mutable state. What the requester signs is the request view.
MISSION_REQUEST_MEMBERS = ("pam_version", "id", "skill_id", "skill_version", "site",
                           "zone", "target_asset", "inputs", "requested_by", "created_at")
TYP = {k: f"pam-{k}+jws" for k in UNSIGNED}
TYP["mission-request"] = "pam-mission-request+jws"

# ---------------------------------------------------------------- canonical form

def _es_number(x):
    """ECMAScript Number::toString, as RFC 8785 section 3.2.2.3 requires."""
    if isinstance(x, int):
        if abs(x) > 2**53:
            raise ValueError("integer outside the I-JSON safe range")
        return str(x)
    if math.isnan(x) or math.isinf(x):
        raise ValueError("NaN and Infinity are not JSON")
    if x == 0:
        return "0"
    sign = "-" if x < 0 else ""
    mant, _, exp = repr(abs(x)).partition("e")
    intpart, _, frac = mant.partition(".")
    digits = (intpart + frac).lstrip("0")
    if intpart.strip("0") == "":                      # 0.000ddd: value = 0.DIGITS * 10^n
        n = len(frac.lstrip("0")) - len(frac)
    else:
        n = len(intpart)
    n += int(exp) if exp else 0
    digits = digits.rstrip("0") or "0"
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + digits
    e = n - 1
    body = digits[0] + ("." + digits[1:] if k > 1 else "")
    return f"{sign}{body}e{'+' if e >= 0 else '-'}{abs(e)}"

def _jcs(v):
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return _es_number(v)
    if isinstance(v, str):
        v.encode("utf-8")                             # rejects lone surrogates
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_jcs(i) for i in v) + "]"
    if isinstance(v, dict):
        keys = sorted(v, key=lambda s: s.encode("utf-16-be"))
        return "{" + ",".join(_jcs(k) + ":" + _jcs(v[k]) for k in keys) + "}"
    raise TypeError(f"not a JSON value: {type(v)}")

def jcs(value):
    """Canonical UTF-8 bytes of a JSON value (RFC 8785)."""
    return _jcs(value).encode("utf-8")

def sha256_digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()

def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def b64u_dec(text):
    if not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))

def signed_view(kind, doc):
    if kind == "mission-request":
        return {k: doc[k] for k in MISSION_REQUEST_MEMBERS if k in doc}
    return {k: v for k, v in doc.items() if k not in UNSIGNED[kind]}

def digest(kind, doc):
    """Digest of the signed view of a document. This is what other objects bind to."""
    return sha256_digest(jcs(signed_view(kind, doc)))

# ---------------------------------------------------------------- signatures

def sign(kind, doc, seed, kid, identity, signed_at):
    """Detached JWS (RFC 7515) with EdDSA (RFC 8037) over the JCS signed view."""
    header = {"alg": "EdDSA", "typ": TYP[kind], "kid": kid,
              "identity": identity, "signed_at": signed_at}
    h = b64u(jcs(header))
    sig, _ = ed25519.sign(seed, (h + "." + b64u(jcs(signed_view(kind, doc)))).encode())
    return {"identity": identity, "kid": kid, "signed_at": signed_at,
            "signature": h + ".." + b64u(sig)}

def jwk(seed):
    return {"kty": "OKP", "crv": "Ed25519", "x": b64u(ed25519.public_key(seed))}

def _raw_verify(kind, doc, entry, key_jwk, identity):
    """True when the entry is a valid signature by key_jwk, bound to identity."""
    try:
        h, mid, s = entry["signature"].split(".")
        header = json.loads(b64u_dec(h))
        if mid != "" or key_jwk.get("kty") != "OKP" or key_jwk.get("crv") != "Ed25519":
            return False
        if (header.get("alg") != "EdDSA" or header.get("typ") != TYP[kind]
                or header.get("kid") != entry["kid"]
                or header.get("identity") != entry["identity"]
                or header.get("signed_at") != entry["signed_at"]
                or entry["identity"] != identity):
            return False
        msg = (h + "." + b64u(jcs(signed_view(kind, doc)))).encode()
        return bool(ed25519.verify(b64u_dec(key_jwk["x"]), msg, b64u_dec(s)))
    except Exception:
        return False

def ts(text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z", text):
        raise ValueError(f"not a UTC RFC 3339 timestamp: {text!r}")
    return datetime.fromisoformat(text[:-1]).replace(tzinfo=timezone.utc).timestamp()

def _identity_kind(identity):
    return identity.split(":", 1)[0]

class _Trust:
    """Keys and revocations an edge verifier holds, after it has verified both."""
    def __init__(self, profile, revocations):
        self.keys = {k["kid"]: k for k in profile.get("signing_keys", [])}
        self.revoked_keys = {r["kid"] for r in (revocations or {}).get("revoked_keys", [])}
        self.revoked_mandates = {r["mandate_id"]
                                 for r in (revocations or {}).get("revoked_mandates", [])}

    def check(self, kind, doc, entry, purpose, now, tier=None, site=None):
        """Codes for one signature entry. An empty list means it counts."""
        key = self.keys.get(entry["kid"])
        if key is None:
            return ["key_unknown"]
        if entry["kid"] in self.revoked_keys:
            return ["key_revoked"]
        signed_at = ts(entry["signed_at"])
        authorized = (
            purpose in key.get("purposes", [])
            and key.get("status", "active") == "active"
            and key.get("alg") == "EdDSA"
            and ts(key["not_before"]) <= signed_at < ts(key["not_after"])
            and (site is None or "sites" not in key or site in key["sites"])
            and (tier is None or TIER_RANK.get(key.get("max_tier"), 0) >= TIER_RANK[tier]))
        if not authorized:
            return ["key_not_authorized"]
        if not _raw_verify(kind, doc, entry, key["public_key_jwk"], key["identity"]):
            return ["signature_invalid"]
        if signed_at > now:
            return ["not_yet_valid"]
        return []

# ---------------------------------------------------------------- policy floor

def tier_floor(skill):
    """Lowest tier any policy may assign to a skill. Policy may only raise it.
    An unknown risk class is treated as the most restrictive one."""
    risk = skill.get("risk_class")
    deterministic = skill.get("implementation_type") == "deterministic"
    if risk == "prohibited":
        return "prohibited"
    if risk == "read_only":
        return "none"
    if risk == "low":
        return "T1" if deterministic else "T2"
    if risk == "medium":
        return "T2"
    return "T3"

# ---------------------------------------------------------------- edge verification

def profile_signed_by(profile, anchor, highest_sequence=0):
    """SPEC.md sections 8.4 and 8.6. True when the profile is signed by the pinned anchor,
    or is a rotation that the pinned anchor itself has endorsed."""
    psig = profile["signature"]
    if psig["kid"] == anchor["kid"]:
        return (profile["sequence"] >= highest_sequence
                and _raw_verify("operator-profile", profile, psig,
                                anchor["public_key_jwk"], psig["identity"]))
    prev = profile.get("previous_anchor_signature")
    new = next((k for k in profile["signing_keys"] if k["kid"] == psig["kid"]), None)
    return (prev is not None and new is not None
            and prev["kid"] == anchor["kid"]
            and prev["identity"] == psig["identity"] == new["identity"]
            and "profile_signing" in new.get("purposes", [])
            and new.get("alg") == "EdDSA" and new.get("status", "active") == "active"
            and ts(new["not_before"]) <= ts(psig["signed_at"]) < ts(new["not_after"])
            and profile["sequence"] > highest_sequence
            and _raw_verify("operator-profile", profile, prev,
                            anchor["public_key_jwk"], prev["identity"])
            and _raw_verify("operator-profile", profile, psig,
                            new["public_key_jwk"], new["identity"]))

def anchor_after(profile, anchor):
    """The anchor to pin, durably, once a profile has been accepted."""
    kid = profile["signature"]["kid"]
    if kid == anchor["kid"]:
        return anchor
    key = next(k for k in profile["signing_keys"] if k["kid"] == kid)
    return {"kid": kid, "public_key_jwk": key["public_key_jwk"]}

def _supported(doc, ctx):
    major_minor = ".".join(str(doc.get("pam_version", "")).split(".")[:2])
    return major_minor in ctx["supported_versions"]

def edge_verify(bundle, ctx):
    """SPEC.md section 9. Returns the sorted list of failure codes.
    An empty list is the only result that permits movement."""
    try:
        return sorted(set(_edge_verify(bundle, ctx)))
    except Exception:
        return ["malformed"]

def _edge_verify(bundle, ctx):
    now = ts(ctx["now"])
    if not ctx.get("clock_trusted"):
        return ["clock_untrusted"]

    # Step 1. Trust material: pinned anchor -> Operator Profile -> revocation list.
    profile, anchor = ctx["operator_profile"], ctx["trust_anchor"]
    if (not profile_signed_by(profile, anchor, ctx.get("min_profile_sequence", 0))
            or ts(profile["issued_at"]) > now
            or ("expires_at" in profile and now >= ts(profile["expires_at"]))):
        return ["profile_untrusted"]

    rl = ctx.get("revocation_list")
    keys_only = _Trust(profile, None)
    if (rl is None or rl["operator_id"] != profile["operator_id"]
            or keys_only.check("revocation-list", rl, rl["signature"],
                               "revocation_signing", now)
            or rl["sequence"] < ctx.get("min_revocation_sequence", 0)
            or ts(rl["next_update"]) - ts(rl["issued_at"]) > profile["revocation"]["max_age_s"]
            or not ts(rl["issued_at"]) <= now < ts(rl["next_update"])):
        return ["revocation_unavailable"]
    trust = _Trust(profile, rl)

    mission, pd, mandate = bundle["mission"], bundle["policy_decision"], bundle.get("mandate")
    codes = []

    # Step 2. Versions.
    if not all(_supported(d, ctx) for d in (mission, pd, mandate) if d is not None):
        return ["unsupported_version"]

    # Step 3. The request: signed by the requester, addressed to this robot.
    req_sig = mission["request_signature"]
    codes += trust.check("mission-request", mission, req_sig,
                         "mission_request_signing", now)
    if req_sig["identity"] != mission["requested_by"]:
        codes.append("signature_invalid")
    if mission["robot_id"] != ctx["robot_id"] or mission["site"] != ctx["site"]:
        codes.append("scope_mismatch")
    if mission["id"] in ctx.get("dispatched_missions", []):
        codes.append("replayed")

    # Step 4. The policy decision: signed by the policy engine, about this request.
    codes += trust.check("policy-decision", pd, pd["signature"],
                         "policy_decision_signing", now)
    if pd["signature"]["identity"] != pd["evaluator"]:
        codes.append("signature_invalid")
    if pd["evaluator"] == mission["requested_by"]:
        codes.append("self_approval")
    if (pd["mission_id"] != mission["id"]
            or pd["mission_digest"] != digest("mission-request", mission)):
        codes.append("binding_mismatch")
    if pd["robot_id"] != mission["robot_id"]:
        codes.append("scope_mismatch")
    required = pd["mandate_tier_required"]
    if pd["decision"] == "deny" or required not in TIER_RANK:
        codes.append("policy_denied")
        return codes
    if (pd["decision"] == "allow") != (required == "none"):
        codes.append("policy_denied")

    # Step 5. The skill release installed here is the one that was evaluated.
    installed = next((s for s in ctx["installed_skills"]
                      if s["id"] == mission["skill_id"]
                      and s["version"] == mission["skill_version"]), None)
    if installed is None or sha256_digest(jcs(installed)) != pd["skill_digest"]:
        codes.append("skill_release_mismatch")
    else:
        floor = tier_floor(installed)
        if floor == "prohibited":
            codes.append("policy_denied")
        elif TIER_RANK[required] < TIER_RANK[floor]:
            codes.append("tier_insufficient")

    if required == "none":
        return codes
    if mandate is None:
        codes.append("tier_insufficient")
        return codes

    # Step 6. The mandate itself.
    tier, binding = mandate["tier"], mandate["binding"]
    if tier not in TIER_MIN_SIGNERS or binding not in ("mission", "standing"):
        codes.append("mandate_invalid")
        return codes
    if semantic_errors(mandate):
        codes.append("mandate_invalid")
    if TIER_RANK[tier] < TIER_RANK[required]:
        codes.append("tier_insufficient")
    if binding == "mission" and (
            mandate.get("mission_id") != mission["id"]
            or mandate.get("mission_digest") != pd["mission_digest"]
            or mandate.get("policy_decision_id") != pd["id"]
            or mandate.get("policy_decision_digest") != digest("policy-decision", pd)):
        codes.append("binding_mismatch")
    if (mandate["issuer"] != profile["operator_id"]
            or mandate["robot_id"] != ctx["robot_id"]
            or mandate["skill_id"] != mission["skill_id"]
            or mandate["skill_version"] != mission["skill_version"]
            or mandate["site"] != mission["site"]
            or mandate["zone"] != mission["zone"]
            or mandate["authorized_agent"] != mission["requested_by"]
            or ("target_asset" in mandate
                and mandate["target_asset"] != mission.get("target_asset"))):
        codes.append("scope_mismatch")
    if mandate["skill_digest"] != pd["skill_digest"]:
        codes.append("skill_release_mismatch")

    # Step 7. Signers: every signature valid, enough distinct humans, no self-approval.
    humans = set()
    for entry in mandate["signers"]:
        entry_codes = trust.check("mandate", mandate, entry, "mandate_signing", now,
                                  tier=tier, site=mandate["site"])
        if not entry_codes and _identity_kind(entry["identity"]) != "human":
            entry_codes = ["key_not_authorized"]
        codes += entry_codes
        if entry["identity"] in (mission["requested_by"], mandate["authorized_agent"],
                                 pd["evaluator"]):
            codes.append("self_approval")
        elif not entry_codes:
            humans.add(entry["identity"])
    if len(humans) < TIER_MIN_SIGNERS[tier]:
        codes.append("signer_count")

    # Step 8. Time.
    if ts(mandate["issued_at"]) > now or ts(mandate["limits"]["window"]["starts_at"]) > now:
        codes.append("not_yet_valid")
    if now >= ts(mandate["expires_at"]) or now >= ts(mandate["limits"]["window"]["ends_at"]):
        codes.append("expired")

    # Step 8, T3 only. The named supervisor is present right now.
    if tier == "T3" and not heartbeat_valid(ctx.get("supervision_heartbeat"), mandate, trust, now):
        codes.append("supervision_lost")

    # Step 9. Revocation and single use.
    if mandate["id"] in trust.revoked_mandates:
        codes.append("revoked")
    if binding == "mission" and mandate["id"] in ctx.get("consumed_mandates", []):
        codes.append("replayed")
    return codes

# ---------------------------------------------------------------- during and after

def heartbeat_valid(hb, mandate, trust, now):
    """SPEC.md section 10.3. A fresh, signed sign of life from the named supervisor."""
    try:
        sup = mandate["supervision"]
        return (hb is not None
                and hb["mandate_id"] == mandate["id"]
                and hb["supervisor"] == sup["supervisor"]
                and hb["signature"]["identity"] == sup["supervisor"]
                and hb["signature"]["signed_at"] == hb["at"]
                and not trust.check("supervision-heartbeat", hb, hb["signature"], "supervision", now)
                and 0 <= now - ts(hb["at"]) <= sup["heartbeat_max_age_s"])
    except Exception:
        return False

def envelope_violations(mandate, sample, state=None):
    """SPEC.md section 10.1. Any returned code means pause to a safe state.
    state is what the edge holds: the Operator Profile, the latest Revocation List it
    accepted and, for T3, the latest supervision heartbeat it received."""
    state = state or {}
    revocation_list = state.get("revocation_list")
    limits, out = mandate["limits"], []
    now = ts(sample["at"])
    if mandate["tier"] == "T3" and not heartbeat_valid(
            state.get("supervision_heartbeat"), mandate,
            _Trust(state["operator_profile"], revocation_list), now):
        out.append("supervision_lost")
    if sample.get("speed_mps", 0) > limits["max_speed_mps"]:
        out.append("speed_limit")
    if "max_payload_kg" in limits and sample.get("payload_kg", 0) > limits["max_payload_kg"]:
        out.append("payload_limit")
    zone = sample.get("zone")
    if zone is not None:
        if any(zone == z or zone.startswith(z + "/") for z in limits.get("no_go_zones", [])):
            out.append("no_go_zone")
        elif not (zone == mandate["zone"] or zone.startswith(mandate["zone"] + "/")):
            out.append("zone_left")
    if now >= ts(mandate["expires_at"]) or now >= ts(limits["window"]["ends_at"]):
        out.append("expired")
    if revocation_list is not None:
        if now >= ts(revocation_list["next_update"]):
            out.append("revocation_unavailable")
        if any(r["mandate_id"] == mandate["id"] for r in revocation_list["revoked_mandates"]):
            out.append("revoked")
    return sorted(out)

def claim_status(confidence, threshold, human_review=None):
    """SPEC.md section 11.2. A model output is a claim, not a fact."""
    if human_review is not None:
        return human_review["decision"]
    return "accepted" if confidence >= threshold else "unverified"

def closure_errors(mandate, evidence_items):
    """SPEC.md section 10.2. A mission closes as completed only with all evidence."""
    have = {a["kind"] for ev in evidence_items for a in ev.get("artifacts", [])}
    return [f"missing evidence: {k}" for k in mandate["evidence_required"] if k not in have]

def evidence_errors(evidence, profile, revocation_list, now, raw=None):
    """SPEC.md section 11. Signature by the adapter, digests match the raw bytes."""
    trust, out = _Trust(profile, revocation_list), []
    out += trust.check("evidence", evidence, evidence["signature"], "evidence_signing", ts(now))
    if evidence["signature"]["identity"] != "adapter:" + evidence["provenance"]["adapter_id"]:
        out.append("signature_invalid")
    if evidence["provenance"]["artifact_hash"] != sha256_digest(jcs(evidence.get("artifacts", []))):
        out.append("artifact_digest_mismatch")
    refs = {a["ref"] for a in evidence.get("artifacts", [])}
    if any(r not in refs for r in evidence.get("media_refs", [])):
        out.append("artifact_digest_mismatch")
    for a in evidence.get("artifacts", []):
        if raw is not None and sha256_digest(raw[a["ref"]]) != a["digest"]:
            out.append("artifact_digest_mismatch")
    for c in evidence.get("claims", []):
        if c["status"] == "accepted" and c["confidence"] < c["threshold"] and "review" not in c:
            out.append("claim_accepted_below_threshold")
    return sorted(set(out))

# ---------------------------------------------------------------- audit log

def audit_append(log, seed, kid, identity, at, type_, actor, subject, detail=None):
    event = {"pam_version": PAM_VERSION, "seq": len(log), "at": at, "type": type_,
             "actor": actor, "subject": subject,
             "prev": sha256_digest(jcs(log[-1])) if log else ZERO_DIGEST}
    if detail:
        event["detail"] = detail
    event["signature"] = sign("audit-event", event, seed, kid, identity, at)
    log.append(event)
    return event

def audit_errors(log, profile, now):
    """SPEC.md section 12. Returns the sequence numbers that break the chain."""
    trust, bad, prev = _Trust(profile, None), [], ZERO_DIGEST
    for i, event in enumerate(log):
        try:
            ok = (event["seq"] == i and event["prev"] == prev
                  and not trust.check("audit-event", event, event["signature"],
                                      "audit_signing", ts(now)))
        except Exception:
            ok = False
        if not ok:
            bad.append(i)
        prev = sha256_digest(jcs(event))
    return bad

# ---------------------------------------------------------------- mission lifecycle

TERMINAL = ("completed", "failed", "needs_recovery", "rejected", "cancelled")
TRANSITIONS = {
    "proposed": ("approved", "rejected", "cancelled"),
    "approved": ("dispatched", "rejected", "cancelled"),
    "dispatched": ("running", "cancelled", "failed"),
    "running": ("blocked", "completed", "failed", "needs_recovery"),
    "blocked": ("running", "failed", "needs_recovery"),
}

def transition_allowed(current, new):
    """SPEC.md section 5.2. Terminal states have no way out: a retry is a new mission."""
    return new in TRANSITIONS.get(current, ())
