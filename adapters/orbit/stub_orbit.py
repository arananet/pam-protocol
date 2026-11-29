"""A local stand-in for the Orbit web API, for tests only.

It answers exactly the requests that bosdyn-orbit 5.2.0 sends for the
calls the adapter uses, over TLS, and checks what the real service is
known to require from that client: the x-csrf-token header, the bearer
token, and the dispatch payload shape. Response bodies contain only the
fields the vendor client itself reads. It is not Orbit and proves
nothing about a real instance.
"""
import datetime, ipaddress, json, ssl, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

CSRF, TOKEN = "stub-csrf-token", "stub-api-token"

def self_signed(directory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                        x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = Path(directory) / "cert.pem", Path(directory) / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return str(cert_path), str(key_path)

class StubOrbit:
    def __init__(self, walks, captures, outcome="SUCCESS", polls_until_done=2):
        self.walks, self.capture_bytes = walks, captures       # {uuid: walk}, {channelName: bytes}
        self.outcome, self.polls_until_done = outcome, polls_until_done
        self.dispatches, self.runs, self.polls, self.requests = [], [], 0, []
        self.dir = tempfile.mkdtemp(prefix="stub-orbit-")
        self.cafile, keyfile = self_signed(self.dir)
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, status, body, cookie=None):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                if cookie:
                    self.send_header("Set-Cookie", cookie)
                self.end_headers()
                self.wfile.write(data)

            def _authorized(self):
                return (self.headers.get("x-csrf-token") == CSRF
                        and self.headers.get("Authorization") == "Bearer " + TOKEN)

            def do_GET(self):
                url = urlparse(self.path)
                stub.requests.append(("GET", url.path))
                if url.path == "/":
                    return self._json(200, {}, cookie=f"x-csrf-token={CSRF}; Path=/")
                if url.path.startswith("/data/"):
                    data = stub.capture_bytes[url.path.rsplit("/", 1)[1]]
                    self.send_response(200 if self._authorized() else 401)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    return self.wfile.write(data)
                if not self._authorized():
                    return self._json(401, {"error": "unauthorized"})
                if url.path == "/api/v0/api_token/authenticate":
                    return self._json(200, {})
                if url.path.startswith("/api/v0/site_walks/"):
                    uuid = url.path.strip("/").rsplit("/", 1)[1]
                    return self._json(200, stub.walks[uuid]) if uuid in stub.walks else self._json(404, {})
                if url.path == "/api/v0/runs/":
                    if stub.runs and stub.runs[-1]["missionStatus"] == "RUNNING":
                        stub.polls += 1
                        if stub.polls >= stub.polls_until_done:
                            stub.runs[-1]["missionStatus"] = stub.outcome
                            stub.runs[-1]["endTime"] = _now()
                    return self._json(200, {"resources": list(reversed(stub.runs))[:1]})
                if url.path == "/api/v0/run_captures/":
                    done = stub.runs and stub.runs[-1]["missionStatus"] == "SUCCESS"
                    return self._json(200, {"resources": [
                        {"channelName": ch, "dataUrl": f"/data/{ch}", "createdAt": _now()}
                        for ch in stub.capture_bytes] if done else []})
                self._json(404, {})

            def do_POST(self):
                url = urlparse(self.path)
                stub.requests.append(("POST", url.path))
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self._authorized():
                    return self._json(401, {"error": "unauthorized"})
                prefix = "/api/v0/calendar/mission/dispatch/"
                if url.path.startswith(prefix):
                    nickname = url.path[len(prefix):]
                    task = body.get("task", {})
                    ok = (body.get("agent", {}).get("nickname") == nickname
                          and "walk" in task.get("dispatchTarget", {})
                          and "currentDriverId" in parse_qs(url.query)
                          and "timeMs" in body.get("schedule", {}))
                    if not ok:
                        return self._json(400, {"error": "payload is not what the vendor client sends"})
                    stub.dispatches.append({"nickname": nickname, "walk": task["dispatchTarget"]["walk"],
                                            "driver": parse_qs(url.query)["currentDriverId"][0]})
                    stub.polls = 0
                    stub.runs.append({"uuid": f"run-{len(stub.runs) + 1}", "missionStatus": "RUNNING"})
                    return self._json(200, {})
                self._json(404, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cafile, keyfile)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.hostname = f"localhost:{self.server.server_address[1]}"

    def stop(self):
        self.server.shutdown()

def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
