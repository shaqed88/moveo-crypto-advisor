import { t } from "./i18n.jsx";

// Profile options, labels and localStorage persistence - one source of truth
// for the onboarding cards, the profile drawer and the navbar pill.

export const EXPERIENCE = [
  { value: "beginner", label: "Beginner", hint: "New to crypto", icon: "seedling" },
  { value: "intermediate", label: "Intermediate", hint: "Bought and held before", icon: "chart" },
  { value: "advanced", label: "Pro", hint: "Trade actively, know DeFi", icon: "rocket" },
];

export const HORIZON = [
  { value: "short_term", label: "Short-term", hint: "Under 1 year", icon: "clock" },
  { value: "medium_term", label: "Medium-term", hint: "1 to 3 years", icon: "calendar" },
  { value: "long_term", label: "Long-term", hint: "3+ years", icon: "target" },
];

export const RISK = [
  { value: "low", label: "Low", sub: "Conservative", hint: "Protect capital first", icon: "shield" },
  { value: "medium", label: "Medium", sub: "Balanced", hint: "Some swings for growth", icon: "scale" },
  { value: "high", label: "High", sub: "Growth", hint: "Big swings are fine", icon: "flame" },
];

export const MODES = [
  { value: "beginner", label: "Beginner", hint: "Clear & educational" },
  { value: "analyst", label: "Analyst", hint: "Technical & concise" },
];

export const EMPTY_PROFILE = { experience_level: null, risk_tolerance: null, investment_horizon: null };

const labelOf = (list, value) => list.find((o) => o.value === value)?.label;

export function profileSummary(profile, mode) {
  const parts = [];
  const exp = labelOf(EXPERIENCE, profile.experience_level);
  const risk = labelOf(RISK, profile.risk_tolerance);
  if (exp) parts.push(t(exp));
  if (risk) parts.push(t(`${risk} risk`));
  parts.push(t(`${labelOf(MODES, mode)} mode`));
  return parts.join(" • ");
}

export const isComplete = (p) => Boolean(p.experience_level && p.risk_tolerance && p.investment_horizon);

export const riskLabel = (risk) => RISK.find((o) => o.value === risk)?.sub?.toLowerCase();

const HEBREW = /[\u0590-\u05FF]/;
export const isHebrew = (text) => HEBREW.test(text || "");

// --- Onboarding quiz (the Moveo brief's 3 questions) -> Daily Dashboard ----------
export const ASSETS = [
  { value: "BTC", label: "Bitcoin", hint: "BTC" },
  { value: "ETH", label: "Ethereum", hint: "ETH" },
  { value: "SOL", label: "Solana", hint: "SOL" },
  { value: "BNB", label: "BNB", hint: "BNB" },
  { value: "XRP", label: "XRP", hint: "XRP" },
  { value: "ADA", label: "Cardano", hint: "ADA" },
  { value: "DOGE", label: "Dogecoin", hint: "DOGE" },
  { value: "DeFi", label: "DeFi", hint: "UNI · AAVE" },
];

export const INVESTOR_TYPES = [
  { value: "hodler", label: "HODLer", hint: "Buy and hold for years", icon: "shield" },
  { value: "day_trader", label: "Day Trader", hint: "In and out within a day", icon: "pulse" },
  { value: "swing_trader", label: "Swing Trader", hint: "Ride moves for days or weeks", icon: "chart" },
  { value: "nft_collector", label: "NFT Collector", hint: "Digital art & collectibles", icon: "spark" },
];

export const CONTENT_TYPES = [
  { value: "news", label: "Market News", hint: "Headlines about my coins", icon: "news" },
  { value: "charts", label: "Charts", hint: "Prices & 7-day trends", icon: "chart" },
  { value: "social", label: "Social", hint: "Crowd sentiment", icon: "chat" },
  { value: "fun", label: "Fun", hint: "A daily crypto meme", icon: "smile" },
];

export const EMPTY_PREFERENCES = { interested_assets: [], investor_type: null, content_types: [] };

export const isOnboarded = (p) =>
  Boolean(p && p.interested_assets?.length && p.investor_type && p.content_types?.length);

export const investorLabel = (v) => INVESTOR_TYPES.find((o) => o.value === v)?.label;
