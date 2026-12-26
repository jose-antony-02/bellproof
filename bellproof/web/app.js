"use strict";
// Everything from outside is put on the page as plain text, never as HTML.
// A screen has two parts: #left is what you read, #panel is the one next step.

const view = document.getElementById("view"), leftBox = document.getElementById("left"), panelBox = document.getElementById("panel");
let pageToken = "", me = null, visit = 0;

const ON_LAPTOP = location.hostname === "127.0.0.1";
const TABS = [["#/ideas", "Ideas", "ideas"], ["#/", "Write", "write"], ["#/profile", "Profile", "profile"]];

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

function button(text, work, look = "sec") {
  return h("button", { type: "button", class: look, onclick: act(work) }, text);
}
const big = (text, work, props = {}) => h("button", { type: "button", class: "big", onclick: act(work), ...props }, text);

function icon(name) {
  const make = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
  const svg = make("svg"), use = make("use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#${name}`);
  svg.append(use);
  return svg;
}
const mark = light => h("span", { class: `mark ${light || "wait"}` }, icon(light || "wait"));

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

// ---- drawing a screen -----------------------------------------------------------

// `left` null keeps what is there. The same `key` means the same screen, so your place is kept.
function paint(key, left, panel, look = "") {
  const same = view.dataset.key === key, title = panelBox.querySelector("h2")?.textContent;
  const places = [leftBox.scrollTop, panelBox.querySelector(".body")?.scrollTop || 0];
  const focus = same && document.activeElement?.dataset?.focus;
  const typed = focus && document.activeElement.selectionStart;
  view.dataset.key = key;
  if (!same) view.classList.remove("folded");
  if (left) leftBox.replaceChildren(...[left].flat(Infinity).filter(Boolean));
  view.className = `${panel ? "" : "wide"} ${view.classList.contains("folded") ? "folded" : ""}`;
  panelBox.hidden = !panel;
  panelBox.className = look;
  panelBox.replaceChildren(...(panel || []).flat(Infinity).filter(Boolean));
  panelBox.querySelector(".less")?.setAttribute("aria-expanded", String(!view.classList.contains("folded")));
  leftBox.scrollTop = same ? places[0] : 0;
  const body = panelBox.querySelector(".body"), now = panelBox.querySelector("h2")?.textContent;
  if (body && same && now === title) body.scrollTop = places[1];
  if (same && now && now !== title) document.getElementById("news").textContent = now;
  if (focus) {
    const again = view.querySelector(`[data-focus="${CSS.escape(focus)}"]`);
    if (again) { again.focus({ preventScroll: true }); if (typed !== undefined && typed !== null) again.setSelectionRange?.(typed, typed); }
    else if (document.activeElement === document.body) view.focus({ preventScroll: true });
  }
}

function sheet(head, title, body, acts) {
  const fold = h("button", { type: "button", class: "less", "aria-label": "Hide or show this panel",
    onclick: () => fold.setAttribute("aria-expanded", String(!view.classList.toggle("folded"))) }, icon("next"));
  return [h("div", { class: "head" }, head, fold),
    h("div", { class: "body" }, h("h2", {}, title), body),
    h("div", { class: "acts" }, acts)];
}

const p = (text, look) => h("p", look ? { class: look } : {}, text);

function bar(done, total) {
  const fill = h("i");
  if (total) requestAnimationFrame(() => { fill.style.width = `${Math.round(100 * done / total)}%`; });
  return h("div", { class: `bar ${total ? "" : "busy"}`, role: "progressbar", "aria-label": "Progress",
    "aria-valuemin": total ? "0" : null, "aria-valuemax": total ? String(total) : null, "aria-valuenow": total ? String(done) : null }, fill);
}

function working(title, job, after) {
  return sheet(h("span", {}, "Working"), title,
    [p(job.total ? `${job.step}: ${job.done} of ${job.total}` : `${job.step}…`), bar(job.done, job.total)],
    button("Stop", async () => { await api("/api/job/stop", {}); toast(after); }));
}

const TROUBLE = {
  limit: "Your Claude plan limit is reached.", missing: "Claude Code is missing.", signin: "Claude Code is not signed in.",
  ai: "Claude gave no usable answer.", stopped: "Stopped.", bug: "Something broke.", other: "That did not work.",
};
const trouble = job => [p(job.message), job.detail && job.detail !== job.message ? p(job.detail) : null];

// ---- the bell: off until you switch it on in Settings ----------------------------

const bellOn = () => { try { return localStorage.getItem("bell") === "on"; } catch { return false; } };
let sounds;
function ring() {
  if (!bellOn()) return;
  try {
    sounds = sounds || new AudioContext();
    sounds.resume();
    for (const [times, loud, long] of [[1, .1, 1.6], [2, .045, 1.1], [2.76, .03, .7], [5.4, .01, .35]]) {
      const tone = sounds.createOscillator(), gain = sounds.createGain(), at = sounds.currentTime;
      tone.frequency.value = 660 * times;
      gain.gain.setValueAtTime(0, at);
      gain.gain.linearRampToValueAtTime(loud, at + .006);
      gain.gain.exponentialRampToValueAtTime(.0001, at + long);
      tone.connect(gain).connect(sounds.destination);
      tone.start(at);
      tone.stop(at + long);
    }
  } catch { /* no sound here, nothing lost */ }
}

// ---- getting in ---------------------------------------------------------------

function locked() {
  document.getElementById("tabs").replaceChildren();
  document.getElementById("gear").hidden = true;
  me = null;
  if (!ON_LAPTOP) return pairPage();
  paint("locked", [h("h1", {}, "This browser has no key yet"),
    p("On the laptop, double-click Bellproof.cmd. It opens the app with a key for this browser.", "lead")]);
}

function pairPage() {
  const given = (location.hash.match(/^#\/pair\/(\d{6})$/) || [])[1] || "";
  const code = h("input", { type: "text", class: "field code", "aria-label": "One-time code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "6", placeholder: "000000" });
  code.value = given;
  const kind = /iPhone|iPad/.test(navigator.userAgent) ? "iPhone" : /Android/.test(navigator.userAgent) ? "Android phone" : "Phone";
  const pair = async () => {
    const reply = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: code.value, name: kind }) })
      .catch(() => { throw new Problem("No answer from the laptop. Is phone use still on there?", 0); });
    if (!reply.ok) throw new Problem((await reply.json().catch(() => ({}))).message || "That did not work.", 400);
    history.replaceState(null, "", "#/");
    await start();
  };
  code.addEventListener("keydown", e => { if (e.key === "Enter") act(pair)(); });
  paint("pair", [h("h1", {}, "Your posts, in your pocket"), p("Your laptop does the work. This phone shows it.", "lead")],
    sheet(h("span", {}, "One time only"), "Pair this phone",
      [p(given ? "The code from the laptop is filled in. Press the button once."
        : "On the laptop, open Bellproof, then Settings, then Phone. Type the 6 numbers you see there."), code],
      big("Pair this phone", pair)));
}

// ---- pages --------------------------------------------------------------------

const PAGES = [
  [/^#\/$/, writePage],
  [/^#\/ideas$/, ideasPage],
  [/^#\/draft\/(\d+)$/, draftPage],
  [/^#\/profile$/, profilePage],
  [/^#\/settings$/, settingsPage],
  [/^#\/private$/, privatePage],
  [/^#\/exam$/, examPage],
  ...(ON_LAPTOP ? [[/^#\/phone$/, phonePage], [/^#\/linkedin$/, linkedinPage]] : []),
];

function markTab(hash) {
  for (const tab of document.querySelectorAll("#tabs a, #gear")) {
    if (tab.getAttribute("href") === hash) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
  }
}

async function go() {
  const mine = ++visit;  // stops an old page's polling when you leave it
  const hash = location.hash || "#/";
  document.getElementById("tabs").replaceChildren(...TABS.map(([to, name, sign]) => h("a", { href: to }, icon(sign), h("span", {}, name))));
  document.getElementById("gear").hidden = false;
  markTab(["#/phone", "#/linkedin", "#/exam", "#/private"].includes(hash) ? "#/settings" : hash);
  for (const [pattern, page] of PAGES) {
    const match = hash.match(pattern);
    if (!match) continue;
    try { await page(() => mine === visit, ...match.slice(1)); }
    catch (error) {
      if (error.status === 401 || mine !== visit) return;
      if (!(error instanceof Problem)) console.error(error);
      paint("problem", h("h1", {}, "That did not work"),
        sheet("", "Something is in the way.", p(error.message || "Something went wrong."), [big("Try again", go), h("a", { class: "sec", href: "#/" }, "Back to the start")]));
    }
    return;
  }
  location.hash = "#/";
}

const back = (to, text) => h("p", { class: "crumb" }, h("a", { href: to }, `← ${text}`));

// ---- choosing repos -------------------------------------------------------------

function repoPicker(about, wanted, changed = () => {}) {
  const box = h("div", { class: "stack" });
  const picked = new Set(wanted || about.chosen);
  let asking = !about.github;
  const name = h("input", { type: "text", class: "field", "aria-label": "Your GitHub name", placeholder: "Your GitHub name", autocapitalize: "none", autocomplete: "off", spellcheck: "false" });
  name.value = about.github;
  const find = async () => { about = await api("/api/github", { name: name.value }); asking = false; draw(); };
  name.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); act(find)(); } });
  const draw = () => {
    const known = about.repos.map(r => r.name);
    const own = about.repos.filter(r => !r.fork || picked.has(r.name));
    own.sort((a, b) => picked.has(b.name) - picked.has(a.name));  // what you picked comes first
    const extra = [...picked].filter(repo => !known.includes(repo)).map(repo => ({ name: repo }));
    box.replaceChildren(...(asking ? [p("Only your public repos are read. No sign-in."), name] : [
      h("fieldset", { class: "chips", "aria-label": "Repos to look in" }, [...extra, ...own].map(repo => h("label", { title: repo.about || "" },
        h("input", {
          type: "checkbox", checked: picked.has(repo.name),
          onchange: e => { e.target.checked ? picked.add(repo.name) : picked.delete(repo.name); },
        }), repo.name.split("/")[0] === about.github ? repo.name.split("/")[1] : repo.name))),
      !own.length && !extra.length ? p("No public repos of your own were found under that name.") : "",
      h("button", { type: "button", class: "link", onclick: () => { asking = true; draw(); name.focus(); changed(); } }, "Refresh, or change GitHub name")]));
    changed();
  };
  draw();
  return { box, find, asking: () => asking, picked: () => [...picked],
    need: () => { if (!picked.size) throw new Problem("Pick at least one repo to look in."); return [...picked]; } };
}

// A panel that first needs your repos, then does its real job.
function repoSheet(picker, head, title, action, work, { above = null, second = null } = {}) {
  return picker.asking()
    ? sheet(h("span", {}, "First step"), "Where is your work?", picker.box, big("Find my repos", picker.find))
    : sheet(h("span", {}, head), title, [above, picker.box], [big(action, work), second]);
}

// ---- write ------------------------------------------------------------------------

const STATE_NAMES = { held: "Not approved", approved: "Approved", rejected: "Rejected", posted: "Posted", posting: "Posting", unsure: "Look on LinkedIn" };

function writing(value, label, hint, changed = () => {}) {
  const box = h("textarea", { class: "new", "aria-label": label, placeholder: hint, "data-focus": "writing" });
  const count = h("span", { class: "dim" });
  const look = () => {
    count.textContent = `${box.value.length} of 3000 characters`;
    box.classList.toggle("long", box.value.length > 280);
    if (!CSS.supports("field-sizing", "content")) { box.style.height = "auto"; box.style.height = `${box.scrollHeight}px`; }
  };
  box.value = value;
  box.addEventListener("input", () => { look(); changed(box.value); });
  look();
  requestAnimationFrame(look);
  return { box, count };
}

const day = when => new Date(when).toLocaleDateString(undefined, { day: "numeric", month: "short" });

async function writePage(here) {
  const [about, { drafts }] = await Promise.all([api("/api/repos"), api("/api/drafts")]);
  if (!here()) return;
  const { box: text, count } = writing(sessionStorage.getItem("unsent") || "", "Your post",
    "Write or paste your post here. Words your work can back will turn heavy.", value => sessionStorage.setItem("unsent", value));
  const left = [
    h("h1", {}, about.github ? "What do you want to say?" : "New words start thin."), text, count,
    drafts.length ? [h("h2", {}, "Your posts"), h("ul", { class: "rows" }, drafts.map(d => h("li", {},
      h("a", { class: "row", href: `#/draft/${d.id}` }, mark({ approved: "go", posted: "go", rejected: "stop", unsure: "caution" }[d.state]),
        h("span", { class: `one ${["approved", "posted"].includes(d.state) ? "heavy" : "thin"}` }, d.title || d.start),
        h("small", {}, STATE_NAMES[d.state] || d.state, h("br"), day(d.updated))))))] : null];
  const check = async () => {
    if (!text.value.trim()) { text.focus(); throw new Problem("Write or paste something first."); }
    const draft = await api("/api/drafts", { text: text.value, repos: picker.need() });
    sessionStorage.removeItem("unsent");
    try { await api(`/api/drafts/${draft.id}/check`, {}); }
    finally { location.hash = `#/draft/${draft.id}`; }
  };
  let first = true;
  const draw = () => { if (picker && here()) { paint("write", first ? left : null, repoSheet(picker, "Your public repos", "Look for proof in", "Check it", check)); first = false; } };
  let picker = null;
  picker = repoPicker(about, null, draw);
  draw();
}

// ---- ideas ------------------------------------------------------------------------

async function ideasPage(here) {
  const about = await api("/api/repos");
  let now = await api("/api/ideas"), picked = now.ideas.length ? 0 : "more", own = sessionStorage.getItem("idea") || "", picker = null;
  if (!here()) return;

  const send = async (path, body) => { now = await api(path, body); draw(); };
  const write = (idea, title, repos) => send("/api/write", { idea, title, repos });
  const pick = what => () => { picked = what; view.classList.remove("folded"); draw(); };
  const choice = (what, text) => h("button", { type: "button", "aria-pressed": String(picked === what), "data-focus": `idea-${what}`, onclick: pick(what) }, text);

  const panel = () => {
    const job = now.job;
    if (job && job.state === "running") return working(job.kind === "ideas" ? "Looking through your work…" : "Writing a first draft…", job, "Stopping after this step.");
    const failed = job && job.state === "failed" ? trouble(job) : null;
    if (picked === "own") {
      const box = h("textarea", { class: "field", rows: "4", "aria-label": "Your idea", placeholder: "The day my own test caught me…", "data-focus": "own" });
      box.value = own;
      box.addEventListener("input", () => { own = box.value; sessionStorage.setItem("idea", own); });
      return repoSheet(picker, "Your own idea", failed ? TROUBLE[job.error] : "Tell it like you would tell a friend.", "Write a draft",
        () => write(own, "", picker.need()), { above: [failed, box] });
    }
    const idea = now.ideas[picked];
    if (!idea) {
      return repoSheet(picker, failed ? "Last try" : "Your public repos", failed ? TROUBLE[job.error] : now.ideas.length ? "Look for three more in" : "Look for ideas in",
        "Suggest 3 ideas", () => send("/api/ideas", { repos: picker.need() }), { above: failed });
    }
    return sheet(h("span", {}, idea.repo), failed ? TROUBLE[job.error] : idea.angle, [failed,
      h("details", { class: "show" }, h("summary", {}, "Show the line it rests on"), h("div", { class: "in" }, h("q", { class: "quote" }, idea.quote)))],
      big(failed ? "Try again" : "Write this one", () => write(`${idea.title}. ${idea.angle} ${idea.quote}`, idea.title, [idea.repo])));
  };

  const draw = () => {
    if (!here() || !picker) return;
    paint("ideas", [h("h1", {}, "What did you really do lately?"),
      h("div", { class: "picks" }, now.ideas.map((idea, i) => choice(i, idea.title)),
        choice("own", "An idea of my own"), choice("more", now.ideas.length ? "Three more ideas" : "Ideas from my work")),
      h("div", { class: "foot" }, h("a", { class: "quiet", href: "#/private" }, now.words.length ? `Private words (${now.words.length})` : "Private words"))],
      panel());
  };

  picker = repoPicker(about, null, () => draw());
  draw();
  while (here()) {
    await sleep(900);
    if (!here() || !now.job || now.job.state !== "running") continue;
    const next = await api("/api/ideas").catch(() => null);
    if (!next || !here()) continue;
    const before = now.job;
    now = next;
    if (now.job && now.job.kind === "draft" && now.job.ref !== "ideas") { sessionStorage.removeItem("idea"); location.hash = `#/draft/${now.job.ref}`; return; }
    if (now.job && now.job.state === "done" && now.job.kind === "ideas") picked = 0;
    if (!same(before, now.job)) draw();
  }
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

async function privatePage(here) {
  const now = await api("/api/ideas");
  if (!here()) return;
  const words = h("textarea", { class: "field", rows: "7", "aria-label": "Private words", placeholder: "One per line: client names, project names", autocapitalize: "none", spellcheck: "false" });
  words.value = now.words.join("\n");
  paint("private", [back("#/settings", "Settings"), h("h1", {}, "Words that must never go out"),
    p("Kept on the laptop only. A text with one of these is stopped before it reaches the AI or LinkedIn.", "lead"), words],
    sheet("", "One word or name per line.", p("Client names, project names, anything secret."),
      big("Save private words", async () => {
        const saved = await api("/api/private-words", { words: words.value });
        words.value = saved.words.join("\n");
        toast(saved.words.length ? `Saved. ${saved.words.length} on the list.` : "Saved. The list is empty.");
      })));
}

// ---- one draft -----------------------------------------------------------------------

const SAYS = {
  backed: "Backed", opinion: "Your opinion", too_strong: "Too strong", user_confirmed: "You vouch for it", not_found: "Nothing found",
  contradicted: "Your work says something else", blank: "Your words go here", ai_opinion: "The AI's opinion",
  no_fact: "Nothing to check", odd_tag: "Tag not in your work", ai_link: "The AI's link",
};
const TITLES = {
  backed: "Your work shows this.", opinion: "This is your opinion.", too_strong: "This says more than your work shows.",
  user_confirmed: "You vouch for this.", not_found: "Nothing shows this.", contradicted: "Your work says something else.",
  blank: "Your own words go here.", ai_opinion: "The AI wrote this opinion.",
  no_fact: "Nothing to check here.", odd_tag: "This tag is not in your work.", ai_link: "The AI added this link.",
};
const FROM = {
  test: "from a test", code: "from the code", commit: "from a commit message",
  docs: "only written in the docs", files: "from the list of files",
};

// The words that disappear in the softer wording, if it is only a few. Those are the loud ones.
function loudWords(sentence, softer) {
  if (!softer) return [];
  const plain = word => word.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const kept = new Set(softer.split(/\s+/).map(plain)), all = sentence.split(/\s+/).map(plain).filter(Boolean);
  const gone = [...new Set(all.filter(word => !kept.has(word)))];
  return gone.length <= 3 && gone.length * 2 < all.length ? gone : [];
}

function sentenceSpan(s, i, look, on, pick) {
  const loud = loudWords(s.text, s.softer), light = s.light;
  const words = s.text.split(/(\s+)/), last = words.pop();
  const say = word => loud.includes(word.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "")) ? h("em", {}, word) : word;
  const name = light ? SAYS[(s.claims.find(c => c.light === light) || {}).verdict] || "" : "Not checked";
  const span = h("span", { class: `s ${look} ${on ? "on" : ""}`, role: "button", tabindex: "0", "aria-pressed": String(on), "aria-label": `${name}: ${s.text}`, "data-focus": `s${i}`, onclick: pick },
    words.map(say), h("span", { class: last.length < 24 ? "nw" : "" }, say(last), light ? mark(light) : null));
  span.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
  return span;
}

function proof(claim) {
  if (!claim.quote && !claim.ref) return null;
  const link = claim.ref ? (claim.url ? outside(claim.url, `See it on GitHub: ${claim.ref}`) : claim.ref) : null;
  return h("details", { class: "show" }, h("summary", {}, "Show the line"), h("div", { class: "in" },
    claim.quote ? h("q", { class: "quote" }, claim.quote) : null,
    link ? h("p", {}, link, ` (${FROM[claim.strength] || claim.strength})`) : null,
    claim.light === "go" ? p(claim.reason) : null));
}
const worstFirst = claims => ["stop", "caution", "go"].flatMap(light => claims.filter(c => c.light === light));
const why = claim => claim.verdict === "opinion" ? "Only you can know this. No fact to check." : claim.reason;

async function draftPage(here, number) {
  let draft, linkedin, mode = "", picked = null;
  const kept = new Set(), looks = new Map();  // looks: how heavy each sentence was last, so a change can be seen
  const key = `draft-${number}`;
  const [about] = await Promise.all([api("/api/repos"), api("/api/linkedin").then(l => { linkedin = l; }), api(`/api/drafts/${number}`).then(d => { draft = d; })]);
  if (!here()) return;

  const isPost = () => draft.kind === "post";
  const running = () => draft.job && draft.job.state === "running";
  const held = () => draft.state === "held";
  const done = () => ["posted", "posting", "unsure"].includes(draft.state);
  const todo = () => draft.sentences.map((s, i) => i).filter(i => {
    const s = draft.sentences[i];
    return s.light === "stop" || (s.light === "caution" && !kept.has(s.text) && s.claims.some(c => ["too_strong", "ai_opinion", "odd_tag", "ai_link"].includes(c.verdict)));
  });
  const change = async (path, body) => { draft = await api(`/api/drafts/${number}/${path}`, body); picked = null; mode = ""; };

  const start = async () => { await change("check", {}); draw(); };
  // Any change needs a new check. Sentences that stayed the same use their saved answers.
  const changed = async (path, body, said) => { await change(path, body); draw(); toast(said); await start(); };
  // What you typed but did not save yet. It waits here when you look at another page.
  const unsaved = {
    name: `edit-${number}`,
    get() { try { const old = JSON.parse(sessionStorage.getItem(this.name)); return old && old.from === draft.text ? old.text : null; } catch { return null; } },
    set(text) { sessionStorage.setItem(this.name, JSON.stringify({ from: draft.text, text })); },
    clear() { sessionStorage.removeItem(this.name); },
  };
  const edit = () => { mode = "edit"; draw(); leftBox.querySelector("textarea").focus(); };
  // Opens the text with this sentence selected, so you can type over it.
  const editAt = (s, all = true) => () => {
    const from = letters().slice(0, s.start).join("").length, box = (edit(), editor.box);
    if (box.value !== draft.text) return;
    box.setSelectionRange(all ? from : from + s.text.length, from + s.text.length);
    // The box is as tall as its text, so the page has to scroll to the right part itself.
    leftBox.scrollTop = Math.max(0, box.offsetTop + box.offsetHeight * from / (box.value.length || 1) - leftBox.clientHeight / 3);
  };
  const pick = i => () => { picked = i; view.classList.remove("folded"); draw(); };
  const next = () => { picked = null; draw(); };

  const letters = () => Array.from(draft.text);  // places are counted in whole signs, so an emoji is one
  const without = s => {
    const all = letters();
    let before = all.slice(0, s.start).join("");
    let after = all.slice(s.end).join("").replace(/^[ \t]+/, "");
    // A list item goes with its bullet or number and its line, unless there is more on that line.
    const item = (!after || after.startsWith("\n")) && before.match(/(?:^|\n)([ \t]*(?:[•*→▪–—-][ \t]*|(\d{1,2})[.)][ \t]+))$/);
    if (item) {
      before = before.slice(0, before.length - item[1].length);
      after = after.slice(1);
      let number = Number(item[2]);  // the items after it move up one
      after = number ? after.split("\n").map(line => {
        const next = line.match(/^([ \t]*)(\d{1,2})([.)][ \t].*)$/);
        return next && Number(next[2]) === number + 1 ? `${next[1]}${number++}${next[3]}` : line;
      }).join("\n") : after;
    }
    before = before.replace(/[ \t]+$/, "");
    const gap = before && !before.endsWith("\n") && after && !after.startsWith("\n") ? " " : "";
    return (before + gap + after).replace(/\n{3,}/g, "\n\n").trim();
  };

  // The sentence the panel talks about.
  const current = () => picked ?? (draft.checked && held() && !running() ? todo()[0] : undefined);

  // ---- the left side ----

  const fresh = [];
  const post = () => {
    const all = letters(), out = [];
    let at = 0;
    const now = current();
    draft.sentences.forEach((s, i) => {
      const before = looks.get(s.text) || "raw", look = s.light || (running() ? before : "raw");
      const span = sentenceSpan(s, i, before, now === i, pick(i));
      if (look !== before) fresh.push([span, before, look]);
      if (s.light) looks.set(s.text, look);
      out.push(all.slice(at, s.start).join(""), span);
      at = s.end;
    });
    out.push(all.slice(at).join(""));
    return h("div", { class: `post ${draft.text.length > 280 ? "long" : ""}` }, out);
  };

  let editor = null;
  const left = () => {
    const ok = draft.sentences.filter(s => s.light === "go").length;
    return [
      h("p", { class: "crumb" }, isPost() ? h("a", { href: "#/" }, "← Your posts") : h("a", { href: "#/profile" }, "← Your profile"),
        draft.checked && mode !== "edit" ? h("span", {}, h("b", {}, `${ok} of ${draft.sentences.length}`), ok === 1 && draft.sentences.length === 1 ? " sentence is fine" : " sentences are fine") : null),
      draft.title ? p(draft.title, "name") : null,
      draft.ai && !done() && mode !== "edit" ? p("The AI wrote the first draft. Make it sound like you before you say yes.", "dim") : null,
      mode === "edit" ? [editor.box, editor.count] : post(),
      mode === "edit" || running() || done() ? null : h("div", { class: "foot" }, button("Edit", () => {
        const s = draft.sentences[current()];
        (s ? editAt(s, false) : edit)();
      }, "quiet"),
        draft.state === "rejected" ? button("Delete it for good", removeDraft, "quiet bad")
          : button("Reject", async () => { await change("reject", {}); draw(); }, "quiet"))];
  };

  // ---- the panel ----

  const vouch = claim => async () => {
    draft = await api(`/api/drafts/${number}/confirm`, { claim: claim.claim, hash: draft.hash });
    if (draft.light === "go") ring();
    picked = null;
    draw();
    toast("Saved. It stays amber, because your code does not show it.");
  };

  const about1 = i => {
    const s = draft.sentences[i], open = held(), lone = s.claims.length === 1;
    const worst = s.claims.find(c => c.light === s.light) || s.claims[0], left = todo();
    const loud = loudWords(s.text, s.softer);
    const title = worst.verdict === "too_strong" && loud.length === 1 ? `“${loud[0][0].toUpperCase()}${loud[0].slice(1)}” is more than your work shows.` : TITLES[worst.verdict];
    const body = [
      lone ? (worst.verdict === "backed" ? null : p(why(worst))) : p(`This sentence says ${s.claims.length} things.`),
      s.softer && open ? h("p", { class: "try" }, h("small", {}, "Say this instead"), s.softer) : null,
      lone ? proof(worst) : h("ul", { class: "claims" }, worstFirst(s.claims).map(c => h("li", {},
        h("div", { class: "line" }, mark(c.light), h("div", {}, c.claim, h("small", {}, SAYS[c.verdict]))),
        h("div", { class: "more" }, c.light === "go" && c.verdict !== "opinion" ? null : p(why(c)), proof(c),
          c.verdict === "not_found" && open ? h("button", { type: "button", class: "link", onclick: act(vouch(c)) }, "It is true, I vouch for it") : null))))];
    const acts = [];
    if (open && s.light !== "go") {
      const several = draft.sentences.length > 1;
      const drop = [several ? "Take it out" : "Change it", several ? () => changed("edit", { text: without(s), seen: draft.text }, "Taken out. Checking the rest again.") : editAt(s)];
      const keep = async () => { kept.add(s.text); next(); };
      if (s.softer) {
        acts.push(big("Use these words", () => changed("softer", { start: s.start, seen: draft.text }, "Swapped. Checking it again.")),
          s.light === "stop" ? button(...drop) : button("Keep mine", keep));
      } else if (worst.verdict === "blank") acts.push(big("Write it", editAt(s)), several ? button(...drop) : null);
      else if (s.light === "stop" && !lone) acts.push(big("Change it", editAt(s)), several ? button(...drop) : null);
      else if (s.light === "stop") acts.push(big(...drop), worst.verdict === "not_found" ? button("It is true, I vouch for it", vouch(worst)) : several ? button("Change it", editAt(s)) : null);
      else if (worst.verdict === "ai_opinion") acts.push(big("Yes, I think so too", keep), button("Change it", editAt(s)));
      else if (["too_strong", "odd_tag", "ai_link"].includes(worst.verdict)) acts.push(big("Change it", editAt(s)), button("Keep mine", keep));
    }
    if (picked !== null && !(left.length && left[0] === i)) acts.push(button(open && left.length ? "Go to what is left" : "Back", next));
    return sheet(steps(), title, body, acts);
  };

  const steps = () => [draft.sentences.length <= 14 ? draft.sentences.map(s => h("i", { class: s.light })) : null,
    h("span", {}, held() && todo().length ? `${todo().length} left` : draft.checked ? "" : "Not checked")];

  const panel = () => {
    const job = draft.job, amber = draft.cautions;
    if (running()) return working("Checking…", job, "Stopping after the current sentence.");
    if (mode === "edit") {
      return repoSheet(editor.picker, "Changing your text", "Look for proof in", "Save and check", async () => {
        await change("edit", { text: editor.box.value, seen: draft.text, repos: editor.picker.need() });
        unsaved.clear();
        await start();
      }, { second: button("Cancel", () => { unsaved.clear(); mode = ""; draw(); }) });
    }
    if (picked !== null && draft.sentences[picked]?.claims.length) return about1(picked);
    if (draft.state === "posted") {
      return sheet(steps(), isPost() ? "Posted." : "Pasted.", p(new Date(draft.posted_at).toLocaleString(undefined, { dateStyle: "long", timeStyle: "short" })),
        [big("Copy text", copy), draft.post_url ? link(draft.post_url, "See it on LinkedIn") : null]);
    }
    if (draft.state === "posting") return sheet(steps(), "Sending it to LinkedIn…", p("This happens once."), big("Look again", go));
    if (draft.state === "unsure") {
      return sheet(steps(), "Is your post on LinkedIn?", [p("LinkedIn gave no clear answer, so it may or may not be there. Bellproof does not try again by itself."), p("Look at your posts on LinkedIn, then say what you see.")],
        [linkBig("https://www.linkedin.com/in/me/recent-activity/all/", "Open my LinkedIn posts"),
          h("div", { class: "pairs" }, button("It is there", () => settle(true)), button("It is not there", () => settle(false)))]);
    }
    if (draft.stops.length && !/^It has not|on red/.test(draft.stops[0])) return sheet(steps(), "A private word is in here.", p(`${draft.stops[0]} Take it out first.`), big("Edit", edit));
    if (draft.state === "rejected") return sheet(steps(), "Rejected.", p("Nothing leaves this app. Changed your mind? Check it again."), big("Check it again", start));
    if (job && job.state === "failed" && !draft.checked) return sheet(h("span", {}, "Not checked"), TROUBLE[job.error], trouble(job), big("Check it again", start));
    if (!draft.checked) return sheet(steps(), "Not checked yet.", p("Nothing can be approved before that."), big("Check it", start));
    if (draft.state === "approved") return approved();
    if (todo().length) return about1(todo()[0]);
    return amber
      ? sheet(steps(), "Your call.", p(`${amber === 1 ? "1 sentence is" : `${amber} sentences are`} on amber. Your code does not fully show ${amber === 1 ? "it" : "them"}. Approve anyway?`), big("Approve anyway", () => approve(true)))
      : sheet(steps(), "Every fact is backed.", p("Your work shows it. That does not mean you can explain it, so read it once more. Then say yes."), big("Approve", () => approve(false)));
  };

  const link = (url, text) => { const a = outside(url, text); a.className = "sec"; return a; };
  const linkBig = (url, text) => { const a = outside(url, text); a.className = "big"; return a; };

  const approved = () => {
    if (mode === "post") {
      return sheet(steps(), "Who may see it?", p(`It goes out now as ${linkedin.name || "you"}, once.`),
        [big("Post for everyone", postNow("PUBLIC")), button("Post for connections only", postNow("CONNECTIONS")), button("Not now", () => { mode = ""; draw(); })]);
    }
    const direct = linkedin.connected && isPost();
    return sheet(steps(), "Approved.", p("You said yes to exactly these words. Any change takes the yes away."), [
      direct ? big("Post to LinkedIn", () => { mode = "post"; draw(); }) : big("Copy text", copy),
      h("div", { class: "pairs" }, direct ? button("Copy text", copy) : isPost() ? link("https://www.linkedin.com/feed/", "Open LinkedIn") : link("https://www.linkedin.com/in/me/", "Open my profile"),
        button(isPost() ? "I posted it" : "I pasted it", async () => { await change("posted", {}); draw(); toast(isPost() ? "Saved in your list as posted." : "Noted."); }))]);
  };

  const approve = async ok => { await change("approve", { hash: draft.hash, cautions_ok: ok }); draw(); toast("Approved, for exactly these words."); };
  const copy = async () => toast(await copyText(draft.text) ? "Copied. Paste it into LinkedIn." : "This browser did not allow copying. Press Edit and copy the text by hand.");
  const removeDraft = async () => { await api(`/api/drafts/${number}/delete`, {}); location.hash = isPost() ? "#/" : "#/profile"; };
  const settle = async there => { await change("settle", { is_there: there }); draw(); };
  let sending = false;
  const postNow = visible_to => async () => {
    if (sending) return;  // both buttons share one ticket
    sending = true;
    try { await change("post", { hash: draft.hash, visible_to }); }
    finally { sending = false; }
    draw();
    toast(draft.state === "posted" ? "Posted on LinkedIn." : "No clear answer from LinkedIn. Please look there.");
  };

  // ---- drawing it ----

  let drawnMode = null, wasOn = null;
  const draw = () => {
    if (!here()) return;
    if (mode === "edit" && drawnMode !== "edit") {
      const { box, count } = writing(unsaved.get() ?? draft.text, "Your post", "", text => unsaved.set(text));
      editor = { box, count, picker: null };
      editor.picker = repoPicker(about, draft.repos, () => { if (editor.picker) draw(); });
    }
    const editing = mode === "edit" && drawnMode === "edit";
    drawnMode = mode;
    fresh.length = 0;
    const win = draft.checked && draft.light === "go" && !running() && picked === null && mode !== "edit" && ["held", "approved", "posted"].includes(draft.state) && !(held() && draft.stops.length);
    paint(key, editing ? null : left(), panel(), win ? "win" : "");
    requestAnimationFrame(() => requestAnimationFrame(() => fresh.forEach(([span, before, look]) => span.classList.replace(before, look))));
    const on = leftBox.querySelector(".s.on"), name = on && on.dataset.focus;
    if (on && name !== wasOn) {
      const spot = on.getBoundingClientRect(), box = leftBox.getBoundingClientRect();
      if (spot.bottom > box.bottom - 10 || spot.top < box.top + 10) leftBox.scrollTop += spot.top - box.top - Math.max(16, (box.height - spot.height) / 3);
    }
    wasOn = name;
  };

  markTab(isPost() ? "#/" : "#/profile");
  if (unsaved.get() !== null && !running() && !done()) {
    mode = "edit";
    toast("Your changes are still here. They are not saved yet.");
  }
  draw();
  while (here()) {
    await sleep(900);
    if (!here() || !running()) continue;
    try {
      const now = await api(`/api/drafts/${number}`);
      if (!here() || !running()) continue;
      const before = draft;
      draft = now;
      if (running() && same(before.sentences, draft.sentences)) { if (!same(before.job, draft.job)) paint(key, null, panel()); continue; }
      draw();
      if (draft.checked && draft.light === "go") ring();
    } catch (error) { if (error.status === 401) return; }  // the laptop may be busy: ask again
  }
}

// ---- settings -----------------------------------------------------------------------------

async function settingsPage(here) {
  if (!here()) return;
  const row = (to, name, text) => h("li", {}, h("a", { class: "row", href: to }, h("span", {}, h("span", { class: "heavy" }, name), h("small", {}, text)), icon("next")));
  const far = (name, text) => h("li", { class: "row" }, h("span", {}, h("span", { class: "thin" }, name), h("small", {}, text)));
  const bell = h("input", { type: "checkbox", role: "switch", class: "switch", checked: bellOn(), onchange: e => {
    try { localStorage.setItem("bell", e.target.checked ? "on" : "off"); } catch { toast("This browser does not let Bellproof remember that."); }
    ring();
  } });
  paint("settings", [h("h1", {}, "Settings"), h("ul", { class: "rows" },
    ON_LAPTOP ? row("#/phone", "Phone", "Use Bellproof on your phone, and see which phones are paired.") : far("Phone", "Change this on the laptop."),
    ON_LAPTOP ? row("#/linkedin", "LinkedIn", "Optional: post straight from here.") : far("LinkedIn", "Connect it on the laptop."),
    row("#/private", "Private words", "Names that must never go out."),
    row("#/exam", "Exam", "Mark the right answers, so the checker can get a score."),
    h("li", {}, h("label", { class: "row" }, h("span", {}, h("span", { class: "heavy" }, "Bell"), h("small", {}, "A soft ring when every fact in a post is backed. Off by default, on this device only.")), bell)))]);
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
  let at = claims.findIndex(c => !c.answer), chosen = "", places = null, file = null, hits = null, asked = "", filter = "";
  const url = (what, extra = "") => `/api/exam/${claims[at].id}/${what}${extra}`;

  const move = to => { at = to; chosen = asked = filter = ""; places = file = hits = null; draw(); leftBox.scrollTop = 0; };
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
    (leftBox.querySelector(".file .hit") || leftBox.querySelector(".file"))?.scrollIntoView({ block: "center" });
  };

  const placeList = (choose, wanted = "") => {
    const small = wanted.toLowerCase();
    return h("div", { class: "places" },
      places.files.filter(f => f.toLowerCase().includes(small)).map(f => h("button", { type: "button", onclick: act(() => choose(f)) }, f)),
      places.commits.filter(c => `${c.ref} ${c.text}`.toLowerCase().includes(small)).map(c =>
        h("button", { type: "button", onclick: act(() => choose(c.ref)) }, c.ref, h("small", {}, c.text))));
  };

  const draw = () => {
    if (!here()) return;
    const marked = claims.filter(c => c.answer).length;
    const head = h("span", {}, `${marked} of ${claims.length} marked`);
    if (at < 0) {
      paint("exam", [back("#/settings", "Settings"), h("h1", {}, "You are the teacher")],
        sheet(head, "All claims are marked.", p("Thank you, teacher."), big("Look through my answers", () => move(0))));
      return;
    }
    const claim = claims[at];
    const search = h("input", { type: "search", class: "field", "aria-label": "Search in the repo", placeholder: "Search in the repo", "data-focus": "search" });
    search.value = asked;
    const look = async () => { asked = search.value; await getPlaces(); hits = (await api(url("search", `?q=${encodeURIComponent(asked)}`))).hits; file = null; draw(); };
    search.addEventListener("keydown", e => { if (e.key === "Enter") act(look)(); });
    const left = [back("#/settings", "Settings"),
      p("You are the teacher. Read the claim, look in the repo, and pick the right answer. The checker's own answer is never shown here.", "dim"),
      p(claim.claim, "claim"),
      h("p", { class: "dim" }, `Question ${at + 1}, about `, outside(`https://github.com/${claim.repo}`, claim.repo)),
      h("div", { class: "foot near" }, button("← Back", () => move((at || claims.length) - 1), "quiet"), button("Skip →", () => move((at + 1) % claims.length), "quiet")),
      h("div", { class: "find" }, search, button("Search", look, "plain"), button("All files", async () => { await getPlaces(); hits = null; file = null; draw(); }, "quiet")),
      file ? [p(file.path, "label"), h("div", { class: "file", tabindex: "0" }, file.text.split("\n").map((line, i) =>
        h("div", { class: file.line === i + 1 ? "hit" : null }, h("i", {}, String(i + 1)), line || " ")))] : null,
      hits ? (hits.length ? h("div", { class: "places" }, hits.map(hit => h("button", { type: "button", onclick: act(() => openFile(hit.place, hit.line)) },
        hit.line ? `${hit.place}, line ${hit.line}` : hit.place, h("small", {}, hit.text)))) : p("Nothing found. Try another word."))
        : places && !chosen ? placeList(path => openFile(path)) : null];
    let panel;
    if (chosen) {
      const list = h("div", {}), box = h("input", { type: "search", class: "field", "aria-label": "Filter files", placeholder: "Type part of a file name", "data-focus": "filter" });
      const fill = () => list.replaceChildren(placeList(path => save(chosen, path), filter));
      box.value = filter;
      box.addEventListener("input", () => { filter = box.value; fill(); });
      fill();
      panel = sheet(head, "Which file or commit shows it?", [box, list],
        [file ? big(`This one: ${file.path}`, () => save(chosen, file.path)) : null,
          h("div", { class: "pairs" }, button("Save without a file", () => save(chosen, "")), button("Cancel", () => { chosen = ""; draw(); }))]);
    } else {
      panel = sheet(head, "What does the work say?", h("div", { class: "answers" }, ANSWERS.map(([id, name, help]) => h("button", {
        type: "button", "aria-pressed": String(claim.answer === id),
        onclick: act(async () => {
          if (!NEEDS_PLACE.includes(id)) return save(id, "");
          await getPlaces();
          chosen = id;
          draw();
        }),
      }, h("b", {}, name), h("span", {}, help)))), null);
    }
    paint("exam", left, panel);
  };
  draw();
}

// ---- your profile ---------------------------------------------------------------------------

async function profilePage(here) {
  const about = await api("/api/repos");
  let now = await api("/api/profile"), picked = null, picker = null;

  const file = h("input", { type: "file", "aria-label": "The zip, one of its CSV files, or your profile saved as PDF", accept: ".zip,.csv,.pdf" });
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
    picked = null;
    draw();
    toast("Read. Only your profile text was kept.");
  }));

  const check = (section, which) => async () => {
    const draft = await api("/api/profile/check", { section, which });
    location.hash = `#/draft/${draft.id}`;
  };
  const improve = async () => { now = await api("/api/profile/better", { repos: picker.need() }); picked = null; draw(); };

  const skills = () => {
    const report = now.skills;
    if (!report) return null;
    const none = report.rows.filter(r => !r.ref), kept = r => now.kept.includes(r.skill);
    return [h("h2", {}, "Skills"), p("Your public code cannot show office work. You decide about those.", "dim"),
      h("ul", { class: "rows" }, report.rows.map(r => h("li", { class: "row" }, mark(r.ref ? "go" : kept(r) ? "caution" : "stop"),
        h("span", {}, h("span", { class: r.ref ? "heavy" : "thin" }, r.skill), h("small", {}, r.ref ? `Seen in ${r.ref}` : kept(r) ? "You vouch for it" : "Nothing in the public code you picked")),
        r.ref ? null : button(kept(r) ? "Undo" : "I vouch for it", async () => { now = await api("/api/profile/skill", { skill: r.skill, keep: !kept(r) }); draw(); }, "link")))),
      !report.rows.length ? p("There are no skills in your file.") : none.length ? null : p("Every listed skill shows up in your code."),
      report.extra.length ? p(`Your code also shows: ${report.extra.join(", ")}. Add one only if you can talk about it in an interview.`, "dim") : null];
  };

  const panel = () => {
    const job = now.job;
    if (job && job.state === "running") return working("Working on your profile…", job, "Stopping after this step.");
    if (!now.profile) {
      return sheet(h("span", {}, "First step"), "Give me your profile file", ON_LAPTOP
        ? [p("The zip from LinkedIn, one of its CSV files, or your profile saved as PDF."), file] : p("Choosing the file works on the laptop only."), null);
    }
    const s = now.sections.find(x => x.id === picked), b = s && now.better.find(x => x.id === picked);
    if (s) {
      return sheet(h("span", {}, s.name), b ? "The AI suggests this" : s.now ? "Does your work show it?" : "Not in your file.", b ? [
        p(b.text, "try text"), p("Not checked yet."),
        b.numbers.length ? h("p", {}, h("strong", {}, `These numbers are in neither your profile nor your code: ${b.numbers.join(", ")}`)) : null]
        : s.now ? p("Check it like a post, sentence by sentence.") : null,
      [b ? big("Check and use this", check(s.id, "better")) : null, s.now ? (b ? button : big)("Check what I have now", check(s.id, "now")) : null,
        button("Back", () => { picked = null; draw(); })]);
    }
    const failed = job && job.state === "failed";
    return repoSheet(picker, failed ? "Last try" : "Your public repos", failed ? TROUBLE[job.error] : "Better text, from your work in", "Suggest better text", improve,
      { above: [failed ? trouble(job) : null, p("Your headline, About, jobs, projects and skills go to Claude, together with public code.")] });
  };

  const left = () => now.profile ? [h("h1", {}, "Your profile"), now.why && now.better.length ? p(now.why, "lead") : null,
    h("div", {}, now.sections.map(s => h("button", { type: "button", class: "part", "aria-pressed": String(picked === s.id), "data-focus": s.id, onclick: () => { picked = s.id; view.classList.remove("folded"); draw(); } },
      h("h3", {}, s.name, now.better.some(b => b.id === s.id) ? h("small", {}, "New text ready") : null), h("span", {}, s.now || "Not in your file.")))),
    skills(),
    p("Bellproof cannot change your LinkedIn. You copy what you like and paste it there yourself.", "dim"),
    h("div", { class: "foot" }, button("Delete my profile data from this app", async () => { now = await api("/api/profile/forget", {}); picked = null; draw(); toast("Deleted from this laptop."); }, "quiet bad"))]
    : [h("h1", {}, "Your profile, with evidence"), h("ol", { class: "steps" },
      h("li", {}, "On LinkedIn: Settings & Privacy, Data privacy, ", outside("https://www.linkedin.com/help/linkedin/answer/a1339364", "Download your data"), "."),
      h("li", {}, "Pick only the profile parts: Profile, Positions, Skills, Projects. Not messages."),
      h("li", {}, "LinkedIn mails you when the file is ready, often after about 10 minutes. Download the zip."),
      h("li", {}, "Pick that zip here.")),
    p("Only headline, About, jobs, projects and skills are read. Messages, contacts, address and birthday are never opened or kept.", "dim")];

  const draw = () => { if (here() && picker) paint("profile", left(), panel()); };
  picker = repoPicker(about, null, () => draw());
  draw();
  while (here()) {
    await sleep(900);
    if (!here() || !now.job || now.job.state !== "running") continue;
    const next = await api("/api/profile").catch(() => null);
    if (next && here() && !same(now, next)) {
      now = next;
      if (now.job && now.job.state === "done" && now.better.length) picked = now.better[0].id;  // show what is new
      draw();
    }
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

  const panel = () => {
    if (now.on && now.code) {
      return sheet(h("span", {}, "Phone use is on"), "Scan this with your phone's camera", [qrPicture(now.qr), p("Or open this address on the phone and type the code:"),
        h("p", {}, h("strong", {}, now.url)), p(now.code, "bigcode"), h("p", {}, clock)], button("Turn off", change("off")));
    }
    if (now.on) return sheet(h("span", {}, "Phone use is on"), "Pair another phone?", [p("The code is used or too old. A paired phone stays paired."), h("p", {}, "It is on at ", h("strong", {}, now.url))],
      [big("New code", change("code")), button("Turn off", change("off"))]);
    if (!now.places.length) return sheet(h("span", {}, "Phone use is off"), "No network.", p("This laptop is not on a network now. Join your Wi-Fi, then try again."), big("Try again", go));
    return sheet(h("span", {}, "Phone use is off"), now.places.length > 1 ? "Where will you use it?" : place[now.places[0].kind][0],
      now.places.length > 1 ? h("ul", { class: "claims" }, now.places.map(x => h("li", {}, h("strong", {}, place[x.kind][0]), p(place[x.kind][1])))) : p(place[now.places[0].kind][1]),
      now.places.map((x, i) => (i ? button : big)(now.places.length > 1 ? (x.kind === "home" ? "Turn on at home" : "Turn on with Tailscale") : "Turn on", change("on", { address: x.address }))));
  };

  const draw = () => {
    if (!here()) return;
    clock = h("span", {});
    paint("phone", [back("#/settings", "Settings"), h("h1", {}, "Use it on your phone"),
      p("The laptop does the work, so it must stay on, awake, and with Bellproof open.", "lead"),
      now.phones.length ? [h("h2", {}, "Paired phones"), h("ul", { class: "rows" }, now.phones.map(phone => h("li", { class: "row" },
        h("span", {}, h("span", { class: "heavy" }, phone.name), h("small", {}, `Paired ${phone.added}`)), button("Forget", change("forget", { id: phone.id }), "link"))))] : null,
      h("h2", {}, "If Windows asks something"),
      h("ul", { class: "dots" }, h("li", {}, "Windows may ask if Python may use the network. That is this app."),
        h("li", {}, "At home: allow it for the kind of network your home Wi-Fi is set to (Private is the safer setting)."),
        h("li", {}, "If the page does not open on the phone, that question was probably answered with Cancel.")),
      h("h2", {}, "Put it on your home screen"),
      h("ul", { class: "dots" }, h("li", {}, "Android, Chrome: menu ⋮, then Add to home screen."),
        h("li", {}, "iPhone, Safari: Share button, then Add to Home Screen. If the icon asks for a code, press New code here.")),
      h("h2", {}, "Stay safe"),
      h("ul", { class: "dots" }, h("li", {}, "Only turn this on at home. On the Wi-Fi way, the page is not encrypted, so others on the same Wi-Fi could listen in."),
        h("li", {}, "Never open a port for it on your router."))], panel());
    tick();
  };
  const tick = () => { if (now.code) clock.textContent = `This code works once, for ${Math.max(0, Math.floor(now.seconds / 60))}:${String(Math.max(0, now.seconds % 60)).padStart(2, "0")} more.`; };

  draw();
  while (here()) {
    await sleep(1000);
    if (!here() || !now.on) continue;
    now.seconds -= 1;
    tick();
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
  const connect = async () => { location.href = (await api("/api/linkedin/connect", {})).url; };
  const redo = again => () => { changing = again; draw(); };
  const draw = () => {
    if (!here()) return;
    const id = h("input", { type: "text", class: "field", "aria-label": "Client ID", placeholder: "Client ID", autocomplete: "off", spellcheck: "false" });
    const secret = h("input", { type: "password", class: "field", "aria-label": "Client Secret", placeholder: "Client Secret", autocomplete: "off" });
    const note = now.note ? h("p", {}, h("strong", {}, now.note)) : null;
    const keys = !now.keys || changing;
    const panel = !now.possible ? sheet("", "This part needs Windows.", p("Use Copy here."), null)
      : now.connected && !changing ? sheet(h("span", {}, "Connected"), `Connected as ${now.name || "you"}.`, [note, p(`LinkedIn asks you to sign in again in ${now.days} days.`)],
        [big("Connect again", connect), button("Disconnect", async () => { now = await api("/api/linkedin/forget", {}); draw(); toast("Keys and sign-in are deleted from this laptop."); })])
        : keys ? sheet(h("span", {}, "Step 1 of 2"), "Give the keys to this laptop", [note, id, secret, p("They are kept in Windows Credential Manager, not in a file. The AI never sees them.")],
          [big("Save keys", async () => { now = await api("/api/linkedin/keys", { id: id.value, secret: secret.value }); changing = false; draw(); }), changing ? button("Cancel", redo(false)) : null])
          : sheet(h("span", {}, "Step 2 of 2"), "Sign in at LinkedIn", [note, p("LinkedIn's own page opens. Bellproof never sees your password.")],
            [big("Connect LinkedIn", connect), button("Change keys", redo(true))]);
    paint("linkedin", [back("#/settings", "Settings"), h("h1", {}, "Post straight to LinkedIn"),
      p("You do not need this. Copy always works. With it, a post goes out when you approve it and press Post, once, and never by itself.", "lead"),
      keys && now.possible ? [h("h2", {}, "Make your own LinkedIn app"), h("ol", { class: "steps" },
        h("li", {}, "Open ", outside("https://www.linkedin.com/developers/apps", "linkedin.com/developers/apps"), " and press Create app."),
        h("li", {}, "Give it a name. For the Page, pick the default one for individual developers if you have no company Page."),
        h("li", {}, "In the Products tab, add ", h("b", {}, "Share on LinkedIn"), " and ", h("b", {}, "Sign In with LinkedIn using OpenID Connect"), "."),
        h("li", {}, "In the Auth tab, add this redirect URL, exactly:", h("span", { class: "copy" }, now.redirect)),
        h("li", {}, "Copy the Client ID and Client Secret from the Auth tab into the panel here."))] : null], panel);
  };
  draw();
}

// ---- start -----------------------------------------------------------------------------------

async function start() {
  try {
    me = await api("/api/me");
    pageToken = me.token;
  } catch (error) {
    if (error.status !== 401) paint("problem", h("h1", {}, "That did not work"), sheet("", "Something is in the way.", p(error.message), big("Try again", () => location.reload())));
    return;
  }
  go();
}

window.addEventListener("hashchange", () => (me ? go() : start()));
start();
