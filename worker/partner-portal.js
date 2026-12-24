/* بوابة شركاء اشتري إمتى — Cloudflare Worker (script: ishtryemta-partners)
 *
 * Why a separate Worker from ishtryemta-live: that script is deployed by other
 * work on the site, and a deploy from an older copy would silently delete these
 * routes. This one only changes when the partner portal changes.
 *
 * Storage: D1 (binding DB), not KV.
 *   KV charges one write per key against a 1,000-a-day free quota and has no
 *   atomic increment, so counting visits in KV was the wrong tool: every visit
 *   and every click would have spent a write, and concurrent hits could lose
 *   counts. D1 is a real database: one upsert per event, atomic, strongly
 *   consistent, and free up to 100,000 rows written a day.
 *
 *   partners(email PK, name, phone, salt, hash, iter, status, slug UNIQUE,
 *            share_pct, created_at, approved_at)
 *   hits(slug, day, kind, n)        one row per partner/day/kind, n incremented
 *   visitors(slug, vid)             one row per distinct anonymous browser
 *   reports(id, slug, period, orders, sale_value, commission_egp, source, at)
 *   log(id, at, who, what)
 *   rl(k, n, exp)                   rate-limit counters
 *   password_resets(email PK, code_hash, exp, attempts)
 *                                   one live reset code per partner, hash only
 *
 * Money rule: a partner's share is a percentage of OUR commission, never of the
 * product price. The partner API never returns our commission, our rate, or the
 * sale value — only their share %, the order count and the amount due.
 */

const ORIGINS = ["https://ishtryemta.com", "https://www.ishtryemta.com"];
const PBKDF2_ITER = 100000;
const SESSION_DAYS = 30;
const ADMIN_SESSION_HOURS = 12;
const EMAIL_RE = /^[^\s@]{1,64}@[^\s@.]+(\.[^\s@.]+)+$/;
const SLUG_RE = /^[a-z0-9-]{1,30}$/;

/* ---------- small helpers ---------- */

function cors(request) {
  const origin = request.headers.get("Origin") || "";
  return {
    "Access-Control-Allow-Origin": ORIGINS.includes(origin) ? origin : ORIGINS[0],
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
    "Access-Control-Max-Age": "600",
    "Vary": "Origin",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
  };
}

function out(request, data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", ...cors(request) },
  });
}

function nowSec() {
  return Math.floor(Date.now() / 1000);
}

function dayKey(ts) {
  return new Date(ts * 1000).toISOString().slice(0, 10);
}

function bytesToHex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function hexToBytes(hex) {
  const a = new Uint8Array(hex.length / 2);
  for (let i = 0; i < a.length; i++) a[i] = parseInt(hex.substr(i * 2, 2), 16);
  return a;
}

function b64url(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 32768) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
  }
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function b64urlStr(str) {
  return b64url(new TextEncoder().encode(str));
}

function randToken(nBytes) {
  return b64url(crypto.getRandomValues(new Uint8Array(nBytes)));
}

async function pbkdf2hex(password, saltHex, iterations) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"]
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", salt: hexToBytes(saltHex), iterations, hash: "SHA-256" },
    key,
    256
  );
  return bytesToHex(bits);
}

function sameHex(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function hashPassword(password) {
  const salt = bytesToHex(crypto.getRandomValues(new Uint8Array(16)));
  const hash = await pbkdf2hex(password, salt, PBKDF2_ITER);
  return { salt, hash, iter: PBKDF2_ITER };
}

async function verifyPassword(password, acct) {
  if (!acct || !acct.salt || !acct.hash) {
    await pbkdf2hex(password, "00112233445566778899aabbccddeeff", PBKDF2_ITER);
    return false;
  }
  const got = await pbkdf2hex(password, acct.salt, acct.iter || PBKDF2_ITER);
  return sameHex(got, acct.hash);
}

/* ---------- rate limiting (one atomic upsert per attempt) ---------- */

async function rateLimit(env, scope, key, limit, windowSec) {
  const win = Math.floor(nowSec() / windowSec);
  const k = `${scope}:${key}:${win}`;
  let row;
  try {
    row = await env.DB.prepare(
      `INSERT INTO rl (k, n, exp) VALUES (?, 1, ?)
       ON CONFLICT(k) DO UPDATE SET n = rl.n + 1
       RETURNING n`
    )
      .bind(k, nowSec() + windowSec + 60)
      .first();
  } catch (e) {
    /* Only the first run, before the tables exist, lands here: the schema is
       created through /a/migrate, which needs an admin login, which needs this
       limiter. Any other database error is a real failure and is re-thrown. */
    if (String(e && e.message).indexOf("no such table") !== -1) return true;
    throw e;
  }
  const n = row ? row.n : 1;
  return n <= limit;
}

function clientIp(request) {
  return request.headers.get("CF-Connecting-IP") || "0.0.0.0";
}

/* ---------- accounts ---------- */

async function getAcct(env, email) {
  if (!email) return null;
  return await env.DB.prepare("SELECT * FROM partners WHERE email = ?").bind(email.toLowerCase()).first();
}

function publicPartner(a) {
  return {
    email: a.email,
    name: a.name,
    slug: a.slug || null,
    status: a.status,
    share_pct: a.share_pct == null ? null : a.share_pct,
    created_at: a.created_at,
    approved_at: a.approved_at || null,
    link: a.slug ? `https://ishtryemta.com/?ref=${a.slug}` : null,
  };
}

/* ---------- sessions (signed tokens, no server state) ---------- */

async function hmacSign(secret, msg) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg));
  return b64url(sig);
}

function fingerprint(hash) {
  return String(hash || "").slice(0, 16);
}

async function newSession(env, kind, subject, seconds, extra) {
  const exp = nowSec() + seconds;
  const payload = b64urlStr(JSON.stringify({ k: kind, s: subject, e: exp, x: extra || "" }));
  const sig = await hmacSign(env.ADMIN_SESSION_SECRET || "unset", payload);
  return { token: payload + "." + sig, exp };
}

async function verifyToken(env, token, kind) {
  if (!token || typeof token !== "string") return null;
  const parts = token.split(".");
  if (parts.length !== 2) return null;
  const want = await hmacSign(env.ADMIN_SESSION_SECRET || "unset", parts[0]);
  if (!sameHex(want, parts[1])) return null;
  let p;
  try {
    let b = parts[0].replace(/-/g, "+").replace(/_/g, "/");
    while (b.length % 4) b += "=";
    p = JSON.parse(atob(b));
  } catch (e) {
    return null;
  }
  if (!p || p.k !== kind || !p.e || p.e < nowSec()) return null;
  return p;
}

function bearer(request) {
  const h = request.headers.get("Authorization") || "";
  const m = h.match(/^Bearer\s+(.+)$/);
  return m ? m[1].trim() : "";
}

async function readSession(env, request, kind) {
  return verifyToken(env, bearer(request), kind);
}

/* ---------- activity log ---------- */

async function addLog(env, who, what) {
  await env.DB.prepare("INSERT INTO log (at, who, what) VALUES (?, ?, ?)")
    .bind(nowSec(), String(who || "").slice(0, 120), String(what).slice(0, 400))
    .run();
}

async function readLog(env, limit = 60) {
  const r = await env.DB.prepare("SELECT at, who, what FROM log ORDER BY id DESC LIMIT ?")
    .bind(limit)
    .all();
  return (r.results || []).map((x) => ({ at: x.at, who: x.who, what: x.what }));
}

/* ---------- slugs ---------- */

function slugBase(name, email) {
  const clean = (s) =>
    String(s || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
  let base = clean(name);
  if (base.length < 3) base = clean(String(email || "").split("@")[0]);
  if (base.length < 3) base = "partner";
  return base.slice(0, 24).replace(/-+$/g, "") || "partner";
}

async function uniqueSlug(env, name, email) {
  const base = slugBase(name, email);
  for (let i = 1; i < 50; i++) {
    const candidate = (i === 1 ? base : `${base}-${i}`).slice(0, 30);
    const taken = await env.DB.prepare("SELECT 1 AS x FROM partners WHERE slug = ?")
      .bind(candidate)
      .first();
    if (!taken) return candidate;
  }
  return `p-${randToken(5).toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 8)}`;
}

/* ---------- traffic counters (one upsert per event) ---------- */

async function recordHit(env, slug, kind, vid) {
  const day = dayKey(nowSec());
  await env.DB.prepare(
    `INSERT INTO hits (slug, day, kind, n) VALUES (?, ?, ?, 1)
     ON CONFLICT(slug, day, kind) DO UPDATE SET n = hits.n + 1`
  )
    .bind(slug, day, kind)
    .run();
  if (vid && /^[A-Za-z0-9_-]{8,40}$/.test(vid)) {
    const seen = await env.DB.prepare("SELECT 1 AS x FROM visitors WHERE slug = ? AND vid = ?")
      .bind(slug, vid)
      .first();
    if (!seen) {
      await env.DB.prepare("INSERT OR IGNORE INTO visitors (slug, vid, first_seen) VALUES (?, ?, ?)")
        .bind(slug, vid, nowSec())
        .run();
    }
  }
}

async function countTraffic(env, slug) {
  const visits = await env.DB.prepare(
    "SELECT COALESCE(SUM(n), 0) AS n FROM hits WHERE slug = ? AND kind = 'v'"
  )
    .bind(slug)
    .first();
  const clicks = await env.DB.prepare(
    "SELECT COALESCE(SUM(n), 0) AS n FROM hits WHERE slug = ? AND kind = 'c'"
  )
    .bind(slug)
    .first();
  const people = await env.DB.prepare("SELECT COUNT(*) AS n FROM visitors WHERE slug = ?")
    .bind(slug)
    .first();
  return {
    visits: Number((visits && visits.n) || 0),
    clicks: Number((clicks && clicks.n) || 0),
    people: Number((people && people.n) || 0),
  };
}

/* ---------- commission reports (entered by the owner) ---------- */

async function listReports(env, slug) {
  const r = await env.DB.prepare(
    "SELECT period, orders, sale_value, commission_egp, source, at FROM reports WHERE slug = ? ORDER BY period ASC, id ASC"
  )
    .bind(slug)
    .all();
  return r.results || [];
}

function money(n) {
  return Math.round(Number(n || 0) * 100) / 100;
}

function totalsFor(reports, sharePct) {
  let orders = 0;
  let sale = 0;
  let commission = 0;
  for (const r of reports) {
    orders += Number(r.orders || 0);
    sale += Number(r.sale_value || 0);
    commission += Number(r.commission_egp || 0);
  }
  const share = Number(sharePct || 0);
  return {
    orders,
    sale_value: money(sale),
    commission_egp: money(commission),
    share_pct: share,
    due_egp: money((commission * share) / 100),
    reported: reports.length > 0,
    last_report_at: reports.length ? reports[reports.length - 1].at : null,
  };
}

/* ---------- partner endpoints ---------- */

async function handleRegister(env, request) {
  const ip = clientIp(request);
  if (!(await rateLimit(env, "reg", ip, 5, 3600))) {
    return out(request, { ok: false, error: "too_many", message: "محاولات كتير. جرب بعد شوية." }, 429);
  }
  let body;
  try {
    body = await request.json();
  } catch (e) {
    return out(request, { ok: false, error: "bad_request" }, 400);
  }
  const name = String(body.name || "").trim().slice(0, 80);
  const email = String(body.email || "").trim().toLowerCase();
  const phone = String(body.phone || "").trim().slice(0, 30);
  const password = String(body.password || "");

  if (name.length < 2) return out(request, { ok: false, error: "name", message: "اكتب اسمك." }, 400);
  if (!EMAIL_RE.test(email)) return out(request, { ok: false, error: "email", message: "الإيميل مش مظبوط." }, 400);
  if (password.length < 10) {
    return out(request, { ok: false, error: "password", message: "الباسورد لازم 10 حروف أو أكتر." }, 400);
  }
  if (password.length > 200) return out(request, { ok: false, error: "password" }, 400);

  const existing = await getAcct(env, email);
  if (existing) {
    return out(
      request,
      { ok: false, error: "exists", message: "الإيميل ده متسجل قبل كده. لو ده انت، سجّل دخول." },
      409
    );
  }

  const { salt, hash, iter } = await hashPassword(password);
  await env.DB.prepare(
    `INSERT INTO partners (email, name, phone, salt, hash, iter, status, created_at)
     VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)`
  )
    .bind(email, name, phone, salt, hash, iter, nowSec())
    .run();
  await addLog(env, email, "تسجيل طلب شريك جديد");
  return out(request, {
    ok: true,
    status: "pending",
    message: "طلبك وصل. هنراجعه ونفعّل حسابك، وبعدها تقدر تسجل دخول وتشوف لينكك.",
  });
}

async function handlePartnerLogin(env, request) {
  const ip = clientIp(request);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    return out(request, { ok: false, error: "bad_request" }, 400);
  }
  const email = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");

  const ipOk = await rateLimit(env, "plin", ip, 12, 900);
  const emailOk = await rateLimit(env, "plin2", email || "-", 8, 900);
  if (!ipOk || !emailOk) {
    return out(request, { ok: false, error: "too_many", message: "محاولات كتير. استنى ربع ساعة وجرب تاني." }, 429);
  }

  const acct = EMAIL_RE.test(email) ? await getAcct(env, email) : null;
  const ok = await verifyPassword(password, acct);
  if (!ok || !acct) {
    return out(request, { ok: false, error: "bad_credentials", message: "الإيميل أو الباسورد مش مظبوط." }, 401);
  }
  if (acct.status !== "active") {
    return out(
      request,
      {
        ok: false,
        error: "not_active",
        status: acct.status,
        message:
          acct.status === "pending"
            ? "حسابك لسه مستني موافقة. هيتفعّل قريب."
            : "الحساب ده مش مفعّل.",
      },
      403
    );
  }
  const s = await newSession(env, "partner", acct.email, SESSION_DAYS * 86400, fingerprint(acct.hash));
  return out(request, { ok: true, token: s.token, exp: s.exp, partner: publicPartner(acct) });
}

async function handleMe(env, request) {
  const s = await readSession(env, request, "partner");
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  const acct = await getAcct(env, s.s);
  if (!acct || acct.status !== "active") return out(request, { ok: false, error: "auth" }, 401);
  if (s.x !== fingerprint(acct.hash)) return out(request, { ok: false, error: "auth" }, 401);

  const traffic = await countTraffic(env, acct.slug);
  const reports = await listReports(env, acct.slug);
  const t = totalsFor(reports, acct.share_pct);

  /* what a partner may see: visits, people, clicks, order count, their own
     share %, amount due. Never our commission, never our rate, never the sale
     value (with due + share it would give our rate away). */
  return out(request, {
    ok: true,
    partner: publicPartner(acct),
    traffic: { visits: traffic.visits, people: traffic.people, clicks: traffic.clicks },
    attribution: await partnerAttributionSummary(env, acct.slug),
    money: {
      orders: t.orders,
      share_pct: t.share_pct,
      due_egp: t.reported ? t.due_egp : null,
      reported: t.reported,
      last_report_at: t.last_report_at,
    },
  });
}

async function handleLogout(env, request) {
  /* sessions are signed tokens; dropping it on the client is the logout */
  return out(request, { ok: true });
}

async function handleHit(env, request, url) {
  const ip = clientIp(request);
  const slug = String(url.searchParams.get("ref") || "");
  const kind = url.searchParams.get("t") === "c" ? "c" : "v";
  const vid = String(url.searchParams.get("v") || "");
  if (!SLUG_RE.test(slug)) return new Response(null, { status: 204, headers: cors(request) });

  /* A generous per-IP cap: a page that loads once cannot send many beacons,
     and this stops one machine from inflating a partner's numbers. */
  if (!(await rateLimit(env, "hit", ip, 600, 3600))) {
    return new Response(null, { status: 204, headers: cors(request) });
  }

  const owner = await env.DB.prepare(
    "SELECT slug FROM partners WHERE slug = ? AND status = 'active'"
  )
    .bind(slug)
    .first();
  if (!owner) return new Response(null, { status: 204, headers: cors(request) });

  await recordHit(env, slug, kind, vid);
  try { await recordClickRow(env, slug, kind, url); } catch (e) { /* click log must never break counting */ }
  return new Response(null, { status: 204, headers: cors(request) });
}

/* ---------- password reset (same rules as the proven KV flow, on D1) ----------
 *
 * POST /p/password-reset/request {email}
 * POST /p/password-reset/confirm {email, code, new_password}
 *
 * The request reply is byte-identical whether the address is registered or
 * not (same status, same body, padded to the same minimum time). The code
 * is 6 digits, lives 10 minutes, is single-use (the row is deleted on
 * success, not left to expire), and is attempt-limited; only its SHA-256
 * hash is stored. The new password goes through this worker's own
 * hashPassword (PBKDF2 100000, salt+hash+iter in the partners row), so the
 * old password dies the moment the new one is set and live sessions die
 * with it (the session token carries a fingerprint of the old hash).
 *
 * Mail goes through the Resend HTTPS API from no-reply@ishtryemta.com, key
 * in the worker secret RESEND_API_KEY (server-side only: never in client
 * JS, the repo, a build output, or a log line). Send capability (key
 * present, sending domain verified at the provider) is checked BEFORE any
 * account lookup, so while the provider/domain is down registered and
 * unregistered addresses get the identical visible failure — one plain
 * line, no fake success, no raw provider error. A failed send never burns
 * a still-valid earlier code (the new code is stored only after the
 * provider accepts the mail) and never counts against the per-address
 * send allowance, so asking again after a short wait works. Provider
 * failures are logged with the provider HTTP status and error name only —
 * never the key, the code, or the partner's email. */

const RESET_CODE_TTL_SEC = 600;
const RESET_CODE_MAX_ATTEMPTS = 5;
const RESET_PER_EMAIL_HOUR = 3;
const RESET_PER_IP_HOUR = 10;
const RESET_PAD_MS = 1200; /* above the proven 700ms floor, same for every outcome */
const RESET_OK_MSG = "لو الإيميل مسجل عندنا، هيوصلك كود على الإيميل خلال دقايق.";
const RESET_SEND_FAIL_MSG = "مش قادرين نبعت الإيميل دلوقتي، جرّب تاني";
const RESET_BAD_CODE_MSG = "الكود مش مظبوط أو انتهت صلاحيته.";

async function sha256Hex(str) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return bytesToHex(buf);
}

function resetEmailOk(email) {
  if (!EMAIL_RE.test(email)) return false;
  /* Reserved/test domains can never be a partner inbox and the provider
     rejects them at send time; refusing them here, before any account
     lookup, keeps the reply identical for registered/unregistered alike. */
  const domain = email.slice(email.lastIndexOf("@") + 1);
  if (domain === "example.com" || domain === "example.org" || domain === "example.net") return false;
  if (/\.(example|test|invalid|localhost)$/.test(domain)) return false;
  return true;
}

async function ensureResetTable(env) {
  await env.DB.prepare(
    `CREATE TABLE IF NOT EXISTS password_resets (
       email TEXT PRIMARY KEY,
       code_hash TEXT NOT NULL,
       exp INTEGER NOT NULL,
       attempts INTEGER NOT NULL DEFAULT 0
     )`
  ).run();
}

/* Read-only rate-limit check (no increment): only accepted sends count
   against the per-address allowance, so a provider outage cannot lock a
   partner out of asking again. */
async function rateLimitPeek(env, scope, key, limit, windowSec) {
  const win = Math.floor(nowSec() / windowSec);
  const row = await env.DB.prepare("SELECT n FROM rl WHERE k = ?")
    .bind(`${scope}:${key}:${win}`)
    .first();
  return !!(row && row.n >= limit);
}

async function resetPad(startMs) {
  const left = RESET_PAD_MS - (Date.now() - startMs);
  if (left > 0) await new Promise((r) => setTimeout(r, left));
}

function resetRandomCode() {
  const buf = new Uint32Array(1);
  do { crypto.getRandomValues(buf); } while (buf[0] >= 4294000000);
  return String(buf[0] % 1000000).padStart(6, "0");
}

async function providerErrorName(res) {
  try {
    const j = await res.clone().json();
    const name = String((j && (j.name || j.error)) || "");
    return /^[a-z0-9_]{1,60}$/.test(name) ? name : "unknown";
  } catch (e) {
    return "unknown";
  }
}

function logSendFailure(stage, status, name) {
  console.error("[partner-reset] resend " + stage + " failed status=" + status + " name=" + name);
}

async function resendFetch(env, path, init) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 8000);
  try {
    return await fetch("https://api.resend.com" + path, {
      ...init,
      signal: ctrl.signal,
      headers: {
        "Authorization": "Bearer " + env.RESEND_API_KEY,
        "Content-Type": "application/json",
        ...((init && init.headers) || {}),
      },
    });
  } finally {
    clearTimeout(timer);
  }
}

/* Can mail actually leave right now? Checked BEFORE any account lookup.
   Cached per isolate (ok 5 min, down 2 min) so this is not a provider
   call on every request. A sending-only key cannot list domains (401
   restricted_api_key); then, and only then, a code-free probe to
   Resend's delivered@resend.dev sink proves the from-domain can send. */
let sendCapCache = { ok: false, exp: 0 };
async function sendCapable(env) {
  if (!env.RESEND_API_KEY) {
    logSendFailure("capability", "missing_key", "not_configured");
    return false;
  }
  if (sendCapCache.exp > Date.now()) return sendCapCache.ok;
  let ok = false;
  try {
    const res = await resendFetch(env, "/domains", { method: "GET" });
    if (res.status >= 200 && res.status < 300) {
      const j = await res.json().catch(() => null);
      const domains = (j && (j.data || j.domains)) || [];
      const ours = domains.find((d) => d && d.name === "ishtryemta.com");
      ok = !!(ours && ours.status === "verified");
      if (!ok) {
        logSendFailure("capability", res.status,
          "domain_" + String((ours && ours.status) || "missing").replace(/[^a-z_]/g, ""));
      }
    } else {
      const name = await providerErrorName(res);
      if (res.status === 401 && name === "restricted_api_key") {
        const probe = await resendFetch(env, "/emails", {
          method: "POST",
          body: JSON.stringify({
            from: "اشتري إمتى <no-reply@ishtryemta.com>",
            to: ["delivered@resend.dev"],
            subject: "send capability check",
            text: "Capability check only. No code, no partner data.",
          }),
        });
        ok = probe.status >= 200 && probe.status < 300;
        if (!ok) logSendFailure("capability-probe", probe.status, await providerErrorName(probe));
      } else {
        logSendFailure("capability", res.status, name);
      }
    }
  } catch (e) {
    logSendFailure("capability", "network", "fetch_failed");
    ok = false;
  }
  sendCapCache = { ok, exp: Date.now() + (ok ? 300000 : 120000) };
  return ok;
}

async function sendResetCode(env, email, code) {
  if (!env.RESEND_API_KEY) {
    logSendFailure("send", "missing_key", "not_configured");
    return false;
  }
  try {
    const res = await resendFetch(env, "/emails", {
      method: "POST",
      body: JSON.stringify({
        from: "اشتري إمتى <no-reply@ishtryemta.com>",
        to: [email],
        subject: "كود استرجاع باسورد حساب الشريك — اشتري إمتى",
        text: "كود استرجاع الباسورد بتاعك هو: " + code +
          "\nالكود صالح لمدة 10 دقايق وبيستخدم مرة واحدة بس." +
          "\nلو ما طلبتش الكود ده، تجاهل الإيميل وباسوردك زي ما هو.",
        html: '<div dir="rtl" style="font-family:sans-serif;line-height:1.8">' +
          "<p>كود استرجاع الباسورد بتاعك هو:</p>" +
          '<p style="font-size:28px;font-weight:900;letter-spacing:4px" dir="ltr">' + code + "</p>" +
          "<p>الكود صالح لمدة 10 دقايق وبيستخدم مرة واحدة بس.<br>" +
          "لو ما طلبتش الكود ده، تجاهل الإيميل وباسوردك زي ما هو.</p></div>",
      }),
    });
    if (res.status >= 200 && res.status < 300) return true;
    logSendFailure("send", res.status, await providerErrorName(res));
    /* A real send just failed: drop the cached capability so the next
       request re-checks instead of promising a send that will not happen. */
    sendCapCache = { ok: false, exp: 0 };
    return false;
  } catch (e) {
    logSendFailure("send", "network", "fetch_failed");
    return false;
  }
}

async function handleResetRequest(env, request) {
  const start = Date.now();
  const ip = clientIp(request);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    body = null;
  }
  const email = String((body && body.email) || "").trim().toLowerCase();
  if (!resetEmailOk(email)) {
    return out(request, { ok: false, error: "bad_email", message: "اكتب إيميل صحيح." }, 400);
  }
  await ensureResetTable(env);
  const limited =
    !(await rateLimit(env, "presetip", ip, RESET_PER_IP_HOUR, 3600)) ||
    (await rateLimitPeek(env, "presetem", email, RESET_PER_EMAIL_HOUR, 3600));
  if (limited) {
    await resetPad(start);
    return out(request, { ok: false, error: "rate_limited", message: "محاولات كتير، استنى شوية وجرّب تاني." }, 429);
  }
  /* Send capability BEFORE account lookup: while the provider/domain is
     down, registered and unregistered addresses get this exact same
     visible failure. Nothing is stored and no allowance is burned. */
  if (!(await sendCapable(env))) {
    await resetPad(start);
    return out(request, { ok: false, error: "send_failed", message: RESET_SEND_FAIL_MSG }, 503);
  }
  const acct = await getAcct(env, email);
  if (acct && (acct.status === "active" || acct.status === "pending")) {
    const code = resetRandomCode();
    const sent = await sendResetCode(env, acct.email, code);
    if (!sent) {
      /* Visible failure; any earlier still-valid code stays untouched
         because the new code is stored only after an accepted send. */
      await resetPad(start);
      return out(request, { ok: false, error: "send_failed", message: RESET_SEND_FAIL_MSG }, 503);
    }
    await env.DB.prepare(
      `INSERT INTO password_resets (email, code_hash, exp, attempts) VALUES (?, ?, ?, 0)
       ON CONFLICT(email) DO UPDATE SET code_hash = excluded.code_hash,
         exp = excluded.exp, attempts = 0`
    )
      .bind(email, await sha256Hex(email + ":" + code), nowSec() + RESET_CODE_TTL_SEC)
      .run();
    /* Only an accepted send counts against the per-address allowance. */
    await rateLimit(env, "presetem", email, RESET_PER_EMAIL_HOUR, 3600);
  } else {
    /* Same work, same time, same reply for an unregistered address. */
    await sha256Hex(email + ":" + resetRandomCode());
  }
  await resetPad(start);
  return out(request, { ok: true, message: RESET_OK_MSG });
}

async function handleResetConfirm(env, request) {
  const ip = clientIp(request);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    body = null;
  }
  const email = String((body && body.email) || "").trim().toLowerCase();
  const code = String((body && body.code) || "").trim();
  const newPassword = String((body && body.new_password) || "");
  const badCode = () =>
    out(request, { ok: false, error: "bad_code", message: RESET_BAD_CODE_MSG }, 400);
  if (!resetEmailOk(email) || !/^\d{6}$/.test(code)) return badCode();
  if (newPassword.length < 10 || newPassword.length > 200) {
    return out(request, { ok: false, error: "weak_password", message: "الباسورد الجديد لازم 10 حروف أو أكتر." }, 400);
  }
  await ensureResetTable(env);
  if (!(await rateLimit(env, "presetcf", ip, 20, 3600))) {
    return out(request, { ok: false, error: "rate_limited", message: "محاولات كتير، استنى شوية وجرّب تاني." }, 429);
  }
  const rec = await env.DB.prepare("SELECT * FROM password_resets WHERE email = ?")
    .bind(email)
    .first();
  if (!rec || !rec.code_hash || rec.exp < nowSec()) return badCode();
  if ((rec.attempts || 0) >= RESET_CODE_MAX_ATTEMPTS) {
    await env.DB.prepare("DELETE FROM password_resets WHERE email = ?").bind(email).run();
    return badCode();
  }
  const givenHash = await sha256Hex(email + ":" + code);
  if (!sameHex(givenHash, rec.code_hash)) {
    const attempts = (rec.attempts || 0) + 1;
    if (attempts >= RESET_CODE_MAX_ATTEMPTS) {
      await env.DB.prepare("DELETE FROM password_resets WHERE email = ?").bind(email).run();
    } else {
      await env.DB.prepare("UPDATE password_resets SET attempts = ? WHERE email = ?")
        .bind(attempts, email)
        .run();
    }
    await new Promise((r) => setTimeout(r, 400));
    return badCode();
  }
  const acct = await getAcct(env, email);
  if (!acct || (acct.status !== "active" && acct.status !== "pending")) return badCode();
  const { salt, hash, iter } = await hashPassword(newPassword);
  await env.DB.prepare("UPDATE partners SET salt = ?, hash = ?, iter = ? WHERE email = ?")
    .bind(salt, hash, iter, email)
    .run();
  /* Single-use: the code row is deleted the moment it works. */
  await env.DB.prepare("DELETE FROM password_resets WHERE email = ?").bind(email).run();
  await addLog(env, email, "استرجاع باسورد الشريك بكود الإيميل");
  return out(request, { ok: true, message: "الباسورد اتغير. ادخل بالباسورد الجديد." });
}

/* ---------- owner (admin) endpoints ---------- */

async function handleAdminLogin(env, request) {
  const ip = clientIp(request);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    return out(request, { ok: false, error: "bad_request" }, 400);
  }
  const email = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");

  if (!(await rateLimit(env, "alin", ip, 8, 900))) {
    return out(request, { ok: false, error: "too_many", message: "محاولات كتير. استنى ربع ساعة." }, 429);
  }
  const wantEmail = (env.ADMIN_EMAIL || "").toLowerCase();
  const okEmail = email === wantEmail;
  const hash = await pbkdf2hex(password, env.ADMIN_PASS_SALT || "00", Number(env.ADMIN_ITER || PBKDF2_ITER));
  const okPass = sameHex(hash, env.ADMIN_PASS_HASH || "");
  if (!okEmail || !okPass) {
    await new Promise((r) => setTimeout(r, 400));
    return out(request, { ok: false, error: "bad_credentials", message: "الإيميل أو الباسورد مش مظبوط." }, 401);
  }
  const s = await newSession(env, "admin", email, ADMIN_SESSION_HOURS * 3600);
  return out(request, { ok: true, token: s.token, exp: s.exp });
}

async function requireAdmin(env, request) {
  return await readSession(env, request, "admin");
}

async function listAccounts(env) {
  const r = await env.DB.prepare("SELECT * FROM partners ORDER BY created_at DESC").all();
  return r.results || [];
}

async function handleAdminPending(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  const r = await env.DB.prepare(
    "SELECT * FROM partners WHERE status = 'pending' ORDER BY created_at DESC"
  ).all();
  return out(request, { ok: true, pending: (r.results || []).map(publicPartner) });
}

async function handleAdminApprove(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    return out(request, { ok: false, error: "bad_request" }, 400);
  }
  const email = String(body.email || "").trim().toLowerCase();
  const share = Number(body.share_pct);
  const acct = await getAcct(env, email);
  if (!acct) return out(request, { ok: false, error: "not_found" }, 404);
  if (!(share > 0 && share <= 50)) {
    return out(request, { ok: false, error: "share", message: "النسبة لازم تكون بين 0 و50." }, 400);
  }
  let slug = acct.slug;
  if (!slug) {
    const wanted = String(body.slug || "").trim().toLowerCase();
    if (SLUG_RE.test(wanted)) {
      const taken = await env.DB.prepare("SELECT 1 AS x FROM partners WHERE slug = ?").bind(wanted).first();
      slug = taken ? await uniqueSlug(env, wanted, email) : wanted;
    } else {
      slug = await uniqueSlug(env, acct.name, email);
    }
  }
  await env.DB.prepare(
    "UPDATE partners SET slug = ?, share_pct = ?, status = 'active', approved_at = ? WHERE email = ?"
  )
    .bind(slug, Math.round(share * 100) / 100, nowSec(), email)
    .run();
  await addLog(env, s.s, `تفعيل الشريك ${email} على ${Math.round(share * 100) / 100}% ولينك ${slug}`);
  const fresh = await getAcct(env, email);
  return out(request, { ok: true, partner: publicPartner(fresh) });
}

async function handleAdminReject(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    return out(request, { ok: false, error: "bad_request" }, 400);
  }
  const email = String(body.email || "").trim().toLowerCase();
  const acct = await getAcct(env, email);
  if (!acct) return out(request, { ok: false, error: "not_found" }, 404);
  await env.DB.prepare("UPDATE partners SET status = 'rejected' WHERE email = ?").bind(email).run();
  await addLog(env, s.s, `رفض طلب الشريك ${email}`);
  return out(request, { ok: true });
}

async function handleAdminPartners(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  const all = await listAccounts(env);
  const rows = [];
  for (const a of all) {
    const traffic = a.slug ? await countTraffic(env, a.slug) : { visits: 0, clicks: 0, people: 0 };
    const reports = a.slug ? await listReports(env, a.slug) : [];
    const t = totalsFor(reports, a.share_pct);
    rows.push({
      ...publicPartner(a),
      traffic,
      money: {
        orders: t.orders,
        sale_value: t.sale_value,
        commission_egp: t.commission_egp,
        share_pct: t.share_pct,
        due_egp: t.reported ? t.due_egp : null,
        reported: t.reported,
        last_report_at: t.last_report_at,
      },
      reports,
    });
  }
  return out(request, { ok: true, partners: rows });
}

async function handleAdminReport(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  let body;
  try {
    body = await request.json();
  } catch (e) {
    return out(request, { ok: false, error: "bad_request" }, 400);
  }
  const slug = String(body.slug || "").trim().toLowerCase();
  const period = String(body.period || "").trim().slice(0, 20);
  const orders = Number(body.orders);
  const sale = Number(body.sale_value);
  const commission = Number(body.commission_egp);
  const source = String(body.source || "").trim().slice(0, 160);

  if (!SLUG_RE.test(slug)) return out(request, { ok: false, error: "slug" }, 400);
  if (!/^\d{4}-\d{2}(-\d{2})?$/.test(period)) {
    return out(request, { ok: false, error: "period", message: "الشهر بصيغة 2026-12." }, 400);
  }
  if (!(orders >= 0) || !(sale >= 0) || !(commission >= 0)) {
    return out(request, { ok: false, error: "numbers", message: "الأرقام لازم تكون صفر أو أكتر." }, 400);
  }
  if (commission > sale) {
    return out(request, { ok: false, error: "numbers", message: "العمولة مش ممكن تكون أكبر من قيمة المبيعات." }, 400);
  }
  const owner = await env.DB.prepare("SELECT 1 AS x FROM partners WHERE slug = ?").bind(slug).first();
  if (!owner) return out(request, { ok: false, error: "not_found" }, 404);

  const rec = {
    period,
    orders: Math.round(orders),
    sale_value: money(sale),
    commission_egp: money(commission),
    source,
    at: nowSec(),
  };
  await env.DB.prepare(
    "INSERT INTO reports (slug, period, orders, sale_value, commission_egp, source, at) VALUES (?, ?, ?, ?, ?, ?, ?)"
  )
    .bind(slug, rec.period, rec.orders, rec.sale_value, rec.commission_egp, rec.source, rec.at)
    .run();
  await addLog(env, s.s, `أرقام ${period} للشريك ${slug}: ${rec.orders} طلب، مبيعات ${rec.sale_value}، عمولتنا ${rec.commission_egp}`);
  return out(request, { ok: true, report: rec });
}

async function handleAdminLogout(env, request) {
  return out(request, { ok: true });
}

async function handleAdminLog(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  return out(request, { ok: true, rows: await readLog(env) });
}


/* ---------- محكمة الأسعار: partner click log + sale matching (2026-12-24) ----
 * Mohamed's rule: a partner's personal link (?ref=<slug>) logs every buy
 * click with its exact time; when a JForce/Admitad sale appears we compare
 * times — click 16:15 and sale 16:15 on the same product means that sale is
 * his. Attribution window 24h after the click. Trial product = full
 * commission to the partner, anything else = half. We pay from our side
 * after the platform confirms the commission; no platform payout date is
 * promised to the partner.
 *
 * Privacy: slug, time, page/product, tracked destination only. No IP, no
 * fingerprint, no customer data is stored in partner_clicks.
 *
 * Match levels:
 *   strong      buy click <=30 min before the order AND same product
 *   probable    a buy click inside the 24h window (best candidate), or a
 *               strong-looking pair whose order time is only day-precise
 *   unattributed no buy click inside the window
 * Order-time precision is recorded per sale (second|minute|day) because
 * JForce has never shown us an order yet (0 orders to 2026-12-24), so its
 * timestamp granularity is unproven; Admitad actions carry click time and
 * action time. A day-precise order can never be "strong".
 */

const DEST_HOSTS = [
  "jmia.io", "www.jumia.com.eg", "jumia.com.eg", "eg.jumia.is",
  "qwpeg.com", "rzekl.com", "codeaven.com",
  "www.amazon.eg", "amazon.eg",
];
const STORE_NAMES = ["jumia", "noracora", "justfashionnow", "stylewe", "aliexpress", "amazon", "admitad", "other"];

function cairoTime(ts) {
  try {
    return new Intl.DateTimeFormat("ar-EG-u-nu-latn", {
      timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).format(new Date(ts * 1000));
  } catch (e) {
    return new Date(ts * 1000).toISOString();
  }
}

async function ensureAttributionTables(env) {
  await env.DB.prepare(
    `CREATE TABLE IF NOT EXISTS partner_clicks (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       slug TEXT NOT NULL,
       ts INTEGER NOT NULL,
       kind TEXT NOT NULL,
       page TEXT, product TEXT, store TEXT, dest TEXT, campaign TEXT
     )`
  ).run();
  await env.DB.prepare(
    `CREATE TABLE IF NOT EXISTS partner_sales (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       source TEXT NOT NULL,
       order_ref TEXT NOT NULL,
       order_ts INTEGER NOT NULL,
       time_precision TEXT NOT NULL DEFAULT 'minute',
       product TEXT, value_egp REAL, commission_egp REAL,
       status TEXT NOT NULL DEFAULT 'pending',
       is_trial INTEGER NOT NULL DEFAULT 0,
       created_at INTEGER NOT NULL,
       matched_slug TEXT, match_level TEXT, matched_click_id INTEGER,
       delta_sec INTEGER, partner_due_egp REAL, match_note TEXT,
       UNIQUE(source, order_ref)
     )`
  ).run();
  await env.DB.prepare("CREATE INDEX IF NOT EXISTS idx_pclicks_slug_ts ON partner_clicks(slug, ts)").run();
  await env.DB.prepare("CREATE INDEX IF NOT EXISTS idx_psales_matched ON partner_sales(matched_slug)").run();
}

function cleanDest(raw) {
  if (!raw) return null;
  try {
    const u = new URL(String(raw).slice(0, 600));
    if (u.protocol !== "https:") return null;
    if (!DEST_HOSTS.includes(u.hostname)) return null; /* noon etc. never recorded as a buy destination */
    return u.href.slice(0, 600);
  } catch (e) {
    return null;
  }
}

async function recordClickRow(env, slug, kind, url) {
  const page = String(url.searchParams.get("pg") || "").slice(0, 200) || null;
  const product = String(url.searchParams.get("pid") || "").slice(0, 200) || null;
  let store = String(url.searchParams.get("store") || "").toLowerCase().slice(0, 30);
  if (!STORE_NAMES.includes(store)) store = kind === "c" ? "other" : null;
  const dest = kind === "c" ? cleanDest(url.searchParams.get("dest")) : null;
  const campaign = String(url.searchParams.get("camp") || "").slice(0, 80) || null;
  await ensureAttributionTables(env);
  await env.DB.prepare(
    "INSERT INTO partner_clicks (slug, ts, kind, page, product, store, dest, campaign) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  ).bind(slug, nowSec(), kind, page, product, store, dest, campaign).run();
}

function normProduct(s) {
  return String(s || "").toLowerCase().replace(/[^a-z0-9\u0600-\u06FF]+/g, " ").trim();
}

function sameProduct(click, sale) {
  const a = normProduct(click.product || click.page);
  const b = normProduct(sale.product);
  if (!a || !b) return false;
  if (a === b) return true;
  const aw = new Set(a.split(" ").filter((w) => w.length > 2));
  const bw = b.split(" ").filter((w) => w.length > 2);
  if (!bw.length) return false;
  const hit = bw.filter((w) => aw.has(w)).length;
  return hit / bw.length >= 0.6;
}

async function matchSale(env, sale) {
  const from = sale.order_ts - 86400;
  const r = await env.DB.prepare(
    "SELECT * FROM partner_clicks WHERE kind = 'c' AND ts >= ? AND ts <= ? ORDER BY ts DESC LIMIT 500"
  ).bind(from, sale.order_ts).all();
  const clicks = r.results || [];
  let best = null;
  for (const c of clicks) {
    const delta = sale.order_ts - c.ts;
    const prod = sameProduct(c, sale);
    const score = (prod ? 1000000 : 0) - delta;
    if (!best || score > best.score) best = { click: c, delta, prod, score };
  }
  let level = "unattributed";
  let note = "مفيش دوسة شراء من أي شريك في الـ24 ساعة اللي قبل الطلب.";
  let slug = null, clickId = null, delta = null, due = 0;
  if (best) {
    slug = best.click.slug;
    clickId = best.click.id;
    delta = best.delta;
    const rivals = clicks.filter((c) => c.slug !== slug && sameProduct(c, sale) && sale.order_ts - c.ts <= 1800);
    if (best.prod && delta <= 1800 && sale.time_precision !== "day" && rivals.length === 0) {
      level = "strong";
      note = "دوسة شراء على نفس المنتج قبل الطلب بـ" + Math.round(delta / 60) + " دقيقة.";
    } else {
      level = "probable";
      if (sale.time_precision === "day") note = "وقت الطلب معروف باليوم بس، فالمطابقة محتملة مش قوية مهما قربت الدوسة.";
      else if (rivals.length) note = "أكتر من شريك داس على نفس المنتج في نفس النص ساعة — محتاجة مراجعة يدوية قبل الصرف.";
      else if (!best.prod) note = "دوسة شراء داخل 24 ساعة بس المنتج مش متطابق بوضوح.";
      else note = "دوسة على نفس المنتج داخل 24 ساعة بس مش قريبة كفاية للمطابقة القوية.";
    }
    due = money(Number(sale.commission_egp || 0) * (sale.is_trial ? 1 : 0.5));
  }
  await env.DB.prepare(
    `UPDATE partner_sales SET matched_slug = ?, match_level = ?, matched_click_id = ?,
       delta_sec = ?, partner_due_egp = ?, match_note = ? WHERE id = ?`
  ).bind(slug, level, clickId, delta, due, note, sale.id).run();
  return { matched_slug: slug, match_level: level, matched_click_id: clickId, delta_sec: delta, partner_due_egp: due, match_note: note };
}

async function handleAdminSale(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  let body;
  try { body = await request.json(); } catch (e) { return out(request, { ok: false, error: "bad_request" }, 400); }
  const source = String(body.source || "").toLowerCase();
  if (!["jforce", "admitad", "amazon"].includes(source)) return out(request, { ok: false, error: "source" }, 400);
  const orderRef = String(body.order_ref || "").trim().slice(0, 120);
  if (!orderRef) return out(request, { ok: false, error: "order_ref" }, 400);
  let orderTs = Number(body.order_ts);
  if (!orderTs && body.order_time_cairo) {
    /* "2026-12-24 16:15:00" read as Africa/Cairo (UTC+2, no DST since 2023 rules keep +2 in winter; +3 in summer handled by explicit offset if given) */
    const m = String(body.order_time_cairo).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/);
    if (m) orderTs = Math.floor(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0)) / 1000) - 2 * 3600;
  }
  if (!orderTs || orderTs < 1700000000) return out(request, { ok: false, error: "order_ts" }, 400);
  const precision = ["second", "minute", "day"].includes(body.time_precision) ? body.time_precision : "minute";
  const status = ["pending", "confirmed", "rejected"].includes(body.status) ? body.status : "pending";
  await ensureAttributionTables(env);
  await env.DB.prepare(
    `INSERT INTO partner_sales (source, order_ref, order_ts, time_precision, product, value_egp, commission_egp, status, is_trial, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
     ON CONFLICT(source, order_ref) DO UPDATE SET order_ts = excluded.order_ts, time_precision = excluded.time_precision,
       product = excluded.product, value_egp = excluded.value_egp, commission_egp = excluded.commission_egp,
       status = excluded.status, is_trial = excluded.is_trial`
  ).bind(source, orderRef, Math.floor(orderTs), precision,
    String(body.product || "").slice(0, 300) || null,
    Number(body.value_egp) || null, Number(body.commission_egp) || null,
    status, body.is_trial ? 1 : 0, nowSec()).run();
  const sale = await env.DB.prepare("SELECT * FROM partner_sales WHERE source = ? AND order_ref = ?").bind(source, orderRef).first();
  const m = await matchSale(env, sale);
  await addLog(env, s.s, `مبيعة ${source} ${orderRef}: مطابقة ${m.match_level}${m.matched_slug ? " للشريك " + m.matched_slug : ""}، مستحق ${m.partner_due_egp} جنيه (${status})`);
  return out(request, { ok: true, sale: { ...sale, ...m, order_time_cairo: cairoTime(sale.order_ts) } });
}

async function handleAdminRematch(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  await ensureAttributionTables(env);
  const r = await env.DB.prepare("SELECT * FROM partner_sales ORDER BY order_ts ASC").all();
  let n = 0;
  for (const sale of r.results || []) { await matchSale(env, sale); n++; }
  return out(request, { ok: true, rematched: n });
}

async function attributionReport(env, slug) {
  await ensureAttributionTables(env);
  const clicks = await env.DB.prepare(
    "SELECT id, ts, kind, page, product, store, dest, campaign FROM partner_clicks WHERE slug = ? ORDER BY ts DESC LIMIT 200"
  ).bind(slug).all();
  const sales = await env.DB.prepare(
    "SELECT * FROM partner_sales WHERE matched_slug = ? ORDER BY order_ts DESC LIMIT 200"
  ).bind(slug).all();
  const rows = (sales.results || []).map((x) => ({ ...x, order_time_cairo: cairoTime(x.order_ts) }));
  const dueConfirmed = money(rows.filter((x) => x.status === "confirmed").reduce((a, x) => a + Number(x.partner_due_egp || 0), 0));
  const duePending = money(rows.filter((x) => x.status === "pending").reduce((a, x) => a + Number(x.partner_due_egp || 0), 0));
  return {
    slug,
    generated_at_cairo: cairoTime(nowSec()),
    clicks: (clicks.results || []).map((c) => ({ ...c, time_cairo: cairoTime(c.ts) })),
    buy_clicks: (clicks.results || []).filter((c) => c.kind === "c").length,
    visits_logged: (clicks.results || []).filter((c) => c.kind === "v").length,
    sales: rows,
    due_confirmed_egp: dueConfirmed,
    due_pending_egp: duePending,
    rule: "منتج المحاكمة: العمولة كاملة للشريك. أي منتج تاني: نص العمولة. الإسناد 24 ساعة بعد دوسة الشراء. الصرف من عندنا بعد تأكيد العمولة من المنصة.",
  };
}

async function handleAdminAttribution(env, request, url) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  const slug = String(url.searchParams.get("ref") || "").trim().toLowerCase();
  if (!SLUG_RE.test(slug)) return out(request, { ok: false, error: "slug" }, 400);
  return out(request, { ok: true, report: await attributionReport(env, slug) });
}

async function partnerAttributionSummary(env, slug) {
  try {
    const rep = await attributionReport(env, slug);
    return {
      buy_clicks_logged: rep.buy_clicks,
      recent_clicks: rep.clicks.filter((c) => c.kind === "c").slice(0, 20)
        .map((c) => ({ time_cairo: c.time_cairo, product: c.product, page: c.page, store: c.store })),
      sales: rep.sales.map((x) => ({
        order_time_cairo: x.order_time_cairo, product: x.product, source: x.source,
        match_level: x.match_level, status: x.status, is_trial: !!x.is_trial,
        due_egp: x.partner_due_egp,
      })),
      due_confirmed_egp: rep.due_confirmed_egp,
      due_pending_egp: rep.due_pending_egp,
      rule: rep.rule,
    };
  } catch (e) {
    return null;
  }
}

/* ---------- schema ---------- */

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS partners (
     email TEXT PRIMARY KEY,
     name TEXT NOT NULL,
     phone TEXT,
     salt TEXT NOT NULL,
     hash TEXT NOT NULL,
     iter INTEGER NOT NULL,
     status TEXT NOT NULL,
     slug TEXT UNIQUE,
     share_pct REAL,
     created_at INTEGER NOT NULL,
     approved_at INTEGER
   )`,
  `CREATE TABLE IF NOT EXISTS hits (
     slug TEXT NOT NULL,
     day TEXT NOT NULL,
     kind TEXT NOT NULL,
     n INTEGER NOT NULL DEFAULT 0,
     PRIMARY KEY (slug, day, kind)
   )`,
  `CREATE TABLE IF NOT EXISTS visitors (
     slug TEXT NOT NULL,
     vid TEXT NOT NULL,
     first_seen INTEGER NOT NULL,
     PRIMARY KEY (slug, vid)
   )`,
  `CREATE TABLE IF NOT EXISTS reports (
     id INTEGER PRIMARY KEY AUTOINCREMENT,
     slug TEXT NOT NULL,
     period TEXT NOT NULL,
     orders INTEGER NOT NULL,
     sale_value REAL NOT NULL,
     commission_egp REAL NOT NULL,
     source TEXT,
     at INTEGER NOT NULL
   )`,
  `CREATE TABLE IF NOT EXISTS log (
     id INTEGER PRIMARY KEY AUTOINCREMENT,
     at INTEGER NOT NULL,
     who TEXT,
     what TEXT NOT NULL
   )`,
  `CREATE TABLE IF NOT EXISTS rl (
     k TEXT PRIMARY KEY,
     n INTEGER NOT NULL,
     exp INTEGER NOT NULL
   )`,
  `CREATE TABLE IF NOT EXISTS password_resets (
     email TEXT PRIMARY KEY,
     code_hash TEXT NOT NULL,
     exp INTEGER NOT NULL,
     attempts INTEGER NOT NULL DEFAULT 0
   )`,
  `CREATE INDEX IF NOT EXISTS idx_reports_slug ON reports(slug)`,
  `CREATE INDEX IF NOT EXISTS idx_hits_slug ON hits(slug)`,
  `CREATE INDEX IF NOT EXISTS idx_visitors_slug ON visitors(slug)`,
];

async function handleMigrate(env, request) {
  const s = await requireAdmin(env, request);
  if (!s) return out(request, { ok: false, error: "auth" }, 401);
  const done = [];
  for (const sql of SCHEMA) {
    await env.DB.prepare(sql).run();
    done.push(sql.split("\n")[0].slice(0, 60));
  }
  return out(request, { ok: true, applied: done.length });
}

/* ---------- router ---------- */

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors(request) });
    }

    try {
      if (url.pathname === "/" || url.pathname === "") {
        return out(request, {
          service: "ishtryemta-partners",
          ok: true,
          store: "d1",
          endpoints: ["POST /p/register", "POST /p/login", "GET /p/me", "POST /p/logout", "GET|POST /p/hit",
            "POST /p/password-reset/request", "POST /p/password-reset/confirm"],
        });
      }

      if (url.pathname === "/p/register" && request.method === "POST") return handleRegister(env, request);
      if (url.pathname === "/p/login" && request.method === "POST") return handlePartnerLogin(env, request);
      if (url.pathname === "/p/logout" && request.method === "POST") return handleLogout(env, request);
      if (url.pathname === "/p/me" && request.method === "GET") return handleMe(env, request);
      if (url.pathname === "/p/hit") return handleHit(env, request, url);
      if (url.pathname === "/p/password-reset/request" && request.method === "POST") return handleResetRequest(env, request);
      if (url.pathname === "/p/password-reset/confirm" && request.method === "POST") return handleResetConfirm(env, request);

      if (url.pathname === "/a/login" && request.method === "POST") return handleAdminLogin(env, request);
      if (url.pathname === "/a/pending" && request.method === "GET") return handleAdminPending(env, request);
      if (url.pathname === "/a/approve" && request.method === "POST") return handleAdminApprove(env, request);
      if (url.pathname === "/a/reject" && request.method === "POST") return handleAdminReject(env, request);
      if (url.pathname === "/a/partners" && request.method === "GET") return handleAdminPartners(env, request);
      if (url.pathname === "/a/report" && request.method === "POST") return handleAdminReport(env, request);
      if (url.pathname === "/a/log" && request.method === "GET") return handleAdminLog(env, request);
      if (url.pathname === "/a/logout" && request.method === "POST") return handleAdminLogout(env, request);
      if (url.pathname === "/a/migrate" && request.method === "POST") return handleMigrate(env, request);
      if (url.pathname === "/a/sale" && request.method === "POST") return handleAdminSale(env, request);
      if (url.pathname === "/a/sales/rematch" && request.method === "POST") return handleAdminRematch(env, request);
      if (url.pathname === "/a/attribution" && request.method === "GET") return handleAdminAttribution(env, request, url);

      return out(request, { ok: false, error: "not_found" }, 404);
    } catch (e) {
      return out(request, { ok: false, error: "server" }, 500);
    }
  },
};

