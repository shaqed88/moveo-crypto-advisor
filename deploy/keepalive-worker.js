// Cloudflare Worker with a Cron Trigger (every 10 minutes, free plan).
//
// Render's free web service sleeps after 15 idle minutes (the next visit waits ~50 s).
// /api/health does not touch the database on purpose: Neon's free compute suspends when
// idle and wakes in under a second, so keeping it awake would only burn compute hours.
//
// Setup: Workers & Pages -> Create -> Worker -> paste this file -> Deploy,
// then Settings -> Triggers -> Cron: */10 * * * *  (HEALTH_URL variable is optional)
const DEFAULT_HEALTH_URL = "https://moveo-crypto-api.onrender.com/api/health";

export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(ping(env));
  },
  // Visiting the worker's URL runs the same check by hand
  async fetch(_request, env) {
    return ping(env);
  },
};

async function ping(env) {
  const started = Date.now();
  try {
    const res = await fetch(env.HEALTH_URL || DEFAULT_HEALTH_URL, { headers: { "User-Agent": "keepalive-cron" } });
    return new Response(`${res.status} in ${Date.now() - started} ms\n${await res.text()}`);
  } catch (err) {
    return new Response(`ping failed: ${err}`, { status: 502 });
  }
}
