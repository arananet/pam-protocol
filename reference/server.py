#!/usr/bin/env python3
"""Reference server for the PAM REST binding (bindings/rest/openapi.yaml).

In-memory, standard library plus jsonschema. It exists to prove that the
binding is implementable and to give adapters something to talk to. It
is not a production control plane: no persistence, demo keys, and bearer
tokens from a static table stand in for the identity provider.

What it does take seriously is authority. It verifies every signature it
receives with the same library the edge uses, it never signs for a
human, and it refuses mandates, revocations and resumes from callers
that are not human.

    python3 reference/server.py --port 8080
"""
import argparse, json, re, sys, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import pam
import demo_world as w
from mandate_checks import semantic_errors

SCHEMAS = {p.name.replace(".schema.json", ""): Draft202012Validator(json.loads(p.read_text()))
           for p in (ROOT / "schemas").glob("*.schema.json")}
DEMO_TOKENS = {"demo-agent": "agent:planner-1", "demo-supervisor": "human:site-supervisor",
               "demo-safety": "human:safety-officer", "demo-fleet-adapter": "adapter:adapter-fleet-demo",
               "demo-edge-adapter": "adapter:adapter-edge-demo"}

class Problem(Exception):
    def __init__(self, status, title, codes=()):
        self.status, self.title, self.codes = status, title, list(codes)

def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

class Operator:
    """All protocol state and rules. No HTTP in here."""

    def __init__(self, clock=None, skills=None, tokens=None):
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.tokens = tokens or DEMO_TOKENS
        self.skills = dict(skills or w.SKILLS)
        self.robots = {k: dict(v) for k, v in w.ROBOTS.items()}
        now = self.clock()
        self.profile = w.operator_profile(issued=iso(now - timedelta(days=1)),
                                          expires=iso(now + timedelta(days=30)))
        self.rl_sequence, self.revoked, self.rl = 0, [], None
        self.missions, self.decisions, self.mandates = {}, {}, {}
        self.evidence, self.heartbeats, self.audit = {}, {}, []
        self.lock = threading.RLock()
        self._issue_revocations()

    # ---- helpers
    def now(self):
        return iso(self.clock())

    def _issue_revocations(self):
        self.rl_sequence += 1
        now = self.clock()
        rl = {"pam_version": pam.PAM_VERSION, "operator_id": self.profile["operator_id"],
              "sequence": self.rl_sequence, "issued_at": iso(now),
              "next_update": iso(now + timedelta(seconds=self.profile["revocation"]["max_age_s"])),
              "revoked_mandates": list(self.revoked), "revoked_keys": []}
        rl["signature"] = w.sign("revocation-list", rl, "op-root-2026", rl["issued_at"])
        self.rl = rl

    def revocations(self):
        with self.lock:
            if pam.ts(self.now()) >= pam.ts(self.rl["next_update"]) - 60:
                self._issue_revocations()
            return self.rl

    def _trust(self):
        return pam._Trust(self.profile, self.revocations())

    def _log(self, type_, actor, kind, id_, digest=None, detail=None):
        subject = {"kind": kind, "id": id_}
        if digest:
            subject["digest"] = digest
        pam.audit_append(self.audit, w.seed("audit-log-1"), "audit-log-1", "service:audit-log",
                         self.now(), type_, actor, subject, detail)

    def _valid(self, kind, doc):
        errors = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in SCHEMAS[kind].iter_errors(doc)]
        if errors:
            raise Problem(422, "document does not match its schema: " + errors[0], ["malformed"])

    def _mission(self, mid):
        if mid not in self.missions:
            raise Problem(404, "no such mission")
        return self.missions[mid]

    def _move(self, mission, to, actor, reason="", codes=()):
        if not pam.transition_allowed(mission["state"], to):
            raise Problem(409, f"transition {mission['state']} to {to} is not allowed", ["invalid_transition"])
        previous, mission["state"] = mission["state"], to
        mission["state_history"].append({"state": to, "at": self.now(), "actor": actor,
                                         **({"reason": reason} if reason else {})})
        if to in pam.TERMINAL:
            mission["closed_at"] = self.now()
        self._log("mission.state_changed", actor, "mission", mission["id"], None,
                  {"from": previous, "to": to, **({"codes": list(codes)} if codes else {})})

    def _adapter_of(self, mission, principal):
        if principal != "adapter:" + self.robots[mission["robot_id"]]["adapter_id"]:
            raise Problem(403, "only the adapter of the assigned robot may do this")

    def _edge_context(self, mission):
        return {"now": self.now(), "clock_trusted": True, "robot_id": mission["robot_id"],
                "site": mission["site"], "supported_versions": ["0.2"],
                "trust_anchor": w.trust_anchor(), "operator_profile": self.profile,
                "revocation_list": self.revocations(),
                "installed_skills": list(self.skills.values())}

    def _mandate_codes(self, mission, mandate):
        """Verify exactly as the edge will. Liveness is the edge's business, not ours."""
        codes = pam.edge_verify({"mission": mission, "policy_decision": self.decisions[mission["id"]],
                                 "mandate": mandate}, self._edge_context(mission))
        return [c for c in codes if c != "supervision_lost"]

    def _approve_if_ready(self, mission, actor):
        if mission["state"] != "proposed":
            return
        pd = self.decisions[mission["id"]]
        if pd["decision"] == "allow":
            return self._move(mission, "approved", actor, "policy decision allow")
        for mandate in self.mandates.values():
            if not self._mandate_codes(mission, mandate):
                mission["mandate_id"] = mandate["id"]
                return self._move(mission, "approved", actor, f"mandate {mandate['id']} verified")

    # ---- fleet
    def list_robots(self, q):
        skill = q.get("skill_id")
        return {"items": [r for r in self.robots.values()
                          if all(q.get(k) in (None, r[k]) for k in ("site", "zone", "state"))
                          and (skill is None or skill in self.skills)], "next_cursor": None}

    def capability(self, rid):
        if rid not in self.robots:
            raise Problem(404, "no such robot")
        return {"id": f"cap-{rid}", "pam_version": pam.PAM_VERSION, "robot_id": rid,
                "skills": [{"skill_id": s["id"], "version": s["version"],
                            "skill_digest": pam.sha256_digest(pam.jcs(s))} for s in self.skills.values()]}

    # ---- missions
    def propose(self, principal, req):
        with self.lock:
            if not isinstance(req, dict) or "request_signature" not in req or "id" not in req:
                raise Problem(422, "a signed mission request is required", ["malformed"])
            if principal != req.get("requested_by"):
                raise Problem(403, "the caller is not the requester named in the request")
            existing = self.missions.get(req["id"])
            if existing:
                if pam.digest("mission-request", existing) == pam.digest("mission-request", req):
                    return 200, existing
                raise Problem(409, "another request already uses this mission id", ["replayed"])
            try:
                codes = self._trust().check("mission-request", req, req["request_signature"],
                                            "mission_request_signing", pam.ts(self.now()))
            except Exception:
                codes = ["malformed"]
            if codes:
                raise Problem(422, "the request signature does not verify", codes)
            skill = self.skills.get(req["skill_id"])
            if not skill or skill["version"] != req["skill_version"]:
                raise Problem(422, "unknown skill release", ["skill_release_mismatch"])
            idle = [r for r in self.robots.values()
                    if r["site"] == req["site"] and r["zone"] == req["zone"] and r["state"] == "idle"]
            if not idle:
                raise Problem(409, "no qualified robot is available", ["no_qualified_robot"])
            robot = max(idle, key=lambda r: r["battery_percent"])
            mission = {**pam.signed_view("mission-request", req), "robot_id": robot["id"],
                       "state": "proposed", "policy_decision_id": None, "mandate_id": None,
                       "closed_at": None, "evidence_refs": [], "request_signature": req["request_signature"],
                       "state_history": [{"state": "proposed", "at": self.now(), "actor": principal}]}
            self._valid("mission", mission)
            self.missions[mission["id"]] = mission
            self._log("mission.proposed", principal, "mission", mission["id"],
                      pam.digest("mission-request", mission))
            tier = pam.tier_floor(skill)      # the deterministic policy: the floor, nothing more
            pd = {"id": "pd-" + mission["id"], "pam_version": pam.PAM_VERSION, "mission_id": mission["id"],
                  "mission_digest": pam.digest("mission-request", mission), "robot_id": robot["id"],
                  "skill_digest": pam.sha256_digest(pam.jcs(skill)), "risk_class": skill["risk_class"],
                  "mandate_tier_required": tier, "rules_matched": ["tier floor"],
                  "decision": {"none": "allow", "prohibited": "deny"}.get(tier, "allow_with_mandate"),
                  "reasons": [f"floor for a {skill['implementation_type']} skill of risk class {skill['risk_class']}"],
                  "policy": {"id": "reference-floor-policy", "version": "1",
                             "digest": pam.sha256_digest(b"reference floor policy 1")},
                  "evaluated_at": self.now(), "evaluator": "service:policy-engine"}
            pd["signature"] = w.sign("policy-decision", pd, "policy-engine-1", pd["evaluated_at"])
            self.decisions[mission["id"]] = pd
            mission["policy_decision_id"] = pd["id"]
            self._log("policy.decided", "service:policy-engine", "policy-decision", pd["id"],
                      pam.digest("policy-decision", pd), {"decision": pd["decision"], "tier": tier})
            if pd["decision"] == "deny":
                self._move(mission, "rejected", "service:policy-engine", "policy decision deny", ["policy_denied"])
            else:
                self._approve_if_ready(mission, "service:policy-engine")
            return 201, mission

    def cancel(self, principal, mid):
        with self.lock:
            mission = self._mission(mid)
            if principal != mission["requested_by"] and not principal.startswith("human:"):
                raise Problem(403, "only the requester or a human may cancel")
            self._move(mission, "cancelled", principal, "withdrawn")
            return mission

    def bundle(self, principal, mid):
        with self.lock:
            mission = self._mission(mid)
            self._adapter_of(mission, principal)
            if mission["state"] != "approved":
                raise Problem(409, "the mission is not approved", ["invalid_transition"])
            return {"mission": mission, "policy_decision": self.decisions[mid],
                    "mandate": self.mandates.get(mission["mandate_id"])}

    def transition(self, principal, mid, body):
        with self.lock:
            mission, to = self._mission(mid), body.get("to")
            resume = mission["state"] == "blocked" and to == "running"
            if resume:
                if not principal.startswith("human:"):
                    raise Problem(403, "only a human may resume a blocked mission")
            else:
                self._adapter_of(mission, principal)
            if to == "completed":
                mandate = self.mandates.get(mission["mandate_id"])
                missing = pam.closure_errors(mandate, self.evidence.get(mid, [])) if mandate else []
                if missing:
                    raise Problem(409, "; ".join(missing), ["evidence_incomplete"])
            self._move(mission, to, principal, body.get("reason", ""), body.get("codes", ()))
            if to == "dispatched" and mission["mandate_id"]:
                mandate = self.mandates[mission["mandate_id"]]
                if mandate["binding"] == "mission":
                    mandate["status"] = "consumed"
            return mission

    def add_evidence(self, principal, mid, ev):
        with self.lock:
            mission = self._mission(mid)
            self._adapter_of(mission, principal)
            self._valid("evidence", ev)
            errors = pam.evidence_errors(ev, self.profile, self.revocations(), self.now())
            if ev["mission_id"] != mid or ev["signature"]["identity"] != principal:
                errors.append("scope_mismatch")
            if errors:
                raise Problem(422, "the evidence does not verify", errors)
            self.evidence.setdefault(mid, []).append(ev)
            mission["evidence_refs"].append(ev["id"])
            self._log("evidence.recorded", principal, "evidence", ev["id"], pam.digest("evidence", ev))

    # ---- mandates
    def _human(self, principal, what):
        if not principal.startswith("human:"):
            raise Problem(403, f"only a human may {what}")

    def _store_mandate(self, principal, mandate):
        mission = self.missions.get(mandate.get("mission_id")) if mandate["binding"] == "mission" else None
        if mandate["binding"] == "mission":
            if mission is None:
                raise Problem(422, "the mandate names no known mission", ["binding_mismatch"])
            # A T3 mandate arrives with one signature and is completed by a co-signer.
            # Everything except the missing signer must already hold.
            codes = [c for c in self._mandate_codes(mission, mandate)
                     if c not in ("signer_count", "mandate_invalid")]
            if [e for e in semantic_errors(mandate) if "distinct signer" not in e]:
                codes.append("mandate_invalid")
            if codes:
                raise Problem(422, "the mandate does not verify", codes)
        self.mandates[mandate["id"]] = mandate
        self._log("mandate.signed", principal, "mandate", mandate["id"], pam.digest("mandate", mandate))
        for m in ([mission] if mission else list(self.missions.values())):
            self._approve_if_ready(m, principal)
        return mandate

    def submit_mandate(self, principal, mandate):
        with self.lock:
            self._human(principal, "submit a mandate")
            self._valid("mandate", {**mandate, "signers": mandate.get("signers", []) * 2}
                        if mandate.get("tier") == "T3" and len(mandate.get("signers", [])) == 1 else mandate)
            if mandate["id"] in self.mandates:
                raise Problem(409, "a mandate with this id exists", ["replayed"])
            if principal not in [s["identity"] for s in mandate["signers"]]:
                raise Problem(403, "the caller did not sign this mandate")
            return self._store_mandate(principal, dict(mandate, status="active"))

    def cosign(self, principal, mandate_id, entry):
        with self.lock:
            self._human(principal, "sign a mandate")
            if mandate_id not in self.mandates:
                raise Problem(404, "no such mandate")
            if entry.get("identity") != principal:
                raise Problem(403, "a signature entry is submitted by its own signer")
            candidate = dict(self.mandates[mandate_id])
            candidate["signers"] = candidate["signers"] + [entry]
            del self.mandates[mandate_id]
            try:
                return self._store_mandate(principal, candidate)
            except Problem:
                candidate["signers"] = candidate["signers"][:-1]
                self.mandates[mandate_id] = candidate
                raise

    def revoke(self, principal, mandate_id, body):
        with self.lock:
            self._human(principal, "revoke a mandate")
            if mandate_id not in self.mandates:
                raise Problem(404, "no such mandate")
            self.revoked.append({"mandate_id": mandate_id, "revoked_at": self.now(),
                                 "revoked_by": principal, "reason": str(body.get("reason", ""))})
            self.mandates[mandate_id]["status"] = "revoked"
            self._issue_revocations()
            self._log("mandate.revoked", principal, "mandate", mandate_id, None,
                      {"revocation_sequence": self.rl_sequence})
            return self.rl

    def heartbeat(self, principal, mid, hb):
        with self.lock:
            mission = self._mission(mid)
            self._valid("supervision-heartbeat", hb)
            mandate = self.mandates.get(mission["mandate_id"])
            if mandate is None or mandate["tier"] != "T3":
                raise Problem(409, "this mission has no T3 mandate")
            if principal != mandate["supervision"]["supervisor"]:
                raise Problem(403, "only the named supervisor sends heartbeats")
            if not pam.heartbeat_valid(hb, mandate, self._trust(), pam.ts(self.now())):
                raise Problem(422, "the heartbeat does not verify", ["supervision_lost"])
            self.heartbeats[mid] = hb

def routes(op):
    """(method, path pattern, public, handler(principal, path args, query, body))."""
    def get(store, what):
        def handler(p, a, q, b):
            if a[0] not in store:
                raise Problem(404, f"no such {what}")
            return 200, store[a[0]]
        return handler
    def skill(p, a, q, b):
        s = op.skills.get(a[0])
        if not s or s["version"] != a[1]:
            raise Problem(404, "no such skill release")
        return 200, s
    def missions(p, a, q, b):
        keys = ("state", "robot_id", "requested_by")
        return 200, {"items": [m for m in op.missions.values()
                               if all(q.get(k) in (None, m[k]) for k in keys)], "next_cursor": None}
    def audit(p, a, q, b):
        after = int(q.get("after_seq", -1))
        return 200, op.audit[after + 1: after + 1 + int(q.get("limit", 50))]
    def latest_heartbeat(p, a, q, b):
        op._adapter_of(op._mission(a[0]), p)
        if a[0] not in op.heartbeats:
            raise Problem(404, "no heartbeat received")
        return 200, op.heartbeats[a[0]]
    M = r"([^/]+)"
    return [
        ("GET", r"/\.well-known/pam/operator-profile\.json", True, lambda p, a, q, b: (200, op.profile)),
        ("GET", r"/revocations", True, lambda p, a, q, b: (200, op.revocations())),
        ("GET", r"/robots", False, lambda p, a, q, b: (200, op.list_robots(q))),
        ("GET", rf"/robots/{M}", False, get(op.robots, "robot")),
        ("GET", rf"/robots/{M}/capabilities", False, lambda p, a, q, b: (200, op.capability(a[0]))),
        ("GET", r"/skills", False, lambda p, a, q, b: (200, {"items": list(op.skills.values()), "next_cursor": None})),
        ("GET", rf"/skills/{M}/versions/{M}", False, skill),
        ("POST", r"/missions", False, lambda p, a, q, b: op.propose(p, b)),
        ("GET", r"/missions", False, missions),
        ("GET", rf"/missions/{M}", False, lambda p, a, q, b: (200, op._mission(a[0]))),
        ("POST", rf"/missions/{M}/cancel", False, lambda p, a, q, b: (200, op.cancel(p, a[0]))),
        ("GET", rf"/missions/{M}/policy-decision", False,
         lambda p, a, q, b: (200, op.decisions[op._mission(a[0])["id"]])),
        ("GET", rf"/missions/{M}/bundle", False, lambda p, a, q, b: (200, op.bundle(p, a[0]))),
        ("POST", rf"/missions/{M}/transitions", False, lambda p, a, q, b: (200, op.transition(p, a[0], b))),
        ("POST", rf"/missions/{M}/evidence", False, lambda p, a, q, b: (201, op.add_evidence(p, a[0], b))),
        ("GET", rf"/missions/{M}/evidence", False, lambda p, a, q, b: (200, op.evidence.get(op._mission(a[0])["id"], []))),
        ("POST", rf"/missions/{M}/heartbeats", False, lambda p, a, q, b: (201, op.heartbeat(p, a[0], b))),
        ("GET", rf"/missions/{M}/heartbeats/latest", False, latest_heartbeat),
        ("POST", r"/mandates", False, lambda p, a, q, b: (201, op.submit_mandate(p, b))),
        ("GET", rf"/mandates/{M}", False, get(op.mandates, "mandate")),
        ("POST", rf"/mandates/{M}/signers", False, lambda p, a, q, b: (200, op.cosign(p, a[0], b))),
        ("POST", rf"/mandates/{M}/revoke", False, lambda p, a, q, b: (200, op.revoke(p, a[0], b))),
        ("GET", r"/audit/events", False, audit),
    ]

def make_handler(op, prefix="/pam/v0.2"):
    table = [(m, re.compile(pat + r"/?$"), public, fn) for m, pat, public, fn in routes(op)]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, problem=False):
            data = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/problem+json" if problem else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _handle(self, method):
            url = urlparse(self.path)
            path = url.path[len(prefix):] if url.path.startswith(prefix) else url.path
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                for m, pattern, public, fn in table:
                    match = pattern.fullmatch(path)
                    if m == method and match:
                        principal = op.tokens.get((self.headers.get("Authorization") or "")[7:])
                        if not public and principal is None:
                            raise Problem(401, "a bearer token bound to a PAM identity is required")
                        status, out = fn(principal, match.groups(), query, body)
                        return self._send(status, out)
                raise Problem(404, "no such resource")
            except Problem as e:
                doc = {"type": "about:blank", "title": e.title, "status": e.status}
                if e.codes:
                    doc.update(code=e.codes[0], codes=e.codes)
                self._send(e.status, doc, problem=True)
            except (ValueError, KeyError, TypeError) as e:
                self._send(422, {"type": "about:blank", "title": f"malformed request: {e}", "status": 422,
                                 "code": "malformed", "codes": ["malformed"]}, problem=True)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")
    return Handler

def serve(op, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(op))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Operator()))
    print(f"PAM reference server on http://127.0.0.1:{args.port}/pam/v0.2 (demo keys, demo tokens)")
    srv.serve_forever()
