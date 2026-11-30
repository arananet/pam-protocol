"""Physical Action Mandate Protocol (PAM). Reference verifier, standard library only.

    from physical_action_mandate import edge_verify
    codes = edge_verify({"mission": m, "policy_decision": pd, "mandate": md}, context)
    # an empty list is the only result that permits movement

See SPEC.md sections 8 to 12 at https://github.com/arananet/pam-protocol
"""
from .core import (PAM_VERSION, TERMINAL, TRANSITIONS, anchor_after, profile_signed_by, audit_append, audit_errors, claim_status,
                   closure_errors, digest, edge_verify, envelope_violations, evidence_errors,
                   heartbeat_valid, jcs, jwk, sha256_digest, sign, signed_view, tier_floor,
                   transition_allowed)
from .mandate_checks import semantic_errors

__version__ = PAM_VERSION
__all__ = ["PAM_VERSION", "TERMINAL", "TRANSITIONS", "audit_append", "audit_errors", "claim_status",
           "closure_errors", "digest", "edge_verify", "envelope_violations", "evidence_errors",
           "heartbeat_valid", "anchor_after", "profile_signed_by", "jcs", "jwk", "semantic_errors", "sha256_digest", "sign", "signed_view",
           "tier_floor", "transition_allowed"]
