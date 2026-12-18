# How I used AI tools

I ran this project as the product owner and reviewer, with an AI coding agent as the engineer. I decided what to build,
set the rules, checked every result in a real browser, and steered the next round. The agent wrote the code.

## My AI toolchain

| Layer | Tool | What it did in this project |
|---|---|---|
| **Coding agent** | **Claude Code** (desktop app, Claude Opus 5.5) | Wrote the backend, frontend and 153 tests, debugged, deployed, and drafted these documents |
| **Spec writing** | **Gemini** | Turned my ideas into detailed written specs that I handed to Claude Code |
| **MCP: browser** | Claude Code's built-in browser (MCP server) | The agent opened the real app, clicked through it, read the page, the console and network errors, switched to phone size, and took screenshots. About 870 browser actions over the project, on the local build and on the live site |
| **MCP: diagrams** | Visualizer (MCP server) | Inline diagrams that explained the architecture to me, so I can explain it myself |
| **Skills** | `claude-api` | Anthropic's reference for the Claude API: streaming, tool use and structured output, used to build the agent loop correctly |
| | `eli5` (installed plugin) | Explains how each part works in simple Hebrew with everyday analogies. I used it to learn the whole system |
| **Hooks** | Claude Code `PostToolUse` and `SessionStart` hooks | After every file write, a hook told the agent to check the change in the browser before moving on. After a long session was summarized, a hook restored the open task list, so no step was lost |
| **Memory** | Claude Code persistent memory | Project facts and my rules (free only, never print secrets, reply in Hebrew) carried over between sessions |
| **In the product** | Free models on OpenRouter | The AI inside the app (chat, insight, memes, committee). Not a development tool |

## How I worked

Every feature went through the same loop:

1. **Spec.** I wrote what I wanted, usually with Gemini, including the limits ("free only", "do not touch the login").
2. **Build with tests.** Claude Code implemented it and ran the 153 offline tests.
3. **Check in a real browser.** Through the browser MCP the agent used the app like a user, in English and Hebrew, on
   desktop and phone sizes, and fixed what it found before showing me.
4. **My review.** I looked at the running app and decided what to change next.
5. **Deploy.** A push to GitHub deployed the site to Cloudflare. The agent then checked the live site.

I started on a conversational advisor before the official brief arrived. When it came, we compared it with what
existed and built the missing parts: the quiz, the daily dashboard, the voting and the meme. I kept the earlier
features as extras.

## Rules I gave the agent

- **Everything free.** I moved all AI features from a paid Claude model to free OpenRouter models, and accepted the
  limit of 50 requests a day instead of keeping a paid backup.
- **Secrets stay secret.** The agent never sees or prints API keys or the database password. I paste them straight into
  Render and Neon. Reviewers get a read-only database user.
- **The AI explains, the code calculates.** No number in the app comes from a model.
- **Nothing ships unchecked.** A change is done only after it was seen working in the browser.

## Decisions I made

- **Hosting.** I chose Cloudflare for the site. Claude Code recommended Render for the Python backend and Neon for the
  database, and I agreed.
- **Scope.** I kept the simulator, market tab, safety audit and chat history when we reviewed what to cut.
- **Memes.** I asked to expand the library and suggested connecting a meme site, which became the imgflip integration.
- **Design.** I rejected a cluttered single-screen layout and later a generic landing page, and asked for a dark
  "fintech terminal" look with a static product preview.
- **Beginners first.** Plain words instead of jargon (full coin names, dollars before coin amounts, "what if Bitcoin
  drops 30%"), and an English / Hebrew switch for the whole site.
- **Less is more.** I removed a developer panel ("How I got this": timings, cache, cost per answer). The brief did not
  ask for it, and it made the cards harder to read. The server still saves that data.
