# Bellproof plan

Think of a strict friend who reads your post before you send it.

## Big picture

1. You give an idea, or the app suggests one from your public GitHub work.
2. The app writes a draft.
3. A checker reads it sentence by sentence and asks "show me".
4. Each sentence gets a verdict, with the evidence beside it.
5. You read it, then press **Yes**, **Edit** or **No**.
6. Only Yes posts it. A **Copy** button is the backup.

## Build order

| Step | What you get |
|---|---|
| 1. Checker and its exam (**built**) | A score showing how often a false claim slips through |
| 2. Screen (**built**) | Weights and marks, evidence, Approve, Edit, Reject, Copy ([new look](look.md) since 26 December 2026) |
| 3. Phone (**built**) | The same page on your phone, at home |
| 4. Drafting (**built**) | Post ideas and drafts from your repos |
| 5. Posting (**built**, not yet tried with the real LinkedIn) | The post goes to LinkedIn |
| 6. Profile help (**built**) | Suggestions for your headline, About and skills, which you paste yourself |
| 7. Home (**built**) | Say what you want; it says what it understood and asks before it acts |
| 8. Jobs (**built**) | Paste a job, see what you can show, get a checked proposal, follow it to the end |
| 9. Finding jobs (**built**, not yet tried with a real Upwork sign-in) | Free public lists and Upwork, read only, by your own rules |

## Rules built in

- A person approves every post. No timer, no scheduling, no automatic retry. LinkedIn's [API terms](https://www.linkedin.com/legal/l/api-terms-of-use) forbid using the API to automate posting.
- The writing AI has no way to post. Only your click does.
- A proposal is never sent by the app, and nothing that costs money can be started from it.
- If the text changes, it is checked again and needs a new Yes.
- Profile files, keys and private words stay on your computer, never in this repository.
- The app never reads or stores your AI sign-in.
- "Backed" means the code supports it. It does not mean proven.

## The exam

- A list of claims from public repositories, including false ones.
- A person marks the right answers, without seeing the checker's.
- Main scores: false claims that pass, and true claims that get blocked.
- Also measured: whether search finds the right file, how often verdicts match, and whether splitting misses claims.
- Half is for practice and half stays locked for the final score.
- It starts with about 70 claims and should grow to about 250.

## Not in version 1

Scheduling, images, automatic post numbers, comments, other users, warnings when an old claim stops being true, interview questions.
