// Emails the 6-digit school-email code for Education editions. The code is made (and its hash stored) by shop_email_start,
// which only the service role may call. Secrets: SHOP_SMTP_USER and SHOP_SMTP_PASS (a Gmail address and its app password).
// Deploy with JWT verification off: the shop calls it with the public key, and shop_email_start does the rate limiting.
import nodemailer from "npm:nodemailer@6.9.16";

const ORIGINS = ["https://mercprojects.github.io"];
const cors = (o: string | null) => ({
  "Access-Control-Allow-Origin": o && ORIGINS.includes(o) ? o : ORIGINS[0],
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "content-type, apikey, authorization",
  "Vary": "Origin",
});
const reply = (o: string | null, body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors(o), "Content-Type": "application/json" } });

Deno.serve(async (req) => {
  const origin = req.headers.get("Origin");
  if (req.method === "OPTIONS") return new Response(null, { headers: cors(origin) });
  if (req.method !== "POST") return reply(origin, { ok: false, error: "POST only." }, 405);
  let b: { email?: string; district?: string; state?: string };
  try { b = await req.json(); } catch { return reply(origin, { ok: false, error: "Bad request." }, 400); }
  const user = Deno.env.get("SHOP_SMTP_USER"), pass = Deno.env.get("SHOP_SMTP_PASS");
  if (!user || !pass) return reply(origin, { ok: false, error: "School email checks aren't set up yet." }, 503);
  const r = await fetch(Deno.env.get("SUPABASE_URL") + "/rest/v1/rpc/shop_email_start", {
    method: "POST",
    headers: { apikey: Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, Authorization: "Bearer " + Deno.env.get("SUPABASE_SERVICE_ROLE_KEY"), "Content-Type": "application/json" },
    body: JSON.stringify({ p_email: String(b.email ?? "").slice(0, 254), p_district: String(b.district ?? "").slice(0, 120), p_state: String(b.state ?? "").slice(0, 2) }),
  });
  const s = await r.json().catch(() => null);
  if (!r.ok || !s) return reply(origin, { ok: false, error: "The shop server didn't answer. Try again." }, 502);
  if (!s.ok) return reply(origin, s);
  const mail = nodemailer.createTransport({ host: "smtp.gmail.com", port: 465, secure: true, auth: { user, pass } });
  try {
    await mail.sendMail({
      from: `Mercury Shop <${user}>`, to: s.email, subject: `Your Mercury code: ${s.code}`,
      text: `Your code is ${s.code}\n\nType it on the Mercury shop page to buy an Education edition for ${s.district}. It works for 15 minutes.\n\nIf you didn't ask for this, ignore this email.`,
    });
  } catch (_) { return reply(origin, { ok: false, error: "The email couldn't be sent. Check the address and try again." }, 502); }
  return reply(origin, { ok: true });
});
