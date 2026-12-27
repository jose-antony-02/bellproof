"""The helper's desk: what you asked, your jobs, and what waits for you.

Nothing in here sends anything. A proposal goes through the same checker and needs the same yes as a post.
"""

import json
import re
import time
from datetime import datetime, timedelta, timezone

from . import feeds, gigs, talk
from .store import POSTED, Refused, now
from .upwork import ADD, LOGIN, NotConnected

FEED_SECONDS = 6 * 3600     # the lists ask for at most 4 visits a day
KEEP_DAYS = 30              # Upwork's rules: do not keep what their connection gave for longer
ANSWER_DAYS, NUMBERS_DAYS = 3, 2
STATES = ("open", "sent", "replied", "won", "lost")
NO_RULES = {"skills": [], "avoid": [], "freelance": True, "lowest": ""}
NOT_WORDS = {"HTML", "CSS", "Jupyter Notebook", "Wolfram Language", "Shell", "Batchfile"}
NUMBERS = ("views", "reactions", "comments")


def days_since(when):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(when)).days if when else 0


class Desk:
    def __init__(self, app, upwork):
        self.app, self.store, self.jobs, self.upwork = app, app.store, app.jobs, upwork

    # ---- talking ----

    def home(self):
        job = self.jobs.view()
        return {"github": self.store.get("github", ""), "understood": self.store.get("understood"),
                "waiting": self.waiting(), "news": self.news(), "upwork": self.store.get("upwork_on", False),
                "job": job if job and job["kind"] == "talk" else None}

    def ask(self, message):
        message = str(message).replace("\r\n", "\n").strip()
        if len(message) < 2:
            raise ValueError("Tell me what you want to do.")
        if len(message) > 20_000:
            raise ValueError("That is too long. Paste only the post or the job.")
        self.app.refuse_private_words(message)
        repos = [r["name"] for r in self.store.get("repo_list", []) if not r.get("fork")]
        self.store.set("understood", None)

        def work(job):
            job.progress("Reading what you wrote")
            found = talk.understand(message, repos, self.app.brain())
            found["repos"] = found["repos"] or self.repos_for(found["topic"] or message)
            self.store.set("understood", found)

        self.jobs.start("talk", "home", work)
        return self.home()

    def forget_ask(self):
        self.store.set("understood", None)
        return self.home()

    def repos_for(self, text):
        """Repos that fit this text, by plain word matching. Your last choice if nothing fits."""
        every = self.store.get("repo_list", [])
        return gigs.pick_repos(text, every) or self.store.get("chosen", [])[:5]

    # ---- what waits for you, and news: plain code, no AI ----

    def waiting(self):
        rows = self.store.rows(
            "SELECT id, kind, title, substr(text, 1, 120) AS start, state, updated FROM drafts WHERE state = 'approved' OR "
            "(state = 'held' AND checked_hash IS NOT NULL) OR state = 'unsure' ORDER BY updated DESC LIMIT 20")
        return [{**r, "title": r["title"] or " ".join(r["start"].split())[:70] + "…"} for r in rows]

    def news(self):
        found = []
        for gig in self.store.rows("SELECT id, title, client, state, sent_at, updated FROM gigs WHERE state IN ('sent', 'replied') "
                                   # A text that already waits for your yes is in the other list.
                                   "AND NOT EXISTS (SELECT 1 FROM drafts WHERE gig = gigs.id AND drafts.state IN ('held', 'approved')) "
                                   "ORDER BY updated DESC LIMIT 50"):
            name = gig["client"] or gig["title"]
            if gig["state"] == "replied":
                found.append({"text": f"{name} answered you.", "more": "Open it to write back, or say how it ended.", "to": f"#/job/{gig['id']}"})
            elif days_since(gig["sent_at"]) >= ANSWER_DAYS:
                found.append({"text": f"Did {name} answer?", "more": f"You sent it {days_since(gig['sent_at'])} days ago.", "to": f"#/job/{gig['id']}"})
        for post in self.store.rows("SELECT id, title, substr(text, 1, 60) AS start, posted_at FROM drafts WHERE kind = 'post' "
                                    "AND state = 'posted' AND numbers IS NULL ORDER BY posted_at DESC LIMIT 3"):
            if NUMBERS_DAYS <= days_since(post["posted_at"]) <= KEEP_DAYS:
                found.append({"text": "How did your post do?", "more": post["title"] or post["start"], "to": f"#/draft/{post['id']}"})
        said = self.upwork_news()
        found += [{"text": f"{n['client'] or 'A client'} on Upwork: {n['said']}", "more": n["when"], "to": "#/jobs"} for n in said["news"][:5]]
        return found[:12]

    def set_numbers(self, number, given):
        """How a post did. You read the numbers on LinkedIn: its own way to get them needs a permission we do not have."""
        draft = self.store.draft(int(number))
        if draft["state"] != POSTED or draft["kind"] != "post":
            raise Refused("Only a posted post has numbers.")
        numbers = {}
        for name in NUMBERS:
            value = re.sub(r"[\s,.]", "", str(given.get(name, "")))
            if value and not value.isdigit():
                raise ValueError("Please use whole numbers.")
            numbers[name] = int(value or 0)
        self.store.run("UPDATE drafts SET numbers = ? WHERE id = ?", (json.dumps(numbers), draft["id"]))
        return self.app.draft_view(number)

    def compared(self, draft):
        """Against your other posts. Only said when there are enough to mean anything."""
        if not draft["numbers"]:
            return ""
        others = [json.loads(r["numbers"])["views"] for r in self.store.rows(
            "SELECT numbers FROM drafts WHERE kind = 'post' AND state = 'posted' AND numbers IS NOT NULL AND id != ?", (draft["id"],))]
        if len(others) < 3:
            return f"After {3 - len(others)} more posts with numbers, I can compare them."
        middle = sorted(others)[len(others) // 2]
        views = json.loads(draft["numbers"])["views"]
        word = "more" if views > middle else "fewer" if views < middle else "as many"
        return f"That is {word} views {'as' if word == 'as many' else 'than'} your usual post ({middle})."

    # ---- your rules and your facts ----

    def rules(self):
        saved = self.store.get("job_rules")
        if saved:
            return saved
        seen = [r.get("language") for r in self.store.get("repo_list", []) if not r.get("fork")]
        listed = (self.store.get("profile") or {}).get("skills", [])
        return {**NO_RULES, "skills": list(dict.fromkeys(listed[:12] or [w for w in seen if w and w not in NOT_WORDS]))[:12]}

    def set_rules(self, given):
        def words(name):
            return list(dict.fromkeys(" ".join(w.split())[:40] for w in re.split(r"[,\n]", str(given.get(name, ""))) if w.strip()))[:30]
        rules = {"skills": words("skills"), "avoid": words("avoid"), "freelance": given.get("freelance") is True,
                 "lowest": " ".join(str(given.get("lowest", "")).split())[:40]}
        if not rules["skills"]:
            raise ValueError("Write at least one skill to look for.")
        self.store.set("job_rules", rules)
        return self.view()

    def facts(self):
        return self.store.get("my_facts", [])

    def set_facts(self, text):
        lines = list(dict.fromkeys(" ".join(l.split())[:300] for l in str(text).splitlines() if l.strip()))[:40]
        self.app.refuse_private_words("\n".join(lines))
        self.store.set("my_facts", lines)
        return self.view()

    # ---- your jobs ----

    def clean_up(self):
        """Upwork texts go after 30 days. Your own proposal and the job's name stay."""
        old = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
        self.store.run("UPDATE gigs SET text = 'Deleted after 30 days, as Upwork asks.', fit = NULL "
                       "WHERE source = 'Upwork' AND created < ? AND fit IS NOT NULL OR source = 'Upwork' AND created < ? "
                       "AND text NOT LIKE 'Deleted after%'", (old, old))
        for name in ("found_upwork", "news_upwork"):
            if time.time() - self.store.get(name, {}).get("at", time.time()) > KEEP_DAYS * 86400:
                self.store.run("DELETE FROM settings WHERE name = ?", (name,))

    def upwork_news(self):
        return self.store.get("news_upwork", {"at": 0, "news": []})

    def found(self):
        """Jobs from the lists that fit your rules, without the ones you already took or hid."""
        gone = {r["url"] for r in self.store.rows("SELECT url FROM gigs WHERE url != ''")} | set(self.store.get("hidden_jobs", []))
        rules = self.rules()
        public = [j for name in feeds.SOURCES for j in self.store.get(f"feed_{name}", {}).get("jobs", [])]
        shown = self.store.get("found_upwork", {}).get("jobs", []) + feeds.matching(public, rules)[:30]
        return [{**{k: j.get(k, "") for k in ("source", "url", "title", "client", "pay", "where")}, "hits": j.get("hits", []),
                 "start": " ".join(j["text"].split())[:260]} for j in shown if j["url"] not in gone]

    def view(self):
        self.clean_up()
        job = self.jobs.view()
        looked = [self.store.get(f"feed_{name}", {}).get("at", 0) for name in feeds.SOURCES]
        return {
            "github": self.store.get("github", ""), "rules": self.rules(), "facts": self.facts(), "found": self.found(),
            "looked": max(looked), "seen": sum(len(self.store.get(f"feed_{name}", {}).get("jobs", [])) for name in feeds.SOURCES),
            "gigs": self.store.rows("SELECT id, source, title, client, pay, state, updated FROM gigs ORDER BY updated DESC LIMIT 100"),
            "upwork": {"on": self.store.get("upwork_on", False), "add": ADD, "login": LOGIN, "looked": self.store.get("found_upwork", {}).get("at", 0)},
            "job": job if job and job["kind"] in ("find", "upwork") else None}

    def find(self, words=()):
        """Look in the free lists, and on Upwork if you connected it."""
        rules = self.rules()
        extra = [" ".join(str(w).split())[:40] for w in words if str(w).strip()] if isinstance(words, (list, tuple)) else []
        if extra:
            rules = {**rules, "skills": list(dict.fromkeys(extra + rules["skills"]))[:30]}
            self.store.set("job_rules", rules)
        if not rules["skills"]:
            raise ValueError("Write at least one skill to look for.")

        def work(job):
            notes, steps = [], len(feeds.SOURCES) + 1
            for number, name in enumerate(feeds.SOURCES):
                job.progress(f"Looking at {name}", number, steps)
                if time.time() - self.store.get(f"feed_{name}", {}).get("at", 0) < FEED_SECONDS:
                    continue
                try:
                    self.store.set(f"feed_{name}", {"at": time.time(), "jobs": self.app.fetch_jobs(name)})
                except RuntimeError as error:
                    notes.append(str(error))
            if self.store.get("upwork_on", False):
                job.progress("Looking at Upwork", steps - 1, steps)
                try:
                    self.store.set("found_upwork", {"at": time.time(), "jobs": self.upwork.find(rules)})
                except NotConnected:
                    self.store.set("upwork_on", False)
                    notes.append("Upwork is not connected any more.")
            return " ".join(notes)

        self.jobs.start("find", "jobs", work)
        return self.view()

    def upwork_check(self):
        """You connected it in the terminal: see if it works, then look for answers."""
        def work(job):
            job.progress("Asking Upwork")
            try:
                news = self.upwork.news()
            except NotConnected:
                self.store.set("upwork_on", False)
                raise ValueError("Upwork is not connected yet. Do the two steps, then press Check again.")
            self.store.set("upwork_on", True)
            self.store.set("news_upwork", {"at": time.time(), "news": news})
            return f"Connected. {len(news)} new message{'' if len(news) == 1 else 's'}."

        self.jobs.start("upwork", "jobs", work)
        return self.view()

    def upwork_off(self):
        for name in ("upwork_on", "found_upwork", "news_upwork"):
            self.store.run("DELETE FROM settings WHERE name = ?", (name,))
        return self.view()

    def hide(self, url):
        self.store.set("hidden_jobs", ([str(url)] + self.store.get("hidden_jobs", []))[:500])
        return self.view()

    # ---- one job ----

    def add(self, text="", url="", taken=""):
        """A pasted job, or one from the lists. Then read it and compare it with your work."""
        if taken:
            public = [j for name in feeds.SOURCES for j in self.store.get(f"feed_{name}", {}).get("jobs", [])]
            one = next((j for j in self.store.get("found_upwork", {}).get("jobs", []) + public if j["url"] == taken), None)
            if not one:
                raise KeyError("That job is not in the list any more. Look again.")
            number = self.store.add_gig(one["source"], one["title"], one["text"], one["url"], one["client"], one["pay"])
        else:
            text = str(text).replace("\r\n", "\n").strip()
            if len(text) < 40:
                raise ValueError("Paste the whole job text, not only its title.")
            if len(text) > 20_000:
                raise ValueError("That is too long. Paste only the job text.")
            url = str(url).strip()
            if url and not re.fullmatch(r"https://\S{4,500}", url):
                raise ValueError("The link should start with https://")
            number = self.store.add_gig("Pasted", text.splitlines()[0][:120], text, url)
        try:
            return self.compare(number)
        except Exception:  # it could not even start: leave nothing half-made in the list
            self.store.run("DELETE FROM gigs WHERE id = ?", (number,))
            raise

    def compare(self, number, repos=None):
        gig = self.store.gig(int(number))
        self.app.refuse_private_words(gig["text"])
        every = [r["name"] for r in self.store.get("repo_list", [])]
        if repos is not None:
            repos = self.app.clean_repos(repos)
        else:
            repos = self.repos_for(gig["text"])
            github = self.store.get("github", "")
            about = f"{github}/{github}"  # the page about yourself
            repos = list(dict.fromkeys(repos + ([about] if about.lower() in [n.lower() for n in every] else [])))
        if not repos and not self.facts():
            raise ValueError("Pick at least one repo, so there is work to show.")

        def work(job):
            job.progress("Reading the job")
            about = gigs.read(gig["text"], self.app.brain())
            index, _ = self.app.look_at(repos, job.progress, self.facts())
            job.progress("Comparing it with your work")
            rows = gigs.fit(about["needs"], index, self.app.brain("sonnet"))
            changes = {"fit": json.dumps(rows), "repos": json.dumps(repos)}
            for name in ("title", "client", "pay"):
                if about[name] and (gig["source"] == "Pasted" or not gig[name]):
                    changes[name] = about[name]
            self.store.change_gig(gig["id"], **changes)

        self.jobs.start("gig", gig["id"], work)
        return self.gig_view(number)

    def gig_view(self, number):
        gig, job = self.store.gig(int(number)), self.jobs.view()
        drafts = self.store.rows("SELECT id, kind, state, updated FROM drafts WHERE gig = ? ORDER BY id", (gig["id"],))
        lights = [r["light"] for r in gig["fit"] or []]
        return {**gig, "warnings": gigs.warnings(gig["text"]), "drafts": drafts, "shown": lights.count("go"), "partly": lights.count("caution"),
                "all_repos": self.app.about_repos(),
                "job": job if job and job["kind"] in ("gig", "words") and job["ref"] == gig["id"] else None}

    def write(self, number, message=""):
        """The first words to a client, or an answer to what the client wrote."""
        gig = self.store.gig(int(number))
        if gig["fit"] is None:
            raise ValueError("Compare the job with your work first.")
        message = str(message).strip()[:5000]
        self.app.refuse_private_words(f"{gig['text']}\n{message}")

        def work(job):
            job.progress("Writing a first draft")
            if message:
                before = self.store.rows("SELECT text FROM drafts WHERE gig = ? AND state = 'posted' ORDER BY id DESC LIMIT 1", (gig["id"],))
                text = ai_text = gigs.reply(gig, before[0]["text"] if before else "", message, self.app.brain("sonnet"))
                self.store.change_gig(gig["id"], said=message, state="replied")
            else:
                ai_text, repo = gigs.proposal(gig, self.app.brain("sonnet"))
                text = f"{ai_text}\n\nCode: https://github.com/{repo}" if repo else ai_text
            made = self.store.add_draft(self.app.clean_text(text), gig["repos"], kind="reply" if message else "proposal",
                                        title=gig["title"], ai_text=ai_text, gig=gig["id"])
            job.result = made
            self.app.run_check(self.store.draft(made), job)
            return made

        self.jobs.start("words", gig["id"], work)
        return self.gig_view(number)

    def client_words(self, number):
        """What the client wrote, so a sentence about them is held against that and not against your code."""
        gig = self.store.gig(number) if number else None
        return f"{gig['title']}\n{gig['text']}\n{gig['said']}" if gig else ""

    def move(self, number, state):
        if state not in STATES:
            raise ValueError("That is not something a job can be.")
        self.store.change_gig(int(number), state=state)
        return self.gig_view(number)

    def sent(self, draft):
        """You say you sent it. Called when a proposal or answer is marked as sent."""
        gig = self.store.gig(draft["gig"])
        if gig["state"] == "open":
            self.store.change_gig(gig["id"], state="sent", sent_at=now())

    def delete(self, number):
        self.store.gig(int(number))
        job = self.jobs.current
        if job and job.state == "running" and job.kind in ("gig", "words") and job.ref == int(number):
            raise Refused("I am still working on this job. Press Stop first.")
        self.store.run("DELETE FROM drafts WHERE gig = ?", (int(number),))
        self.store.run("DELETE FROM gigs WHERE id = ?", (int(number),))
        return {}
