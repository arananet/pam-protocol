#!/usr/bin/env python3
"""Validate every PAM example: shape, sense and cryptography.

1. Every example against its JSON Schema (Draft 2020-12).
2. Semantic rules a schema cannot express (tools/mandate_checks.py).
3. Every signature, digest and cross-reference in the worked example,
   by running the edge verification algorithm on it.
4. Repository rules: published schemas match the source, no em dashes.

Exit code 0 means everything holds.
"""
import json, sys
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import pam
from mandate_checks import semantic_errors

MAP = {
    "operator-profile.json": "operator-profile",
    "operator-profile-rotation.json": "operator-profile",
    "revocation-list.json": "revocation-list",
    "robot-spot.json": "robot",
    "robot-unitree.json": "robot",
    "capability-spot.json": "capability",
    "capability-unitree.json": "capability",
    "skill-inspect-asset.json": "skill",
    "skill-read-gauge.json": "skill",
    "model-manifest-gauge-vlm.json": "model-manifest",
    "mission-inspect-pump.json": "mission",
    "policy-decision-inspect-pump.json": "policy-decision",
    "mandate-inspect-pump.json": "mandate",
    "mandate-transfer-component-t3.json": "mandate",
    "supervision-heartbeat.json": "supervision-heartbeat",
    "evidence-inspect-pump.json": "evidence",
    "evidence-read-gauge.json": "evidence",
    "audit-log-inspect-pump.json": "audit-event",   # an array: every item is validated
}

def load(name):
    return json.loads((ROOT / "examples" / name).read_text())

def main():
    failures = 0
    def report(ok, label, details=()):
        nonlocal failures
        failures += not ok
        print(("OK   " if ok else "FAIL ") + label)
        for d in details:
            print("    ", d)

    schema_failures = 0
    for ex_name, kind in MAP.items():
        schema = json.loads((ROOT / "schemas" / f"{kind}.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        doc = load(ex_name)
        errors = [f"{list(e.path)} {e.message}" for item in (doc if isinstance(doc, list) else [doc])
                  for e in Draft202012Validator(schema).iter_errors(item)]
        schema_failures += bool(errors)
        report(not errors, f"{ex_name} against {kind}.schema.json", errors)
    print(f"\n{len(MAP) - schema_failures}/{len(MAP)} examples valid\n")

    for name in ("mandate-inspect-pump.json", "mandate-transfer-component-t3.json"):
        errs = semantic_errors(load(name))
        report(not errs, f"{name} semantic checks", errs)

    profile, rl = load("operator-profile.json"), load("revocation-list.json")
    mission, mandate = load("mission-inspect-pump.json"), load("mandate-inspect-pump.json")
    skills = [load("skill-inspect-asset.json"), load("skill-read-gauge.json")]
    root = next(k for k in profile["signing_keys"] if "profile_signing" in k["purposes"])
    ctx = {"now": mission["state_history"][2]["at"], "clock_trusted": True,
           "robot_id": mission["robot_id"], "site": mission["site"], "supported_versions": ["0.2"],
           "trust_anchor": {"kid": root["kid"], "public_key_jwk": root["public_key_jwk"]},
           "operator_profile": profile, "revocation_list": rl, "installed_skills": skills}
    codes = pam.edge_verify({"mission": mission, "mandate": mandate,
                             "policy_decision": load("policy-decision-inspect-pump.json")}, ctx)
    report(not codes, "worked example: request, policy decision and mandate verify as one chain", codes)

    rotation = load("operator-profile-rotation.json")
    old_anchor = ctx["trust_anchor"]
    new_anchor = pam.anchor_after(rotation, old_anchor)
    report(pam.profile_signed_by(rotation, old_anchor, profile["sequence"])
           and new_anchor["kid"] != old_anchor["kid"]
           and not pam.profile_signed_by(rotation, new_anchor, rotation["sequence"] + 1),
           "operator-profile-rotation.json moves the trust anchor, endorsed by the old one")

    for name in ("evidence-inspect-pump.json", "evidence-read-gauge.json"):
        ev = load(name)
        errs = pam.evidence_errors(ev, profile, rl, ev["provenance"]["timestamp"])
        report(not errs, f"{name} signature and artifact digests", errs)
    closure = pam.closure_errors(mandate, [load("evidence-inspect-pump.json")])
    report(not closure, "worked example: evidence covers everything the mandate requires", closure)

    log = load("audit-log-inspect-pump.json")
    broken = pam.audit_errors(log, profile, log[-1]["at"])
    report(not broken, "audit-log-inspect-pump.json hash chain and signatures", [f"broken at {broken}"] if broken else ())

    manifest = load("model-manifest-gauge-vlm.json")
    pinned = skills[1]["model_manifests"][0]["digest"]
    report(pinned == pam.sha256_digest(pam.jcs(manifest)), "skill-read-gauge.json pins the Model Manifest digest")
    digests = {s["id"]: pam.sha256_digest(pam.jcs(s)) for s in skills}
    caps_ok = all(c["skill_digest"] == digests[c["skill_id"]]
                  for n in ("capability-spot.json", "capability-unitree.json") for c in load(n)["skills"])
    report(caps_ok, "capabilities reference the exact Skill documents by digest")

    src = {p.name: p.read_bytes() for p in (ROOT / "schemas").glob("*.json")}
    pub = {p.name: p.read_bytes() for p in (ROOT / "site" / "schemas" / "v0.2").glob("*.json")}
    report(src == pub, "site/schemas/v0.2 is identical to schemas/")

    import re
    refs = set(re.findall(r"https://pam\.arananet\.net/schemas/v0\.2/([a-z-]+\.schema\.json)",
                          (ROOT / "bindings" / "rest" / "openapi.yaml").read_text()))
    missing = sorted(refs - set(src))
    report(refs and not missing, "bindings/rest/openapi.yaml references only schemas that exist", missing)

    dash = chr(0x2014)
    hits = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
            and p.suffix in (".md", ".json", ".py", ".mjs", ".yaml", ".yml", ".html")
            and dash in p.read_text(encoding="utf-8")]
    report(not hits, "no em dashes in repository documents", hits)

    print("\n" + ("all checks passed" if not failures else f"{failures} check(s) failed"))
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
