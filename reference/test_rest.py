#!/usr/bin/env python3
"""End-to-end test of the REST binding over real HTTP.

Starts reference/server.py on a local port and plays every role as a
separate caller with its own credential and its own key: the agent, two
humans, two adapters. Every response is validated against the JSON
Schemas, and at the end the test checks that every operation in
bindings/rest/openapi.yaml was exercised and answered with a status the
document declares.
"""
import copy, json, re, sys, urllib.error, urllib.request
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "reference"))
import pam, server
import demo_world as w

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SEEN = set()          # (method, path pattern) answered by the server

class Clock:
    def __init__(self):
        self.t = w.NOW
    def __call__(self):
        return self.t
    def advance(self, **kw):
        self.t += timedelta(**kw)

def main():
    clock = Clock()
    skills = dict(w.SKILLS)
    skills["open_guard_gate"] = {**w.SKILLS["report_status"], "id": "open_guard_gate",
                                 "name": "Open guard gate", "risk_class": "prohibited"}
    op = server.Operator(clock=clock, skills=skills)
    srv = server.serve(op)
    host = f"http://127.0.0.1:{srv.server_address[1]}"
    patterns = [(m, re.compile(p + r"/?$"), p) for m, p, _, _ in server.routes(op)]
    results = []

    def call(token, method, path, body=None, base="/pam/v0.2"):
        req = urllib.request.Request(host + base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": "Bearer " + token} if token else {})})
        try:
            with OPENER.open(req) as r:
                status, raw, ctype = r.status, r.read(), r.headers["Content-Type"]
        except urllib.error.HTTPError as e:
            status, raw, ctype = e.code, e.read(), e.headers["Content-Type"]
        for m, rx, pat in patterns:
            if m == method and rx.fullmatch(path.split("?")[0]):
                SEEN.add((method, pat, status))
        out = json.loads(raw) if raw else None
        assert (ctype == "application/problem+json") == (status >= 400), (status, ctype)
        return status, out

    def check(label, cond, detail=""):
        results.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + label + (f"  ({detail})" if detail and not cond else ""))

    def valid(kind, doc):
        return not list(server.SCHEMAS[kind].iter_errors(doc))

    def request_for(mid, skill, asset="PUMP-104"):
        m = w.mission(mid=mid, skill="report_status", asset=asset, created_at=op.now(),
                      skill_id=skill, skill_version=skills[skill]["version"])
        return {**pam.signed_view("mission-request", m), "request_signature": m["request_signature"]}

    def edge(mission_id, token, robot_id, heartbeat=None):
        """What an adapter does: pull the bundle and the trust material, verify locally."""
        s, bundle = call(token, "GET", f"/missions/{mission_id}/bundle")
        if s != 200:
            return s, bundle
        _, profile = call(None, "GET", "/.well-known/pam/operator-profile.json", base="")
        _, rl = call(None, "GET", "/revocations")
        ctx = {"now": op.now(), "clock_trusted": True, "robot_id": robot_id, "site": "plant-demo",
               "supported_versions": ["0.2"], "trust_anchor": w.trust_anchor(),
               "operator_profile": profile, "revocation_list": rl,
               "installed_skills": list(skills.values()), "supervision_heartbeat": heartbeat}
        return 200, (bundle, pam.edge_verify(bundle, ctx))

    AGENT, SUP, SAFE, FLEET, EDGE = "demo-agent", "demo-supervisor", "demo-safety", "demo-fleet-adapter", "demo-edge-adapter"

    print("-- discovery and fleet")
    s, profile = call(None, "GET", "/.well-known/pam/operator-profile.json", base="")
    check("Operator Profile is public, schema-valid and served at the well-known path", s == 200 and valid("operator-profile", profile))
    s, rl = call(None, "GET", "/revocations")
    check("Revocation List is public and schema-valid", s == 200 and valid("revocation-list", rl))
    check("everything else needs a credential", call(None, "GET", "/robots")[0] == 401)
    s, robots = call(AGENT, "GET", "/robots?site=plant-demo&state=idle")
    check("agent lists robots", s == 200 and len(robots["items"]) == 2 and all(valid("robot", r) for r in robots["items"]))
    check("agent reads one robot and its capabilities",
          call(AGENT, "GET", "/robots/alpha-01")[0] == 200
          and valid("capability", call(AGENT, "GET", "/robots/alpha-01/capabilities")[1]))
    s, sk = call(AGENT, "GET", "/skills")
    check("agent lists skills and reads one release",
          s == 200 and all(valid("skill", x) for x in sk["items"])
          and call(AGENT, "GET", "/skills/inspect_asset/versions/1.2.0")[1]["risk_class"] == "medium"
          and call(AGENT, "GET", "/skills/inspect_asset/versions/9.9.9")[0] == 404)

    print("-- propose, decide")
    req = request_for("msn-rest-1", "inspect_asset")
    s, mission = call(AGENT, "POST", "/missions", req)
    check("agent proposes without naming a robot: the service assigns one and the mission is proposed",
          s == 201 and valid("mission", mission) and mission["state"] == "proposed" and mission["robot_id"] == "alpha-01")
    check("the same signed request again returns the same mission", call(AGENT, "POST", "/missions", req)[0] == 200)
    check("a different request under the same id is refused",
          call(AGENT, "POST", "/missions", {**request_for("msn-rest-1", "inspect_asset", asset="PUMP-200")})[0] == 409)
    forged = dict(req, id="msn-rest-forged", target_asset="PUMP-999")
    s, problem = call(AGENT, "POST", "/missions", forged)
    check("a request altered after signing is refused", s == 422 and problem["code"] == "signature_invalid")
    check("a human credential cannot propose in the name of the agent", call(SUP, "POST", "/missions", request_for("msn-rest-x", "inspect_asset"))[0] == 403)
    s, pd = call(AGENT, "GET", "/missions/msn-rest-1/policy-decision")
    check("the PolicyDecision is signed, bound to the request, and requires T2",
          s == 200 and valid("policy-decision", pd) and pd["mandate_tier_required"] == "T2"
          and pd["mission_digest"] == pam.digest("mission-request", mission))
    s, denied = call(AGENT, "POST", "/missions", request_for("msn-rest-deny", "open_guard_gate"))
    check("a prohibited skill is rejected by policy at once", s == 201 and denied["state"] == "rejected")
    s, t0 = call(AGENT, "POST", "/missions", request_for("msn-rest-t0", "report_status"))
    check("a read-only skill is approved with no mandate", s == 201 and t0["state"] == "approved" and t0["mandate_id"] is None)

    print("-- the mandate is signed by a human, on their side")
    mandate = w.mandate(mission, pd, issued=op.now())
    s, problem = call(AGENT, "POST", "/mandates", mandate)
    check("an agent credential cannot submit a mandate, even a validly signed one", s == 403)
    check("the adapter cannot fetch a bundle before approval", call(FLEET, "GET", "/missions/msn-rest-1/bundle")[0] == 409)
    bad = copy.deepcopy(mandate); bad["limits"]["max_speed_mps"] = 3.0
    s, problem = call(SUP, "POST", "/mandates", bad)
    check("a mandate altered after signing is refused by the service too", s == 422 and "signature_invalid" in problem["codes"])
    check("a human who did not sign cannot submit it", call(SAFE, "POST", "/mandates", mandate)[0] == 403)
    s, stored = call(SUP, "POST", "/mandates", mandate)
    check("the supervisor submits the mandate: stored and schema-valid", s == 201 and valid("mandate", stored))
    check("the mandate can be read back", call(SUP, "GET", f"/mandates/{mandate['id']}")[1]["id"] == mandate["id"])
    check("the mission is now approved", call(AGENT, "GET", "/missions/msn-rest-1")[1]["state"] == "approved")

    print("-- the adapter verifies at the edge, then reports")
    check("another adapter cannot fetch the bundle", call(EDGE, "GET", "/missions/msn-rest-1/bundle")[0] == 403)
    s, (bundle, codes) = edge("msn-rest-1", FLEET, "alpha-01")
    check("the bundle served over HTTP passes edge verification unchanged", s == 200 and codes == [])
    def move(token, mid, to, **kw):
        return call(token, "POST", f"/missions/{mid}/transitions", {"to": to, "at": op.now(), "actor": "x", **kw})
    check("approved to running skips dispatched: refused", move(FLEET, "msn-rest-1", "running")[0] == 409)
    check("the agent cannot report transitions", move(AGENT, "msn-rest-1", "dispatched")[0] == 403)
    check("dispatched, then running", move(FLEET, "msn-rest-1", "dispatched")[0] == 200 and move(FLEET, "msn-rest-1", "running")[1]["state"] == "running")
    check("dispatch consumed the mandate (service view)", call(SUP, "GET", f"/mandates/{mandate['id']}")[1]["status"] == "consumed")
    s, problem = move(FLEET, "msn-rest-1", "completed")
    check("completed without the required evidence: refused", s == 409 and problem["code"] == "evidence_incomplete")

    raw = {f"media/msn-rest-1/{k}": f"raw {k}".encode() for k in ("photo", "thermal")}
    arts = [{"ref": r, "kind": r.rsplit("/", 1)[1], "digest": pam.sha256_digest(d), "size_bytes": len(d)} for r, d in raw.items()]
    ev = {"id": "ev-rest-1", "pam_version": w.V, "mission_id": "msn-rest-1", "mandate_id": mandate["id"],
          "robot_id": "alpha-01", "kind": "inspection_capture_set", "media_refs": list(raw), "artifacts": arts,
          "claims": [], "provenance": {"sensor": "inspection gimbal", "skill_release": "inspect_asset@1.2.0",
                                       "adapter_id": "adapter-fleet-demo", "timestamp": op.now(),
                                       "artifact_hash": pam.sha256_digest(pam.jcs(arts))}}
    ev["signature"] = w.sign("evidence", ev, "adapter-fleet-1", op.now())
    tampered = copy.deepcopy(ev); tampered["artifacts"][0]["digest"] = pam.sha256_digest(b"swapped")
    s, problem = call(FLEET, "POST", "/missions/msn-rest-1/evidence", tampered)
    check("evidence altered after the adapter signed it: refused", s == 422)
    check("signed evidence is accepted", call(FLEET, "POST", "/missions/msn-rest-1/evidence", ev)[0] == 201)
    s, listed = call(AGENT, "GET", "/missions/msn-rest-1/evidence")
    check("the agent reads the evidence", s == 200 and len(listed) == 1 and valid("evidence", listed[0]))
    check("now the mission completes", move(FLEET, "msn-rest-1", "completed")[1]["state"] == "completed")
    check("a completed mission cannot run again", move(FLEET, "msn-rest-1", "running")[0] == 409)

    print("-- revocation")
    s, m2 = call(AGENT, "POST", "/missions", request_for("msn-rest-2", "inspect_asset"))
    _, pd2 = call(AGENT, "GET", "/missions/msn-rest-2/policy-decision")
    md2 = w.mandate(m2, pd2, issued=op.now())
    call(SUP, "POST", "/mandates", md2)
    check("an agent cannot revoke", call(AGENT, "POST", f"/mandates/{md2['id']}/revoke", {"reason": "x"})[0] == 403)
    before = call(None, "GET", "/revocations")[1]["sequence"]
    s, new_rl = call(SAFE, "POST", f"/mandates/{md2['id']}/revoke", {"reason": "area closed"})
    check("a human revokes: a new signed list with a higher sequence",
          s == 200 and valid("revocation-list", new_rl) and new_rl["sequence"] == before + 1)
    s, (bundle2, codes) = edge("msn-rest-2", FLEET, m2["robot_id"])
    check("the edge now refuses the revoked mandate", codes == ["revoked"])
    s, m2 = move(FLEET, "msn-rest-2", "rejected", codes=codes, reason="edge verification failed")
    check("the adapter reports the refusal with its codes", s == 200 and m2["state"] == "rejected")

    print("-- T3: two humans and a live supervisor")
    s, m3 = call(AGENT, "POST", "/missions", request_for("msn-rest-3", "transfer_component", asset="FIXTURE-7"))
    _, pd3 = call(AGENT, "GET", "/missions/msn-rest-3/policy-decision")
    full = w.mandate(m3, pd3, signers=("human:site-supervisor", "human:safety-officer"),
                     issued=op.now(), ends=w.iso(clock() + timedelta(minutes=40)))
    first = dict(full, signers=full["signers"][:1])
    s, _ = call(SUP, "POST", "/mandates", first)
    check("first signature stored, mission still waiting for the second human",
          s == 201 and call(AGENT, "GET", "/missions/msn-rest-3")[1]["state"] == "proposed")
    check("nobody can add a signature entry that is not their own",
          call(SUP, "POST", f"/mandates/{full['id']}/signers", full["signers"][1])[0] == 403)
    s, cos = call(SAFE, "POST", f"/mandates/{full['id']}/signers", full["signers"][1])
    check("the second human co-signs: mission approved",
          s == 200 and len(cos["signers"]) == 2 and call(AGENT, "GET", "/missions/msn-rest-3")[1]["state"] == "approved")
    robot3 = m3["robot_id"]; adapter3 = FLEET if robot3 == "alpha-01" else EDGE
    s, (b3, codes) = edge("msn-rest-3", adapter3, robot3)
    check("without a heartbeat the edge refuses", codes == ["supervision_lost"])
    hb = w.heartbeat(full, seconds=0); hb["at"] = op.now()
    hb["signature"] = w.sign("supervision-heartbeat", hb, "safety-officer-1", hb["at"])
    check("an agent cannot send a heartbeat", call(AGENT, "POST", "/missions/msn-rest-3/heartbeats", hb)[0] == 403)
    check("no heartbeat yet for the adapter to read", call(adapter3, "GET", "/missions/msn-rest-3/heartbeats/latest")[0] == 404)
    check("the named supervisor sends a signed heartbeat", call(SAFE, "POST", "/missions/msn-rest-3/heartbeats", hb)[0] == 201)
    s, latest = call(adapter3, "GET", "/missions/msn-rest-3/heartbeats/latest")
    s, (b3, codes) = edge("msn-rest-3", adapter3, robot3, heartbeat=latest)
    check("with the heartbeat the edge accepts", valid("supervision-heartbeat", latest) and codes == [])
    clock.advance(seconds=20)
    s, (b3, codes) = edge("msn-rest-3", adapter3, robot3, heartbeat=latest)
    check("twenty seconds later the same heartbeat is stale: the edge refuses", codes == ["supervision_lost"])
    move(adapter3, "msn-rest-3", "rejected", codes=codes)

    print("-- blocked missions and cancellation")
    s, m4 = call(AGENT, "POST", "/missions", request_for("msn-rest-4", "inspect_asset"))
    _, pd4 = call(AGENT, "GET", "/missions/msn-rest-4/policy-decision")
    call(SUP, "POST", "/mandates", w.mandate(m4, pd4, issued=op.now(), starts=op.now(), ends=w.iso(clock() + timedelta(minutes=30))))
    a4 = FLEET if m4["robot_id"] == "alpha-01" else EDGE
    for to in ("dispatched", "running"):
        move(a4, "msn-rest-4", to)
    check("the adapter pauses the mission on an envelope violation",
          move(a4, "msn-rest-4", "blocked", codes=["speed_limit"])[1]["state"] == "blocked")
    check("neither the adapter nor the agent may resume it",
          move(a4, "msn-rest-4", "running")[0] == 403 and move(AGENT, "msn-rest-4", "running")[0] == 403)
    check("a human resumes it", move(SUP, "msn-rest-4", "running")[1]["state"] == "running")
    check("the adapter ends it in needs_recovery, which is final",
          move(a4, "msn-rest-4", "needs_recovery")[1]["state"] == "needs_recovery" and move(SUP, "msn-rest-4", "running")[0] in (403, 409))
    s, m5 = call(AGENT, "POST", "/missions", request_for("msn-rest-5", "inspect_asset"))
    check("the requester cancels a proposed mission", call(AGENT, "POST", "/missions/msn-rest-5/cancel")[1]["state"] == "cancelled")
    check("a cancelled mission cannot be cancelled again", call(AGENT, "POST", "/missions/msn-rest-5/cancel")[0] == 409)
    s, page = call(AGENT, "GET", "/missions?state=completed")
    check("missions can be listed by state", s == 200 and [m["id"] for m in page["items"]] == ["msn-rest-1"])

    print("-- audit")
    log, after = [], -1
    while True:
        s, chunk = call(SAFE, "GET", f"/audit/events?after_seq={after}&limit=20")
        if not chunk:
            break
        log += chunk; after = chunk[-1]["seq"]
    check(f"the audit log read over HTTP in pages ({len(log)} events) is schema-valid and its chain verifies",
          len(log) > 30 and all(valid("audit-event", e) for e in log) and pam.audit_errors(log, profile, op.now()) == [])

    print("-- the server and the OpenAPI document describe the same API")
    try:
        import yaml
    except ImportError:
        print("SKIP pyyaml not installed: OpenAPI coverage not checked")
    else:
        doc = yaml.safe_load((ROOT / "bindings" / "rest" / "openapi.yaml").read_text())
        declared = {}
        for path, item in doc["paths"].items():
            rx = re.sub(r"\{[^}]+\}", "([^/]+)", re.escape(path).replace(r"\{", "{").replace(r"\}", "}")).replace(r"\-", "-")
            for method in ("get", "post"):
                if method in item:
                    declared[(method.upper(), rx)] = set(item[method]["responses"])
        served = {(m, p) for m, p, _, _ in server.routes(op)}
        check("every operation in the OpenAPI document is served, and nothing else is",
              set(declared) == served, f"only in doc: {set(declared) - served}, only in server: {served - set(declared)}")
        exercised = {(m, p) for m, p, _ in SEEN}
        check("every operation was exercised by this test", exercised == served, f"not exercised: {served - exercised}")
        undeclared = [(m, p, st) for m, p, st in SEEN
                      if str(st) not in declared.get((m, p), set()) and "default" not in declared.get((m, p), set())]
        check("every status the server returned is declared for that operation", not undeclared, str(undeclared))

    srv.shutdown()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main())
