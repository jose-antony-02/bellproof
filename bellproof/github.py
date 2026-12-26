"""List someone's public repos. No sign-in, so private ones can never show up."""

import json
import re
import urllib.error
import urllib.request

API = "https://api.github.com"


def public_repos(name, opener=urllib.request.urlopen):
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", name):
        raise ValueError("That does not look like a GitHub name.")
    request = urllib.request.Request(
        f"{API}/users/{name}/repos?per_page=100&sort=pushed",
        headers={"User-Agent": "bellproof", "Accept": "application/vnd.github+json"})
    try:
        with opener(request, timeout=20) as reply:
            found = json.loads(reply.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ValueError(f"GitHub has no user called {name}.")
        if error.code in (403, 429):
            raise ValueError("GitHub says: too many questions for now. Try again in an hour.")
        raise ValueError(f"GitHub answered with an error ({error.code}).")
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise ValueError("GitHub cannot be reached. Is the laptop online?")
    return [{"name": r["full_name"], "about": r.get("description") or "", "fork": bool(r.get("fork")),
             "language": r.get("language") or ""} for r in found if not r.get("private")]
