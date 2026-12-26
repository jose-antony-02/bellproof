"""The exam: claims, your right answers, the checker's answers, and the score."""

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from . import claims as splitting
from .checker import (BACKED, CONTRADICTED, NOT_FOUND, OPINION, TOO_STRONG,
                      USER_CONFIRMED, VERDICTS, Checker)
from .evidence import RepoIndex, tokens

EXAM_DIR = Path("exam")
RUN_DIR = Path("data") / "runs"

# What you can answer when marking. "user_confirmed" is not a marking choice.
ANSWERS = [BACKED, TOO_STRONG, NOT_FOUND, CONTRADICTED, OPINION]
FALSE_ANSWERS = {TOO_STRONG, NOT_FOUND, CONTRADICTED}
TRUE_ANSWERS = {BACKED, OPINION}
PASSES = {BACKED, OPINION, USER_CONFIRMED}

HALVES = ("practice", "locked")


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def add_line(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(record, ensure_ascii=False) + "\n")


def fingerprint(text):
    """Ties an answer to the exact words it was given for."""
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_claims(folder=EXAM_DIR):
    found = read_jsonl(Path(folder) / "claims.jsonl")
    ids = [c["id"] for c in found]
    if len(ids) != len(set(ids)):
        raise ValueError("Two claims share an id.")
    for claim in found:
        if claim["half"] not in HALVES:
            raise ValueError(f"Claim {claim['id']} has an unknown half.")
    return found


def load_latest(path, claims_or_posts, field):
    """The newest record per id, skipping ones written for older wording."""
    wording = {c["id"]: fingerprint(c[field]) for c in claims_or_posts}
    latest = {}
    for record in read_jsonl(path):
        if wording.get(record["id"]) == record["fingerprint"]:
            latest[record["id"]] = record
    return latest


def run_path(backend):
    safe = "".join(c if c.isalnum() else "-" for c in f"{backend.name}-{backend.model}")
    return RUN_DIR / f"{safe}.jsonl"


def run_exam(claims, backend, folders, out, say=print):
    """Ask the checker about every claim. Safe to stop and start again.

    Verdicts are saved but never printed, so they cannot sway your marking.
    """
    indexes = {}
    done = load_latest(out, claims, "claim")
    for number, claim in enumerate(claims, 1):
        repo = claim["repo"]
        if repo not in indexes:
            indexes[repo] = Checker(RepoIndex.from_folders({repo: folders[repo]}), backend, [repo])
        result = indexes[repo].check(claim["claim"])
        record = {
            "id": claim["id"], "fingerprint": fingerprint(claim["claim"]),
            "verdict": result.verdict, "ai_verdict": result.ai_verdict,
            "searched": result.searched[:5], "ref": result.ref, "reason": result.reason,
        }
        if done.get(claim["id"]) != record:
            add_line(out, record)
        say(f"{number}/{len(claims)} checked")


# ---- scoring ---------------------------------------------------------------

def wilson(hits, total, z=1.96):
    """95% range for a rate. Honest with small numbers, even at 0 or 100%."""
    if total == 0:
        return None
    rate = hits / total
    bottom = 1 + z * z / total
    middle = (rate + z * z / (2 * total)) / bottom
    half = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / bottom
    low = 0.0 if hits == 0 else max(0.0, middle - half)
    high = 1.0 if hits == total else min(1.0, middle + half)
    return low, high


def rate_line(label, hits, total):
    if total == 0:
        return f"{label}: no cases yet"
    low, high = wilson(hits, total)
    return f"{label}: {hits}/{total} = {hits / total:.0%}  (95% range {low:.0%} to {high:.0%})"


def score(claims, answers, run):
    """Compare the checker with your answers. Only claims that have both count."""
    pairs = [(answers[c["id"]], run[c["id"]]) for c in claims if c["id"] in answers and c["id"] in run]
    false = [(a, r) for a, r in pairs if a["answer"] in FALSE_ANSWERS]
    true = [(a, r) for a, r in pairs if a["answer"] in TRUE_ANSWERS]
    table = {truth: {said: 0 for said in VERDICTS} for truth in ANSWERS}
    for answer, result in pairs:
        table[answer["answer"]][result["verdict"]] += 1
    with_evidence = [(a, r) for a, r in pairs if a.get("evidence")]
    return {
        "claims": len(claims),
        "marked": sum(c["id"] in answers for c in claims),
        "checked": sum(c["id"] in run for c in claims),
        "compared": len(pairs),
        "false_pass": (sum(r["verdict"] in PASSES for _, r in false), len(false)),
        "false_block": (sum(r["verdict"] not in PASSES for _, r in true), len(true)),
        "exact": (sum(a["answer"] == r["verdict"] for a, r in pairs), len(pairs)),
        "recall_at_5": (
            sum(any(same_evidence(a["evidence"], path) for path in r["searched"]) for a, r in with_evidence),
            len(with_evidence),
        ),
        "overruled": (sum(r["verdict"] != r["ai_verdict"] for _, r in pairs), len(pairs)),
        "table": table,
    }


def same_evidence(marked, found):
    marked = marked.strip().replace("\\", "/").lower()
    found = found.lower()
    if marked.startswith("commit "):
        short = marked.split()[1]
        return found.startswith("commit ") and (found[7:].startswith(short) or short.startswith(found[7:]))
    return found == marked


def report(result, half, backend_name):
    lines = [
        f"Checker: {backend_name}    Half: {half}",
        f"Claims: {result['claims']}, marked by you: {result['marked']}, checked: {result['checked']}",
    ]
    if result["compared"] == 0:
        lines.append("No score yet: nothing is both marked and checked.")
        return "\n".join(lines)
    if result["compared"] < result["claims"]:
        lines.append(f"PARTIAL: only {result['compared']} of {result['claims']} compared. Not a real score yet.")
    lines += [
        "",
        rate_line("False claims that pass  (lower is better)", *result["false_pass"]),
        rate_line("True claims blocked     (lower is better)", *result["false_block"]),
        "",
        "Step by step:",
        rate_line("  Search: right file in the top 5", *result["recall_at_5"]),
        rate_line("  Verdict: same as yours", *result["exact"]),
        rate_line("  Plain code overruled the AI", *result["overruled"]),
        "",
        "Confusion table (rows: your answer, columns: checker)",
    ]
    short = {BACKED: "backed", TOO_STRONG: "strong", NOT_FOUND: "notfnd",
             CONTRADICTED: "contra", OPINION: "opinion", USER_CONFIRMED: "confirm"}
    lines.append(" " * 14 + "".join(f"{short[v]:>9}" for v in VERDICTS))
    for truth, row in result["table"].items():
        lines.append(f"{truth:14}" + "".join(f"{row[v]:>9}" for v in VERDICTS))
    lines += ["", "Each verdict:"]
    for verdict in ANSWERS:
        right = result["table"][verdict][verdict]
        said = sum(row[verdict] for row in result["table"].values())
        real = sum(result["table"][verdict].values())
        lines.append(rate_line(f"  {verdict}: precision", right, said))
        lines.append(rate_line(f"  {verdict}: recall   ", right, real))
    return "\n".join(lines)


# ---- splitting step --------------------------------------------------------

def same_claim(a, b):
    ta, tb = set(tokens(a)), set(tokens(b))
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.5


def match_claims(gold, predicted):
    """How many of your claims the splitter found, pairing each one once."""
    free = list(predicted)
    found = 0
    for wanted in gold:
        hit = next((p for p in free if same_claim(wanted, p)), None)
        if hit is not None:
            free.remove(hit)
            found += 1
    return found


def score_splitting(posts, gold, backend):
    found = wanted = made = 0
    for post in posts:
        if post["id"] not in gold:
            continue
        predicted = splitting.split(post["text"], backend)
        mine = gold[post["id"]]["claims"]
        found += match_claims(mine, predicted)
        wanted += len(mine)
        made += len(predicted)
    return found, wanted, made
