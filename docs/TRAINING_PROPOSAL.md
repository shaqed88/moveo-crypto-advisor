# Bonus: how feedback could train better recommendations

This is a proposal. Section 1 describes what already runs; sections 2 to 5 are not implemented.

## 1. What is stored today

Each thumbs up / thumbs down is one row in `feedback_votes`, unique per user, section and item:

| Field | Example | Why it matters for training |
|---|---|---|
| `section`, `item_id` | `meme`, `hodl-success` | What was judged: one news article, one meme, the day's insight or the day's prices |
| `vote` | `1` or `-1` | The label |
| `context_snapshot.item` | captions, coins, mood, model | The features, frozen as the user saw them |
| `context_snapshot.preferences` | assets, investor type, content types | Who the user was at that moment |
| `created_at`, `updated_at` | UTC timestamps | Lets us split training and test data by time |

The snapshot matters because news and preferences change. Without it, an old vote could not be used as a training example.

A simple learner already uses these votes. For every coin, topic and section it keeps a count of likes and dislikes per
user, and ranks news and memes with Thompson sampling, plus 15% random exploration. It works from the first
vote, but it learns each user separately and cannot transfer what it learned between similar users.

## 2. What I would add to the data first

1. **Impressions.** Log everything that was shown, with its position. Today only votes are stored, so "saw it and
   ignored it" looks the same as "never saw it".
2. **The probability that each item was shown.** This allows a new ranking to be evaluated on old data.
3. **Prompt version** for each AI text, next to the model name that is already stored.
4. **Interface language** (English or Hebrew), because the same item can be liked in one language and not the other.

## 3. Training the recommender

1. **Export nightly** into a training table with pseudonymous user ids: one row per impression, joined with its vote if there is one.
2. **Split by time:** train on older weeks and test on the newest, so the model never sees the future.
3. **Start with a simple shared model,** such as logistic regression or gradient-boosted trees, predicting the chance
   of a thumbs up from user features and item features. It must beat the current learner to be worth deploying.
4. **Keep the current learner on top** for personal taste, and for new users start from the average of users with the same quiz answers.

## 4. Improving the AI text

1. **Prompts first.** Compare prompt versions by their thumbs-up rate, and add well-rated insights as examples in the prompt. This is cheap and reversible.
2. **Fine-tuning later,** once there are thousands of rated texts. Votes are single likes or dislikes rather than
   side-by-side comparisons, so a method built for that (KTO) fits better than DPO, which needs pairs.

## 5. Releasing it safely

- **Offline check:** ranking quality on the newest weeks, compared with the current learner.
- **A/B test:** a small share of users first, measuring thumbs-up rate and return visits, with a quick rollback.
- **Popularity is not truth.** People may like overconfident predictions. Every new version must also pass the
  guardrail audit (no guaranteed returns, no invented prices), and a failure blocks release whatever the thumbs-up rate is.
- **Avoid a bubble:** keep some exploration, and watch how varied the content is.
- **Privacy:** no names or emails in training data, and a deleted user's votes are removed from the next export.

**Suggested order:** impressions first, then the shared model, then prompt testing, then fine-tuning only if the first steps stop helping.
