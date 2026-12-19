# How I used AI

I treated AI as part of an engineering system, not as a chat window. A coding agent (Claude Code) wrote the code. Around it
I set up specs, context, tools, automated checks and review, so that its output was tested before it counted as done.

I was the product owner: I decided what to build, set the constraints, reviewed the running app and directed every round.

## 1. The setup: what each AI layer was responsible for

| Layer | Tool | Responsibility |
|---|---|---|
| **Specification** | Gemini | Turned my ideas into detailed written specs: scope, data shapes, limits |
| **Implementation** | Claude Code (Claude Opus 5.5) | Planned and wrote the React frontend, the FastAPI backend, the database layer, the tests and the draft documentation |
| **Verification** | MCP: browser server | Let the agent open the app, click, type, and read the page, the console and the network traffic. More than 400 calls, on the local build and the live site, in desktop and phone sizes |
| **Diagrams** | MCP: Visualizer | Drew the system structure inside the conversation |
| **API knowledge** | Skill: `claude-api` | Reference for the agent loop: streaming, tool use, structured output |
| **Code review** | Skill: `code-review` | Read the backend looking for real failure cases |
| **Design review** | Skill: `impeccable` | Checked contrast, tap-target size and generic "AI-made" patterns |
| **Understanding** | Skill: `eli5` | Explained every layer to me in plain Hebrew, so I can defend each decision |

## 2. Context engineering: what the agent knows, and when

An agent is only as accurate as its context. The work took several days and long sessions, so I managed context on purpose:

- **Specs per feature.** Each round started from a written spec with explicit limits, including what must not break: the
  login, the API, the routing and the existing tests.
- **Persistent project memory.** Decisions, architecture and my rules were saved and loaded again in later sessions.
- **Skills on demand.** Expert knowledge was loaded only for the task that needed it.
- **Hooks.** Claude Code's `SessionStart` hook restored the open task list when a long session continued. `PostToolUse`
  reminded the agent to check the running app after editing a file.

## 3. The development loop

1. **Spec.** I define the feature and its limits.
2. **Plan and build.** The agent reads the existing code, plans the change and implements it.
3. **Automated tests.** 165 tests run without internet: scripted AI replies, simulated network and a temporary database.
   They give the same result every time and use no AI quota.
4. **Browser check.** The agent uses the app like a real user and reads the console and network for errors.
5. **My review.** I go over the running app and decide: accept, change or reject.
6. **Ship.** A push to GitHub deploys the site and the server. Key flows are then checked again on the live site.

## 4. Where the AI's output was not enough

- **A bug that passed the tests.** On the live site I found that onboarding failed. The site sent back a currency field, and
  the server's strict validation (`extra="forbid"`) rejected it. Unknown fields are still rejected: this one was declared
  explicitly, the site was corrected, and a regression test was added.
- **A recommendation I rejected.** Claude advised a paid model for the chat, because free ones are less reliable. I kept the
  project 100% free, and reliability was built in code: three models in line, retries and clear errors.
- **A free model that disappeared** from OpenRouter mid-project. The single model was replaced by an ordered list, with
  rule-based text behind it for the daily insight.

## 5. AI inside the product

The app has its own AI agents, built with the same approach: limited tools and checked output.

| Component | What it does | What controls it |
|---|---|---|
| **Advisor** | Chat agent with 11 tools over live data | Up to 6 tool rounds, validated inputs, saved run trace |
| **Market watcher** | Scans 50 coins in the background every 15 min | At most 4 AI calls a day, and none when no news matches |
| **Committee** | Bull and Bear agents argue, a Chief agent decides | Fixed, validated output. Risk numbers come from code |
| **Red team** | 4 trick prompts test the real advisor on demand | Code checks and a separate AI judge |
| **Vote learning** | Ranks news and memes by the user's thumbs up / down votes (Thompson sampling) | Each vote saves what the user saw and their preferences, so it can serve as training data later |
