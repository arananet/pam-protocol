#!/usr/bin/env python3
"""Run the conformance vectors against the Python reference library."""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pam

VEC = Path(__file__).resolve().parent.parent / "conformance" / "vectors"

def main():
    verbose = "-v" in sys.argv
    passed = total = 0
    def check(cid, ok, detail):
        nonlocal passed, total
        total += 1
        passed += bool(ok)
        if verbose or not ok:
            print(("PASS " if ok else "FAIL ") + cid + "  " + detail)

    for c in json.loads((VEC / "jcs.json").read_text())["cases"]:
        out = pam.jcs(c["input"])
        check(c["id"], out.decode() == c["canonical"] and pam.sha256_digest(out) == c["sha256"],
              "canonical form")

    edge = json.loads((VEC / "edge-verification.json").read_text())
    for c in edge["cases"]:
        ctx = {**edge["context"], **c["context"]}
        codes = pam.edge_verify({"mission": c["mission"], "policy_decision": c["policy_decision"],
                                 "mandate": c["mandate"]}, ctx)
        ok = (codes == []) if c["expect"]["allowed"] else (c["expect"]["code"] in codes)
        check(c["id"], ok, f"{c['title']} -> {codes or 'allowed'}")

    audit = json.loads((VEC / "audit-chain.json").read_text())
    for c in audit["cases"]:
        broken = pam.audit_errors(c["log"], audit["operator_profile"], audit["now"])
        check(c["id"], broken == c["expect"]["broken"], f"{c['title']} -> broken {broken}")

    env = json.loads((VEC / "envelope.json").read_text())
    for c in env["cases"]:
        got = pam.envelope_violations(c["mandate"], c["sample"], {**env["state"], **c["state"]})
        check(c["id"], got == c["expect"]["violations"], f"{c['title']} -> {got or 'within envelope'}")

    print(f"python reference: {passed}/{total} conformance vectors passed")
    return 0 if passed == total else 1

if __name__ == "__main__":
    sys.exit(main())
