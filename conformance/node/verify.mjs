#!/usr/bin/env node
// PAM v0.2 edge verifier, second implementation. Node.js standard library only.
//
// Written against SPEC.md sections 8, 9 and 12, not ported from tools/pam.py.
// It shares no code with the Python reference: canonical form, base64url, JWS
// handling and Ed25519 (node:crypto) are all separate. Both implementations
// must agree on every vector in conformance/vectors/.
import { createHash, createPublicKey, verify as edVerify } from "node:crypto";
import { readFileSync, realpathSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const RANK = { none: 0, T1: 1, T2: 2, T3: 3 };
const MIN_SIGNERS = { T1: 1, T2: 1, T3: 2 };
const T3_MAX_VALIDITY_MS = 3600 * 1000;
const T3_MAX_HEARTBEAT_AGE_S = 60;
const ZERO = "sha256:" + "0".repeat(64);
const UNSIGNED = {
  "mandate": ["signers", "status"], "policy-decision": ["signature"], "evidence": ["signature"],
  "operator-profile": ["signature", "previous_anchor_signature"], "revocation-list": ["signature"], "audit-event": ["signature"],
  "supervision-heartbeat": ["signature"],
};
const REQUEST_VIEW = ["pam_version", "id", "skill_id", "skill_version", "site", "zone",
  "target_asset", "inputs", "requested_by", "created_at"];

// ---- RFC 8785. JSON.stringify already serializes numbers and strings as required.
export function canonical(v) {
  if (v === null || typeof v !== "object") {
    if (typeof v === "number" && !Number.isFinite(v)) throw new Error("not JSON");
    return JSON.stringify(v);
  }
  if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
  return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canonical(v[k])).join(",") + "}";
}
const sha256 = (text) => "sha256:" + createHash("sha256").update(text, "utf8").digest("hex");

function view(kind, doc) {
  const out = {};
  if (kind === "mission-request") {
    for (const k of REQUEST_VIEW) if (k in doc) out[k] = doc[k];
  } else {
    for (const k of Object.keys(doc)) if (!UNSIGNED[kind].includes(k)) out[k] = doc[k];
  }
  return out;
}
const digestOf = (kind, doc) => sha256(canonical(view(kind, doc)));

function time(text) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/.test(text)) throw new Error("bad timestamp");
  return Date.parse(text);
}

// ---- One detached JWS, EdDSA, bound to the identity the key is registered for.
function signatureValid(kind, doc, entry, jwk, identity) {
  try {
    const parts = entry.signature.split(".");
    if (parts.length !== 3 || parts[1] !== "") return false;
    if (jwk.kty !== "OKP" || jwk.crv !== "Ed25519") return false;
    const header = JSON.parse(Buffer.from(parts[0], "base64url").toString("utf8"));
    if (header.alg !== "EdDSA" || header.typ !== `pam-${kind}+jws`) return false;
    if (header.kid !== entry.kid || header.identity !== entry.identity) return false;
    if (header.signed_at !== entry.signed_at || entry.identity !== identity) return false;
    const payload = Buffer.from(canonical(view(kind, doc)), "utf8").toString("base64url");
    const key = createPublicKey({ key: { kty: "OKP", crv: "Ed25519", x: jwk.x }, format: "jwk" });
    return edVerify(null, Buffer.from(parts[0] + "." + payload, "ascii"), key,
      Buffer.from(parts[2], "base64url"));
  } catch {
    return false;
  }
}

function checkEntry(trust, kind, doc, entry, purpose, now, tier, site) {
  const key = trust.keys.get(entry.kid);
  if (!key) return ["key_unknown"];
  if (trust.revokedKeys.has(entry.kid)) return ["key_revoked"];
  const signedAt = time(entry.signed_at);
  const authorized = (key.purposes ?? []).includes(purpose)
    && (key.status ?? "active") === "active"
    && key.alg === "EdDSA"
    && time(key.not_before) <= signedAt && signedAt < time(key.not_after)
    && (site === undefined || key.sites === undefined || key.sites.includes(site))
    && (tier === undefined || (RANK[key.max_tier] ?? 0) >= RANK[tier]);
  if (!authorized) return ["key_not_authorized"];
  if (!signatureValid(kind, doc, entry, key.public_key_jwk, key.identity)) return ["signature_invalid"];
  if (signedAt > now) return ["not_yet_valid"];
  return [];
}

function tierFloor(skill) {
  const deterministic = skill.implementation_type === "deterministic";
  switch (skill.risk_class) {
    case "prohibited": return "prohibited";
    case "read_only": return "none";
    case "low": return deterministic ? "T1" : "T2";
    case "medium": return "T2";
    default: return "T3";
  }
}

function mandateSemanticsOk(m) {
  const start = time(m.limits.window.starts_at), end = time(m.limits.window.ends_at);
  const issued = time(m.issued_at), expires = time(m.expires_at);
  if (end <= start || expires < end || expires <= start || expires <= issued) return false;
  if (m.tier === "T3" && expires - issued > T3_MAX_VALIDITY_MS) return false;
  const identities = new Set(m.signers.map((s) => s.identity));
  if (identities.size < MIN_SIGNERS[m.tier] || identities.has(m.authorized_agent)) return false;
  if (m.binding === "standing" && m.tier !== "T1") return false;
  if (m.tier === "T3") {
    const supervisor = m.supervision?.supervisor;
    if (!supervisor || supervisor === m.authorized_agent) return false;
    const age = m.supervision.heartbeat_max_age_s;
    if (!Number.isInteger(age) || age < 1 || age > T3_MAX_HEARTBEAT_AGE_S) return false;
  }
  return m.limits.max_speed_mps > 0;
}

// ---- Sections 8.4 and 8.6: signed by the pinned anchor, or a rotation that anchor endorsed.
export function profileSignedBy(profile, anchor, highestSequence = 0) {
  const sig = profile.signature;
  if (sig.kid === anchor.kid) {
    return profile.sequence >= highestSequence
      && signatureValid("operator-profile", profile, sig, anchor.public_key_jwk, sig.identity);
  }
  const prev = profile.previous_anchor_signature;
  const next = profile.signing_keys.find((k) => k.kid === sig.kid);
  if (!prev || !next || prev.kid !== anchor.kid) return false;
  if (prev.identity !== sig.identity || next.identity !== sig.identity) return false;
  if (!(next.purposes ?? []).includes("profile_signing") || next.alg !== "EdDSA") return false;
  if ((next.status ?? "active") !== "active") return false;
  const signedAt = time(sig.signed_at);
  if (!(time(next.not_before) <= signedAt && signedAt < time(next.not_after))) return false;
  if (!(profile.sequence > highestSequence)) return false;
  return signatureValid("operator-profile", profile, prev, anchor.public_key_jwk, prev.identity)
    && signatureValid("operator-profile", profile, sig, next.public_key_jwk, next.identity);
}

export function edgeVerify(bundle, ctx) {
  try {
    return [...new Set(run(bundle, ctx))].sort();
  } catch {
    return ["malformed"];
  }
}

function run({ mission, policy_decision: pd, mandate }, ctx) {
  const now = time(ctx.now);
  if (ctx.clock_trusted !== true) return ["clock_untrusted"];

  // 1. Trust material.
  const profile = ctx.operator_profile, anchor = ctx.trust_anchor;
  const profileOk = profileSignedBy(profile, anchor, ctx.min_profile_sequence ?? 0)
    && time(profile.issued_at) <= now
    && (profile.expires_at === undefined || now < time(profile.expires_at));
  if (!profileOk) return ["profile_untrusted"];
  const trust = { keys: new Map(profile.signing_keys.map((k) => [k.kid, k])), revokedKeys: new Set() };

  const rl = ctx.revocation_list;
  if (!rl || rl.operator_id !== profile.operator_id
      || checkEntry(trust, "revocation-list", rl, rl.signature, "revocation_signing", now).length
      || rl.sequence < (ctx.min_revocation_sequence ?? 0)
      || time(rl.next_update) - time(rl.issued_at) > profile.revocation.max_age_s * 1000
      || !(time(rl.issued_at) <= now && now < time(rl.next_update))) {
    return ["revocation_unavailable"];
  }
  trust.revokedKeys = new Set(rl.revoked_keys.map((r) => r.kid));
  const revokedMandates = new Set(rl.revoked_mandates.map((r) => r.mandate_id));

  // 2. Versions.
  for (const doc of [mission, pd, mandate]) {
    if (doc == null) continue;
    const mm = String(doc.pam_version ?? "").split(".").slice(0, 2).join(".");
    if (!ctx.supported_versions.includes(mm)) return ["unsupported_version"];
  }

  const codes = [];
  // 3. Request.
  codes.push(...checkEntry(trust, "mission-request", mission, mission.request_signature,
    "mission_request_signing", now));
  if (mission.request_signature.identity !== mission.requested_by) codes.push("signature_invalid");
  if (mission.robot_id !== ctx.robot_id || mission.site !== ctx.site) codes.push("scope_mismatch");
  if ((ctx.dispatched_missions ?? []).includes(mission.id)) codes.push("replayed");

  // 4. Policy decision.
  codes.push(...checkEntry(trust, "policy-decision", pd, pd.signature, "policy_decision_signing", now));
  if (pd.signature.identity !== pd.evaluator) codes.push("signature_invalid");
  if (pd.evaluator === mission.requested_by) codes.push("self_approval");
  if (pd.mission_id !== mission.id || pd.mission_digest !== digestOf("mission-request", mission)) {
    codes.push("binding_mismatch");
  }
  if (pd.robot_id !== mission.robot_id) codes.push("scope_mismatch");
  const required = pd.mandate_tier_required;
  if (pd.decision === "deny" || !(required in RANK)) return [...codes, "policy_denied"];
  if ((pd.decision === "allow") !== (required === "none")) codes.push("policy_denied");

  // 5. Skill release.
  const installed = ctx.installed_skills.find(
    (s) => s.id === mission.skill_id && s.version === mission.skill_version);
  if (!installed || sha256(canonical(installed)) !== pd.skill_digest) {
    codes.push("skill_release_mismatch");
  } else {
    const floor = tierFloor(installed);
    if (floor === "prohibited") codes.push("policy_denied");
    else if (RANK[required] < RANK[floor]) codes.push("tier_insufficient");
  }
  if (required === "none") return codes;
  if (mandate == null) return [...codes, "tier_insufficient"];

  // 6. Mandate.
  const tier = mandate.tier, binding = mandate.binding;
  if (!(tier in MIN_SIGNERS) || !["mission", "standing"].includes(binding)) return [...codes, "mandate_invalid"];
  if (!mandateSemanticsOk(mandate)) codes.push("mandate_invalid");
  if (RANK[tier] < RANK[required]) codes.push("tier_insufficient");
  if (binding === "mission" && (mandate.mission_id !== mission.id
      || mandate.mission_digest !== pd.mission_digest
      || mandate.policy_decision_id !== pd.id
      || mandate.policy_decision_digest !== digestOf("policy-decision", pd))) {
    codes.push("binding_mismatch");
  }
  if (mandate.issuer !== profile.operator_id || mandate.robot_id !== ctx.robot_id
      || mandate.skill_id !== mission.skill_id || mandate.skill_version !== mission.skill_version
      || mandate.site !== mission.site || mandate.zone !== mission.zone
      || mandate.authorized_agent !== mission.requested_by
      || ("target_asset" in mandate && mandate.target_asset !== mission.target_asset)) {
    codes.push("scope_mismatch");
  }
  if (mandate.skill_digest !== pd.skill_digest) codes.push("skill_release_mismatch");

  // 7. Signers.
  const humans = new Set();
  for (const entry of mandate.signers) {
    let entryCodes = checkEntry(trust, "mandate", mandate, entry, "mandate_signing", now, tier, mandate.site);
    if (!entryCodes.length && !entry.identity.startsWith("human:")) entryCodes = ["key_not_authorized"];
    codes.push(...entryCodes);
    if ([mission.requested_by, mandate.authorized_agent, pd.evaluator].includes(entry.identity)) {
      codes.push("self_approval");
    } else if (!entryCodes.length) {
      humans.add(entry.identity);
    }
  }
  if (humans.size < MIN_SIGNERS[tier]) codes.push("signer_count");

  // 8. Time.
  if (time(mandate.issued_at) > now || time(mandate.limits.window.starts_at) > now) codes.push("not_yet_valid");
  if (now >= time(mandate.expires_at) || now >= time(mandate.limits.window.ends_at)) codes.push("expired");

  if (tier === "T3" && !heartbeatValid(ctx.supervision_heartbeat, mandate, trust, now)) codes.push("supervision_lost");

  // 9. Revocation and single use.
  if (revokedMandates.has(mandate.id)) codes.push("revoked");
  if (binding === "mission" && (ctx.consumed_mandates ?? []).includes(mandate.id)) codes.push("replayed");
  return codes;
}

// ---- Section 10.3: a fresh, signed sign of life from the named supervisor.
function heartbeatValid(hb, mandate, trust, now) {
  try {
    const sup = mandate.supervision;
    if (!hb || hb.mandate_id !== mandate.id || hb.supervisor !== sup.supervisor) return false;
    if (hb.signature.identity !== sup.supervisor || hb.signature.signed_at !== hb.at) return false;
    if (checkEntry(trust, "supervision-heartbeat", hb, hb.signature, "supervision", now).length) return false;
    const age = now - time(hb.at);
    return age >= 0 && age <= sup.heartbeat_max_age_s * 1000;
  } catch {
    return false;
  }
}

// ---- Section 10.1: continuous enforcement. Any code means pause to a safe state.
export function envelopeViolations(mandate, sample, state = {}) {
  const out = [], limits = mandate.limits, now = time(sample.at), rl = state.revocation_list;
  if (mandate.tier === "T3") {
    const trust = {
      keys: new Map(state.operator_profile.signing_keys.map((k) => [k.kid, k])),
      revokedKeys: new Set((rl?.revoked_keys ?? []).map((r) => r.kid)),
    };
    if (!heartbeatValid(state.supervision_heartbeat, mandate, trust, now)) out.push("supervision_lost");
  }
  if ((sample.speed_mps ?? 0) > limits.max_speed_mps) out.push("speed_limit");
  if ("max_payload_kg" in limits && (sample.payload_kg ?? 0) > limits.max_payload_kg) out.push("payload_limit");
  const inside = (zone, parent) => zone === parent || zone.startsWith(parent + "/");
  if (sample.zone != null) {
    if ((limits.no_go_zones ?? []).some((z) => inside(sample.zone, z))) out.push("no_go_zone");
    else if (!inside(sample.zone, mandate.zone)) out.push("zone_left");
  }
  if (now >= time(mandate.expires_at) || now >= time(limits.window.ends_at)) out.push("expired");
  if (rl) {
    if (now >= time(rl.next_update)) out.push("revocation_unavailable");
    if (rl.revoked_mandates.some((r) => r.mandate_id === mandate.id)) out.push("revoked");
  }
  return out.sort();
}

export function auditBroken(log, profile, nowText) {
  const trust = { keys: new Map(profile.signing_keys.map((k) => [k.kid, k])), revokedKeys: new Set() };
  const broken = [];
  let prev = ZERO;
  log.forEach((event, i) => {
    let ok = false;
    try {
      ok = event.seq === i && event.prev === prev
        && checkEntry(trust, "audit-event", event, event.signature, "audit_signing", time(nowText)).length === 0;
    } catch { ok = false; }
    if (!ok) broken.push(i);
    prev = sha256(canonical(event));
  });
  return broken;
}

function main() {
  const given = process.argv.slice(2).find((a) => !a.startsWith("-"));
  const dir = given ?? join(dirname(fileURLToPath(import.meta.url)), "..", "vectors");
  const load = (name) => JSON.parse(readFileSync(join(dir, name), "utf8"));
  const verbose = process.argv.includes("-v");
  let passed = 0, total = 0;
  const check = (id, ok, detail) => {
    total += 1; passed += ok ? 1 : 0;
    if (verbose || !ok) console.log((ok ? "PASS " : "FAIL ") + id + "  " + detail);
  };

  for (const c of load("jcs.json").cases) {
    const out = canonical(c.input);
    check(c.id, out === c.canonical && sha256(out) === c.sha256, "canonical form");
  }
  const edge = load("edge-verification.json");
  for (const c of edge.cases) {
    const codes = edgeVerify(c, { ...edge.context, ...c.context });
    const ok = c.expect.allowed ? codes.length === 0 : codes.includes(c.expect.code);
    check(c.id, ok, `${c.title} -> ${codes.length ? JSON.stringify(codes) : "allowed"}`);
  }
  const audit = load("audit-chain.json");
  for (const c of audit.cases) {
    const broken = auditBroken(c.log, audit.operator_profile, audit.now);
    check(c.id, JSON.stringify(broken) === JSON.stringify(c.expect.broken), `${c.title} -> broken ${JSON.stringify(broken)}`);
  }
  const env = load("envelope.json");
  for (const c of env.cases) {
    const got = envelopeViolations(c.mandate, c.sample, { ...env.state, ...c.state });
    check(c.id, JSON.stringify(got) === JSON.stringify(c.expect.violations),
      `${c.title} -> ${got.length ? JSON.stringify(got) : "within envelope"}`);
  }
  console.log(`node implementation: ${passed}/${total} conformance vectors passed`);
  process.exit(passed === total ? 0 : 1);
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) main();
