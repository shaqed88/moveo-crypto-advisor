// Cloudflare Pages Function: forwards every /api/* request to the FastAPI backend on Render.
//
// Why a proxy and not a direct call from the browser:
//   - same origin for the browser -> no CORS configuration, the JWT header just passes through
//   - the backend address lives in one setting (API_ORIGIN), not baked into the JS bundle
//   - responses are streamed through untouched, so the chat's Server-Sent Events still stream
//
// Set API_ORIGIN in Pages -> Settings -> Environment variables, e.g. https://moveo-crypto-api.onrender.com
export async function onRequest({ request, env }) {
  if (!env.API_ORIGIN) {
    return new Response(JSON.stringify({ detail: "API_ORIGIN is not configured" }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }
  const url = new URL(request.url);
  const target = new URL(url.pathname + url.search, env.API_ORIGIN);
  const started = Date.now();
  const upstream = await fetch(new Request(target, request));
  // Timing headers for the System tab's Live Architecture Pulse. The body is passed through as a
  // stream (not read), so the chat's Server-Sent Events keep streaming.
  const response = new Response(upstream.body, upstream);
  response.headers.set("x-proxy-upstream-ms", String(Date.now() - started));
  response.headers.set("x-edge-colo", (request.cf && request.cf.colo) || "unknown");
  return response;
}
