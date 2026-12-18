# How I used AI tools

## Tools

| Tool | Used for |
|---|---|
| **Claude Code** (Claude Opus 5.5) | Writing the code and tests, debugging, checking the app in a browser, deployment guidance, and drafting these documents |
| **Gemini** | Turning my ideas into detailed written specs for Claude Code |
| **OpenRouter free models** | Part of the product itself, not a development tool |

Claude Code wrote almost all of the code. My part was deciding what to build, setting the constraints, reviewing the
result on screen, and steering it.

## How we worked

I worked in rounds: I prepared a written spec, often with Gemini, Claude Code implemented it with tests, I looked at the running app, and the
next round started from what I wanted to change. I started on a conversational advisor before the official brief
arrived. When it came, we compared it with what existed and built the missing parts: the quiz, the daily dashboard,
the voting and the meme. I kept the earlier features as extras.

## Decisions I made

- **Everything must be free.** I moved all AI features from a paid Claude model to free OpenRouter models, and accepted the limit of 50 requests a day instead of keeping a paid backup.
- **Hosting.** I chose Cloudflare for the site. Claude Code recommended Render for the Python backend and Neon for the database, and I agreed.
- **Scope.** I kept the simulator, market tab, safety audit and chat history when we reviewed what to cut.
- **Memes.** I asked to expand the library and suggested connecting a meme site, which became the imgflip integration.
- **Design.** I rejected a cluttered single-screen layout and later a generic landing page, then simplified the landing page again, and finally asked for a dark "fintech terminal" look with a static product preview.
- **Beginners first.** I asked for plain words instead of jargon (full coin names, dollars before coin amounts, "what if Bitcoin drops 30%"), and for an English / Hebrew switch for the whole site.
- **Less is more.** I removed a developer panel ("How I got this": timings, cache, cost per answer). The brief did not ask for it, and it made the cards harder to read. The server still saves that data.

## Where the AI was wrong, and how it was caught

| Problem | How it was found | Fix |
|---|---|---|
| Saving the second onboarding step failed with "Extra inputs are not permitted" | I hit the error while using the app | The request was corrected |
| The daily insight stayed on "loading" for too long | I saw it on the dashboard | A quick rule-based preview appears first, and the AI text replaces it |
| The chat said it had checked 5 news feeds when only 3 had answered | A check on the live site | The agent must report only the feeds that answered |
| The automatic imgflip list included unsuitable memes | Reading the filtered list | A stricter name filter, with tests |
| An expected value in a stress-test test was wrong | The test failed and the sum was redone | The test was corrected |
| A meme template ("The Scroll of Truth") had our caption over the comic's own words | I saw it on the dashboard | Per-template text boxes, with text that shrinks to fit |
| In Hebrew mode some text broke: "!demo" showed reversed, a closed side panel slid across the screen | Checking every screen in Hebrew in a browser | Text-direction fixes and hiding the closed panel |

## What I learned

- A clear spec with constraints ("free only", "do not touch the login") gives much better results than a general request.
- AI output needs checking against the running app. Passing tests did not catch the slow insight.
- Models should not do the math, so in this app they explain numbers that the code calculates.
