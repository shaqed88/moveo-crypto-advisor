// Cloudflare Worker with a Cron Trigger (every 10 minutes, free plan).
//
// Render's free web service sleeps after 15 idle minutes (the next visit waits ~50 s),
// and a free Supabase project pauses after a week without activity. /api/health also
// runs "SELECT 1" against the database, so one ping keeps both awake.
//
// Setup: Workers & Pages -> Create -> Worker -> paste this file -> Deploy,
// then Settings -> Variables: HEALTH_URL = https://<your-render-service>.onrender.com/api/health
// and Settings -> Triggers -> Cron: */10 * * * *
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
    const res = await fetch(env.HEALTH_URL, { headers: { "User-Agent": "keepalive-cron" } });
    return new Response(`${res.status} in ${Date.now() - started} ms\n${await res.text()}`);
  } catch (err) {
    return new Response(`ping failed: ${err}`, { status: 502 });
  }
}
