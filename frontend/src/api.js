// Thin client for the FastAPI backend.
//
// Auth: the JWT from /api/auth/login|register is kept in localStorage and sent
// as "Authorization: Bearer <token>". Any 401 means the token is missing,
// expired or signed with an old secret, so the app signs the user out.

const TOKEN_KEY = "cryptoadvisor.token";

export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export const AUTH_EXPIRED_EVENT = "cryptoadvisor:auth-expired";

function authHeaders(extra = {}) {
  const t = token.get();
  return t ? { ...extra, Authorization: `Bearer ${t}` } : extra;
}

async function request(path, { method = "GET", body, auth = true } = {}) {
  const base = body ? { "Content-Type": "application/json" } : {};
  const res = await fetch(path, {
    method,
    headers: auth ? authHeaders(base) : base,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && auth) window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(", ") : data.detail;
    const err = new Error(detail || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return res.status === 204 ? null : res.json();
}

// --- auth & profile -----------------------------------------------------------
export const register = (name, email, password) =>
  request("/api/auth/register", { method: "POST", body: { name, email, password }, auth: false });
// identifier = email, or a username (the demo account also accepts "demo")
export const login = (identifier, password) =>
  request("/api/auth/login", { method: "POST", body: { identifier, password }, auth: false });
export const getMe = () => request("/api/auth/me");
// Only fields the server stores; the profile object we received also carries read-only ones
const PROFILE_FIELDS = ["experience_level", "risk_tolerance", "investment_horizon", "advisor_mode",
  "interested_assets", "investor_type", "content_types"];
export const saveProfile = (patch) =>
  request("/api/profile", {
    method: "PUT",
    body: Object.fromEntries(Object.entries(patch).filter(([k]) => PROFILE_FIELDS.includes(k))),
  });

// --- daily dashboard + feedback votes --------------------------------------------
export const getDashboard = (excludeMeme) =>
  request(`/api/dashboard${excludeMeme ? `?exclude_meme=${encodeURIComponent(excludeMeme)}` : ""}`);
export const getInsight = () => request("/api/dashboard/insight");
// excludeIds: every meme already shown this session, so "Next Meme" never repeats one
export const getMeme = (exclude, excludeIds = []) =>
  request(`/api/dashboard/meme?exclude=${encodeURIComponent(exclude || "")}&exclude_ids=${encodeURIComponent(excludeIds.slice(-40).join(","))}`);
// What the feedback engine (Thompson-sampling bandit) learned from my votes
export const getAffinity = () => request("/api/dashboard/affinity");
// Deep Committee Analysis: Bull vs Bear vs Quant + a verdict for my profile
export const runCommittee = (coin) => request("/api/advisor/committee", { method: "POST", body: { coin } });
export const getDailyMeme = () => request("/api/memes/daily");
export const remixMeme = (templateId, tone, top, bottom) =>
  request("/api/memes/remix", { method: "POST", body: { template_id: templateId, tone, top_text: top || "", bottom_text: bottom || "" } });
export const runStressTest = (scenarioId) =>
  request("/api/quant/stress-test", { method: "POST", body: { scenario_id: scenarioId } });
// vote: 1 = 👍, -1 = 👎, 0 = remove. item = what was shown (stored with the vote for training).
export const sendVote = (section, itemId, vote, item = {}) =>
  request("/api/dashboard/vote", { method: "POST", body: { section, item_id: itemId, vote, item } });

// --- chat history ---------------------------------------------------------------
export const listSessions = () => request("/api/sessions");
export const getMessages = (id) => request(`/api/sessions/${id}/messages`);
export const deleteSession = (id) => request(`/api/sessions/${id}`, { method: "DELETE" });

// --- portfolios -------------------------------------------------------------------
export const calculatePortfolio = (amount, risk, mode = "lump_sum", months = null) =>
  request("/api/portfolio", {
    method: "POST",
    auth: false,
    body: { investment_amount_usd: amount, risk_tolerance: risk, mode, ...(mode === "dca" ? { dca_months: months } : {}) },
  });
export const listPortfolios = () => request("/api/portfolios");
export const savePortfolio = (name, allocation) => request("/api/portfolios", { method: "POST", body: { name, allocation } });
export const deletePortfolio = (id) => request(`/api/portfolios/${id}`, { method: "DELETE" });

// --- public market data -----------------------------------------------------------
export const getTicker = () => request("/api/ticker", { auth: false });
export const getMarket = (limit = 20) => request(`/api/market?limit=${limit}`, { auth: false });
export const getNews = (category = "ALL", limit = 9, { source = "ALL", sentiment = "ALL" } = {}) =>
  request(`/api/news?${new URLSearchParams({ category, limit, source, sentiment })}`, { auth: false });
export const getAnomalies = (limit = 5) => request(`/api/market/anomalies?limit=${limit}`, { auth: false });
export const getSystem = () => request("/api/system", { auth: false });
export const getCoinChart = (coin, days) =>
  request(`/api/coins/${encodeURIComponent(coin)}/chart?days=${days}`, { auth: false });

// --- quant engine (same functions the AI calls as tools) ------------------------
const quant = (kind, body) => request(`/api/quant/${kind}`, { method: "POST", auth: false, body });
export const getRisk = (amount, risk, windowDays = 180) =>
  quant("risk", { investment_amount_usd: amount, risk_tolerance: risk, window_days: windowDays });
export const getBacktest = (amount, risk, frequency = "monthly", windowDays = 180) =>
  quant("backtest", { investment_amount_usd: amount, risk_tolerance: risk, window_days: windowDays, frequency });
export const getStress = (amount, risk) => quant("stress", { investment_amount_usd: amount, risk_tolerance: risk });

/** Read a text/event-stream response body and call onEvent for every "data:" line. */
async function readSse(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      for (const line of frame.split("\n")) {
        if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)));
      }
    }
  }
}

async function postStream(path, body, onEvent, signal) {
  const res = await fetch(path, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });
  if (res.status === 401) window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => ({}));
    const err = new Error(data.detail || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  await readSse(res, onEvent);
}

/** Live red-team audit: real adversarial prompts through the real agent, streamed per case. */
export const runGuardrailAudit = (onEvent, signal) => postStream("/api/guardrails/audit", null, onEvent, signal);

/**
 * Send one message and receive the answer as Server-Sent Events.
 * sessionId null -> the server creates a new titled thread and announces it
 * in the first event ({type: "session"}).
 *
 * Why fetch() and not EventSource: EventSource only supports GET and can't
 * send an Authorization header, so we read the response stream ourselves.
 */
export const streamChat = ({ sessionId, message, mode }, onEvent, signal) =>
  postStream("/api/chat", { session_id: sessionId || null, message, mode }, onEvent, signal);

// --- System tab: Live Architecture Pulse + the CoinGecko 429 drill ----------------------
// Raw fetch (not request()) so the proxy's timing headers can be read.
export async function getPulse(checkDb = false) {
  const t0 = performance.now();
  const res = await fetch(`/api/system/pulse${checkDb ? "?check_db=true" : ""}`);
  const rtt = Math.round(performance.now() - t0);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  const upstream = Number(res.headers.get("x-proxy-upstream-ms"));
  return { ...data, rtt_ms: rtt, upstream_ms: Number.isFinite(upstream) && res.headers.has("x-proxy-upstream-ms") ? upstream : null,
           edge: res.headers.get("x-edge-colo") };
}
export const getPriceProbe = () => request("/api/system/price-probe", { auth: false });
export const startDrill429 = () => request("/api/system/simulate-429", { method: "POST" });
export const stopDrill429 = () => request("/api/system/simulate-429", { method: "DELETE" });
