# CryptoAdvisor AI: project description

**Live app:** https://moveo-crypto-advisor.pages.dev (click **Launch Demo Workspace** to enter without signing up)
**Code:** https://github.com/shaqed88/moveo-crypto-advisor

CryptoAdvisor AI is a personalized dashboard for crypto investors. A new user signs up, answers a short quiz (assets,
investor type, content types) and gets a daily dashboard built from those answers.

**The four dashboard sections**

- **Market News:** free RSS feeds from several crypto outlets, the user's coins first. If every feed is down, a static list is shown.
- **Coin Prices:** live CoinGecko prices for the coins the user chose.
- **AI Insight of the Day:** written by a free OpenRouter model once per user per day, then stored.
- **Fun Crypto Meme** (the "Meme Studio" card): matched to the user and the market mood.

Each section has 👍/👎 voting. A vote is stored with a snapshot of what was shown and the user's preferences, and it
already influences how news and memes are ranked for that user.

**How it is built**

| Layer | Choice | Why |
|---|---|---|
| Frontend | React, Vite, Tailwind on Cloudflare Pages | Fast static hosting; a small proxy keeps the API on the same origin, so no CORS setup |
| Backend | Python, FastAPI on Render | Validated inputs, async calls to several data sources, streaming chat |
| Database | PostgreSQL on Neon (SQLite locally) | Free, and the same code runs on both |
| Auth | bcrypt and JWT | Passwords are never stored as text; no session store needed |
| AI | Free OpenRouter models | Follows the free-tier requirement |

**The main design rule: the AI explains, the code calculates.** Prices come from live tools, and allocations and risk
figures are computed in Python. When a data source fails, the app shows the last cached value or says the data is
unavailable.

**Beyond the brief:** an advisor chat in English and Hebrew, a portfolio simulator with risk metrics and stress tests,
a Bull/Bear/Quant debate on a coin, unusual-move alerts, a rumor checker, and a System screen that shows live
component status and can simulate a CoinGecko rate limit.

**Quality:** 153 automated tests run offline, and a built-in audit sends adversarial prompts to the real agent.

**Known limits:** the free AI quota is 50 requests a day, after which the insight and memes fall back to rule-based text
and the chat says it is unavailable. Login and chat have no rate limiting yet. Free hosting can make the first
load slow. The app is educational and does not give financial advice.
