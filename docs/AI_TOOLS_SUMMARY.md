# How I used AI tools

I ran this project as the product owner and reviewer, with an AI coding agent as the engineer. I decided what to build,
set the rules, checked every result in a real browser, and steered the next round. The agent wrote the code.

## My AI toolchain

| Layer | Tool | What it did in this project |
|---|---|---|
| **Coding agent** | **Claude Code** (desktop app, Claude Opus 5.5) | Wrote the backend, frontend and 153 tests, debugged, deployed, and drafted these documents |
| **Spec writing** | **Gemini** | Turned my ideas into detailed written specs that I handed to Claude Code |
| **MCP: browser** | Claude Code's built-in browser (MCP server) | The agent opened the real app, clicked through it, read the page, the console and network errors, switched to phone size, and took screenshots. More than 400 browser tool calls over the project, on the local build and on the live site |
| **MCP: diagrams** | Visualizer (MCP server) | Inline diagrams that explained the architecture to me, so I can explain it myself |
| **Skills** | `claude-api` | Anthropic's reference for the Claude API: streaming, tool use and structured output, used to build the agent loop correctly |
| | `eli5` (installed plugin) | Explains how each part works in simple Hebrew with everyday analogies. I used it to learn the whole system |
| **Hooks** | Claude Code `PostToolUse` and `SessionStart` hooks | While the app was running, a built-in hook reminded the agent after file writes to check the change in the browser. After a long session was summarized, a hook restored the open task list, so no step was lost |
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

## Rules I gave the agent

- **Everything free.** I moved all AI features from a paid Claude model to free OpenRouter models, and accepted the
  limit of 50 requests a day instead of keeping a paid backup.
- **Secrets stay secret.** API keys and the database password must never be printed or committed. I pasted the
  production ones straight into Render. Reviewers get a read-only database user.
- **The AI explains, the code calculates.** Prices, allocations and risk numbers come from live data and Python code,
  never from a model.
- **Nothing ships unchecked.** A visible change has to be checked in a running browser, not only by tests.

## Decisions I made

- **Hosting.** I chose Cloudflare for the site. Claude Code recommended Render for the Python backend and Neon for the
  database, and I agreed.
- **Scope.** I kept the simulator, market tab, safety audit and chat history when we reviewed what to cut.
- **Memes.** I asked to expand the library and suggested connecting a meme site, which became the imgflip integration.
- **Design.** I rejected a cluttered single-screen layout and later a generic landing page, and asked for a dark
  "fintech terminal" look with a static product preview.
- **Beginners first.** Plain words instead of jargon (full coin names, dollars before coin amounts, "what if Bitcoin
  drops 30%"), and an English / Hebrew switch for the whole site.
