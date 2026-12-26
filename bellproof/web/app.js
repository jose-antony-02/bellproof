"use strict";
// Everything from outside is put on the page as plain text, never as HTML.

const view = document.getElementById("view");
let pageToken = "", me = null, visit = 0;

const ON_LAPTOP = location.hostname === "127.0.0.1";
const TABS = [["#/ideas", "Ideas"], ["#/", "Write"], ["#/profile", "Profile"], ["#/exam", "Exam"], ...(ON_LAPTOP ? [["#/phone", "Phone"], ["#/linkedin", "LinkedIn"]] : [])];

// ---- small helpers ----------------------------------------------------------

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) el.addEventListener(name.slice(2), value);
    else if (name === "class") el.className = value;
    else if (name in el && typeof value !== "string") el[name] = value;
    else el.setAttribute(name, value === true ? "" : value);
  }
  el.append(...kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false && k !== ""));
  return el;
}

function outside(url, text) {
  // Only real web links, so a strange address can never run code.
  return /^https:\/\//.test(url || "") ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text) : null;
}

let toastTimer;
function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 5000);
}

class Problem extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, body) {
  let reply;
  try {
    reply = await fetch(path, body === undefined ? {} : {
      method: "POST", body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", "X-Bellproof": pageToken },
    });
  } catch {
    throw new Problem("No answer from the laptop. Is it on, and is the Bellproof window open?", 0);
  }
  const data = await reply.json().catch(() => ({}));
  if (reply.status === 401) { locked(); throw new Problem("", 401); }
  if (!reply.ok) throw new Problem(data.message || "Something went wrong.", reply.status);
  return data;
}

// Runs a button's work: no double clicks, and problems are always said out loud.
function act(work) {
  return async event => {
    const button = event && event.currentTarget;
    if (button && button.disabled) return;
    if (button) button.disabled = true;
    try { await work(event); }
    catch (error) {
      if (!(error instanceof Problem)) console.error(error);
      if (error.status !== 401) toast(error.message || "Something went wrong.");
    }
    finally { if (button) button.disabled = false; }
  };
}

function button(text, work, look = "") {
  return h("button", { type: "button", class: `btn ${look}`, onclick: act(work) }, text);
}

function show(...parts) {
  view.replaceChildren(...parts.flat(Infinity).filter(Boolean));
}

const sleep = ms => new Promise(done => setTimeout(done, ms));

async function copyText(text) {
  // The modern way only works on secure pages; a phone on home Wi-Fi needs the old way.
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); return true; } catch { /* try the old way */ }
  }
  const box = h("textarea", { readonly: true });
  box.value = text;
  document.body.append(box);
  box.select();
  box.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { /* said below */ }
  box.remove();
  return ok;
}

// ---- getting in ---------------------------------------------------------------

function locked() {
  document.getElementById("tabs").replaceChildren();
  me = null;
  if (!ON_LAPTOP) return pairPage();
  show(h("h1", {}, "This browser has no key yet"),
    h("p", { class: "lead" }, "On the laptop, double-click Bellproof.cmd. It opens the app with a key for this browser."));
}

function pairPage() {
  const given = (location.hash.match(/^#\/pair\/(\d{6})$/) || [])[1] || "";
  const code = h("input", { type: "text", id: "code", class: "code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "6", placeholder: "000000" });
  code.value = given;
  const kind = /iPhone|iPad/.test(navigator.userAgent) ? "iPhone" : /Android/.test(navigator.userAgent) ? "Android phone" : "Phone";
  const pair = act(async () => {
    const reply = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: code.value, name: kind }) })
      .catch(() => { throw new Problem("No answer from the laptop. Is phone use still on there?", 0); });
    if (!reply.ok) throw new Problem((await reply.json().catch(() => ({}))).message || "That did not work.", 400);
    history.replaceState(null, "", "#/");
    await start();
  });
  code.addEventListener("keydown", e => { if (e.key === "Enter") pair(); });
  show(h("h1", {}, "Pair this phone"),
    h("p", { class: "lead" }, given ? "The code from the laptop is filled in. Press the button once." : "On the laptop, open Bellproof, press Phone, and type the 6 numbers you see there."),
    h("label", { for: "code" }, "One-time code"), code,
    h("button", { type: "button", class: "btn main", onclick: pair }, "Pair this phone"));
}

// ---- pages --------------------------------------------------------------------

const PAGES = [
  [/^#\/$/, writePage],
  [/^#\/ideas$/, ideasPage],
  [/^#\/draft\/(\d+)$/, draftPage],
  [/^#\/profile$/, profilePage],
  [/^#\/exam$/, examPage],
  ...(ON_LAPTOP ? [[/^#\/phone$/, phonePage], [/^#\/linkedin$/, linkedinPage]] : []),
];

function markTab(hash) {
  for (const tab of document.querySelectorAll("#tabs a")) {
    if (tab.getAttribute("href") === hash) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
  }
}

async function go() {
  const mine = ++visit;  // stops an old page's polling when you leave it
  const hash = location.hash || "#/";
  document.getElementById("tabs").replaceChildren(...TABS.map(([to, name]) =>
    h("a", { href: to }, name)));
  markTab(hash);
  for (const [pattern, page] of PAGES) {
    const match = hash.match(pattern);
    if (!match) continue;
    try { await page(() => mine === visit, ...match.slice(1)); }
    catch (error) {
      if (error.status === 401) return;
      if (!(error instanceof Problem)) console.error(error);
      show(h("div", { class: "note stop" }, h("p", {}, error.message || "Something went wrong."),
        button("Try again", go), " ", h("a", { href: "#/" }, "Back to the start")));
    }
    return;
  }
  location.hash = "#/";
}

// ---- choosing repos -------------------------------------------------------------

function repoPicker(about, wanted) {
  const box = h("div", {});
  const picked = new Set(wanted || about.chosen);
  const draw = () => {
    const known = about.repos.map(r => r.name);
    const own = about.repos.filter(r => !r.fork || picked.has(r.name));
    const extra = [...picked].filter(name => !known.includes(name)).map(name => ({ name }));
    const name = h("input", { type: "text", "aria-label": "Your GitHub name", placeholder: "Your GitHub name", autocapitalize: "none", autocomplete: "off", spellcheck: "false" });
    name.value = about.github;
    const find = act(async () => { about = await api("/api/github", { name: name.value }); draw(); });
    name.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); find(); } });
    const finder = h("div", { class: "row", hidden: Boolean(about.github) }, name, h("button", { type: "button", class: "btn", onclick: find }, "Find my repos"));
    box.replaceChildren(
      h("p", { class: "label" }, "Look for evidence in"),
      h("div", { class: "chips" }, [...own, ...extra].map(repo => h("label", { title: repo.about || "" },
        h("input", {
          type: "checkbox", checked: picked.has(repo.name),
          onchange: e => { e.target.checked ? picked.add(repo.name) : picked.delete(repo.name); },
        }), repo.name.split("/")[0] === about.github ? repo.name.split("/")[1] : repo.name))),
      about.github ? h("button", { type: "button", class: "link", onclick: () => { finder.hidden = false; name.focus(); } }, "Refresh the list, or change GitHub name")
        : h("p", { class: "quiet" }, "Only your public repos are read. No GitHub sign-in."),
      finder);
  };
  draw();
  return { box, picked: () => [...picked] };
}

// ---- write ------------------------------------------------------------------------

const STATE_NAMES = { held: "Held", approved: "Approved", rejected: "Rejected", posted: "Posted", posting: "Posting", unsure: "Look on LinkedIn" };

function counter(box) {
  const out = h("span", { class: "quiet" });
  const count = () => { out.textContent = `${box.value.length} of 3000 characters`; };
  box.addEventListener("input", count);
  count();
  return out;
}

function draftList(drafts) {
  if (!drafts.length) return null;
  return [h("h2", {}, "Your posts so far"), h("ul", { class: "list" }, drafts.map(d => h("li", {},
    h("a", { href: `#/draft/${d.id}` }, h("span", { class: `tag ${d.state}` }, STATE_NAMES[d.state] || d.state),
      h("span", {}, d.title || d.start), h("span", { class: "quiet" }, new Date(d.updated).toLocaleDateString())))))];
}

async function writePage(here) {
  const [about, { drafts }] = await Promise.all([api("/api/repos"), api("/api/drafts")]);
  if (!here()) return;
  const picker = repoPicker(about);
  const text = h("textarea", { id: "post", placeholder: "I built a small app that…" });
  text.value = sessionStorage.getItem("unsent") || "";
  text.addEventListener("input", () => sessionStorage.setItem("unsent", text.value));
  show(
    h("h1", {}, "Every sentence has to show its evidence"),
    h("label", { for: "post" }, "Paste or write your post"),
    text, counter(text), picker.box,
    button("Check it", async () => {
      if (!picker.picked().length) throw new Problem("Pick at least one repo to look in.");
      const draft = await api("/api/drafts", { text: text.value, repos: picker.picked() });
      sessionStorage.removeItem("unsent");
      try { await api(`/api/drafts/${draft.id}/check`, {}); }
      finally { location.hash = `#/draft/${draft.id}`; }
    }, "main"),
    draftList(drafts));
}

// ---- ideas ------------------------------------------------------------------------

async function ideasPage(here) {
  const about = await api("/api/repos");
  let now = await api("/api/ideas");
  const picker = repoPicker(about);
  const own = h("textarea", { id: "idea", class: "short", placeholder: "The day my own test caught me…" });
  const words = h("textarea", { id: "words", class: "short", placeholder: "One per line: client names, project names", autocapitalize: "none", spellcheck: "false" });
  words.value = now.words.join("\n");
  const list = h("div", { class: "stack" }), status = h("div", {});

  const send = async (path, body) => {
    now = await api(path, body);
    draw();
    status.scrollIntoView({ block: "center" });
  };
  const write = (idea, title, repos) => send("/api/write", { idea, title, repos });

  const draw = () => {
    const job = now.job, running = job && job.state === "running";
    status.replaceChildren(...[
      running ? board("", job.kind === "ideas" ? "LOOKING" : "WRITING", h("div", {}, `${job.step}…`, h("progress", {})),
        button("Stop", async () => { await api("/api/job/stop", {}); toast("Stopping after this step."); }, "small")) : null,
      job && job.state === "failed" ? h("div", { class: `note ${job.error === "limit" ? "caution" : "stop"}` }, h("p", {}, job.message)) : null,
    ].filter(Boolean));
    list.replaceChildren(...(running ? [] : now.ideas.map(idea => h("div", { class: "note idea" },
      h("h2", {}, idea.title), h("p", {}, idea.angle),
      h("p", { class: "quiet" }, `Rests on this line in ${idea.repo}:`), h("q", {}, idea.quote),
      button("Write this one", () => write(`${idea.title}. ${idea.angle} ${idea.quote}`, idea.title, [idea.repo]))))));
  };

  show(h("h1", {}, "What did you really do lately?"), picker.box,
    button("Suggest 3 ideas", async () => {
      if (!picker.picked().length) throw new Problem("Pick at least one repo to look in.");
      await send("/api/ideas", { repos: picker.picked() });
    }, "main"),
    status, list,
    h("label", { for: "idea" }, "Or start from your own idea"), own,
    button("Write a draft from this", () => write(own.value, "", picker.picked())),
    h("div", { class: "note" }, h("label", { for: "words" }, "Private words that must never go out"),
      h("p", { class: "quiet" }, "Kept on the laptop only. A text with one of these is stopped before it reaches the AI or LinkedIn."), words,
      button("Save private words", async () => {
        const saved = await api("/api/private-words", { words: words.value });
        words.value = saved.words.join("\n");
        toast(saved.words.length ? `Saved. ${saved.words.length} on the list.` : "Saved. The list is empty.");
      }, "small")));
  draw();
  while (here()) {
    await sleep(900);
    if (!here() || !now.job || now.job.state !== "running") continue;
    const next = await api("/api/ideas").catch(() => null);
    if (!next || !here()) continue;
    now = next;
    if (now.job && now.job.kind === "draft" && now.job.ref !== "ideas") { location.hash = `#/draft/${now.job.ref}`; return; }
    draw();
  }
}

// ---- one draft -----------------------------------------------------------------------

const SAYS = {
  backed: "BACKED", opinion: "YOUR OPINION", too_strong: "TOO STRONG",
  user_confirmed: "YOU VOUCH FOR IT", not_found: "NOTHING FOUND", contradicted: "THE WORK SAYS SOMETHING ELSE",
  blank: "YOUR WORDS GO HERE", ai_opinion: "THE AI'S OPINION, NOT YOURS YET",
};
const FROM = {
  test: "from a test", code: "from the code", commit: "from a commit message",
  docs: "only written in the docs", files: "from the list of files",
};
const MARKS = { go: "✓", caution: "!", stop: "✕" };
const WORDS = { go: "GO", caution: "CAUTION", stop: "STOP" };

function board(light, title, line, extra) {
  return h("section", { class: `board ${extra ? "working" : ""}`, "aria-live": "polite" },
    h("div", { class: "head", "aria-hidden": "true" },
      ["stop", "caution", "go"].map(l => h("i", { class: `${l} ${l === light ? "on" : ""}` }, MARKS[l]))),
    h("div", {}, h("b", {}, title), line), extra);
}

function plate(draft, claim, alone, redraw) {
  return h("div", { class: `plate ${claim.light}` },
    h("b", {}, SAYS[claim.verdict]),
    alone ? null : h("span", { class: "about" }, `About: ${claim.claim}`),
    claim.quote ? h("q", {}, claim.quote) : null,
    h("span", { class: "about" }, claim.verdict === "opinion" ? "Only you can know this. No fact to check." : claim.reason),
    claim.ref ? h("span", { class: "about" }, claim.url ? outside(claim.url, `See it on GitHub: ${claim.ref}`) : claim.ref,
      ` (${FROM[claim.strength] || claim.strength})`) : null,
    claim.verdict === "not_found" && draft.state === "held" ? button("It is true, I vouch for it", async () => {
      redraw(await api(`/api/drafts/${draft.id}/confirm`, { claim: claim.claim, hash: draft.hash }));
      toast("Saved as confirmed by you. It stays amber, because the code does not show it.");
    }, "small") : null);
}

function stopItem(draft, s, redraw) {
  const open = draft.state === "held";
  const without = () => {
    const before = draft.text.slice(0, s.start).replace(/(^|\n)[ \t•-]+$/, "$1").replace(/[ \t]+$/, "");
    const after = draft.text.slice(s.end).replace(/^[ \t]+/, "");
    const gap = before && !before.endsWith("\n") && after && !after.startsWith("\n") ? " " : "";
    return (before + gap + after).replace(/\n{3,}/g, "\n\n").trim();
  };
  return h("li", { class: s.light },
    h("div", { class: "lamp", role: "img", "aria-label": s.light ? WORDS[s.light] : "Not checked" }, MARKS[s.light] || "?"),
    h("div", { class: "said" }, s.text,
      s.softer && open ? h("div", { class: "softer" }, h("span", {}, "SOFTER WORDING"), s.softer) : null,
      open && (s.softer || s.light === "stop") ? h("div", { class: "row" },
        s.softer ? button("Use softer wording", async () => {
          redraw(await api(`/api/drafts/${draft.id}/softer`, { start: s.start, seen: draft.text }));
          toast("Swapped. The text changed, so check it again.");
        }, "small") : null,
        s.light === "stop" && draft.sentences.length > 1 ? button("Remove sentence", async () => {
          redraw(await api(`/api/drafts/${draft.id}/edit`, { text: without(), seen: draft.text }));
          toast("Removed. The text changed, so check it again.");
        }, "small") : null) : null),
    h("div", { class: "plates" }, s.claims.map(c => plate(draft, c, s.claims.length === 1, redraw))));
}

function headline(draft) {
  const n = light => draft.sentences.filter(s => s.light === light).length;
  const many = (count, one) => `${count} ${one}${count === 1 ? "" : "s"}`;
  if (draft.stops.length && !/^It has not|on red/.test(draft.stops[0])) return ["stop", "STOP", `${draft.stops[0]} Press Edit and take it out.`];
  if (!draft.checked) return ["", "NOT CHECKED YET", "Press Check it. Nothing can be approved before that."];
  if (draft.light === "stop") return ["stop", "STOP", `${many(n("stop"), "sentence")} on red. Change it, remove it, or vouch for it.`];
  if (draft.light === "caution") return ["caution", "CAUTION", `${many(n("caution"), "sentence")} on amber. You decide.`];
  return ["go", "GO", "Every fact is backed. Backed means the work shows it, not that you understand it."];
}

async function draftPage(here, number) {
  let draft, linkedin, editing = false, asking = false, posting = false;

  const start = async () => { draft = await api(`/api/drafts/${number}/check`, {}); redraw(draft); };

  const isPost = () => draft.kind === "post";

  const redraw = next => {
    if (!here()) return;
    if (next) { draft = next; editing = asking = posting = false; }
    const job = draft.job, running = job && job.state === "running";
    const failed = job && job.state === "failed" && !draft.checked ? job : null;
    const [light, title, line] = headline(draft);
    const done = ["posted", "posting", "unsure"].includes(draft.state);
    const top = running
      ? board("", "CHECKING", h("div", {}, job.total ? `${job.step}: ${job.done} of ${job.total}` : `${job.step}…`,
          h("progress", job.total ? { max: String(job.total), value: String(job.done) } : {})),
        button("Stop", async () => { await api("/api/job/stop", {}); toast("Stopping after the current sentence."); }, "small"))
      : board(light, title, h("span", {}, line));
    show(
      isPost() ? h("a", { href: "#/" }, "← All posts") : h("a", { href: "#/profile" }, "← Your profile"),
      draft.title ? h("h1", {}, draft.title) : null,
      draft.ai && !done ? h("p", { class: "lead" }, "The AI wrote the first draft. Make it sound like you before you say yes.") : null,
      top,
      failed ? h("div", { class: `note ${failed.error === "limit" ? "caution" : "stop"}` },
        h("p", {}, failed.message), failed.detail && failed.detail !== failed.message ? h("p", { class: "quiet" }, failed.detail) : null) : null,
      editing ? editor() : h("ol", { class: "track" }, draft.sentences.map(s => stopItem(draft, s, redraw))),
      !running && !draft.checked && !editing && !done ? button("Check it", start, "main") : null,
      draft.state === "approved" ? approvedNote() : null,
      draft.state === "rejected" ? h("div", { class: "note stop" }, h("p", {}, "Rejected. Nothing leaves this app."),
        h("div", { class: "row" }, button("Delete it for good", removeDraft, "bad"))) : null,
      draft.state === "posted" ? h("div", { class: "note go" }, h("p", {}, `${isPost() ? "Posted" : "Pasted"} on ${new Date(draft.posted_at).toLocaleString()}.`),
        h("div", { class: "row" }, button("Copy text", copy), draft.post_url ? outside(draft.post_url, "See it on LinkedIn") : null)) : null,
      draft.state === "posting" ? h("div", { class: "note caution" }, h("p", {}, "Sending it to LinkedIn. This happens once."), button("Reload", go)) : null,
      draft.state === "unsure" ? h("div", { class: "note caution" },
        h("p", {}, "LinkedIn gave no clear answer, so the post may or may not be there. Bellproof does not try again by itself."),
        h("p", {}, "Look at your posts on LinkedIn, then say what you see."),
        h("div", { class: "row" }, outside("https://www.linkedin.com/in/me/recent-activity/all/", "Open my LinkedIn posts"),
          button("It is there", () => settle(true)), button("It is not there", () => settle(false)))) : null,
      asking ? h("div", { class: "note caution" },
        h("p", {}, `${draft.cautions} on amber. Your code does not fully show ${draft.cautions === 1 ? "it" : "them"}. Approve anyway?`),
        h("div", { class: "row" }, button("Yes, approve", () => approve(true)), button("No, go back", () => { asking = false; redraw(); }))) : null,
      running || editing || done ? null : levers());
    if (asking) view.querySelector(".note.caution").scrollIntoView({ block: "center" });
  };

  const lever = (name, look, work, off) => h("button", {
    type: "button", class: `lever ${look}`, disabled: Boolean(off),
    "aria-pressed": String(draft.state === { approve: "approved", reject: "rejected" }[look]), onclick: act(work),
  }, name, h("i"));

  const levers = () => h("div", { class: "levers" },
    lever("Approve", "approve", async () => { if (draft.cautions) { asking = true; redraw(); } else await approve(false); },
      !draft.checked || draft.stops.length || draft.state === "approved"),
    lever("Edit", "edit", async () => { editing = true; redraw(); view.querySelector("textarea").focus(); }),
    lever("Reject", "reject", async () => { redraw(await api(`/api/drafts/${number}/reject`, {})); }, draft.state === "rejected"));

  const approve = async ok => {
    redraw(await api(`/api/drafts/${number}/approve`, { hash: draft.hash, cautions_ok: ok }));
    toast("Approved, for exactly these words.");
  };

  const copy = async () => {
    toast(await copyText(draft.text) ? "Copied. Paste it into LinkedIn." : "This browser did not allow copying. Press Edit and copy the text by hand.");
  };

  const removeDraft = async () => { await api(`/api/drafts/${number}/delete`, {}); location.hash = isPost() ? "#/" : "#/profile"; };

  const settle = async there => redraw(await api(`/api/drafts/${number}/settle`, { is_there: there }));

  const postNow = visible_to => async () => {
    redraw(await api(`/api/drafts/${number}/post`, { hash: draft.hash, visible_to }));
    toast(draft.state === "posted" ? "Posted on LinkedIn." : "No clear answer from LinkedIn. Please look there.");
  };

  const postPart = () => {
    if (!linkedin.connected || !isPost()) return null;
    if (!posting) return button("Post to LinkedIn", () => { posting = true; redraw(); view.querySelector(".sure").scrollIntoView({ block: "center" }); }, "main");
    return h("div", { class: "sure" }, h("p", {}, `This goes out now as ${linkedin.name || "you"}, once. Who may see it?`),
      h("div", { class: "row" }, button("Post for everyone", postNow("PUBLIC"), "main"),
        button("Post for connections only", postNow("CONNECTIONS")), button("Not now", () => { posting = false; redraw(); })));
  };

  const approvedNote = () => h("div", { class: "note go" },
    h("p", {}, "You said yes to exactly these words. Any change takes the yes away."),
    postPart(),
    h("div", { class: "row" }, button("Copy text", copy, linkedin.connected && isPost() ? "" : "main"),
      isPost() ? outside("https://www.linkedin.com/feed/", "Open LinkedIn") : outside("https://www.linkedin.com/in/me/", "Open my profile")),
    h("div", { class: "row" }, button(isPost() ? "I posted it" : "I pasted it", async () => {
      redraw(await api(`/api/drafts/${number}/posted`, {}));
      toast(isPost() ? "Saved in your list as posted." : "Noted.");
    }, "small")));

  const editor = () => {
    const text = h("textarea", { "aria-label": "Your post" });
    text.value = draft.text;
    const picker = repoPicker(about, draft.repos);
    return h("div", { class: "note" }, text, counter(text), picker.box,
      h("p", { class: "quiet" }, "Any change takes away the check and the yes."),
      h("div", { class: "row" },
        button("Save and check", async () => {
          redraw(await api(`/api/drafts/${number}/edit`, { text: text.value, seen: draft.text, repos: picker.picked() }));
          await start();
        }, "main"),
        button("Cancel", () => { editing = false; redraw(); })));
  };

  const about = await api("/api/repos");
  linkedin = await api("/api/linkedin");
  draft = await api(`/api/drafts/${number}`);
  markTab(isPost() ? "#/" : "#/profile");
  redraw();
  while (here()) {
    await sleep(900);
    if (!here() || !draft.job || draft.job.state !== "running") continue;
    try {
      const next = await api(`/api/drafts/${number}`);
      if (draft.job && draft.job.state === "running") redraw(next);
    } catch (error) { if (error.status === 401) return; }  // the laptop may be busy: ask again
  }
}

// ---- the exam -----------------------------------------------------------------------------

const ANSWERS = [
  ["backed", "Backed", "The code or a commit shows it, as strongly as it is said."],
  ["too_strong", "Too strong", "Partly true, but it says more than the work shows."],
  ["not_found", "Not found", "Nothing shows it. Also when it is true but you cannot see it here."],
  ["contradicted", "Wrong", "The work shows something different."],
  ["opinion", "Opinion", "A feeling or a plan. No fact to check."],
];
const NEEDS_PLACE = ["backed", "too_strong", "contradicted"];

async function examPage(here) {
  let { claims } = await api("/api/exam");
  let at = claims.findIndex(c => !c.answer), chosen = "", places = null, file = null, hits = null;
  const url = (what, extra = "") => `/api/exam/${claims[at].id}/${what}${extra}`;

  const move = to => { at = to; chosen = ""; places = file = hits = null; draw(); view.focus(); window.scrollTo(0, 0); };
  const next = () => {
    const later = claims.findIndex((c, i) => i > at && !c.answer);
    move(later >= 0 ? later : claims.findIndex(c => !c.answer));
  };
  const save = async (answer, evidence) => {
    ({ claims } = await api(url("answer"), { answer, evidence }));
    toast("Saved.");
    next();
  };
  const getPlaces = async () => { places = places || await api(url("places")); };
  const openFile = async (path, line) => {
    file = path.startsWith("commit ") ? { path, text: places.commits.find(c => c.ref === path)?.text || "" }
      : { ...await api(url("file", `?path=${encodeURIComponent(path)}`)), line };
    draw();
    view.querySelector(".file .hit, .file")?.scrollIntoView({ block: "center" });
  };

  const placeList = (pick, filter = "") => {
    const small = filter.toLowerCase();
    return h("div", { class: "places" },
      places.files.filter(f => f.toLowerCase().includes(small)).map(f => h("button", { type: "button", onclick: act(() => pick(f)) }, f)),
      places.commits.filter(c => `${c.ref} ${c.text}`.toLowerCase().includes(small)).map(c =>
        h("button", { type: "button", onclick: act(() => pick(c.ref)) }, c.ref, h("small", {}, c.text))));
  };

  const draw = () => {
    if (!here()) return;
    const marked = claims.filter(c => c.answer).length;
    const bar = [h("h1", {}, "You are the teacher"),
      h("p", { class: "lead" }, "Read each claim, look in the repo, and pick the right answer. The checker's own answer is never shown here."),
      h("div", {}, h("progress", { max: String(claims.length), value: String(marked), "aria-label": "Marked" }), h("p", { class: "quiet" }, `${marked} of ${claims.length} marked`))];
    if (at < 0) {
      show(bar, h("div", { class: "note go" }, h("p", {}, "All claims are marked. Thank you, teacher."),
        button("Look through my answers", () => move(0))));
      return;
    }
    const claim = claims[at];
    const search = h("input", { type: "search", "aria-label": "Search in the repo", placeholder: "Search in the repo" });
    const look = act(async () => { await getPlaces(); hits = (await api(url("search", `?q=${encodeURIComponent(search.value)}`))).hits; file = null; draw(); });
    search.addEventListener("keydown", e => { if (e.key === "Enter") look(); });
    const filter = h("input", { type: "search", "aria-label": "Filter files", placeholder: "Type part of a file name" });
    const list = h("div", {});
    if (chosen && places) {
      const fill = () => list.replaceChildren(placeList(p => save(chosen, p), filter.value));
      filter.addEventListener("input", fill);
      fill();
    }
    show(h("div", { class: "exam" }, bar),
      h("div", { class: "row spread" }, h("span", {}, `Question ${at + 1}. Repo: `, outside(`https://github.com/${claim.repo}`, claim.repo)),
        h("span", { class: "row" },
          button("← Back", () => move((at || claims.length) - 1), "small"),
          button("Skip →", () => move((at + 1) % claims.length), "small"))),
      h("p", { class: "claim" }, claim.claim),
      h("div", { class: "answers" }, ANSWERS.map(([id, name, help]) => h("button", {
        type: "button", "aria-pressed": String((chosen || claim.answer) === id),
        onclick: act(async () => {
          if (!NEEDS_PLACE.includes(id)) return save(id, "");
          await getPlaces();
          chosen = id;
          draw();
          view.querySelector(".which").scrollIntoView({ block: "start" });
        }),
      }, h("b", {}, name), h("span", {}, help)))),
      chosen ? h("div", { class: "note which" },
        h("h2", {}, "Which file or commit shows it?"),
        file ? button(`This one: ${file.path}`, () => save(chosen, file.path), "main") : null,
        filter, list,
        h("div", { class: "row" }, button("Save without a file", () => save(chosen, "")), button("Cancel", () => { chosen = ""; draw(); }))) : null,
      h("h2", {}, "Look for yourself"),
      h("div", { class: "row" }, search, h("button", { type: "button", class: "btn", onclick: look }, "Search"),
        button("Show all files", async () => { await getPlaces(); hits = null; file = null; draw(); })),
      hits ? (hits.length ? h("div", { class: "places" }, hits.map(hit => h("button", { type: "button", onclick: act(() => openFile(hit.place, hit.line)) },
        hit.line ? `${hit.place}, line ${hit.line}` : hit.place, h("small", {}, hit.text)))) : h("p", {}, "Nothing found. Try another word."))
        : places && !chosen ? placeList(p => openFile(p)) : null,
      file ? [h("p", { class: "label" }, file.path), h("div", { class: "file", tabindex: "0" }, file.text.split("\n").map((line, i) =>
        h("div", { class: file.line === i + 1 ? "hit" : null }, h("i", {}, String(i + 1)), line || " ")))] : null);
  };
  draw();
}

// ---- your profile ---------------------------------------------------------------------------

async function profilePage(here) {
  const about = await api("/api/repos");
  let now = await api("/api/profile");
  const picker = repoPicker(about);
  const status = h("div", {}), body = h("div", { class: "parts" });
  const better = id => now.better.find(b => b.id === id);

  const file = h("input", { type: "file", id: "file", accept: ".zip,.csv,.pdf" });
  file.addEventListener("change", act(async () => {
    const one = file.files[0];
    if (!one) return;
    let reply;
    try {
      reply = await fetch(`/api/profile/file?name=${encodeURIComponent(one.name)}`, {
        method: "POST", body: one, headers: { "Content-Type": "application/octet-stream", "X-Bellproof": pageToken } });
    } catch { throw new Problem("The file could not be read.", 0); }
    const data = await reply.json().catch(() => ({}));
    file.value = "";
    if (!reply.ok) throw new Problem(data.message || "The file could not be read.", reply.status);
    now = data;
    draw();
    toast("Read. Only your profile text was kept.");
  }));

  const check = (section, which) => async () => {
    const draft = await api("/api/profile/check", { section, which });
    location.hash = `#/draft/${draft.id}`;
  };

  const part = s => {
    const b = better(s.id);
    return h("section", { class: "part" }, h("h2", {}, s.name), h("div", { class: "two" },
      h("div", { class: "note" }, h("p", { class: "label" }, "Now"), h("p", { class: "text" }, s.now || "Not in your file."),
        s.now ? button("Check this", check(s.id, "now"), "small") : null),
      b ? h("div", { class: "note hint" }, h("p", { class: "label" }, "Suggested by the AI, not checked yet"), h("p", { class: "text" }, b.text),
        b.numbers.length ? h("p", { class: "warn" }, `These numbers are in neither your profile nor your code: ${b.numbers.join(", ")}`) : null,
        button("Check and use this", check(s.id, "better"), "small")) : null));
  };

  const skills = () => {
    const report = now.skills;
    if (!report) return null;
    const none = report.rows.filter(r => !r.ref), kept = r => now.kept.includes(r.skill);
    return h("section", { class: "part" }, h("h2", {}, "Skills"),
      h("p", { class: "quiet" }, "Your public code cannot show office work. You decide about those."),
      h("ul", { class: "list skills" }, report.rows.map(r => h("li", { class: r.ref ? "go" : kept(r) ? "caution" : "stop" },
        h("div", { class: "lamp", role: "img", "aria-label": r.ref ? "GO" : kept(r) ? "CAUTION" : "STOP" }, r.ref ? "✓" : kept(r) ? "!" : "✕"),
        h("div", {}, h("b", {}, r.skill), h("span", { class: "quiet" }, r.ref ? `Seen in ${r.ref}` : kept(r) ? "You vouch for it" : "Nothing in the public code you picked")),
        r.ref ? null : button(kept(r) ? "Undo" : "I vouch for it", async () => { now = await api("/api/profile/skill", { skill: r.skill, keep: !kept(r) }); draw(); }, "small")))),
      !report.rows.length ? h("p", {}, "There are no skills in your file.") : null,
      none.length ? null : h("p", {}, "Every listed skill shows up in your code."),
      report.extra.length ? h("div", { class: "note" }, h("p", {}, `Your code also shows: ${report.extra.join(", ")}.`),
        h("p", { class: "quiet" }, "Add one only if you can talk about it in an interview.")) : null);
  };

  const draw = () => {
    if (!here()) return;
    const job = now.job, running = job && job.state === "running";
    status.replaceChildren(...[
      running ? board("", "WORKING", h("div", {}, `${job.step}…`, h("progress", {})),
        button("Stop", async () => { await api("/api/job/stop", {}); toast("Stopping after this step."); }, "small")) : null,
      job && job.state === "failed" ? h("div", { class: `note ${job.error === "limit" ? "caution" : "stop"}` }, h("p", {}, job.message)) : null,
    ].filter(Boolean));
    body.replaceChildren(...[
      now.profile ? [
        now.why && now.better.length ? h("p", { class: "lead" }, now.why) : null,
        now.sections.map(part), skills(),
        h("div", { class: "note" }, h("p", {}, "Bellproof cannot change your LinkedIn. You copy what you like and paste it there yourself."),
          button("Delete my profile data from this app", async () => { now = await api("/api/profile/forget", {}); draw(); toast("Deleted from this laptop."); }, "small bad")),
      ] : null].flat(Infinity).filter(Boolean));
    steps.open = !now.profile;
    improve.hidden = !now.profile;
  };

  const steps = h("details", { class: "note" }, h("summary", {}, "Give me your profile file"),
    h("ol", {},
      h("li", {}, "On LinkedIn: Settings & Privacy, Data privacy, ", outside("https://www.linkedin.com/help/linkedin/answer/a1339364", "Download your data"), "."),
      h("li", {}, "Pick only the profile parts: Profile, Positions, Skills, Projects. Not messages."),
      h("li", {}, "LinkedIn mails you when the file is ready, often after about 10 minutes. Download the zip."),
      h("li", {}, "Pick that zip here.")),
    ON_LAPTOP ? [h("label", { for: "file" }, "The zip, one of its CSV files, or your profile saved as PDF"), file]
      : h("p", {}, "Choosing the file works on the laptop only."),
    h("p", { class: "quiet" }, "Only headline, About, jobs, projects and skills are read. Messages, contacts, address and birthday are never opened or kept."));

  const improve = h("div", { class: "improve" }, picker.box,
    h("p", { class: "quiet" }, "This sends your headline, About, jobs, projects and skills to Claude, together with public code."),
    button("Suggest better text", async () => { now = await api("/api/profile/better", { repos: picker.picked() }); draw(); status.scrollIntoView({ block: "center" }); }, "main"));

  show(h("h1", {}, "Your profile, with evidence"), steps, improve, status, body);
  draw();
  while (here()) {
    await sleep(900);
    if (!here() || !now.job || now.job.state !== "running") continue;
    const next = await api("/api/profile").catch(() => null);
    if (next && here()) { now = next; draw(); }
  }
}

// ---- use it on your phone ------------------------------------------------------------------

function qrPicture(rows) {
  const side = rows.length + 8, canvas = h("canvas", { class: "qr", role: "img", "aria-label": "QR code to pair your phone" });
  canvas.width = canvas.height = side * 8;
  const pen = canvas.getContext("2d");
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.fillStyle = "#000";
  rows.forEach((row, y) => [...row].forEach((dot, x) => { if (dot === "1") pen.fillRect((x + 4) * 8, (y + 4) * 8, 8, 8); }));
  return canvas;
}

async function phonePage(here) {
  let now = await api("/api/phone"), clock;
  const change = (what, body = {}) => async () => { now = await api(`/api/phone/${what}`, body); draw(); };
  const place = { home: ["At home, on this Wi-Fi", "Your phone must be on the same Wi-Fi."],
    tailscale: ["Anywhere, through Tailscale", "Needs the free Tailscale app on your phone, signed in like this laptop. It is private and encrypted."] };

  const draw = () => {
    if (!here()) return;
    clock = h("span", {});
    show(h("h1", {}, "Use it on your phone"),
      h("p", { class: "lead" }, "The laptop does the work, so it must stay on, awake, and with Bellproof open."),
      now.on ? [
        now.code ? h("div", { class: "note pairing" }, qrPicture(now.qr), h("div", {},
          h("h2", {}, "Scan this with your phone's camera"),
          h("p", {}, "Or open this address on the phone and type the code:"),
          h("p", { class: "address" }, now.url), h("p", { class: "bigcode" }, now.code), clock))
          : h("div", { class: "note" }, h("p", {}, "The code is used or too old. A paired phone stays paired."), button("New code", change("code"), "main")),
        h("div", { class: "note go" }, h("p", {}, `Phone use is on at ${now.url}`), button("Turn off", change("off"))),
      ] : [
        h("p", {}, "Phone use is off. Nobody else can reach this app now."),
        now.places.length ? h("div", { class: "places-row" }, now.places.map(p => h("div", { class: "note" },
          h("h2", {}, place[p.kind][0]), h("p", {}, place[p.kind][1]), button("Turn on", change("on", { address: p.address }), "main"))))
          : h("div", { class: "note stop" }, h("p", {}, "This laptop is not on a network now. Join your Wi-Fi, then reload this page.")),
      ],
      now.phones.length ? [h("h2", {}, "Paired phones"), h("ul", { class: "list phones" }, now.phones.map(p => h("li", { class: "row spread" },
        h("span", {}, `${p.name}, paired ${p.added}`), button("Forget", change("forget", { id: p.id }), "small bad"))))] : null,
      h("div", { class: "note help" },
        h("h2", {}, "If Windows asks something"),
        h("ul", {}, h("li", {}, "Windows may ask if Python may use the network. That is this app."),
          h("li", {}, "At home: allow it for the kind of network your home Wi-Fi is set to (Private is the safer setting)."),
          h("li", {}, "If the page does not open on the phone, that question was probably answered with Cancel.")),
        h("h2", {}, "Put it on your home screen"),
        h("ul", {}, h("li", {}, "Android, Chrome: menu ⋮, then Add to home screen."),
          h("li", {}, "iPhone, Safari: Share button, then Add to Home Screen. If the icon asks for a code, press New code here.")),
        h("h2", {}, "Stay safe"),
        h("ul", {}, h("li", {}, "Only turn this on at home. On the Wi-Fi way, the page is not encrypted, so others on the same Wi-Fi could listen in."),
          h("li", {}, "Never open a port for it on your router."))));
  };

  draw();
  while (here()) {
    await sleep(1000);
    if (!here() || !now.on) continue;
    now.seconds -= 1;
    if (now.code) clock.textContent = `This code works once, for ${Math.max(0, Math.floor(now.seconds / 60))}:${String(Math.max(0, now.seconds % 60)).padStart(2, "0")} more.`;
    if (now.seconds % 3 === 0 || (now.code && now.seconds <= 0)) {
      const next = await api("/api/phone").catch(() => null);
      if (!next || !here()) continue;
      const changed = next.code !== now.code || next.phones.length !== now.phones.length || next.on !== now.on;
      if (next.phones.length > now.phones.length) toast("Your phone is paired.");
      now = next;
      if (changed) draw();
    }
  }
}

// ---- connecting LinkedIn ----------------------------------------------------------------------

async function linkedinPage(here) {
  let now = await api("/api/linkedin"), changing = false;
  const draw = () => {
    if (!here()) return;
    const id = h("input", { type: "text", id: "cid", autocomplete: "off", spellcheck: "false" });
    const secret = h("input", { type: "password", id: "csecret", autocomplete: "off" });
    const keys = !now.keys || changing;
    show(h("h1", {}, "Post straight to LinkedIn"),
      h("p", { class: "lead" }, "You do not need this. Copy always works. With it, a post goes out when you approve it and press Post, once, and never by itself."),
      now.note ? h("div", { class: "note stop" }, h("p", {}, now.note)) : null,
      !now.possible ? h("div", { class: "note caution" }, h("p", {}, "This part needs Windows. Use Copy here."))
        : now.connected && !changing ? h("div", { class: "note go" },
          h("p", {}, `Connected as ${now.name || "you"}. LinkedIn asks you to sign in again in ${now.days} days.`),
          h("div", { class: "row" }, button("Connect again", connect), button("Disconnect", async () => { now = await api("/api/linkedin/forget", {}); draw(); toast("Keys and sign-in are deleted from this laptop."); }, "bad")))
          : keys ? h("div", { class: "note" },
            h("h2", {}, "1. Make your own LinkedIn app"),
            h("ol", {},
              h("li", {}, "Open ", outside("https://www.linkedin.com/developers/apps", "linkedin.com/developers/apps"), " and press Create app."),
              h("li", {}, "Give it a name. For the Page, pick the default one for individual developers if you have no company Page."),
              h("li", {}, "In the Products tab, add ", h("b", {}, "Share on LinkedIn"), " and ", h("b", {}, "Sign In with LinkedIn using OpenID Connect"), "."),
              h("li", {}, "In the Auth tab, add this redirect URL, exactly:", h("p", { class: "address" }, now.redirect)),
              h("li", {}, "Copy the Client ID and Client Secret from the Auth tab into the boxes below.")),
            h("h2", {}, "2. Give the keys to this laptop"),
            h("label", { for: "cid" }, "Client ID"), id, h("label", { for: "csecret" }, "Client Secret"), secret,
            h("p", { class: "quiet" }, "They are kept in Windows Credential Manager, not in a file. The AI never sees them."),
            h("div", { class: "row" }, button("Save keys", async () => { now = await api("/api/linkedin/keys", { id: id.value, secret: secret.value }); changing = false; draw(); }, "main"),
              changing ? button("Cancel", () => { changing = false; draw(); }) : null))
            : h("div", { class: "note" }, h("h2", {}, "3. Sign in at LinkedIn"), h("p", {}, "LinkedIn's own page opens. Bellproof never sees your password."),
              h("div", { class: "row" }, button("Connect LinkedIn", connect, "main"), button("Change keys", () => { changing = true; draw(); }))));
  };
  const connect = async () => { location.href = (await api("/api/linkedin/connect", {})).url; };
  draw();
}

// ---- start -----------------------------------------------------------------------------------

async function start() {
  try {
    me = await api("/api/me");
    pageToken = me.token;
  } catch (error) {
    if (error.status !== 401) show(h("div", { class: "note stop" }, h("p", {}, error.message), button("Try again", () => location.reload())));
    return;
  }
  go();
}

window.addEventListener("hashchange", () => (me ? go() : start()));
start();
