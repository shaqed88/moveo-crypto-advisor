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
  return fetch(new Request(target, request));
}
