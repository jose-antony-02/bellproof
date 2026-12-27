import json
import threading
import time

import pytest

from bellproof import feeds, gigs, review
from bellproof.jobs import Busy
from bellproof.store import Refused
from bellproof.upwork import NotConnected, Upwork, only_reads

from .demo import pretend_jobs
from .fake_upwork import TOOLS

JOB = ("I run a bakery and need a small tool. It must store notes in SQLite and limit how many notes are kept. "
       "Later an iPhone app. My budget is $300. Greetings, Mia's Bakery")


@pytest.fixture
def desk(app):
    app.set_github("someone")
    return app.desk


def done(desk):
    desk.jobs.wait()
    job = desk.jobs.view()
    assert job["state"] == "done", job
    return job


def compared(desk, text=JOB, url=""):
    number = desk.add(text, url)["id"]
    done(desk)
    return desk.gig_view(number)


def proposal(desk):
    gig = compared(desk)
    desk.write(gig["id"])
    return gig["id"], done(desk)["result"]


def approve(app, number):
    """Take out what is red and say yes, like you would."""
    app.edit(number, "My tiny tool stores notes in SQLite.", app.store.draft(number)["text"])
    app.check(number)
    app.jobs.wait()
    draft = app.draft_view(number)
    return app.approve(number, draft["hash"], True)


# ---- one job ----

def test_a_pasted_job_is_read_and_compared(desk):
    gig = compared(desk, url="https://www.upwork.com/jobs/~01")
    assert (gig["title"], gig["client"], gig["pay"]) == ("Small notes tool in SQLite", "Mia's Bakery", "$300")
    assert [r["light"] for r in gig["fit"]] == ["go", "go", "stop"] and gig["shown"] == 2
    assert gig["fit"][0]["repo"] == "someone/toy"


@pytest.mark.parametrize("text, url", [("Too short", ""), ("x" * 20_001, ""), (JOB, "javascript:alert(1)"), (JOB, "http://a.example")])
def test_a_bad_paste_is_refused(desk, text, url):
    with pytest.raises(ValueError):
        desk.add(text, url)


def test_a_line_the_ai_made_up_proves_nothing(index):
    class Liar:
        def ask(self, *_):
            return {"answers": [{"id": "1", "shows": "all", "quote": "I led a team of 40 at NASA", "why": "Sure."}]}
    [row] = gigs.fit(["Lead a team"], index, Liar())
    assert (row["light"], row["quote"]) == ("stop", "")


def test_the_link_goes_to_the_repo_the_text_names():
    row = {"need": "x", "light": "go", "quote": "q", "ref": "a", "why": ""}
    gig = {"text": JOB, "fit": [{**row, "repo": "me/other"}, {**row, "repo": "me/other"}, {**row, "repo": "me/dq-control"}]}

    class Writer:
        text = "The closest thing I made is dq-control. Other things too."

        def ask(self, *_):
            return {"text": self.text}
    assert gigs.proposal(gig, Writer())[1] == "me/dq-control"
    Writer.text = "I made a tool."
    assert gigs.proposal(gig, Writer())[1] == "me/other"


def test_partly_shown_is_amber(index):
    class Judge:
        def ask(self, *_):
            return {"answers": [{"id": str(i), "shows": shows, "quote": "A tiny tool that stores notes in SQLite.", "why": "Hm."}
                                for i, shows in enumerate(("all", "part", "nothing"), 1)]}
    assert [r["light"] for r in gigs.fit(["SQLite", "SQLite and Oracle", "Oracle"], index, Judge())] == ["go", "caution", "stop"]


def test_pay_that_is_not_in_the_job_is_not_shown():
    class Dreamer:
        def ask(self, *_):
            return {"title": "Tool", "client": "A bakery (no name given)", "pay": "$9000", "needs": ["SQL", "SQL", ""]}
    read = gigs.read(JOB, Dreamer())
    assert (read["pay"], read["client"], read["needs"]) == ("", "", ["SQL"])


@pytest.mark.parametrize("text, count", [
    ("Contact me on Telegram", 1), ("You pay a small registration fee first", 1), ("Do a free test task", 1),
    ("We pay outside Upwork", 1), ("Share your account with us", 1), (JOB, 0),
    ("We need a login page and a payment form", 0), ("Read signals from a sensor", 0)])
def test_warning_signs(text, count):
    assert len(gigs.warnings(text)) == count


def test_a_proposal_is_checked_needs_your_yes_and_is_never_sent(desk, app):
    gig, number = proposal(desk)
    draft = app.draft_view(number)
    assert (draft["kind"], draft["gig"]["id"], draft["state"]) == ("proposal", gig, "held")
    assert draft["text"].endswith("Code: https://github.com/someone/toy")
    with pytest.raises(Refused):
        app.approve(number, draft["hash"], True)  # a gap is still open
    with pytest.raises(Refused):
        app.mark_posted(number)
    assert desk.gig_view(gig)["state"] == "open"
    approve(app, number)
    with pytest.raises(Refused):
        app.post(number, app.store.draft(number)["hash"], "PUBLIC")  # a proposal never goes to LinkedIn
    app.mark_posted(number)
    assert desk.gig_view(gig)["state"] == "sent"


def test_an_answer_from_the_client_leads_to_a_reply(desk, app):
    gig, number = proposal(desk)
    approve(app, number)
    app.mark_posted(number)
    desk.write(gig, "Can you start on Monday?")
    reply = app.draft_view(done(desk)["result"])
    assert (reply["kind"], desk.gig_view(gig)["state"]) == ("reply", "replied")
    assert desk.move(gig, "won")["state"] == "won"
    with pytest.raises(ValueError):
        desk.move(gig, "stolen")
    desk.delete(gig)
    with pytest.raises(KeyError):
        app.draft_view(number)


def test_private_words_stop_a_job_before_the_ai(desk, app):
    app.set_blocked_words("bakery")
    with pytest.raises(ValueError, match="private word"):
        desk.add(JOB)
    with pytest.raises(ValueError, match="private word"):
        desk.ask("write about the bakery")


def test_nothing_half_made_stays_behind(desk, app):
    app.set_blocked_words("bakery")
    with pytest.raises(ValueError):
        desk.add(JOB)
    app.set_blocked_words("")
    wait = threading.Event()
    desk.jobs.start("other", 0, lambda job: wait.wait(5))
    with pytest.raises(Busy):
        desk.add(JOB)
    wait.set()
    desk.jobs.wait()
    assert desk.view()["gigs"] == []


def test_a_job_is_not_deleted_while_it_is_worked_on(desk):
    gig, wait = compared(desk)["id"], threading.Event()
    desk.jobs.start("words", gig, lambda job: wait.wait(5))
    with pytest.raises(Refused):
        desk.delete(gig)
    wait.set()
    desk.jobs.wait()
    assert desk.delete(gig) == {}


# ---- sentences to a client ----

@pytest.mark.parametrize("sentence, verdict", [
    ("How many notes do you save per day?", "question"),
    ("You need a small tool that can store notes.", "from_job"),
    ("You must be tired of paper.", "about_client"),
    ("An iPhone app would be new for me.", "admits"),
    ("I have not built an iPhone app yet.", "admits"),
    ("Doing this for $300 would be new for me.", "admits"),
    ("After 40 apps this is new for me.", None),
    ("I have built 40 iPhone apps.", None),
    ("Did you know that I built 40 apps?", None),
    ("You get 12 years of experience.", None),
    ("You get a Kubernetes expert.", None),
    ("iPhone is new for me, but I led a team at NASA.", None),
    ("My tiny tool stores notes in SQLite.", None),
    ("Senior engineers love this tool.", None)])
def test_only_harmless_sentences_skip_the_judge(sentence, verdict):
    answer = review.to_client(sentence, JOB)
    assert (answer and answer["verdict"]) == verdict


def test_a_post_does_not_get_the_easy_rules(app):
    draft = app.new_draft("You need notes that stay safe.", ["someone/toy"])
    app.check(draft["id"])
    app.jobs.wait()
    assert app.draft_view(draft["id"])["light"] == "stop"


# ---- your own facts ----

def test_your_facts_count_but_never_turn_green(desk, app):
    desk.set_facts("I have used Power BI at work for four years.\n\n")
    draft = app.new_draft("I have used Power BI at work for four years.", ["someone/toy"])
    app.check(draft["id"])
    app.jobs.wait()
    [sentence] = app.draft_view(draft["id"])["sentences"]
    assert (sentence["light"], sentence["claims"][0]["verdict"], sentence["claims"][0]["url"]) == ("caution", "user_confirmed", "")


# ---- finding jobs ----

def test_your_rules_decide_what_is_shown():
    jobs = pretend_jobs("Remotive")
    rules = {"skills": ["Python"], "avoid": [], "freelance": True, "lowest": ""}
    assert [j["client"] for j in feeds.matching(jobs, rules)] == ["Corner Shop"]
    assert len(feeds.matching(jobs, {**rules, "freelance": False})) == 2
    assert feeds.matching(jobs, {**rules, "avoid": ["shop"]}) == []
    assert feeds.matching(jobs, {**rules, "freelance": False, "avoid": ["USA", "shop"]}) == []  # also where they are
    assert not feeds.FREELANCE.search("Contract Lifecycle Management Administrator")
    assert feeds.matching(jobs, {**rules, "skills": ["R"]}) == []  # not every word with an r in it


def test_finding_looks_everywhere_even_if_one_list_is_down(desk, app):
    desk.set_rules({"skills": "Python, SQL", "avoid": "", "freelance": True, "lowest": ""})
    desk.find()
    assert "Hacker News did not answer" in done(desk)["result"]
    found = desk.view()["found"]
    assert {j["source"] for j in found} == {"Remotive", "Remote OK"} and found[0]["hits"] == ["Python", "SQL"]
    app.fetch_jobs = lambda name: pytest.fail("asked again too soon") if name != "Hacker News" else []
    desk.find()
    done(desk)
    desk.hide(found[0]["url"])
    gig = desk.add(taken=found[1]["url"])
    done(desk)
    assert gig["url"] == found[1]["url"] and desk.view()["found"] == []


def test_each_list_is_read_right():
    pages = {
        feeds.REMOTIVE: {"jobs": [{"url": "https://remotive.com/1", "title": "Data &amp; SQL", "company_name": "A", "job_type": "contract",
                                   "description": "<p>One</p><ul><li>Two</li></ul><script>bad</script>"}]},
        feeds.REMOTE_OK: [{"legal": "terms"}, {"url": "https://remoteOK.com/2", "position": "Dev", "company": "B", "description": "CafÃ©",
                                               "salary_min": 10, "salary_max": 20, "tags": ["part time"]}],
        f"{feeds.HN}/search_by_date?tags=story,author_whoishiring&hitsPerPage=6": {"hits": [
            {"title": "Ask HN: Who wants to be hired?", "objectID": "1"}, {"title": "Ask HN: Who is hiring?", "objectID": "2"}]},
        f"{feeds.HN}/items/2": {"children": [{"id": 5, "text": "Acme | Data person<p>Freelance ok"}, {"id": 6, "text": None}, {"id": 7, "text": "SEEKING WORK | Python"}]},
    }
    [one] = feeds.fetch("Remotive", pages.get)
    assert (one["title"], one["freelance"], "<" in one["text"]) == ("Data & SQL", True, False)
    [two] = feeds.fetch("Remote OK", pages.get)
    assert (two["text"], two["pay"], two["freelance"]) == ("Café", "$10 to $20 a year", True)
    [three] = feeds.fetch("Hacker News", pages.get)
    assert (three["client"], three["url"], three["freelance"]) == ("Acme", "https://news.ycombinator.com/item?id=5", True)
    with pytest.raises(RuntimeError, match="did not answer"):
        feeds.fetch("Remotive", lambda url: {"other": 1})


# ---- Upwork: reading only ----

def test_only_reading_tools_are_allowed():
    assert [t for t in TOOLS if only_reads(f"mcp__upwork__{t}")] == ["search_jobs", "get_messages"]
    for name in ("submitProposal", "getAndSubmit", "search_and_execute", "mystery", "draft_proposal", "read_and_mark"):
        assert not only_reads(name)
    assert only_reads("listContracts")


def test_the_other_tools_are_forbidden_by_name():
    ran = []

    class Up(Upwork):
        def tools(self):
            return ["mcp__upwork__search_jobs"], ["mcp__upwork__submit_proposal"]

    class Done:
        returncode, stderr = 0, ""
        stdout = json.dumps({"structured_output": {"jobs": [
            {"title": "A", "url": "https://www.upwork.com/jobs/~1", "pay": "", "client": "", "text": "Real"},
            {"title": "B", "url": "https://evil.example/", "pay": "", "client": "", "text": "Elsewhere"}]}})
    up = Up(run=lambda command, **more: ran.append(command) or Done)
    assert [j["title"] for j in up.find({"skills": ["SQL"], "avoid": [], "lowest": ""})] == ["A"]
    [command] = ran
    assert command[command.index("--allowedTools") + 1] == "mcp__upwork__search_jobs"
    assert command[command.index("--disallowedTools") + 1] == "mcp__upwork__submit_proposal"
    assert command[command.index("--tools") + 1] == "" and "--strict-mcp-config" in command


def test_connecting_upwork_brings_news_and_jobs(desk):
    desk.upwork_check()
    desk.jobs.wait()
    assert "not connected" in desk.jobs.view()["message"] and not desk.view()["upwork"]["on"]
    desk.upwork_check()
    assert done(desk)["result"] == "Connected. 1 new message."
    assert "Mia on Upwork" in desk.news()[0]["text"]
    desk.set_rules({"skills": "Python", "lowest": "$50"})
    desk.find()
    done(desk)
    assert [j["pay"] for j in desk.view()["found"] if j["source"] == "Upwork"] == ["$50"]
    desk.upwork_off()
    assert not desk.news() and not [j for j in desk.view()["found"] if j["source"] == "Upwork"]


def test_upwork_that_went_away_does_not_stop_the_search(desk):
    def gone(rules):
        raise NotConnected("no")
    desk.store.set("upwork_on", True)
    desk.upwork.find = gone
    desk.set_rules({"skills": "Python"})
    desk.find()
    assert "Upwork is not connected any more" in done(desk)["result"]


def test_upwork_texts_go_after_30_days(desk):
    old = desk.store.add_gig("Upwork", "Old", "secret text", "https://www.upwork.com/jobs/~1")
    mine = desk.store.add_gig("Pasted", "Mine", "my text")
    desk.store.run("UPDATE gigs SET created = '2020-01-01T00:00:00+00:00'")
    desk.store.set("found_upwork", {"at": time.time() - 31 * 86400, "jobs": [{"text": "x"}]})
    desk.view()
    assert "secret" not in desk.store.gig(old)["text"] and desk.store.gig(mine)["text"] == "my text"
    assert desk.store.get("found_upwork") is None


# ---- talking, news, numbers ----

def test_it_says_what_it_understood_and_does_nothing_yet(desk):
    desk.ask("write a post about my notes tool")
    done(desk)
    home = desk.home()
    assert (home["understood"]["do"], home["understood"]["repos"]) == ("write_post", ["someone/toy"])
    assert desk.store.drafts() == []
    assert desk.forget_ask()["understood"] is None
    with pytest.raises(ValueError):
        desk.ask(" ")


def test_home_shows_what_waits_and_what_is_new(desk, app):
    gig, number = proposal(desk)
    assert [w["id"] for w in desk.home()["waiting"]] == [number]
    approve(app, number)
    app.mark_posted(number)
    assert desk.home()["waiting"] == [] and desk.home()["news"] == []
    desk.store.run("UPDATE gigs SET sent_at = '2020-01-01T00:00:00+00:00'")
    [news] = desk.home()["news"]
    assert news["text"] == "Did Mia's Bakery answer?" and news["to"] == f"#/job/{gig}"


def test_numbers_of_a_post(desk, app):
    ids = []
    for views in ("1,200", "10", "30", "50"):
        number = app.new_draft(f"It stores notes in SQLite. I enjoyed this {views}.", ["someone/toy"])["id"]
        with pytest.raises(Refused):
            desk.set_numbers(number, {"views": 1})
        app.store.run("UPDATE drafts SET state = 'posted' WHERE id = ?", (number,))
        ids.append(number)
        view = desk.set_numbers(number, {"views": views, "reactions": "3"})
    assert view["numbers"] == {"views": 50, "reactions": 3, "comments": 0}
    assert "more views than your usual post (30)" in view["compared"]
    assert app.draft_view(ids[0])["numbers"]["views"] == 1200
    with pytest.raises(ValueError):
        desk.set_numbers(ids[0], {"views": "many"})


def test_the_pages_answer_over_the_web(laptop, server):
    assert laptop.ask("POST", "/api/github", {"name": "someone"})[0] == 200
    assert laptop.ask("GET", "/api/home")[1]["news"] == []
    status, gig = laptop.ask("POST", "/api/jobs", {"text": JOB})
    server.app.jobs.wait()
    assert status == 200 and laptop.ask("GET", f"/api/jobs/{gig['id']}")[1]["shown"] == 2
    assert laptop.ask("GET", "/desk.js")[0] == 200
    assert laptop.ask("GET", "/api/jobs/99")[0] == 404
    assert laptop.ask("POST", "/api/jobs/rules", {"skills": ""})[0] == 400
