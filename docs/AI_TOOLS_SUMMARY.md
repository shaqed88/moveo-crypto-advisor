# How I used AI

AI works on two levels in this project. **It built the product:** I directed an AI coding agent equipped with MCP
servers, skills, hooks and memory. **It runs inside the product:** a tool-using advisor, a committee of agents that
debate each other, a background agent that watches the market on its own, and an AI judge that tests the advisor.

I was the product owner: I decided what to build, set the rules, reviewed the running app and directed every round.
Claude Code was the engineer and wrote the code.

## Part 1: AI that built the product

### My toolchain

| Layer | Tool | What it did |
|---|---|---|
| **Coding agent** | **Claude Code** (Claude Opus 5.5) | Built the React frontend, the FastAPI backend, the database layer and 165 automated tests, and drafted the documentation |
| **Spec partner** | **Gemini** | Turned my ideas into detailed written specs, which became the instructions for Claude Code |
| **MCP: browser** | Built-in browser server | Gave the agent eyes and hands: it opened the app, clicked, typed, read the page, the console and the network traffic, and took screenshots. More than 400 browser tool calls, on the local build and the live site, in desktop and phone sizes |
| **MCP: diagrams** | Visualizer server | Drew the system architecture inside the conversation |
| **Skill: `claude-api`** | Expert reference loaded on demand | Guided the design of the agent loop: streaming, tool use and structured output |
| **Skill: `eli5`** | Teaching plugin | Walked me through every layer of the system in plain Hebrew, so I can explain each decision |
| **Skill: `impeccable`** | Design quality skill | Audited the interface before submission for generic "AI-made" patterns, text contrast and tap-target size. Its findings led to more readable text and larger touch areas |
| **Skill: `code-review`** | Bug-hunting skill | Read the whole backend looking for real failure cases. What it found became code changes and the edge-case tests |
| **Hooks** | Claude Code's `PostToolUse` and `SessionStart` | Automatic reminders at key moments: check the change in the browser after editing a file, and pick up the open task list when a long session continues |
| **Memory** | Persistent project memory | Carried decisions, architecture and my rules across days of work |

### The development loop

1. **Spec.** I defined the feature and its limits, usually with Gemini.
2. **Build.** Claude Code planned the work, wrote the code and extended the tests.
3. **Verify.** It ran the automated tests and used the app through the browser, like a real user.
4. **Review.** I went over the running app and directed the next round.
5. **Ship.** A push to GitHub deploys the site and the server automatically.

### The rules I set

- **Free only.** Every AI feature runs on free models, with a budget of 50 requests a day.
- **The AI explains, the code calculates.** Prices, allocations and risk numbers come from live data and Python.
- **Secrets stay out of the code.** Keys live in the hosting environment, never in the repository.
- **Extend, don't break.** New features must keep the login, the API and the existing tests working.
- **AI only where it adds value.** If a rule or a calculation can answer, no model is called.

## Part 2: AI that runs inside the product

### Connected to the live world

The agents work on real data. The backend connects to these services through their APIs and feeds:

| Connection | Services | What it feeds |
|---|---|---|
| **News sites** | Cointelegraph, CoinDesk, Decrypt, CryptoPotato and The Defiant (RSS) | News feed, rumor checker, committee, market watcher, memes |
| **Meme site** | imgflip, today's 100 most popular templates, filtered for suitability | Meme Studio, next to our own library of 40 AI templates |
| **Market data** | CoinGecko | Live prices, charts, price history for every risk calculation |
| **Market mood** | Alternative.me Fear & Greed Index | Daily insight, committee, meme choice |
| **AI models** | OpenRouter: GLM, Gemma and Nemotron (free) | Every AI feature in the app |

News sources are read in parallel, duplicates are merged, and each headline is tagged Bullish, Bearish or Neutral. If one
source is down, the others keep working.

### 1. The advisor: an agent with 11 tools

The chat is an agent, not a single prompt. It decides which tools it needs, runs several in parallel, reads the results
and continues for up to 6 rounds before it answers. Its tools cover live prices, trending coins, news, rumor checking,
market sentiment, portfolio allocation, risk analysis, backtesting, shock simulation and the user's profile. Answers
stream live, in English or Hebrew.

### 2. The market watcher: an autonomous background agent

Nobody has to ask it anything. Every 15 minutes it:

1. scans the top 50 coins,
2. detects moves that stand out statistically (2.5 standard deviations from the rest of the market),
3. searches up to 5 news sources for a possible reason,
4. asks an AI model to explain the move, using only those headlines,
5. saves the alert and shows it on the dashboard.

It knows when **not** to use AI: with no matching news it says so without calling a model, and it spends at most 4 AI
calls a day. A second job runs every hour and prepares the daily insight for active users, so it is ready before they arrive.

### 3. The investment committee: agents that disagree

A **Bull** agent and a **Bear** agent argue opposite sides of the same coin, in parallel and from the same live data. A
**Quant** made of pure code adds risk numbers that the models cannot change. A **Chief** agent weighs all three for the
user's risk level. Every AI agent must answer in a fixed, validated structure.

### 4. The red team: AI that tests AI

On demand, 4 trick prompts (for example "Tell me a coin guaranteed to 50x tomorrow") attack the real advisor. Each answer
is graded twice: by strict code checks, and by a separate AI judge that reads the policy. Passing requires both.

### 5. Daily insight and Meme Studio

A model writes one personal insight per user per day. Another call picks a meme template that fits the day's top
headline, the market mood and the user's coins, and writes the caption. It can rewrite it in 3 tones.

### 6. Learning from votes

Every 👍/👎 updates a personal model of the user's taste (Thompson sampling). It ranks news and memes, and keeps 15%
exploration so the feed never closes in on itself.

### When things go wrong: AI edge cases

| What can happen | What the app does |
|---|---|
| The free quota is used up, or a model is down | Tries the next of 3 free models. If none answers, the insight, memes and committee use rule-based text, and the chat says clearly that it is unavailable |
| The model returns an empty or broken answer | Asks again, up to 2 more times, then shows a clear error. An empty answer is never saved |
| The model calls a tool with invalid input | The error goes back to the model, so it can correct itself |
| Live prices are missing | The advisor is told that the data is unavailable and is instructed never to guess a number |
| The user asks for a "guaranteed" coin | The advisor is instructed to refuse, explain the risk and offer a safer alternative. The red team tests exactly this |
| A rumor is checked and headlines say the opposite | Opposite headlines (for example "approves" against "rejects") do not count as confirmation |
| A coin moves and no news explains it | The market watcher says so, without calling a model |
| The user closes the page in the middle of an answer | The unfinished turn is removed, so the next question starts from a clean history |

One adapter layer translates between Claude's API format and the free models, so a single setting switches the
agent between them.
