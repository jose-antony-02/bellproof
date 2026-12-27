"""Your drafts, your yes, and your settings. One private file: data/app.db"""

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

# held -> approved -> posting -> posted. "unsure": LinkedIn gave no clear answer.
HELD, APPROVED, REJECTED, POSTING, UNSURE, POSTED = "held", "approved", "rejected", "posting", "unsure", "posted"

TABLES = """
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL DEFAULT 'post', title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL, repos TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'held',
    checked TEXT, checked_hash TEXT, approved_hash TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL, posted_at TEXT, post_ref TEXT);
CREATE TABLE IF NOT EXISTS gigs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, url TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
    client TEXT NOT NULL DEFAULT '', pay TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open',
    fit TEXT, repos TEXT NOT NULL DEFAULT '[]', said TEXT NOT NULL DEFAULT '',
    created TEXT NOT NULL, updated TEXT NOT NULL, sent_at TEXT);
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    token_hash TEXT PRIMARY KEY, role TEXT NOT NULL, name TEXT NOT NULL, added TEXT NOT NULL,
    expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (ticket_hash TEXT PRIMARY KEY, expires REAL NOT NULL);
"""


class Refused(Exception):
    """You asked for something the rules do not allow right now."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def text_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.executescript(TABLES)
            if "ai_text" not in [row["name"] for row in self._db.execute("PRAGMA table_info(drafts)")]:
                self._db.execute("ALTER TABLE drafts ADD COLUMN ai_text TEXT NOT NULL DEFAULT ''")
            if "gig" not in [row["name"] for row in self._db.execute("PRAGMA table_info(drafts)")]:
                self._db.execute("ALTER TABLE drafts ADD COLUMN gig INTEGER")
                self._db.execute("ALTER TABLE drafts ADD COLUMN numbers TEXT")

    def close(self):
        self._db.close()

    def run(self, sql, values=()):
        """Change something. Returns how many rows changed."""
        with self._lock, self._db:
            return self._db.execute(sql, values).rowcount

    def rows(self, sql, values=()):
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, values).fetchall()]

    # ---- settings ----

    def get(self, name, default=None):
        found = self.rows("SELECT value FROM settings WHERE name = ?", (name,))
        return json.loads(found[0]["value"]) if found else default

    def set(self, name, value):
        self.run("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, json.dumps(value)))

    # ---- drafts ----

    def add_draft(self, text, repos, kind="post", title="", ai_text="", gig=None):
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO drafts (kind, title, text, repos, created, updated, ai_text, gig) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, title, text, json.dumps(repos), now(), now(), ai_text, gig)).lastrowid

    def draft(self, number):
        found = self.rows("SELECT * FROM drafts WHERE id = ?", (number,))
        if not found:
            raise KeyError("That draft is gone.")
        draft = found[0]
        draft["repos"] = json.loads(draft["repos"])
        draft["hash"] = text_hash(draft["text"])
        # A check or a yes only counts for the exact words it was given for.
        fresh = draft["checked_hash"] == draft["hash"]
        draft["check"] = json.loads(draft["checked"]) if fresh and draft["checked"] else None
        return draft

    def drafts(self, kind="post"):
        return self.rows(
            "SELECT id, title, substr(text, 1, 160) AS start, state, updated, posted_at, post_ref, numbers "
            "FROM drafts WHERE kind = ? ORDER BY updated DESC, id DESC LIMIT 200", (kind,))

    def edit(self, number, text, repos, seen):
        """Any change takes away the check and the yes."""
        changed = self.run(
            "UPDATE drafts SET text = ?, repos = ?, state = 'held', checked = NULL, checked_hash = NULL, "
            "approved_hash = NULL, updated = ? "
            "WHERE id = ? AND text = ? AND state IN ('held', 'approved', 'rejected')",
            (text, json.dumps(repos), now(), number, seen))
        if not changed:
            raise Refused("This draft changed on another screen, or is already posted. Open it again.")

    def save_check(self, number, text, repos, check):
        """Only saved if the words and repos are still the ones that were checked."""
        return self.run(
            "UPDATE drafts SET checked = ?, checked_hash = ?, state = 'held', approved_hash = NULL, updated = ? "
            "WHERE id = ? AND text = ? AND repos = ? AND state IN ('held', 'approved', 'rejected')",
            (json.dumps(check), text_hash(text), now(), number, text, json.dumps(repos))) == 1

    def approve(self, number, seen_hash):
        changed = self.run(
            "UPDATE drafts SET state = 'approved', approved_hash = checked_hash, updated = ? "
            "WHERE id = ? AND checked_hash = ? AND state IN ('held', 'rejected')",
            (now(), number, seen_hash))
        if not changed:
            raise Refused("The text changed after it was checked. Check it again.")

    def reject(self, number):
        if not self.run("UPDATE drafts SET state = 'rejected', approved_hash = NULL, updated = ? "
                        "WHERE id = ? AND state IN ('held', 'approved')", (now(), number)):
            raise Refused("This one cannot be rejected any more.")

    def mark_posted(self, number, post_ref=""):
        if not self.run("UPDATE drafts SET state = 'posted', posted_at = ?, post_ref = ?, updated = ? "
                        "WHERE id = ? AND state = 'approved' AND approved_hash = checked_hash",
                        (now(), post_ref, now(), number)):
            raise Refused("Only an approved post can be marked as posted.")

    def start_posting(self, number, seen_hash):
        """Take the one ticket for this post. Two clicks at once: only the first gets it."""
        changed = self.run(
            "UPDATE drafts SET state = 'posting', updated = ? WHERE id = ? AND kind = 'post' AND state = 'approved' "
            "AND approved_hash = ? AND checked_hash = ? AND NOT EXISTS (SELECT 1 FROM drafts AS other "
            "WHERE other.id != drafts.id AND other.approved_hash = drafts.approved_hash "
            "AND other.state IN ('posting', 'unsure', 'posted'))",
            (now(), number, seen_hash, seen_hash))
        if not changed:
            raise Refused("This cannot be posted: it is not approved, it changed, or the same words went out before.")

    def end_posting(self, number, state, post_ref=""):
        self.run("UPDATE drafts SET state = ?, post_ref = ?, posted_at = ?, updated = ? "
                 "WHERE id = ? AND state IN ('posting', 'unsure')",
                 (state, post_ref, now() if state == POSTED else None, now(), number))

    # ---- jobs. open -> sent -> replied -> won or lost ----

    def add_gig(self, source, title, text, url="", client="", pay=""):
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO gigs (source, url, title, client, pay, text, created, updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (source, url, title, client, pay, text, now(), now())).lastrowid

    def gig(self, number):
        found = self.rows("SELECT * FROM gigs WHERE id = ?", (number,))
        if not found:
            raise KeyError("That job is gone.")
        gig = found[0]
        gig["fit"] = json.loads(gig["fit"]) if gig["fit"] else None
        gig["repos"] = json.loads(gig["repos"])
        return gig

    def change_gig(self, number, **values):
        names = ", ".join(f"{name} = ?" for name in values)  # names come from our own code only
        if not self.run(f"UPDATE gigs SET {names}, updated = ? WHERE id = ?", (*values.values(), now(), number)):
            raise KeyError("That job is gone.")

    def after_a_crash(self):
        """If the app stopped in the middle of posting, nobody knows whether it went out."""
        self.run("UPDATE drafts SET state = 'unsure' WHERE state = 'posting'")

    def delete(self, number):
        if not self.run("DELETE FROM drafts WHERE id = ? AND state NOT IN ('posting', 'unsure')", (number,)):
            raise Refused("This one cannot be deleted now.")
