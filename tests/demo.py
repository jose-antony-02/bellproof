"""The real page with a pretend AI, for clicking around without using your Claude plan.

    python -m tests.demo

Words that act out a problem when they are in a post: LIMIT, MISSING, SIGNIN, BROKEN.
"""

import re
import sys
import tempfile
import time
from pathlib import Path

from bellproof import backends, claims, feeds
from bellproof.app import App
from bellproof.evidence import tokens
from bellproof.server import Doors, Server
from bellproof.upwork import NotConnected

from .fake_linkedin import Fake
from .fakes import make_repo, verdict


class PretendAI:
    name, model = "pretend", "pretend"

    def __init__(self, delay=0.6):
        self.delay = delay

    def ask(self, system, prompt, schema):
        time.sleep(self.delay)
        for word, error in (("LIMIT", backends.Pause("resets at 5pm")), ("BROKEN", backends.BackendError("odd answer")),
                            ("MISSING", backends.ClaudeMissing("not found")), ("SIGNIN", backends.NotSignedIn("no login"))):
            if word in prompt:
                raise error
        if "ideas" in schema["properties"]:
            repo = re.search(r'<repo name="([^"]+)"', prompt).group(1)
            return {"ideas": [
                {"title": "Why my notes app stops at a limit", "angle": "A small limit keeps a small tool small.",
                 "repo": repo, "quote": "Add note saving with a limit"},
                {"title": "One table was enough", "angle": "SQLite can hold a whole tiny tool.",
                 "repo": repo, "quote": "A tiny tool that stores notes in SQLite."},
                {"title": "A made-up idea", "angle": "It rests on nothing.", "repo": repo, "quote": "this line is not there"},
                {"title": "Testing the save button first", "angle": "The first test guards the first promise.",
                 "repo": repo, "quote": "Add note saving"}]}
        if "do" in schema["properties"]:
            said = re.search(r"<message>\n(.*)\n</message>", prompt, re.S).group(1)
            for word, do, say in (("budget", "answer_job", "I will compare this job with your work."),
                                  ("find", "find_jobs", "I will look for jobs that fit your rules."),
                                  ("post", "write_post", "I will write a post about that."),
                                  ("new", "status", "I will show you what is new.")):
                if word in said.lower():
                    return {"do": do, "topic": said[:80] if do == "write_post" else "", "say": say, "words": [], "repos": []}
            return {"do": "unclear", "topic": "", "say": "I can write posts, answer jobs and help with your profile.", "words": [], "repos": []}
        if "needs" in schema["properties"]:
            return {"title": "Small notes tool in SQLite", "client": "Mia's Bakery", "pay": "$300",
                    "needs": ["Store notes in SQLite", "Limit how many notes are kept", "Build an iPhone app"]}
        if "answers" in schema["properties"]:
            quotes = ["A tiny tool that stores notes in SQLite.", "Add note saving with a limit", ""]
            return {"answers": [{"id": n, "quote": quotes[int(n) - 1] if int(n) <= 3 else "", "shows": "all" if int(n) < 3 else "nothing",
                                 "why": "Your notes tool does this." if int(n) < 3 else "Nothing here is about iPhone."}
                                for n in re.findall(r'<need id="(\d+)"', prompt)]}
        if list(schema["properties"]) == ["text"]:
            return {"text": "You need notes that stay safe. My tiny tool stores notes in SQLite.\n\n[your words: your price]\n\n"
                            "How many notes do you save per day?"}
        if "headline" in schema["properties"]:
            return {"headline": "Data analyst who builds small tools in Python and SQLite",
                    "about": "I built a tiny tool that stores notes in SQLite.\n\n[your words: what you like about this work]",
                    "why": "It starts with something you built.", "experience": [
                        {"id": "job1", "text": "I made 12 reports for the sales team."}, {"id": "job9", "text": "Not yours."}]}
        if "post" in schema["properties"]:
            return {"post": "My tiny tool stores notes in SQLite.\n\n[your words: why you made it]\n\n"
                            "It fully keeps notes with a limit in the app. I love small tools."}
        if "claims" in schema["properties"]:
            return {"claims": claims.sentences(re.search(r"<post>\n(.*)\n</post>", prompt, re.S).group(1))}
        return self.judge(prompt)

    def judge(self, prompt):
        claim = re.search(r"<claim>(.*)</claim>", prompt, re.S).group(1)
        if re.search(r"\b(love|enjoy|enjoyed|think|feel)\b", claim, re.I):
            return verdict("opinion", reason="A feeling.")
        best, words = "", set(tokens(claim))
        for line in prompt.split("<claim>")[0].splitlines():
            if not line.startswith("<") and len(words & set(tokens(line))) > len(words & set(tokens(best))):
                best = line.strip()
        if len(words & set(tokens(best))) < 2:
            return verdict("not_found", reason="Looked in the code, commits and README. Nothing shows this.")
        if re.search(r"\b(fully|all|every|always)\b", claim, re.I):
            return verdict("too_strong", best, softer=re.sub(r"\b(fully|all|every|always)\s*", "", claim).strip(),
                           reason="The work shows a part of this, not all of it.")
        return verdict("backed", best, reason="The words match this line.")


def pretend_repos(name):
    return [{"name": f"{name}/toy", "about": "Keeps notes", "fork": False, "language": "Python"},
            {"name": f"{name}/a-rather-long-repository-name", "about": "", "fork": False, "language": ""},
            {"name": f"{name}/someone-elses-code", "about": "", "fork": True, "language": ""}]


def pretend_jobs(name):
    if name == "Hacker News":
        raise RuntimeError("Hacker News did not answer.")
    return [feeds.job(name, f"https://jobs.example/{name.replace(' ', '')}/1", f"Python helper for a small shop ({name})", "Corner Shop",
                      "<p>We need a freelancer who knows Python and SQL.</p>", "$25 an hour", "Worldwide", True),
            feeds.job(name, f"https://jobs.example/{name.replace(' ', '')}/2", "Full-time Python lead", "Big Corp", "Python all day.", "", "USA")]


class PretendUpwork:
    """Connected after you ask twice, like someone who first forgets the steps."""

    def __init__(self):
        self.asked = 0

    def news(self):
        self.asked += 1
        if self.asked == 1:
            raise NotConnected("no")
        return [{"client": "Mia", "said": "Can you start on Monday?", "when": "today"}]

    def find(self, rules):
        return [{"source": "Upwork", "url": "https://www.upwork.com/jobs/~01", "title": "Clean up a Python script", "client": "Payment verified",
                 "pay": rules["lowest"] or "$30 an hour", "text": "Our Python script is slow. Please make it faster and add tests."}]


def make_app(folder, delay=0.6, exam_dir=None, toy=None, linkedin=None):
    folder = Path(folder)
    toy = toy or make_repo(folder / "toy")
    return App(folder / "data", exam_dir or folder / "exam", make_backend=lambda name, model=None: PretendAI(delay),
               fetch=lambda repo, root=None, update=False: toy, list_repos=pretend_repos,
               linkedin=linkedin or Fake().client(),
               fetch_jobs=pretend_jobs, upwork=PretendUpwork())


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    folder = Path(tempfile.mkdtemp(prefix="bellproof-demo-"))
    (folder / "exam").mkdir()
    lines = Path("exam/claims.jsonl").read_text(encoding="utf-8").splitlines()[:5]
    (folder / "exam" / "claims.jsonl").write_text("\n".join(lines), encoding="utf-8")
    fake = Fake()
    app = make_app(folder, linkedin=fake.client(3))
    doors = Doors(app.store)
    server = Server(app, doors, ("127.0.0.1", port))
    # A second address of this same computer plays the phone, so nothing goes on the real network.
    server.phone._find = lambda: [{"address": "127.0.0.2", "kind": "home"}, {"address": "127.0.0.3", "kind": "tailscale"}]
    print(f"{server.url}/open?t={doors.ticket()}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
