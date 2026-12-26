# Bellproof

A helper for LinkedIn posts that asks "show me" before anything goes out.

The goal: it drafts a post, checks each sentence against your public GitHub work, shows the evidence, and posts only after you say yes.

**Status:** step 1 of 5. The checker and its exam work. There is no drafting, review screen or posting yet. See [the plan](docs/plan.md).

**No score yet.** The exam has 72 claims, but the right answers are not all marked, so there is no number to show.

## How it checks a sentence

1. **Cut** the text into single claims.
2. **Search** the repo's files and commits for the words in each claim.
3. **Ask an AI** for a verdict and a quoted line.
4. **Plain code checks the AI:** is the quote really there? Are the numbers and names there? If not, the claim is blocked.

| Verdict | Meaning |
|---|---|
| backed | the work shows it (this does not mean proven) |
| too strong | partly true; a softer wording is offered |
| not found | nothing shows it |
| contradicted | the work shows something else |
| opinion | a feeling or plan, nothing to check |
| user confirmed | you listed it in `data/confirmed.txt`; the code does not show it |

## How to run it

You need Python 3.10 or newer, Git, and one of:

- [Claude Code](https://claude.com/claude-code), signed in (the default), or
- [Ollama](https://ollama.com) with the `qwen3:4b` model (runs on your own computer).

Nothing else to install. Run these from the project folder.

Check a sentence against a public repo:

```powershell
python -m bellproof check "My tool stores notes in SQLite." --repo owner/name
```

Add `--backend ollama` to use the local model. Local models load your graphics card and memory; if your graphics driver is unstable, this can crash the computer, so save your work first.

## The exam

**1. You give the right answers.** The checker's answers are never shown while you do this. Quit any time; it carries on where you left off.

```powershell
python -m bellproof mark
```

**2. The checker takes the exam.** It saves as it goes. `--batch 10` stops after 10 AI calls; run it again to continue.

```powershell
python -m bellproof run --batch 10
```

**3. See the score.**

```powershell
python -m bellproof score
```

The two numbers that matter most:

- **False claims that pass.** A lie that got through.
- **True claims blocked.** A checker that says no to everything is useless.

Each comes with a 95% range, because 72 claims is a small exam.

The claims are split in two. Tune the checker on the **practice** half. Open the **locked** half only for a final score (`run --half locked`, then `score --half locked`). Every locked score is written to a log.

Optional: `python -m bellproof mark-posts` asks you to list the claims in a few short posts, and `score --splitting` then measures how many the splitter misses.

## Limits

- It does not check who wrote the code, or whether a repo is a fork.
- Search is by keyword, so it can miss evidence that uses different words.
- The number and name checks are simple rules. They can block a true claim.
- Text from a repo goes to the AI you pick. Claude gets no tools, so text hidden in a repo cannot make it do anything, but it could still sway a verdict.

## Tests

The tests use a pretend AI, so they call no model and need no sign-in.

```powershell
python -m pip install pytest
```

```powershell
python -m pytest
```

## Why this name?

*Chosen on 26 December 2026.*

- The name comes from a story moment in One Piece. An explorer said a city of gold was real. He could not show it, so he was called a liar. Hundreds of years later a great bell rang, and people learned he had told the truth.
- "Bell" is that ring. "Proof" is what has to come first.
- In this app it works the same way: no proof, no ring. A sentence goes out only when something backs it, and only after you say yes.
