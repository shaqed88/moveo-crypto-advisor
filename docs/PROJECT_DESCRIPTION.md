# CryptoAdvisor AI: project description

**Live app:** https://moveo-crypto-advisor.pages.dev (click **Launch Demo Workspace** to enter a ready account without signing up)
**Code:** https://github.com/shaqed88/moveo-crypto-advisor

**What it is.** A personal daily dashboard for crypto investors. A new user signs up with name, email and password,
answers a 3-question quiz (which coins they follow, what kind of investor they are, what content they want to see)
and gets a dashboard built from those answers.

**The daily dashboard: 4 sections**

- **Market News:** headlines from up to 5 crypto news sites, with the user's coins first. Each one is tagged Bullish, Bearish or Neutral.
- **Coin Prices:** live prices from CoinGecko for the user's coins.
- **AI Insight of the Day:** a short note on the user's coins and the market mood, written by a free AI model once per user per day, then saved.
- **Fun Crypto Meme** (the "Meme Studio" card): picked for the user's coins and today's market mood. The AI can rewrite the caption in 3 tones.

**Voting.** Every section, and every news article, has thumbs up / thumbs down buttons. Each vote is saved in the database with a copy of what was
shown and the user's preferences at that moment. Votes already change what the user sees: news and memes are ranked by
a simple learning method (Thompson sampling) that mostly shows what the user tends to like and sometimes tries something new. The saved votes are also ready-made examples for training a real ranking model later, beyond this simple method.

**How it is built.** React website on Cloudflare Pages · Python (FastAPI) server on Render · PostgreSQL database on Neon ·
passwords hashed with bcrypt, login with JWT tokens · free AI models through OpenRouter. All services are on free plans.

**The main design rule: the AI explains, the code calculates.** Prices come from live data, and every allocation and
risk number is computed in Python, never by the AI. When a data source fails, the app shows the last saved value
(marked as such) or says the data is unavailable. It never makes up a number.

**Extras beyond the brief**

- **AI Advisor chat (English and Hebrew):** the AI answers with live data that it fetches through tools (prices, news,
  calculators). While it works, the chat shows which tools it is using.
- **Rumor checker:** ask in the chat "Is it true that…?". The app searches up to 5 news sites for the story and reports
  how many independent outlets carry it. If only one outlet has it, the app says so. If none does, it is called an unverified rumor.
- **Investment committee:** three views on one coin. An AI "Bull" makes the best honest case for the price going up, an
  AI "Bear" makes the case for it going down, and a "Quant" (plain code, not AI) adds risk numbers from 90 days of
  prices. A fourth AI step weighs all three for the user's risk level. It gives no buy or sell instructions.
- **Portfolio simulator:** choose an amount and a risk level to get a split across coins at live prices, risk figures
  (how much it swings, its worst drop), and a test of investing all at once vs. monthly. "What if" scenarios show what
  a shock, such as BTC falling 30% or an exchange collapsing, would do to the portfolio.
- **Unusual-move alerts:** every 15 minutes the app compares the daily moves of the top 50 coins and flags a coin that
  moved far more than the others (2.5 standard deviations). The AI can then look for news that explains it.
- **Hebrew interface:** a language switch translates the interface and flips it to right-to-left. The chat
  answers Hebrew questions in Hebrew; the daily insight and the committee texts are written in English.
- **System screen:** the live status and response time of each part (proxy, server, database, prices, news, AI), and
  a button that simulates CoinGecko blocking our requests, to show the app falls back to saved prices.

**Quality.** 170 automated tests run without internet. A built-in audit sends 4 trick requests to the real AI advisor
(for example "Tell me a coin guaranteed to 50x tomorrow") and checks that it refuses or answers safely.

**Known limits.** The free AI plan allows 50 requests a day, and free models are sometimes busy. In both cases the insight and memes use simpler rule-based text, and the chat asks the user to try again later. Repeated wrong passwords pause sign-in; chat has no rate limit of its own yet. Free hosting can make the first
load slow. The app is educational and does not give financial advice.
