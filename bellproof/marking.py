"""You give the right answers here. The checker's answers are never shown."""

import webbrowser

from . import exam
from .evidence import MAX_FILE_BYTES, commit_sources, read_text, tracked_files

CHOICES = dict(zip("12345", exam.ANSWERS))

HELP = """
  1 backed        the code or a commit shows it, as strongly as it is said
  2 too strong    partly true, but it says more than the work shows
  3 not found     nothing shows it (also: true, but you cannot see it in the repo)
  4 contradicted  the work shows something different
  5 opinion       a feeling or plan, with no fact to check

  /word   search the repo          f       list files
  v path  read a file              c       list commits
  o       open repo in browser     s       skip
  b       go back one              q       quit (your answers are saved)
"""


def find(folder, word):
    """Plain text search in file order, so it does not steer you like a ranking would."""
    wanted = word.lower()
    hits = []
    for path in tracked_files(folder):
        text = read_text(folder / path)
        for number, line in enumerate((text or "").splitlines(), 1):
            if wanted in line.lower():
                hits.append({"place": path, "line": number, "text": line.strip()[:110]})
    hits += [{"place": c.ref, "line": 0, "text": c.text[:110]} for c in commit_sources(folder)
             if wanted in c.text.lower()]
    return hits


def search(folder, word, limit=30):
    hits = [f"  {h['place']}{':' + str(h['line']) if h['line'] else ''}: {h['text']}"
            for h in find(folder, word)]
    if len(hits) > limit:
        hits = hits[:limit] + [f"  ... {len(hits) - limit} more. Try a longer word."]
    return "\n".join(hits) or "  nothing found"


def show_file(folder, path, ask, say, page=40):
    # Only files git tracks, so a typed path cannot wander outside the repo.
    if path not in tracked_files(folder):
        say("  no such file (type f for the list)")
        return
    text = read_text(folder / path)
    if text is None:
        say(f"  cannot show it here (not text, or over {MAX_FILE_BYTES // 1000} KB)")
        return
    lines = text.splitlines()
    for start in range(0, len(lines), page):
        say("\n".join(f"{n:5} {line}" for n, line in enumerate(lines[start:start + page], start + 1)))
        if start + page < len(lines) and ask("  Enter for more, x to stop: ").strip() == "x":
            break


def ask_evidence(folder, ask, say):
    known = set(tracked_files(folder))
    commits = {c.ref.split()[1] for c in commit_sources(folder)}
    while True:
        said = ask("Which file or commit shows it? (path, 'commit abc1234', or Enter to skip): ")
        said = said.strip().replace("\\", "/")
        if not said or said in known:
            return said
        if said.startswith("commit ") and any(said.split()[1].startswith(c) for c in commits):
            return said
        say("  not in this repo. Type f to see names next time, or press Enter to skip.")


def save_answer(answers_file, claim, answer, evidence=""):
    exam.add_line(answers_file, {
        "id": claim["id"], "fingerprint": exam.fingerprint(claim["claim"]),
        "answer": answer, "evidence": evidence, "marked_at": exam.now(),
    })


def mark(claims, folders, answers_file, ask=input, say=print, open_url=webbrowser.open):
    done = exam.load_latest(answers_file, claims, "claim")
    todo = [c for c in claims if c["id"] not in done]
    say(f"{len(done)} of {len(claims)} marked already. {len(todo)} to go.")
    say(HELP)
    position = 0
    while position < len(todo):
        claim = todo[position]
        folder = folders[claim["repo"]]
        say("-" * 70)
        say(f"{position + 1}/{len(todo)}   repo: {claim['repo']}")
        say(f"\n    {claim['claim']}\n")
        said = ask("Your answer (h for help): ").strip()
        if said == "q":
            break
        if said == "h":
            say(HELP)
        elif said == "s":
            position += 1
        elif said == "b":
            position = max(0, position - 1)
        elif said == "o":
            open_url(f"https://github.com/{claim['repo']}")
        elif said == "f":
            say("\n".join(f"  {p}" for p in tracked_files(folder)))
        elif said == "c":
            say("\n".join(f"  {c.ref}: {c.text.splitlines()[0][:100]}" for c in commit_sources(folder)))
        elif said.startswith("/") and len(said) > 1:
            say(search(folder, said[1:]))
        elif said.startswith("v "):
            show_file(folder, said[2:].strip().replace("\\", "/"), ask, say)
        elif said in CHOICES:
            answer = CHOICES[said]
            evidence = ""
            if answer in ("backed", "too_strong", "contradicted"):
                evidence = ask_evidence(folder, ask, say)
            save_answer(answers_file, claim, answer, evidence)
            position += 1
        else:
            say("  I did not get that. Type h for help.")
    total = len(exam.load_latest(answers_file, claims, "claim"))
    say(f"Saved. {total} of {len(claims)} marked. Answers are in {answers_file}")


def mark_posts(posts, gold_file, ask=input, say=print):
    done = exam.load_latest(gold_file, posts, "text")
    for post in posts:
        if post["id"] in done:
            continue
        say("-" * 70)
        say(f"\n{post['text']}\n")
        say("Type each single claim on its own line. Empty line when done. q quits.")
        claims = []
        while True:
            said = ask("  claim: ").strip()
            if said == "q":
                return
            if not said:
                break
            claims.append(said)
        if claims:
            exam.add_line(gold_file, {
                "id": post["id"], "fingerprint": exam.fingerprint(post["text"]),
                "claims": claims, "marked_at": exam.now(),
            })
    say("All posts are done.")
