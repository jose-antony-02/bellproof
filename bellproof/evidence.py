"""Get public repos and find the pieces that talk about a claim (keyword search)."""

import math
import os
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

REPO_ROOT = Path("data") / "repos"

CHUNK_LINES = 30
CHUNK_STEP = 22
MAX_FILE_BYTES = 200_000
MAX_LISTED_FILES = 120

SKIP_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".pdf", ".zip", ".docx",
    ".xlsx", ".pbix", ".exe", ".dll", ".jar", ".woff", ".woff2", ".ttf", ".mp4",
}
SKIP_NAMES = {"package-lock.json", "yarn.lock", "poetry.lock"}

STOPWORDS = set(
    "a an and are as at be been but by can did do does for from had has have i if "
    "in into is it its me my no not of on or our so that the their them then there "
    "they this to was we were what when which who will with you your".split()
)


@dataclass(frozen=True)
class Source:
    """One piece of evidence: part of a file, a commit, or the list of files."""

    ref: str   # "src/app.py:1-30", "commit 1a2b3c4", "file list"
    path: str  # "src/app.py", "commit 1a2b3c4", ""
    kind: str  # code, test, docs, commit, files
    text: str
    repo: str = ""  # "owner/name" it came from


def parse_repo(spec):
    """Turn "owner/name" into its parts and refuse anything that could escape."""
    match = re.fullmatch(r"([A-Za-z0-9][\w.-]*)/([\w.-]+)", spec)
    if not match or match.group(2) in {".", ".."} or match.group(2).startswith("-"):
        raise ValueError(f"Repo must look like owner/name, got: {spec!r}")
    return match.group(1), match.group(2)


def _git(*args, cwd=None):
    # No saved sign-in is used and nothing may ask for one, so a private repo
    # cannot be fetched by accident.
    quiet = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": ""}
    done = subprocess.run(
        ["git", "-c", "credential.helper=", *args], cwd=cwd, capture_output=True, text=True,
        encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, env={**os.environ, **quiet},
    )
    if done.returncode != 0:
        raise RuntimeError(f"git {next(a for a in args if not a.startswith('-'))} failed: {done.stderr.strip()}")
    return done.stdout


def fetch_repo(spec, root=REPO_ROOT, update=False):
    """Clone a public repo once. Returns its folder."""
    owner, name = parse_repo(spec)
    folder = Path(root) / owner / name
    if not (folder / ".git").is_dir():
        folder.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", f"https://github.com/{owner}/{name}.git", str(folder))
    elif update:
        _git("pull", "--quiet", "--ff-only", cwd=folder)
    return folder


def head_of(folder):
    """The exact version we looked at, so links keep pointing at the same lines."""
    return _git("rev-parse", "HEAD", cwd=folder).strip()


def kind_of(path):
    lower = path.lower()
    if re.search(r"(^|/)tests?/|(^|/)test_|_test\.|\.test\.", lower):
        return "test"
    if lower.endswith((".md", ".txt", ".rst")) and not lower.endswith("requirements.txt"):
        return "docs"
    return "code"


def read_text(file):
    """The file's text, or None if it is too big or not text."""
    if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_FILE_BYTES:
        return None
    raw = file.read_bytes()
    if b"\0" in raw:
        return None
    return raw.decode("utf-8", errors="replace")


def tracked_files(folder):
    out = _git("-c", "core.quotepath=off", "ls-files", cwd=folder)
    return [line for line in out.splitlines() if line]


def chunk_file(path, text):
    lines = text.splitlines()
    chunks = []
    for start in range(0, max(len(lines), 1), CHUNK_STEP):
        part = lines[start:start + CHUNK_LINES]
        if not part:
            break
        chunks.append(Source(
            ref=f"{path}:{start + 1}-{start + len(part)}",
            path=path, kind=kind_of(path), text="\n".join(part),
        ))
        if start + CHUNK_LINES >= len(lines):
            break
    return chunks


def commit_sources(folder):
    out = _git("log", "--date=short", "--format=%h%x00%ad%x00%B%x1e", cwd=folder)
    sources = []
    for record in out.split("\x1e"):
        parts = record.strip("\n").split("\x00")
        if len(parts) != 3:
            continue
        short, date, message = parts
        ref = f"commit {short}"
        sources.append(Source(ref, ref, "commit", f"{date} {message.strip()}"))
    return sources


def stem(word):
    for ending in ("ing", "ed", "es", "s"):
        if len(word) > len(ending) + 2 and word.endswith(ending):
            return word[: -len(ending)]
    return word


def tokens(text):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in words if w not in STOPWORDS]


class RepoIndex:
    """Keyword search (BM25) over one or more repos."""

    def __init__(self, sources, file_list):
        self.sources = sources
        self.file_list = file_list
        self._counts = [Counter(tokens(f"{s.path} {s.text}")) for s in sources]
        self._lengths = [sum(c.values()) for c in self._counts]
        self._average = sum(self._lengths) / len(sources) if sources else 1
        self._seen_in = Counter(t for c in self._counts for t in c)

    @classmethod
    def from_folders(cls, folders):
        """folders: {"owner/name": path}"""
        sources, listing = [], []
        several = len(folders) > 1
        for spec, folder in folders.items():
            prefix = f"{spec}/" if several else ""
            for path in tracked_files(folder):
                listing.append(prefix + path)
                file = Path(folder) / path
                if file.suffix.lower() in SKIP_SUFFIXES or file.name in SKIP_NAMES:
                    continue
                text = read_text(file)
                if text is not None:
                    sources.extend(replace(s, repo=spec) for s in chunk_file(prefix + path, text))
            sources.extend(replace(s, repo=spec) for s in commit_sources(folder))
        return cls(sources, listing)

    def _score(self, query, i):
        total, counts, k1, b = len(self.sources), self._counts[i], 1.5, 0.75
        score = 0.0
        for term in query:
            tf = counts.get(term, 0)
            if not tf:
                continue
            idf = math.log(1 + (total - self._seen_in[term] + 0.5) / (self._seen_in[term] + 0.5))
            norm = k1 * (1 - b + b * self._lengths[i] / self._average)
            score += idf * tf * (k1 + 1) / (tf + norm)
        return score

    def search(self, claim, limit=6, per_path=2):
        query = set(tokens(claim))
        scored = sorted(
            ((self._score(query, i), i) for i in range(len(self.sources))),
            key=lambda pair: (-pair[0], pair[1]),
        )
        found, used = [], Counter()
        for score, i in scored:
            if score <= 0 or len(found) == limit:
                break
            source = self.sources[i]
            if used[source.path] < per_path:
                used[source.path] += 1
                found.append(source)
        return found

    def listing_source(self):
        shown = self.file_list[:MAX_LISTED_FILES]
        return Source("file list", "", "files", "\n".join(shown))
