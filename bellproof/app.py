"""What the buttons on the page do. No web code in here (that is server.py)."""

import json
import threading
import time
from pathlib import Path

from . import backends, claims, drafting, exam, feeds, gigs, github, marking, profile, review
from .checker import Checker
from .desk import Desk
from .evidence import (RepoIndex, commit_sources, fetch_repo, head_of, parse_repo,
                       read_text, tracked_files)
from .jobs import Jobs
from .linkedin import LinkedIn, NotPosted, Unsure, post_url
from .store import APPROVED, POSTED, UNSURE, Refused, Store
from .upwork import Upwork
from .vault import WindowsVault

DATA = Path("data")
MAX_POST = 3000        # LinkedIn's limit for one post
REFRESH_SECONDS = 600  # how old our copy of a repo may be before we ask GitHub again


def whole_number(value):
    if isinstance(value, bool) or not str(value).isdigit():
        raise ValueError("That is not a valid number.")
    return int(value)


class App:
    def __init__(self, data=DATA, exam_dir=exam.EXAM_DIR, make_backend=backends.make_backend,
                 fetch=fetch_repo, list_repos=github.public_repos, linkedin=None,
                 fetch_jobs=feeds.fetch, upwork=None):
        self.data = Path(data)
        self.exam_dir = Path(exam_dir)
        self.store = Store(self.data / "app.db")
        self.jobs = Jobs()
        self.linkedin = linkedin or LinkedIn(WindowsVault())
        self.fetch_jobs = fetch_jobs
        self.desk = Desk(self, upwork or Upwork())
        self._make_backend = make_backend
        self._fetch = fetch
        self._list_repos = list_repos
        self._fetched = {}   # repo -> when we last asked GitHub
        self._indexes = {}   # (repo, version) list -> search index
        self._caches = {}
        self._files = threading.RLock()

    def close(self):
        self.jobs.wait(5)
        for cache in self._caches.values():
            cache.close()
        self.store.close()

    # ---- the AI and the repos ----

    def brain(self, model="haiku"):
        with self._files:
            if model not in self._caches:
                self._caches[model] = backends.Cached(
                    self._make_backend("claude", model), self.data / "cache.db")
            return self._caches[model]

    def folder(self, repo):
        """Our copy of a public repo, refreshed now and then."""
        parse_repo(repo)
        with self._files:
            fresh = time.monotonic() - self._fetched.get(repo, -1e9) < REFRESH_SECONDS
            root = self.data / "repos"
            if fresh:
                return self._fetch(repo, root=root)
            try:
                folder = self._fetch(repo, root=root, update=True)
            except RuntimeError as error:
                if not (root / repo / ".git").is_dir():
                    raise RuntimeError(f"Could not get {repo} from GitHub. Is it public, and is the laptop online?") from error
                folder = self._fetch(repo, root=root)  # offline: use the copy we have
            self._fetched[repo] = time.monotonic()
            return folder

    def look_at(self, repos, progress, facts=()):
        """Search index and exact version of each repo. `facts` are things you say about yourself."""
        folders = {}
        for number, repo in enumerate(repos):
            progress(f"Getting {repo}", number, len(repos))
            folders[repo] = self.folder(repo)
        versions = {repo: head_of(folder) for repo, folder in folders.items()}
        key = tuple(sorted(versions.items())) + tuple(facts)
        if key not in self._indexes:
            progress("Reading the files", 0, 0)
            index = RepoIndex.from_folders(folders)
            if facts:
                index = RepoIndex(index.sources + gigs.fact_sources(facts), index.file_list)
            self._indexes = {key: index}  # keep one, they are big
        return self._indexes[key], versions

    def confirmed(self):
        file = self.data / "confirmed.txt"
        return [l for l in file.read_text(encoding="utf-8").splitlines() if l.strip()] if file.exists() else []

    def check_against(self, text, repos, progress, ai_text="", job=""):
        self.refuse_private_words(text)  # before anything is sent to the AI
        index, versions = self.look_at(repos, progress, self.desk.facts())
        checker = Checker(index, self.brain(), repos, self.confirmed())
        return review.doubt_ai_opinions(review.check_text(text, checker, versions, progress, job), text, ai_text)

    # ---- private words ----

    def blocked_words(self):
        file = self.data / "blocked.txt"
        return [l.strip() for l in file.read_text(encoding="utf-8").splitlines() if l.strip()] if file.exists() else []

    def set_blocked_words(self, words):
        lines = list(dict.fromkeys(" ".join(l.split()) for l in str(words).splitlines() if l.strip()))
        short = [l for l in lines if len("".join(c for c in l if c.isalnum())) < 2]
        if short:
            raise ValueError("Each private word needs at least 2 letters.")
        (self.data / "blocked.txt").write_bytes("\n".join(lines).encode())
        return {"words": lines}

    def refuse_private_words(self, text):
        hits = drafting.blocked_in(text, self.blocked_words())
        if hits:
            raise ValueError(f"This text has a private word in it: {', '.join(hits)}. Take it out first.")

    # ---- settings ----

    def about_repos(self):
        return {"github": self.store.get("github", ""), "repos": self.store.get("repo_list", []),
                "chosen": self.store.get("chosen", [])}

    def set_github(self, name):
        name = str(name).strip().removeprefix("https://github.com/").strip("/@")
        found = self._list_repos(name)
        self.store.set("github", name)
        self.store.set("repo_list", found)
        return self.about_repos()

    def choose(self, repos):
        self.store.set("chosen", self.clean_repos(repos))
        return self.about_repos()

    def clean_repos(self, repos):
        if not isinstance(repos, list) or len(repos) > 10:
            raise ValueError("Pick between 1 and 10 repos.")
        for repo in repos:
            parse_repo(str(repo))
        return list(dict.fromkeys(str(r) for r in repos))

    # ---- drafts ----

    def clean_text(self, text):
        text = str(text).replace("\r\n", "\n").strip()
        if not text:
            raise ValueError("Write or paste something first.")
        if len(text) > MAX_POST:
            raise ValueError(f"That is {len(text)} characters. LinkedIn allows {MAX_POST}.")
        return text

    def draft_view(self, number):
        draft = self.store.draft(whole_number(number))
        check, job = draft["check"], self.jobs.view()
        sentences = check["sentences"] if check else [
            {"start": s, "end": e, "claims": [], "light": "", "softer": ""} for s, e in claims.spans(draft["text"])]
        return {
            "id": draft["id"], "kind": draft["kind"], "title": draft["title"], "text": draft["text"],
            "hash": draft["hash"], "repos": draft["repos"], "state": draft["state"],
            "ai": bool(draft["ai_text"]), "updated": draft["updated"], "posted_at": draft["posted_at"], "post_url": post_url(draft["post_ref"]),
            "checked": bool(check), "light": check["light"] if check else "",
            "sentences": [{**s, "text": draft["text"][s["start"]:s["end"]]} for s in sentences],
            "stops": self.stops(draft), "cautions": self.cautions(draft),
            "numbers": json.loads(draft["numbers"]) if draft["numbers"] else None, "compared": self.desk.compared(draft),
            "gig": self.gig_line(draft["gig"]), "job": self.job_of(draft, job),
        }

    def gig_line(self, number):
        """The job this text is for."""
        if not number:
            return None
        gig = self.store.gig(number)
        return {name: gig[name] for name in ("id", "title", "client", "url", "source")}

    @staticmethod
    def job_of(draft, job):
        mine = job and (job["ref"] == draft["id"] and job["kind"] in ("check", "draft")
                        or job["kind"] == "words" and job["result"] == draft["id"])
        return job if mine else None

    def stops(self, draft):
        """Plain reasons why this may not be approved yet."""
        hits = drafting.blocked_in(draft["text"], self.blocked_words())
        if hits:
            return [f"It has a private word in it: {', '.join(hits)}."]
        if not draft["check"]:
            return ["It has not been checked yet."]
        reds = sum(s["light"] == review.STOP for s in draft["check"]["sentences"])
        return [f"{reds} sentence{'s' if reds > 1 else ''} on red."] if reds else []

    def cautions(self, draft):
        return sum(s["light"] == review.CAUTION for s in draft["check"]["sentences"]) if draft["check"] else 0

    def new_draft(self, text, repos):
        repos = self.clean_repos(repos)
        number = self.store.add_draft(self.clean_text(text), repos)
        if repos:
            self.store.set("chosen", repos)
        return self.draft_view(number)

    def edit(self, number, text, seen, repos=None):
        draft = self.store.draft(whole_number(number))
        self.store.edit(draft["id"], self.clean_text(text),
                        draft["repos"] if repos is None else self.clean_repos(repos), str(seen))
        return self.draft_view(number)

    def check(self, number):
        draft = self.store.draft(whole_number(number))
        if draft["state"] not in ("held", "approved", "rejected"):
            raise Refused("This post is finished. Start a new one.")
        if not draft["repos"] and not self.desk.facts():
            raise ValueError("Pick at least one repo to check against.")

        self.jobs.start("check", draft["id"], lambda job: self.run_check(draft, job))
        return self.draft_view(number)

    def run_check(self, draft, job):
        check = self.check_against(draft["text"], draft["repos"], job.progress, draft["ai_text"],
                                   self.desk.client_words(draft["gig"]))
        if not self.store.save_check(draft["id"], draft["text"], draft["repos"], check):
            raise ValueError("You changed the text while it was being checked. Check it again.")

    # ---- ideas and first drafts ----

    def ideas_view(self):
        job = self.jobs.view()
        return {"ideas": self.store.get("ideas", []), "words": self.blocked_words(),
                "job": job if job and job["kind"] in ("ideas", "draft") else None}

    def used_topics(self):
        """Everything already written about, so topics do not come back."""
        return [d["title"] or d["start"] for d in self.store.drafts()] + self.store.get("ideas_shown", [])

    def suggest(self, repos):
        repos = self.clean_repos(repos)
        if not repos:
            raise ValueError("Pick at least one repo to look for ideas in.")
        self.store.set("chosen", repos)

        def work(job):
            folders = {}
            for number, repo in enumerate(repos):
                job.progress(f"Getting {repo}", number, len(repos))
                folders[repo] = self.folder(repo)
            job.progress("Looking for things worth telling")
            ideas = drafting.suggest(folders, self.used_topics(), self.brain("sonnet"))
            if not ideas:
                raise ValueError("No new idea came up this time. Pick other repos, or type your own.")
            self.store.set("ideas", ideas)
            self.store.set("ideas_shown", ([i["title"] for i in ideas] + self.store.get("ideas_shown", []))[:40])

        self.jobs.start("ideas", "ideas", work)
        return self.ideas_view()

    def write_draft(self, idea, repos, title=""):
        idea, title = " ".join(str(idea).split()), " ".join(str(title).split())[:120]
        repos = self.clean_repos(repos)
        if not 5 <= len(idea) <= 1000:
            raise ValueError("Describe your idea in a sentence or two.")
        if not repos:
            raise ValueError("Pick at least one repo, so there is something to write from.")
        self.refuse_private_words(idea)
        self.store.set("chosen", repos)

        def work(job):
            index, _ = self.look_at(repos, job.progress)
            job.progress("Writing a first draft")
            voice = [d["text"] for d in self.store.rows(
                "SELECT text FROM drafts WHERE kind = 'post' AND state = 'posted' ORDER BY posted_at DESC LIMIT 2")]
            post = self.clean_text(drafting.write(idea, index, self.brain("sonnet"), voice))
            number = self.store.add_draft(post, repos, title=title or idea[:120], ai_text=post)
            job.ref = number  # from here on the page can show the draft
            self.run_check(self.store.draft(number), job)

        self.jobs.start("draft", "ideas", work)
        return self.ideas_view()

    def use_softer(self, number, start, seen):
        """Swap one sentence for its softer wording. The new text needs a new check."""
        draft = self.store.draft(whole_number(number))
        if draft["text"] != seen or not draft["check"]:
            raise Refused("The text changed. Check it again first.")
        for sentence in draft["check"]["sentences"]:
            if sentence["start"] == start and sentence["softer"]:
                text = draft["text"][:start] + sentence["softer"] + draft["text"][sentence["end"]:]
                return self.edit(number, text, seen)
        raise ValueError("There is no softer wording for that sentence.")

    def confirm(self, number, claim, seen_hash):
        draft = self.store.draft(whole_number(number))
        if not draft["check"] or draft["hash"] != seen_hash:
            raise Refused("The text changed. Check it again first.")
        check = review.confirm(draft["check"], claim)
        if claim not in self.confirmed():
            with (self.data / "confirmed.txt").open("a", encoding="utf-8", newline="\n") as out:
                out.write(" ".join(claim.split()) + "\n")
        self.store.save_check(draft["id"], draft["text"], draft["repos"], check)
        return self.draft_view(number)

    def approve(self, number, seen_hash, cautions_ok=False):
        draft = self.store.draft(whole_number(number))
        stops = self.stops(draft)
        if stops:
            raise Refused("Not yet: " + " ".join(stops))
        if self.cautions(draft) and cautions_ok is not True:
            raise Refused("Some sentences are on amber. Say yes to them first.")
        self.store.approve(draft["id"], str(seen_hash))
        return self.draft_view(number)

    def reject(self, number):
        self.store.reject(whole_number(number))
        return self.draft_view(number)

    def mark_posted(self, number):
        draft = self.store.draft(whole_number(number))
        self.refuse_private_words(draft["text"])
        self.store.mark_posted(draft["id"])
        if draft["gig"]:
            self.desk.sent(draft)
        return self.draft_view(number)

    def post(self, number, seen_hash, visible_to):
        """The only place that posts. It needs your click, and it tries once."""
        draft = self.store.draft(whole_number(number))
        if self.stops(draft):
            raise Refused("Not yet: " + " ".join(self.stops(draft)))
        self.store.start_posting(draft["id"], str(seen_hash))
        try:
            post_ref = self.linkedin.post(draft["text"], visible_to)
        except NotPosted as error:
            self.store.end_posting(draft["id"], APPROVED)
            raise ValueError(f"Nothing was posted. {error}")
        except Unsure as error:
            self.store.end_posting(draft["id"], UNSURE)
            return {**self.draft_view(number), "note": str(error)}
        except BaseException:
            self.store.end_posting(draft["id"], UNSURE)
            raise
        self.store.end_posting(draft["id"], POSTED, post_ref)
        return self.draft_view(number)

    def settle(self, number, is_there):
        """You looked on LinkedIn: is the post there or not?"""
        draft = self.store.draft(whole_number(number))
        if draft["state"] != UNSURE:
            raise Refused("There is nothing to settle here.")
        self.store.end_posting(draft["id"], POSTED if is_there is True else APPROVED)
        return self.draft_view(number)

    def delete(self, number):
        self.store.delete(whole_number(number))
        return {}

    # ---- your LinkedIn profile: read from your own file, changed by your own hand ----

    def profile_view(self):
        job = self.jobs.view()
        mine = self.store.get("profile")
        return {
            "profile": mine, "repos": self.store.get("chosen", []),
            "sections": [{"id": key, "name": name, "now": now} for key, name, now in profile.sections(mine)] if mine else [],
            "better": self.store.get("profile_better", []), "why": self.store.get("profile_why", ""),
            "skills": self.store.get("profile_skills"), "kept": self.store.get("skills_kept", []),
            "job": job if job and job["kind"] == "profile" else None,
        }

    def add_profile_file(self, name, raw):
        found = profile.read_file(name, raw)
        self.store.set("profile", {**profile.EMPTY, **self.store.get("profile", {}), **found})
        self.store.set("profile_better", [])
        self.store.set("profile_skills", None)
        return self.profile_view()

    def forget_profile(self):
        for name in ("profile", "profile_better", "profile_why", "profile_skills", "skills_kept"):
            self.store.run("DELETE FROM settings WHERE name = ?", (name,))
        self.store.run("DELETE FROM drafts WHERE kind = 'profile'")
        return self.profile_view()

    def improve_profile(self, repos):
        mine, repos = self.store.get("profile"), self.clean_repos(repos)
        if not mine:
            raise ValueError("Give me your profile file first.")
        if not repos:
            raise ValueError("Pick at least one repo, so your real work can be used.")
        self.refuse_private_words(profile.as_prompt(mine))
        self.store.set("chosen", repos)

        def work(job):
            index, _ = self.look_at(repos, job.progress)
            job.progress("Comparing your skills with your code")
            self.store.set("profile_skills", profile.skills_report(mine["skills"], index))
            job.progress("Writing better text")
            better, why = profile.suggest(mine, {repo: self.folder(repo) for repo in repos}, self.brain("sonnet"))
            self.store.set("profile_better", better)
            self.store.set("profile_why", why)

        self.jobs.start("profile", "profile", work)
        return self.profile_view()

    def check_section(self, section, which):
        """Open one part, as it is now or as suggested, in the same checker as a post."""
        view = self.profile_view()
        if which == "better":
            part = next((b for b in view["better"] if b["id"] == section), None)
            text = part["text"] if part else ""
        else:
            part = next((s for s in view["sections"] if s["id"] == section), None)
            text = part["now"] if part else ""
        if not text:
            raise ValueError("There is no text to check there.")
        text = self.clean_text(text)
        number = self.store.add_draft(text, self.store.get("chosen", []), kind="profile",
                                      title=f"{part['name']} ({'suggested' if which == 'better' else 'as it is now'})",
                                      ai_text=text if which == "better" else "")
        return self.check(number)

    def keep_skill(self, skill, keep):
        mine = self.store.get("profile") or profile.EMPTY
        if skill not in mine["skills"]:
            raise ValueError("That skill is not in your profile file.")
        kept = [s for s in self.store.get("skills_kept", []) if s != skill] + ([skill] if keep is True else [])
        self.store.set("skills_kept", kept)
        return self.profile_view()

    # ---- the exam: the checker's answers must never appear in here ----

    @property
    def answers_file(self):
        return self.exam_dir / "answers.jsonl"

    def exam_list(self):
        every = exam.load_claims(self.exam_dir)
        done = exam.load_latest(self.answers_file, every, "claim")
        return {"claims": [
            {"id": c["id"], "repo": c["repo"], "claim": c["claim"],
             "answer": done.get(c["id"], {}).get("answer", ""),
             "evidence": done.get(c["id"], {}).get("evidence", "")} for c in every]}

    def exam_claim(self, claim_id):
        found = next((c for c in exam.load_claims(self.exam_dir) if c["id"] == claim_id), None)
        if not found:
            raise KeyError("That question does not exist.")
        return found

    def exam_places(self, claim_id):
        folder = self.folder(self.exam_claim(claim_id)["repo"])
        return {"files": tracked_files(folder),
                "commits": [{"ref": c.ref, "text": c.text.splitlines()[0][:140]} for c in commit_sources(folder)]}

    def exam_search(self, claim_id, words):
        words = str(words).strip()
        if len(words) < 2:
            raise ValueError("Type at least 2 letters to search.")
        return {"hits": marking.find(self.folder(self.exam_claim(claim_id)["repo"]), words)[:60]}

    def exam_file(self, claim_id, path):
        folder = self.folder(self.exam_claim(claim_id)["repo"])
        if path not in tracked_files(folder):
            raise KeyError("No such file in this repo.")
        text = read_text(folder / path)
        return {"path": path, "text": "This file cannot be shown here." if text is None else text}

    def exam_answer(self, claim_id, answer, evidence=""):
        claim = self.exam_claim(claim_id)
        if answer not in exam.ANSWERS:
            raise ValueError("Pick one of the five answers.")
        if evidence:
            places = self.exam_places(claim_id)
            if evidence not in places["files"] and evidence not in [c["ref"] for c in places["commits"]]:
                raise ValueError("That file or commit is not in this repo.")
        with self._files:
            marking.save_answer(self.answers_file, claim, answer, evidence)
        return self.exam_list()
