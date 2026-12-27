# Bellproof

A helper for freelancers and builders that asks "show me" before anything goes out.

It writes LinkedIn posts, job proposals and profile text. It checks each sentence against your public GitHub work, shows the evidence, and nothing leaves before you say yes.

**Status:** posts, jobs and profile work. Nobody has yet tried it with a real LinkedIn or Upwork sign-in. See [the plan](docs/plan.md).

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

## Start it

You need Python 3.10 or newer, Git, and [Claude Code](https://claude.com/claude-code), signed in once. Nothing else to install.

- **Double-click `Bellproof.cmd`.** Your browser opens the app.
- Keep the black window open while you use it. Close it to stop.

Not on Windows? Run this in the project folder:

```powershell
python -m bellproof
```

## Home: just say it

Type what you want in your own words, or paste a job or a post. Bellproof says what it understood, and does it only after you press the button. Below that you see what waits for your yes, and news.

## Win a job

1. Open **Jobs**. Paste a job from any site, or press **I have no job yet** to look through free public job lists with your own rules.
2. You see what the client wants, and for each point the line in your work that shows it: all of it, partly, or not at all. Plain code also warns about usual scam signs, such as a fee you must pay.
3. Press **Write my proposal**. It goes through the same checker as a post.
4. Copy it and send it yourself. Bellproof never sends a proposal.
5. Paste what the client answers, and it drafts your reply.

Things your code cannot show, such as years of work, go under **Facts about me**. They count, but stay amber. Where jobs come from, how to connect Upwork, and what is locked: [docs/jobs.md](docs/jobs.md).

## Write a post

Open **Posts** and pick what you have: a text, an idea, or nothing yet.

1. With nothing yet, tick your public repos and press **Find 3 ideas**. Each idea shows the real line it rests on.
2. Press **Write this one**, or **Write a draft** for your own idea. The draft is checked straight away.
3. Fill the `[your words: ...]` gaps (press **Write it**). The AI leaves them where only you know the answer. A post with a gap cannot be approved.

- The AI may not invent numbers, feelings or experiences. If an opinion of its own slips in, it turns amber until you make it yours.
- Topics you already used or already saw do not come back (a simple word comparison, so it can miss some).
- **Private words:** list client or project names in Settings, under **Private words**. Plain code stops any text that has one, before it goes to the AI or out.

## Check a post

1. Paste your post and tick the public repos to look in.
2. Press **Check it**. Every sentence gets a weight and a mark:
   - **heavy, green mark**: backed, or your own opinion
   - **normal, amber mark**: too strong, or only you vouch for it
   - **thin, red mark**: nothing found, or the work says something else
3. The panel walks you through what is left, one at a time: use the softer words, change it, take it out, or vouch for it yourself. After "Use these words" and "Take it out" it checks again by itself; sentences that did not change use their saved answers.
4. Tap any sentence to see why, and **Show the line** for the evidence. A line with only links or hashtags has nothing to prove, so it does not block you. A hashtag for a technology your work does not show turns amber.
5. The panel turns green only when every sentence is green. Then press **Approve**. Your yes counts for those exact words only. Any change needs a new check.
6. Press **Copy text** and paste it into LinkedIn.
7. After a day or two, type in the views, reactions and comments you see there. After a few posts it tells you which did better than usual. LinkedIn gives these numbers to approved apps only, so Bellproof cannot fetch them.

If you reach your Claude plan limit, the app says so and keeps what it already checked.

## Better profile text

1. Open **Profile** and follow the steps to get your own file from LinkedIn ("Download your data"). Pick the zip on the laptop.
2. Press **Suggest better text**. You see what you have now next to the suggestion, and which skills your public code shows.
3. Check a text like a post. Office facts are not in your public code, so those turn red until you vouch for them.
4. Copy what you like and paste it into LinkedIn yourself. Bellproof cannot change your profile.

- Only headline, About, jobs, projects and skills are read. Messages, contacts, address and birthday are never opened or kept.
- That text goes to Claude when you ask for suggestions or a check.
- "Save to PDF" works too, but needs one free helper: `py -3 -m pip install pypdf`. It has no headline, and jobs come as one block.

## Post to LinkedIn (optional)

Copy always works. If you want a Post button, set up your own free LinkedIn app: [docs/linkedin.md](docs/linkedin.md). It uses the official API only. Your keys go in Windows Credential Manager. This part was tested with a pretend LinkedIn, not yet with the real one.

## On your phone

Open **Settings**, then **Phone**, turn it on, and scan the code. The laptop must stay on, because it does the work. Steps, what Windows may ask, and a free private way to use it away from home: [docs/phone.md](docs/phone.md).

## Who can open it

- The app listens on your own computer only, until you turn phone use on.
- A phone must be paired with a one-time code before it can see anything.
- A browser needs a key. The start command gives one to your browser.
- Other websites cannot read it or press its buttons (own address only, own page only, secret token).
- Your posts and settings stay in the `data/` folder, which Git ignores.
- What Claude sees: what you type or paste, your facts about you, and matching pieces of the public repos you picked.

## Settings

**Settings** is at the top right, on the laptop and on the phone. It holds Phone, LinkedIn, Upwork, Facts about me, Private words, Exam, and the bell: a soft ring when every fact is backed. The bell is off until you switch it on.

## Command line

Check a sentence without the page:

```powershell
python -m bellproof check "My tool stores notes in SQLite." --repo owner/name
```

Add `--backend ollama` to use a local model (`qwen3:4b` in [Ollama](https://ollama.com)). Local models load your graphics card and memory; if your graphics driver is unstable, this can crash the computer, so save your work first.

## The exam

**1. You give the right answers.** Open **Settings**, then **Exam**, and press the big buttons. The checker's answers are never shown there. Stop any time; it carries on where you left off. (`python -m bellproof mark` does the same in a terminal.)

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
- Text from a repo goes to the AI you pick. Claude gets no tools, so text hidden in a repo or a job cannot make it do anything, but it could still sway a verdict. The one exception is Upwork, where it gets reading tools only ([how](docs/jobs.md)).

## Tests

The tests use a pretend AI, so they call no model and need no sign-in.

```powershell
python -m pip install pytest pypdf
```

```powershell
python -m pytest
```

To click around with a pretend AI, open the link this prints:

```powershell
python -m tests.demo
```

## The look

Words your work backs are heavy, the others stay thin. Why, and since when: [docs/look.md](docs/look.md). The font is [Roboto Flex](https://github.com/google/fonts/tree/main/ofl/robotoflex), served by the app itself, under the [SIL Open Font License](bellproof/web/roboto-flex-OFL.txt).

## Why this name?

*Chosen on 26 December 2026.*

- The name comes from a story moment in One Piece. An explorer said a city of gold was real. He could not show it, so he was called a liar. Hundreds of years later a great bell rang, and people learned he had told the truth.
- "Bell" is that ring. "Proof" is what has to come first.
- In this app it works the same way: no proof, no ring. A sentence goes out only when something backs it, and only after you say yes.
