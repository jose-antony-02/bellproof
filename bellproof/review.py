"""Check a whole post: every sentence gets a light, with its evidence beside it."""

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote as url_quote

from . import claims as splitting
from . import facts
from .checker import (BACKED, CONTRADICTED, NOT_FOUND, OPINION, TOO_STRONG,
                      USER_CONFIRMED)
from .drafting import BLANK
from .evidence import tokens

GO, CAUTION, STOP = "go", "caution", "stop"
UNFILLED = "blank"          # a gap the AI left for your own words
AI_OPINION = "ai_opinion"   # an opinion the AI wrote, not you
NO_FACT = "no_fact"         # only a link or hashtags: there is nothing to judge
ODD_TAG = "odd_tag"         # a hashtag for a technology your work does not show
AI_LINK = "ai_link"         # a link the AI wrote, so it may lead nowhere
# Only in a text to a client:
QUESTION = "question"         # you ask, so there is nothing to prove
FROM_JOB = "from_job"         # you repeat what the client wrote
ABOUT_CLIENT = "about_client" # you say something about the client that the job does not say
ADMITS = "admits"             # you say that something would be new for you
LIGHTS = {
    BACKED: GO, OPINION: GO, TOO_STRONG: CAUTION, USER_CONFIRMED: CAUTION,
    NOT_FOUND: STOP, CONTRADICTED: STOP, UNFILLED: STOP, AI_OPINION: CAUTION,
    NO_FACT: GO, ODD_TAG: CAUTION, AI_LINK: CAUTION,
    QUESTION: GO, FROM_JOB: GO, ABOUT_CLIENT: CAUTION, ADMITS: GO,
}
AT_ONCE = 3  # each check starts one `claude` program, so keep this small


TAG = re.compile(r"(?<!\w)#(\w+)")
# Words that only point at a link. Any other word may be a claim, and is judged.
POINTING = set("a app at check code demo docs full github here home in is it link links live my on out page post "
               "project read readme repo repository see site source the this to try video watch website".split())
TECH = (facts.KNOWN_TECH | set(" ".join(facts.LANGUAGE_BY_SUFFIX.values()).split())) - {"github"}


def no_fact(sentence, evidence):
    """The ready answer for a line of only links and hashtags. None if it says anything more."""
    rest = facts.without_links(sentence)
    tags = TAG.findall(rest)
    if rest == sentence and not tags or set(re.findall(r"\w+", TAG.sub(" ", rest).lower())) - POINTING:
        return None
    odd = facts.missing_names(" ".join(t.lower() for t in tags if t.lower() in TECH), evidence) if tags else []
    if odd:
        return ready(sentence, ODD_TAG, f"The work you picked does not show {', '.join('#' + t for t in odd)}.")
    return ready(sentence, NO_FACT, "A link or a hashtag is no fact, so there is nothing to prove. "
                                    + ("Open the link once yourself." if rest != sentence else "Readers use tags to find posts."))


ME = re.compile(r"\b(i|me|my|mine|myself|we|us|our|ours)\b", re.I)
NEW_FOR_ME = re.compile(r"\bnew (to|for) me\b|\bi(\s+have|'ve)?\s*(not|n't|haven't)\s+(yet\s+)?(used|built|done|made|worked)\b"
                        r"|\bi haven't\b|\bi have no experience\b", re.I)
MORE = re.compile(r"\b(but|though|although|however|while|because|since|and)\b|[;:]", re.I)


def to_client(sentence, job):
    """The ready answer for a sentence that says nothing about your skills. None if it might, so it is judged.

    A number or a tool that is not in the job text always gets judged.
    """
    said = sentence.replace("\u2019", "'")
    if NEW_FOR_ME.search(said) and len(ME.findall(said)) == 1 and not MORE.search(said) and not (
            facts.numbers(said) - facts.numbers(job)):
        return ready(sentence, ADMITS, "You say openly what you cannot show yet. Nothing to prove.")
    words = set(re.findall(r"\w+", said.lower()))
    theirs = set(re.findall(r"\w+", job.lower()))
    if ME.search(said) or facts.numbers(said) - facts.numbers(job) or (words & TECH) - theirs:
        return None
    if said.rstrip().endswith("?"):
        return ready(sentence, QUESTION, "A question to the client. Nothing to prove.")
    if not words & {"you", "your", "yours"}:
        return None
    mine = set(tokens(said))
    if mine and len(mine & set(tokens(job))) / len(mine) >= 0.6:
        return ready(sentence, FROM_JOB, "The client says this in the job text.")
    return ready(sentence, ABOUT_CLIENT, "This is about the client, not about you. Is it really what they wrote?")


def ready(claim, verdict, reason):
    """An answer that plain code gives, without the AI."""
    return {"claim": claim, "verdict": verdict, "light": LIGHTS[verdict], "quote": "", "ref": "", "strength": "",
            "softer": "", "url": "", "reason": reason}


def plain(sentence):
    return sentence.lower().strip(" .!?")


def worst(lights):
    for light in (STOP, CAUTION, GO):
        if light in lights:
            return light
    return STOP  # nothing was checked, so nothing may pass


def best_places(sentences, claims):
    """Which sentence each claim belongs to, by shared words and numbers.

    Claims come in reading order, so a later claim never goes to an earlier
    sentence. That matters because claims repeat words from sentences before.
    """
    bags = [(set(tokens(s)), facts.numbers(s)) for s in sentences]
    best = [(0.0, [])] * len(sentences)  # best way so far that ends at each sentence
    for claim in claims:
        words, digits = set(tokens(claim)), facts.numbers(claim)
        way, step = (float("-inf"), []), []
        for i, (bag, nums) in enumerate(bags):
            way = max(way, best[i], key=lambda w: w[0])
            shared = len(words & bag) + 2 * len(digits & nums) + len(words & bag) / (len(bag) or 1)
            step.append((way[0] + shared, way[1] + [i]))
        best = step
    return max(best, key=lambda w: w[0])[1]


def link_claims(sentences, claims):
    """Put every claim under the sentence it came from. Returns a list per sentence.

    A sentence whose own claims do not carry all of it is also checked whole,
    so no sentence can get a green light for something nobody looked at.
    """
    under = [[c for c in claims if c == sentence] for sentence in sentences]
    rest = [c for c in claims if c not in sentences]
    for claim, place in zip(rest, best_places(sentences, rest)):
        under[place].append(claim)
    for sentence, own in zip(sentences, under):
        if not own or not splitting.covered(sentence, own):
            if sentence not in own:
                own.append(sentence)
    return under


def receipt_url(result, version, text):
    """A link to the exact line on GitHub, at the version that was checked."""
    if not result.repo or not version:
        return ""
    base = f"https://github.com/{result.repo}"
    if result.path.startswith("commit "):
        return f"{base}/commit/{result.path.split()[1]}"
    path = result.path.removeprefix(f"{result.repo}/")
    first = int(re.search(r":(\d+)-\d+$", result.ref).group(1))
    wanted = facts.squash(result.quote.strip().splitlines()[0])
    offset = next((i for i, line in enumerate(text.splitlines()) if wanted in facts.squash(line)), 0)
    return f"{base}/blob/{version}/{url_quote(path)}#L{first + offset}"


def describe(result, index, versions):
    text = next((s.text for s in index.sources if s.ref == result.ref and s.repo == result.repo), "")
    return {
        "claim": result.claim, "verdict": result.verdict, "light": LIGHTS[result.verdict],
        "reason": result.reason, "quote": result.quote.strip()[:400], "ref": result.ref,
        "strength": result.strength, "softer": result.softer.strip(),
        "url": receipt_url(result, versions.get(result.repo), text),
    }


def softer_sentence(own):
    """The sentence again, with the too-strong parts said more carefully."""
    if not any(c["verdict"] == TOO_STRONG and c["softer"] for c in own):
        return ""
    parts = [c["softer"] if c["verdict"] == TOO_STRONG and c["softer"] else c["claim"]
             for c in own if c["light"] != STOP]
    return " ".join(p if p[-1] in ".!?" else p + "." for p in parts)


def finish(sentences):
    """Work out the lights again, for example after you confirm a claim."""
    for sentence in sentences:
        sentence["light"] = worst([c["light"] for c in sentence["claims"]])
        sentence["softer"] = softer_sentence(sentence["claims"])
    return {"sentences": sentences, "light": worst([s["light"] for s in sentences])}


def check_text(text, checker, versions=None, progress=lambda step, done, total: None, job=""):
    """The whole check. `progress` may raise to stop it early. `job` is what the client wrote, if this is for a client."""
    spans = splitting.spans(text)
    if not spans:
        raise ValueError("There is no sentence to check.")
    parts = [text[start:end] for start, end in spans]
    progress("Cutting your post into single claims", 0, 0)
    shown = "\n".join([checker.context] + [f"{s.path}\n{s.text}" for s in checker.index.sources])
    results = {}
    for part in parts:
        answer = (ready(part, UNFILLED, "Only you can write this. Edit it, or remove it.") if BLANK.search(part)
                  else no_fact(part, shown) or (to_client(part, job) if job else None))
        if answer:
            results[part] = answer
    gaps = list(results)
    full = [part for part in parts if part not in gaps]
    under = link_claims(full, splitting.split("\n".join(full) if gaps else text, checker.backend)) if full else []
    linked = iter(under)
    under = [[part] if part in gaps else next(linked) for part in parts]
    jobs = list(dict.fromkeys(claim for own in under for claim in own if claim not in gaps))
    around = {plain(part): " ".join(p for p in parts[max(0, i - 2):i] if p not in gaps) for i, part in enumerate(parts)}
    progress("Looking for evidence", 0, len(jobs))
    pool = ThreadPoolExecutor(AT_ONCE)
    try:
        waiting = {pool.submit(checker.check, claim, around.get(plain(claim), "")): claim for claim in jobs}
        for done in as_completed(waiting):
            results[waiting[done]] = describe(done.result(), checker.index, versions or {})
            progress("Looking for evidence", len(results) - len(gaps), len(jobs))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)  # answers we already have are saved
    return finish([
        {"start": start, "end": end, "claims": [results[c] for c in own]}
        for (start, end), own in zip(spans, under)
    ])


def doubt_ai_opinions(check, text, ai_text):
    """An opinion or a link that the AI wrote is not yours until you say so."""
    for sentence in check["sentences"]:
        if text[sentence["start"]:sentence["end"]] in ai_text:
            for item in sentence["claims"]:
                if item["verdict"] == OPINION and not item["claim"].endswith("?"):
                    item.update(verdict=AI_OPINION, light=CAUTION,
                                reason="The AI wrote this opinion. Keep it only if you really think so.")
                elif item["light"] == GO and facts.LINK.search(text[sentence["start"]:sentence["end"]]):
                    item.update(verdict=AI_LINK, light=CAUTION,
                                reason="The AI wrote this link. Open it first, to see that it is right.")
    return finish(check["sentences"])


def confirm(check, claim):
    """You vouch for a claim the code does not show. It never beats a contradiction."""
    hit = False
    for sentence in check["sentences"]:
        for item in sentence["claims"]:
            if item["claim"] == claim and item["verdict"] == NOT_FOUND:
                item.update(verdict=USER_CONFIRMED, light=LIGHTS[USER_CONFIRMED],
                            reason="You confirmed this. The code does not show it.")
                hit = True
    if not hit:
        raise ValueError("Only a claim with nothing found can be confirmed by you.")
    return finish(check["sentences"])
