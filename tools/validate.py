#!/usr/bin/env python3
"""Validate every PAM example: shape, sense and cryptography.

1. Every example against its JSON Schema (Draft 2020-12).
2. Semantic rules a schema cannot express (tools/mandate_checks.py).
3. Every signature, digest and cross-reference in the worked example,
   by running the edge verification algorithm on it.
4. Repository rules: published schemas match the source, no em dashes.

Exit code 0 means everything holds.
"""
import json, re, sys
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
    "robot-alpha.json": "robot",
    "robot-bravo.json": "robot",
    "capability-alpha.json": "capability",
    "capability-bravo.json": "capability",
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
                  for n in ("capability-alpha.json", "capability-bravo.json") for c in load(n)["skills"])
    report(caps_ok, "capabilities reference the exact Skill documents by digest")

    src = {p.name: p.read_bytes() for p in (ROOT / "schemas").glob("*.json")}
    pub = {p.name: p.read_bytes() for p in (ROOT / "site" / "schemas" / "v0.2").glob("*.json")}
    report(src == pub, "site/schemas/v0.2 is identical to schemas/")

    refs = set(re.findall(r"https://pam\.arananet\.net/schemas/v0\.2/([a-z-]+\.schema\.json)",
                          (ROOT / "bindings" / "rest" / "openapi.yaml").read_text()))
    missing = sorted(refs - set(src))
    report(refs and not missing, "bindings/rest/openapi.yaml references only schemas that exist", missing)

    # One version number everywhere (SPEC.md section 16).
    version = pam.PAM_VERSION
    minor = "v" + ".".join(version.split(".")[:2])
    def found(path, pattern):
        m = re.search(pattern, (ROOT / path).read_text(), flags=re.M)
        return m.group(1) if m else None
    places = {
        "SPEC.md status line": found("SPEC.md", r"^Status: Draft proposal, version ([0-9.]+),"),
        "CHANGELOG.md latest entry": found("CHANGELOG.md", r"^## ([0-9.]+),"),
        "pyproject.toml": found("pyproject.toml", r'^version = "([0-9.]+)"'),
        "conformance/node/package.json": json.loads((ROOT / "conformance/node/package.json").read_text())["version"],
        "bindings/rest/openapi.yaml": found("bindings/rest/openapi.yaml", r"^  version: ([0-9.]+)$"),
    }
    import physical_action_mandate
    places["physical_action_mandate.__version__"] = physical_action_mandate.__version__
    wrong = [f"{k}: {v}" for k, v in places.items() if v != version]
    report(not wrong, f"one version everywhere: {version}", wrong)
    examples = [load(n) for n in MAP]
    stray = sorted({d["pam_version"] for doc in examples for d in (doc if isinstance(doc, list) else [doc])
                    if "pam_version" in d} - {version})
    report(not stray, f"every example carries pam_version {version}", stray)
    ids = {json.loads(p.read_text())["$id"].split("/schemas/")[1].split("/")[0] for p in (ROOT / "schemas").glob("*.json")}
    title_minor = found("SPEC.md", r"^# .*Specification (v[0-9.]+)")
    report(ids == {minor} and title_minor == minor and (ROOT / "site" / "schemas" / minor).is_dir(),
           f"schema URIs, the specification title and the published directory all say {minor}",
           () if ids == {minor} and title_minor == minor else
           [f"schema $id: {sorted(ids)}", f"SPEC.md title: {title_minor}"])

    # The requirement index (openspec/specs) and the proofs must not drift apart.
    vector_ids = {c["id"] for f in (ROOT / "conformance" / "vectors").glob("*.json")
                  for c in json.loads(f.read_text())["cases"]}
    index = "\n".join(p.read_text() for p in sorted((ROOT / "openspec" / "specs").glob("*/spec.md")))
    cited = set(re.findall(r"\b(?:EV|ENV|AUD|JCS)-[0-9]{3}\b", index))
    report(vector_ids <= cited, "every conformance vector is cited by a requirement in openspec/specs",
           sorted(vector_ids - cited))
    report(cited <= vector_ids, "every vector cited in openspec/specs exists", sorted(cited - vector_ids))
    blocks = re.split(r"^### Requirement: ", index, flags=re.M)[1:]
    unanchored = [b.splitlines()[0] for b in blocks if "SPEC.md section" not in b]
    unproven = [b.splitlines()[0] for b in blocks
                if not re.search(r"\b(?:EV|ENV|AUD|JCS)-[0-9]{3}\b|Verified by `", b)]
    report(blocks and not unanchored and not unproven,
           f"all {len(blocks)} requirements name their SPEC.md section and a vector or test that proves them",
           unanchored + unproven)
    tests = set(re.findall(r"`([a-z_/]+\.py)`", index))
    report(all((ROOT / t).is_file() for t in tests), "every test named in openspec/specs exists",
           sorted(t for t in tests if not (ROOT / t).is_file()))

    # The full name leads; PAM is only the abbreviation (see AGENTS.md).
    full_name = "Physical Action Mandate Protocol"
    titles = {
        "README.md": (ROOT / "README.md").read_text().splitlines()[0],
        "SPEC.md": (ROOT / "SPEC.md").read_text().splitlines()[0],
        "site/index.html <title>": found("site/index.html", r"<title>(.*?)</title>"),
        "site/changelog.html <title>": found("site/changelog.html", r"<title>(.*?)</title>"),
        "bindings/rest/openapi.yaml title": found("bindings/rest/openapi.yaml", r"^  title: (.*)$"),
    }
    bad_titles = [f"{k}: {v}" for k, v in titles.items() if not v or full_name not in v]
    package_names = {
        "pyproject.toml": found("pyproject.toml", r'^name = "([^"]+)"'),
        "conformance/node/package.json": json.loads((ROOT / "conformance/node/package.json").read_text())["name"],
    }
    bad_names = [f"{k}: {v}" for k, v in package_names.items() if v != "physical-action-mandate"]
    report(not bad_titles and not bad_names,
           "titles lead with the full protocol name and both packages are named physical-action-mandate",
           bad_titles + bad_names)

    # Vendor and product names stay where they are needed (see AGENTS.md).
    names = re.compile(r"Boston Dynamics|Unitree|bosdyn|\b(?:Spot|Orbit|Go2)\b")
    paths = re.compile(r"adapters/(?:orbit|unitree)/?[A-Za-z_./]*|unitree_sdk[A-Za-z_0-9]*|UNITREE_SDK")
    def outside_landscape(text, start, end):
        a, b = text.find(start), text.find(end)
        return text[:a] + text[b:] if 0 <= a < b else text
    leaks = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT).as_posix()
        if (not p.is_file() or p.suffix not in (".md", ".json", ".py", ".mjs", ".yaml", ".yml", ".html", ".toml")
                or any(part in (".git", "node_modules", "__pycache__", "build", "dist") for part in p.parts)
                or rel.startswith("adapters/")
                or rel in ("README.md", "CHANGELOG.md", "site/changelog.html", ".github/workflows/ci.yml",
                           "tools/validate.py")):
            continue
        text = p.read_text(encoding="utf-8")
        if rel == "SPEC.md":
            text = outside_landscape(text, "## 2. Landscape basis", "## 3. Conventions")
        if rel == "site/index.html":
            text = outside_landscape(text, "<h2>2. Landscape basis", "<h2>3. Conventions")
        found_names = sorted(set(names.findall(paths.sub("", text))))
        if found_names:
            leaks.append(f"{rel}: {', '.join(found_names)}")
    report(not leaks, "vendor and product names appear only in adapters/, the README, SPEC.md section 2 and the CHANGELOG", leaks)

    dash = chr(0x2014)
    hits = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
            and "node_modules" not in p.parts
            and p.suffix in (".md", ".json", ".py", ".mjs", ".yaml", ".yml", ".html", ".toml")
            and dash in p.read_text(encoding="utf-8")]
    report(not hits, "no em dashes in repository documents", hits)

    print("\n" + ("all checks passed" if not failures else f"{failures} check(s) failed"))
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
