"""Run the PAM conformance vectors against this implementation.

    python -m physical_action_mandate vectors path/to/conformance/vectors
"""
import json
from pathlib import Path

from . import core

def run(directory, verbose=False, out=print):
    """Returns (passed, total)."""
    directory = Path(directory)
    passed = total = 0
    def check(cid, ok, detail):
        nonlocal passed, total
        total += 1
        passed += bool(ok)
        if verbose or not ok:
            out(("PASS " if ok else "FAIL ") + cid + "  " + detail)
    def load(name):
        return json.loads((directory / name).read_text())

    for c in load("jcs.json")["cases"]:
        got = core.jcs(c["input"])
        check(c["id"], got.decode() == c["canonical"] and core.sha256_digest(got) == c["sha256"],
              "canonical form")

    edge = load("edge-verification.json")
    for c in edge["cases"]:
        codes = core.edge_verify({"mission": c["mission"], "policy_decision": c["policy_decision"],
                                  "mandate": c["mandate"]}, {**edge["context"], **c["context"]})
        ok = (codes == []) if c["expect"]["allowed"] else (c["expect"]["code"] in codes)
        check(c["id"], ok, f"{c['title']} -> {codes or 'allowed'}")

    audit = load("audit-chain.json")
    for c in audit["cases"]:
        broken = core.audit_errors(c["log"], audit["operator_profile"], audit["now"])
        check(c["id"], broken == c["expect"]["broken"], f"{c['title']} -> broken {broken}")

    env = load("envelope.json")
    for c in env["cases"]:
        got = core.envelope_violations(c["mandate"], c["sample"], {**env["state"], **c["state"]})
        check(c["id"], got == c["expect"]["violations"], f"{c['title']} -> {got or 'within envelope'}")
    return passed, total
