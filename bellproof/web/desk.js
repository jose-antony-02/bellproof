"use strict";
// Home, Posts and Jobs. The small helpers (h, paint, sheet, api...) live in app.js.
// Each page says in its first line what it is for, and the panel always holds the one next step.

const KIND_NAMES = { post: "Post", proposal: "Proposal", reply: "Answer to a client", profile: "Profile text" };
const GIG_NAMES = { open: "Not sent", sent: "Sent", replied: "They answered", won: "You got it", lost: "Closed" };
const GIG_LIGHTS = { replied: "caution", won: "go", lost: "stop" };

// The choice you made opens right under its own words.
const pickOne = (label, options, now, choose, inside) => h("div", { class: "picks", role: "group", "aria-label": label },
  options.map(([what, text, more]) => [h("button", { type: "button", "aria-pressed": String(now === what), "data-focus": `pick-${what}`, onclick: () => choose(what) }, text, h("small", {}, more)),
    now === what && inside ? h("div", { class: "open" }, inside) : null]));

const rowLink = (to, light, text, more, side) => h("li", {}, h("a", { class: "row", href: to }, light === undefined ? null : mark(light),
  h("span", {}, h("span", { class: "heavy" }, text), more ? h("small", {}, more) : null), side ? h("small", {}, side) : icon("next")));

function field(label, value, hint, props = {}) {
  const { rows, ...rest } = props;
  const box = h(rows ? "textarea" : "input", { class: "field", rows: rows ? String(rows) : null, type: rows ? null : "text", placeholder: hint, "aria-label": label, ...rest });
  box.value = value;
  return box;
}

const labelled = (label, box, more) => h("label", { class: "ask" }, label, more ? h("small", {}, more) : null, box);

const remember = {
  get(name) { try { return sessionStorage.getItem(name) || ""; } catch { return ""; } },
  set(name, value) { try { sessionStorage.setItem(name, value); } catch { /* only a comfort */ } },
};

// Asks the laptop again while something runs, and draws only when there is news.
async function follow(here, path, now, seen) {
  while (here()) {
    await sleep(900);
    const before = now();
    if (!here() || !before.job || before.job.state !== "running") continue;
    const next = await api(path).catch(() => null);
    if (!next || !here()) continue;
    if (seen(next, before) === "leave") return;
  }
}

// ---- home: ask, and see what waits ------------------------------------------------------

async function homePage(here) {
  let about, now;
  [about, now] = await Promise.all([api("/api/repos"), api("/api/home")]);
  if (!here()) return;
  let picker = null, pickerFor = null;

  const { box } = writing(remember.get("asked"), "What do you want to do?", "For example: write a post about my last project. Or paste a job here.", value => remember.set("asked", value));
  box.classList.add("ask-box");
  const send = async () => {
    if (!box.value.trim()) { box.focus(); throw new Problem("Write what you want first."); }
    now = await api("/api/ask", { message: box.value });
    draw();
  };
  box.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); act(send)(); } });
  const forget = async () => { now = await api("/api/ask/forget", {}); picker = null; draw(); };
  const finish = async to => { await api("/api/ask/forget", {}); remember.set("asked", ""); location.hash = to; };

  // What the "Do it" button does. Nothing here sends or posts anything.
  const PLANS = {
    write_post: ["Write it", async u => { await api("/api/write", { idea: (u.topic || u.message).slice(0, 1000), title: u.topic.slice(0, 120), repos: picker.need() }); remember.set("postway", "idea"); await finish("#/posts"); }, true],
    check_text: ["Check it", async u => { const d = await api("/api/drafts", { text: u.message, repos: picker.need() }); await api(`/api/drafts/${d.id}/check`, {}); await finish(`#/draft/${d.id}`); }, true],
    find_ideas: ["Find ideas", async () => { await api("/api/ideas", { repos: picker.need() }); remember.set("postway", "find"); await finish("#/posts"); }, true],
    answer_job: ["Yes, start", async u => {
      if (u.message.length < 200) { remember.set("jobway", "paste"); return finish("#/jobs"); }
      const gig = await api("/api/jobs", { text: u.message });
      await finish(`#/job/${gig.id}`);
    }],
    find_jobs: ["Look for jobs", async u => { await api("/api/jobs/find", { words: u.words }); remember.set("jobway", "find"); await finish("#/jobs"); }],
    read_replies: now.upwork && ON_LAPTOP ? ["Look on Upwork", async () => { await api("/api/upwork/check", {}); await finish("#/upwork"); }] : ["Show my jobs", () => finish("#/jobs")],
    profile: ["Open my profile", () => finish("#/profile")],
  };

  const panel = () => {
    const job = now.job, u = now.understood;
    if (!about.github) {
      picker = picker || repoPicker(about, null, () => { if (picker && !picker.asking()) { api("/api/repos").then(a => { about = a; picker = null; draw(); }); } });
      return repoSheet(picker, "", "", "", null);
    }
    if (job && job.state === "running") return working("Reading what you wrote…", job, "Stopping.");
    if (job && job.state === "failed" && !u) return sheet(h("span", {}, "Not understood"), TROUBLE[job.error], trouble(job), [big("Try again", send), button("Leave it", forget)]);
    if (u) {
      const plan = PLANS[u.do];
      if (!plan) {
        const n = now.waiting.length + now.news.length;
        return sheet(h("span", {}, u.do === "status" ? "What is new" : "Hm"), u.do === "status" ? (n ? `${n} thing${n === 1 ? "" : "s"} to look at.` : "Nothing waits for you.") : "I cannot do that one.",
          p(u.do === "status" ? (n ? "They are in the list on this page." : "No text waits for your yes, and there is no news.") : u.say), big("OK", forget));
      }
      const [name, work, repos] = plan;
      const go1 = big(name, () => work(u)), no = button("No, something else", async () => { await forget(); box.focus(); });
      if (u.do === "read_replies" && !(now.upwork && ON_LAPTOP)) {
        return sheet(h("span", {}, "Not by myself"), "I cannot see your messages.", p("When a client writes to you, open that job here and paste what they wrote. I help you answer. If you connect Upwork, I can look there."), [go1, no]);
      }
      if (!repos) return sheet(h("span", {}, "Is this right?"), u.say, p("Nothing is sent to anyone."), [go1, no]);
      if (pickerFor !== u.message) { pickerFor = u.message; picker = null; picker = repoPicker(about, u.repos, () => { if (picker) draw(); }); }
      return repoSheet(picker, "Is this right?", u.say, name, () => work(u), { above: p("I will use your work in these repos. Tap to change."), second: no });
    }
    return sheet(h("span", {}, "I ask before I do"), "Tell me in your own words.",
      [p("I say what I understood. You press yes or no. I never post or send anything alone.")], big("Ask", send));
  };

  const left = () => [
    h("h1", {}, about.github ? "What shall we do?" : "Win work with words you can prove."),
    about.github ? null : p("Bellproof writes your LinkedIn posts and your job proposals, and checks every sentence against your real code. First it needs to know where your code is.", "lead"),
    about.github ? box : null,
    now.waiting.length ? [h("h2", {}, "Waiting for you"), h("ul", { class: "rows" }, now.waiting.map(d =>
      rowLink(`#/draft/${d.id}`, d.state === "approved" ? "go" : "caution", d.title, `${KIND_NAMES[d.kind] || "Text"}. ${{ approved: "You said yes. Not sent yet.", unsure: "Look on LinkedIn: is it there?" }[d.state] || "Read it, then say yes or no."}`)))] : null,
    now.news.length ? [h("h2", {}, "News"), h("ul", { class: "rows" }, now.news.map(n => rowLink(n.to, undefined, n.text, n.more)))] : null,
    about.github ? [h("h2", {}, "Or start here"), h("ul", { class: "rows" },
      rowLink("#/jobs", undefined, "Win a job", "Paste a job, or let me look for some. I write the proposal."),
      rowLink("#/posts", undefined, "Write a LinkedIn post", "From your text, your idea, or your work."),
      rowLink("#/profile", undefined, "Make my profile better", "The first thing a client looks at."))] : null];

  const draw = () => { if (here()) paint("home", left(), panel()); };
  draw();
  await follow(here, "/api/home", () => now, next => { now = next; draw(); });
}

// ---- posts: one page, three ways to start ------------------------------------------------

const POST_WAYS = [["text", "I have a text.", "Check it before I post it."], ["idea", "I have an idea.", "Write it for me."], ["find", "I have nothing yet.", "Find ideas in my work."]];

async function postsPage(here) {
  let about, drafts, now;
  [about, { drafts }, now] = await Promise.all([api("/api/repos"), api("/api/drafts"), api("/api/ideas")]);
  if (!here()) return;
  let way = remember.get("postway"), idea = 0, picker = null;
  if (now.job && now.job.state === "running") way = now.job.kind === "ideas" ? "find" : way || "idea";
  if (!POST_WAYS.some(([w]) => w === way)) way = "text";

  const text = writing(remember.get("unsent"), "Your post", "Paste or write your post here.", value => remember.set("unsent", value));
  const own = writing(remember.get("idea"), "Your idea", "For example: the day my own test caught me.", value => remember.set("idea", value));
  own.box.classList.add("ask-box");
  text.box.classList.add("ask-box");
  const choose = what => { way = what; remember.set("postway", what); view.classList.remove("folded"); draw(); };
  const send = async (path, body) => { now = await api(path, body); draw(); };
  const write = (what, title, repos) => send("/api/write", { idea: what, title, repos });
  const check = async () => {
    if (!text.box.value.trim()) { text.box.focus(); throw new Problem("Write or paste your post first."); }
    const draft = await api("/api/drafts", { text: text.box.value, repos: picker.need() });
    remember.set("unsent", "");
    try { await api(`/api/drafts/${draft.id}/check`, {}); }
    finally { location.hash = `#/draft/${draft.id}`; }
  };

  const panel = () => {
    const job = now.job;
    if (job && job.state === "running") return working(job.kind === "ideas" ? "Looking through your work…" : "Writing a first draft…", job, "Stopping after this step.");
    const mine = job && job.state === "failed" && (job.kind === "ideas") === (way === "find") && way !== "text";
    const failed = mine ? trouble(job) : null, head = mine ? "Last try" : null;
    if (way === "text") return repoSheet(picker, "Check my text", "Is it true? Look for proof in", "Check it", check);
    if (way === "idea") {
      return repoSheet(picker, head || "Write it for me", mine ? TROUBLE[job.error] : "Take the facts from", "Write a draft", () => {
        if (own.box.value.trim().length < 5) { own.box.focus(); throw new Problem("Tell me your idea in a sentence or two."); }
        return write(own.box.value, "", picker.need());
      }, { above: failed });
    }
    const one = now.ideas[idea];
    if (one && !mine) {
      return sheet(h("span", {}, one.repo), one.angle,
        h("details", { class: "show" }, h("summary", {}, "Show the line it rests on"), h("div", { class: "in" }, h("q", { class: "quote" }, one.quote))),
        [big("Write this one", () => write(`${one.title}. ${one.angle} ${one.quote}`, one.title, [one.repo])), button("Find three others", () => { idea = -1; draw(); })]);
    }
    return repoSheet(picker, head || "Find ideas", mine ? TROUBLE[job.error] : now.ideas.length ? "Find three others in" : "Look for ideas in", "Find 3 ideas",
      () => send("/api/ideas", { repos: picker.need() }), { above: failed });
  };

  const left = () => [
    h("h1", {}, "Write a LinkedIn post"), p("What do you have?", "lead"),
    pickOne("How to start", POST_WAYS, way, choose, way === "text" ? [text.box, text.count] : way === "idea" ? own.box
      : now.ideas.length ? h("div", {}, now.ideas.map((one, i) => h("button", { type: "button", class: "part", "aria-pressed": String(i === idea), "data-focus": `idea-${i}`,
        onclick: () => { idea = i; view.classList.remove("folded"); draw(); } }, h("h3", {}, one.title), h("span", {}, one.angle)))) : null),
    drafts.length ? [h("h2", {}, "Your posts"), h("ul", { class: "rows" }, drafts.map(d =>
      rowLink(`#/draft/${d.id}`, { approved: "go", posted: "go", rejected: "stop", unsure: "caution" }[d.state] || "wait", d.title || d.start,
        d.numbers ? `${JSON.parse(d.numbers).views} views` : "", `${STATE_NAMES[d.state] || d.state}, ${day(d.updated)}`)))] : null];

  const draw = () => { if (here() && picker) paint(`posts-${way}`, left(), panel()); };
  picker = repoPicker(about, null, () => draw());
  draw();
  await follow(here, "/api/ideas", () => now, (next, before) => {
    now = next;
    if (now.job && now.job.kind === "draft" && now.job.ref !== "ideas") { remember.set("idea", ""); location.hash = `#/draft/${now.job.ref}`; return "leave"; }
    if (now.job && now.job.state === "done" && now.job.kind === "ideas") { idea = 0; way = "find"; }
    if (!same(before.job, now.job)) draw();
  });
}

// ---- jobs ------------------------------------------------------------------------------------

const JOB_WAYS = [["paste", "I found a job.", "Help me answer it."], ["find", "I have no job yet.", "Look for some."]];

async function jobsPage(here) {
  let now = await api("/api/jobs");
  if (!here()) return;
  if (!now.github) {
    paint("jobs", [h("h1", {}, "Win a job"), p("First I need to know where your work is, so I can show it to clients.", "lead")],
      sheet(h("span", {}, "First step"), "Where is your work?", p("Your GitHub name is asked on the first page."), h("a", { class: "big", href: "#/" }, "Go there")));
    return;
  }
  let way = remember.get("jobway"), open = null, ruling = !now.looked;
  if (now.job && now.job.state === "running") way = "find";
  if (!JOB_WAYS.some(([w]) => w === way)) way = "paste";
  const text = writing(remember.get("jobtext"), "The job", "Paste the whole job text here. From Upwork, Fiverr, Freelancer, an email, anywhere.", value => remember.set("jobtext", value));
  text.box.classList.add("ask-box");
  const link = field("Link to the job", remember.get("joblink"), "https://…  (you can leave this empty)", { inputmode: "url", autocapitalize: "none", spellcheck: "false", oninput: e => remember.set("joblink", e.target.value) });
  const skills = field("Skills to look for", now.rules.skills.join(", "), "Python, SQL, Power BI", { rows: 3, "data-focus": "skills" });
  const avoid = field("Words to leave out", now.rules.avoid.join(", "), "US Only, unpaid", { "data-focus": "avoid" });
  const lowest = field("Lowest pay", now.rules.lowest, "20 dollars an hour", { "data-focus": "lowest" });
  const only = h("input", { type: "checkbox", role: "switch", class: "switch", checked: now.rules.freelance, "data-focus": "only" });

  const choose = what => { way = what; open = null; remember.set("jobway", what); view.classList.remove("folded"); draw(); };
  const take = async body => { const gig = await api("/api/jobs", body); remember.set("jobtext", ""); remember.set("joblink", ""); location.hash = `#/job/${gig.id}`; };
  const paste = async () => {
    if (!text.box.value.trim()) { text.box.focus(); throw new Problem("Paste the job text first."); }
    await take({ text: text.box.value, url: link.value });
  };
  const look = async () => {
    await api("/api/jobs/rules", { skills: skills.value, avoid: avoid.value, lowest: lowest.value, freelance: only.checked });
    now = await api("/api/jobs/find", {});
    ruling = false;
    draw();
  };

  const panel = () => {
    const job = now.job;
    if (job && job.state === "running") return working(job.kind === "find" ? "Looking for jobs…" : "Asking Upwork…", job, "Stopping after this step.");
    if (way === "paste") {
      return sheet(h("span", {}, "Answer a job"), "Does it fit you?", [p("I read the job and show which of its wishes your work can prove. Then I write the proposal."), labelled("Link to the job", link)], big("Compare it with my work", paste));
    }
    const one = now.found.find(j => j.url === open);
    if (one) {
      return sheet(h("span", {}, one.source), one.title, [
        one.client || one.pay || one.where ? p([one.client, one.pay, one.where].filter(Boolean).join(". ")) : null,
        one.hits.length ? h("p", {}, "It has your words: ", h("strong", {}, one.hits.join(", ")), ".") : null, p(one.start.length < 260 ? one.start : one.start + "…"), outside(one.url, `Read it all on ${one.source}`)],
        [big("Does it fit me?", () => take({ taken: one.url })), button("Hide this job", async () => { now = await api("/api/jobs/hide", { url: one.url }); open = null; draw(); })]);
    }
    const failed = job && job.state === "failed" && job.kind === "find";
    if (!ruling && !failed) {
      return sheet(h("span", {}, "Your rules"), now.found.length ? "Tap a job to look closer." : "No job fits your rules today.", [
        p(`I looked through ${now.seen} jobs for: ${now.rules.skills.join(", ")}.${now.rules.freelance ? " Only freelance and contract work." : ""}`),
        !now.found.length && now.rules.freelance ? p("These free lists hold mostly full-time jobs. Allow those too, or add more skills.") : null,
        job && job.kind === "find" && job.result ? p(job.result) : null],
        [big("Change my rules", () => { ruling = true; draw(); }), button("Look again", look)]);
    }
    return sheet(h("span", {}, "Your rules"), failed ? TROUBLE[job.error] : "Which jobs do you want?", [failed ? trouble(job) : null,
      labelled("Skills to look for", skills, "Put a comma between them. One match is enough."), labelled("Leave out jobs with these words", avoid),
      h("label", { class: "row tight" }, h("span", {}, "Only freelance and contract work"), only),
      now.upwork.on ? labelled("Lowest pay (for Upwork)", lowest) : null], big("Look for jobs", look));
  };

  const left = () => [
    h("h1", {}, "Win a job"), p("What do you have?", "lead"),
    pickOne("How to start", JOB_WAYS, way, choose, way === "paste" ? text.box : [
      now.found.length ? h("div", {}, now.found.map((j, i) => h("button", { type: "button", class: "part", "aria-pressed": String(j.url === open), "data-focus": `job-${i}`,
      onclick: () => { open = j.url; view.classList.remove("folded"); draw(); } }, h("h3", {}, j.title), h("span", {}, [j.client, j.pay, j.where, `from ${j.source}`].filter(Boolean).join(" · "))))) : null,
      p(`I look in ${now.upwork.on ? "Upwork, " : ""}Remotive, Remote OK and Hacker News. They are free and need no account.`, "dim")]),
    now.gigs.length ? [h("h2", {}, "Your jobs"), h("ul", { class: "rows" }, now.gigs.map(g =>
      rowLink(`#/job/${g.id}`, GIG_LIGHTS[g.state] || "wait", g.title, [g.client, g.pay].filter(Boolean).join(" · "), `${GIG_NAMES[g.state]}, ${day(g.updated)}`)))] : null,
    h("div", { class: "foot" }, h("a", { class: "quiet", href: "#/facts" }, now.facts.length ? `Facts about me (${now.facts.length})` : "Facts about me"),
      ON_LAPTOP ? h("a", { class: "quiet", href: "#/upwork" }, now.upwork.on ? "Upwork (connected)" : "Connect Upwork") : null)];

  const draw = () => { if (here()) paint(`jobs-${way}`, left(), panel()); };
  draw();
  await follow(here, "/api/jobs", () => now, (next, before) => { now = next; if (!same(before.job, now.job)) draw(); });
}

// ---- one job -----------------------------------------------------------------------------------

async function gigPage(here, number) {
  const url = `/api/jobs/${number}`;
  let now = await api(url), other = false, picker = null, answering = false;
  if (!here()) return;
  const change = async (path, body = {}) => { now = await api(`${url}/${path}`, body); other = false; draw(); };
  const message = field("What the client wrote", remember.get(`said-${number}`), "Paste the client's message here.", { rows: 5, "data-focus": "said", oninput: e => remember.set(`said-${number}`, e.target.value) });
  const answer = async () => {
    if (!message.value.trim()) { message.focus(); throw new Problem("Paste what the client wrote first."); }
    await change("write", { message: message.value });
  };
  const move = state => () => change("move", { state });

  const panel = () => {
    const job = now.job, waiting = now.drafts.filter(d => ["held", "approved"].includes(d.state)).pop();
    if (job && job.state === "running") return working(job.kind === "gig" ? "Does it fit you?" : "Writing…", job, "Stopping after this step.");
    if (other) {
      picker = picker || repoPicker(now.all_repos, now.repos, () => { if (picker) draw(); });
      return repoSheet(picker, "Compare again", "Look for proof in", "Compare", () => change("compare", { repos: picker.need() }), { second: button("Cancel", () => { other = false; draw(); }) });
    }
    if (job && job.state === "failed") {
      return sheet(h("span", {}, "Not finished"), TROUBLE[job.error], trouble(job), [big("Try again", () => job.kind === "gig" ? change("compare") : now.state === "replied" || answering ? answer() : change("write")), button("Choose other repos", () => { other = true; draw(); })]);
    }
    if (!now.fit) return sheet("", "Not compared yet.", p("First I compare it with your work."), big("Compare it with my work", () => change("compare")));
    if (now.state === "won") return sheet("", "You got it.", p("Well done. Agree on price, date and what is included in writing before you start."), [big("Tell people about it", () => { remember.set("postway", "idea"); location.hash = "#/posts"; }), button("That was a mistake", move("sent"))]);
    if (now.state === "lost") return sheet("", "Closed.", p("Not every job is yours. The next one is easier."), [h("a", { class: "big", href: "#/jobs" }, "Find another job"), button("Open it again", move("sent"))]);
    if (waiting) {
      const kind = waiting.kind === "reply" ? "answer" : "proposal";
      return sheet(h("span", {}, waiting.state === "approved" ? "You said yes" : "Not sent yet"), `Your ${kind} is ready to read.`, p("Nothing has gone to the client."), [h("a", { class: "big", href: `#/draft/${waiting.id}` }, `Open my ${kind}`), button("Close this job", move("lost"))]);
    }
    if (now.state === "sent" && !answering) {
      return sheet(h("span", {}, `Sent ${day(now.sent_at)}`), "Did they answer?", p("I cannot see that by myself. Tell me, and I help you write back."),
        [big("Yes, they wrote back", () => { answering = true; draw(); message.focus(); }), h("div", { class: "pairs" }, button("I got the job", move("won")), button("They said no", move("lost")))]);
    }
    if (now.state === "replied" || answering) {
      return sheet(h("span", {}, "Your turn"), "What did they write?", message, [big("Write my answer", answer), h("div", { class: "pairs" }, button("I got the job", move("won")), button("They said no", move("lost")))]);
    }
    const all = now.fit.length, part = now.partly, some = now.shown + part;
    const title = !all ? "This job names no skills." : !some ? "Your work shows none of this." : now.shown === all ? "Your work shows all of it."
      : `Your work shows ${now.shown} of ${all}${part ? `, and a part of ${part} more` : ""}.`;
    const say = !all ? "I can still write to them. Read the job again first: is it a real job?" : !some ? "I would skip this one. A proposal costs time, and on some sites also money." : some * 2 < all ? "That is thin. Send it only if you can learn the rest." : "The proposal uses only what is shown, and says honestly what would be new.";
    return sheet(h("span", {}, "Does it fit?"), title, p(say), [big(some || !all ? "Write my proposal" : "Write it anyway", () => change("write")), button("Look in other repos", () => { other = true; draw(); })]);
  };

  const need = r => h("li", { class: "need" }, mark(r.light), h("div", {}, h("span", { class: r.light === "stop" ? "thin" : "heavy" }, r.need),
    h("small", {}, r.light === "stop" ? (r.why || "Nothing in your work shows this.") : r.light === "caution" ? `${r.ref === "your own facts" ? "You say so in your facts. Your code does not show it." : "Only partly."} ${r.why}` : r.why),
    r.quote ? h("details", { class: "show" }, h("summary", {}, "Show the line"), h("div", { class: "in" }, h("q", { class: "quote" }, r.quote), p([r.repo, r.ref].filter(Boolean).join(", ")))) : null));

  const left = () => [back("#/jobs", "Your jobs"), h("h1", { class: "small" }, now.title),
    h("p", { class: "lead" }, [now.client, now.pay].filter(Boolean).join(" · "), now.client || now.pay ? " · " : "", now.url ? outside(now.url, now.source === "Pasted" ? "Open the job" : `See it on ${now.source}`) : now.source === "Pasted" ? "Pasted by you" : now.source),
    now.warnings.length ? h("div", { class: "warn", role: "note" }, h("b", {}, "Be careful with this one"), h("ul", { class: "dots" }, now.warnings.map(w => h("li", {}, w)))) : null,
    now.fit && now.fit.length ? [h("h2", {}, "What they want, and what you can show"), h("ul", { class: "needs" }, now.fit.map(need))] : null,
    now.drafts.some(d => d.state === "posted") ? [h("h2", {}, "What you sent"), h("ul", { class: "rows" }, now.drafts.filter(d => d.state === "posted").map(d => rowLink(`#/draft/${d.id}`, "go", KIND_NAMES[d.kind], "", day(d.updated))))] : null,
    h("details", { class: "show whole", open: !now.fit }, h("summary", {}, "The whole job text"), h("div", { class: "in text" }, now.text)),
    h("div", { class: "foot" }, h("a", { class: "quiet", href: "#/facts" }, "Something missing? Add a fact about you"),
      button("Delete this job", async () => { if (confirm("Delete this job and what you wrote for it?")) { await api(`${url}/delete`, {}); location.hash = "#/jobs"; } }, "quiet bad"))];

  let drawn = "";
  const draw = () => {
    if (!here()) return;
    // The left side only changes when the job itself does, so an open line stays open.
    const looks = JSON.stringify({ ...now, job: null });
    paint(`gig-${number}`, looks === drawn ? null : left(), panel(), now.state === "won" ? "win" : "");
    drawn = looks;
  };
  const leaveFor = job => { if (job && job.kind === "words" && job.result && job.state !== "failed") { remember.set(`said-${number}`, ""); location.hash = `#/draft/${job.result}`; return true; } };
  markTab("#/jobs");
  draw();
  await follow(here, url, () => now, next => { now = next; if (leaveFor(now.job)) return "leave"; draw(); });
}

// ---- facts about you, and Upwork -----------------------------------------------------------------

async function factsPage(here) {
  const now = await api("/api/jobs");
  if (!here()) return;
  const box = field("Facts about me", now.facts.join("\n"), "One per line:\nI have 4 years of work experience with Power BI.\nI speak English, Tamil and German.", { rows: 9 });
  markTab("#/jobs");
  paint("facts", [back("#/jobs", "Your jobs"), h("h1", {}, "True things your code cannot show"),
    p("Years of work, languages you speak, tools from your day job. I may use them in posts and proposals. They stay amber, because only you vouch for them.", "lead"), box,
    p("No client names and no secrets. This list stays on the laptop, and parts of it go to Claude when it writes for you.", "dim")],
    sheet("", "One fact per line.", p("Write them the way you would say them to a client. Only true ones: the client will ask."),
      big("Save my facts", async () => {
        const saved = await api("/api/jobs/facts", { facts: box.value });
        box.value = saved.facts.join("\n");
        toast(saved.facts.length ? `Saved. ${saved.facts.length} on the list.` : "Saved. The list is empty.");
      })));
}

async function upworkPage(here) {
  let now = await api("/api/jobs");
  if (!here()) return;
  const command = text => h("div", { class: "command" }, h("span", { class: "copy" }, text), button("Copy", async () => toast(await copyText(text) ? "Copied." : "Select it and copy it by hand."), "quiet"));
  const check = async () => { now = await api("/api/upwork/check", {}); draw(); };
  const panel = () => {
    const job = now.job && now.job.kind === "upwork" ? now.job : null;
    if (job && job.state === "running") return working("Asking Upwork…", job, "Stopping after this step.");
    if (now.upwork.on) {
      return sheet(h("span", {}, "Connected"), "Upwork is connected.", [p(job && job.result ? job.result : "Look for new messages here. Look for jobs on the Jobs page."), p("New messages are shown on the first page.")],
        [big("Look for messages", check), h("a", { class: "sec", href: "#/jobs" }, "Find jobs"), button("Stop using Upwork", async () => { now = await api("/api/upwork/off", {}); draw(); })]);
    }
    return sheet(h("span", {}, "You do this once"), job && job.state === "failed" ? TROUBLE[job.error] : "Did both steps?", job && job.state === "failed" ? trouble(job) : p("Then I check if it works."), big("Check it", check));
  };
  const draw = () => {
    if (!here()) return;
    paint("upwork", [back("#/jobs", "Your jobs"), h("h1", {}, "Let me look at Upwork"),
      p("Upwork has its own free door for AI helpers. I use it to look for jobs and to read messages. You do not need it: pasting a job always works.", "lead"),
      now.upwork.on ? null : [h("h2", {}, "Two steps, in a terminal"), h("ol", { class: "steps" },
        h("li", {}, "Add Upwork to Claude Code:", command(now.upwork.add)),
        h("li", {}, "Sign in. Upwork's own page opens, and I never see your password:", command(now.upwork.login)))],
      h("h2", {}, "What I can and cannot do there"), h("ul", { class: "dots" },
        h("li", {}, "I can search and read. Tools that change something are locked."),
        h("li", {}, "I cannot send a proposal. That costs Connects, which is money, so you send it yourself."),
        h("li", {}, "I look only when you press a button. What I read is deleted after 30 days, as Upwork asks."),
        h("li", {}, "Each look uses a part of your Claude plan."))], panel());
  };
  markTab("#/jobs");
  draw();
  await follow(here, "/api/jobs", () => now, (next, before) => { now = next; if (!same(before.job, now.job)) draw(); });
}
