"""Post to LinkedIn through its official API. Only a click on the page leads here.

Facts from Microsoft's docs, read on 2026-12-26:
- Posts API: POST /rest/posts, answer 201 with the post's id in the x-restli-id header
  https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
- Reserved letters in the text need a backslash
  https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/little-text-format
- Sign-in, 60-day tokens
  https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow
Not stated there, so to be seen with the first real post: that a personal account may use
/rest/posts, and that the "sub" from sign-in is the id for urn:li:person.
"""

import hmac
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "202611"  # LinkedIn supports each version for at least a year
SCOPES = "openid profile w_member_social"
CALLBACK = "/linkedin/callback"
SIGN_IN_SECONDS = 600
VISIBLE_TO = ("PUBLIC", "CONNECTIONS")


class NotPosted(Exception):
    """LinkedIn clearly said no, or was never reached. Nothing went out."""


class Unsure(Exception):
    """No clear answer. The post may or may not be there, so nothing may retry."""


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # never carry the key to another address


def escape(text):
    """Make every letter show up as typed. "#word" stays a hashtag."""
    text = re.sub(r"[\\|{}@\[\]()<>*_~]", lambda m: "\\" + m.group(), text)
    return re.sub("#", lambda m: "#" if is_tag(text, m.start()) else "\\#", text)


def is_tag(text, at):
    return bool(re.compile(r"(?<!\S)#[^\W_]").match(text, at))


class LinkedIn:
    def __init__(self, vault, sign_in="https://www.linkedin.com", api="https://api.linkedin.com", timeout=30):
        self.vault = vault
        self.sign_in, self.api, self.timeout = sign_in, api, timeout
        self.note = ""
        self._open = urllib.request.build_opener(NoRedirects).open
        self._lock = threading.Lock()
        self._waiting = None  # (state, redirect address, ends)

    # ---- setting up, on the laptop only ----

    def view(self):
        keys, token = self.vault.read("app"), self.vault.read("token")
        days = int((token["ends"] - time.time()) // 86400) if token else 0
        return {"possible": self.vault.ready, "keys": bool(keys), "connected": bool(token and days >= 0),
                "name": token["name"] if token else "", "days": max(days, 0), "note": self.note}

    def save_keys(self, client_id, client_secret):
        client_id, client_secret = str(client_id).strip(), str(client_secret).strip()
        if not re.fullmatch(r"[\w-]{6,64}", client_id) or not 8 <= len(client_secret) <= 200:
            raise ValueError("That does not look like a Client ID and a Client Secret.")
        self.vault.write("app", {"id": client_id, "secret": client_secret})
        self.vault.delete("token")
        self.note = ""

    def forget(self):
        self.vault.delete("token")
        self.vault.delete("app")
        self.note = ""

    def start_sign_in(self, redirect):
        keys = self.vault.read("app")
        if not keys:
            raise ValueError("Save the Client ID and Client Secret first.")
        state = secrets.token_urlsafe(32)
        with self._lock:
            self._waiting = (state, redirect, time.time() + SIGN_IN_SECONDS)
        self.note = ""
        return f"{self.sign_in}/oauth/v2/authorization?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": keys["id"], "redirect_uri": redirect,
            "state": state, "scope": SCOPES})

    def finish_sign_in(self, answer):
        """LinkedIn sends the browser back here. The secret `state` shows that we asked for it."""
        with self._lock:
            waiting = self._waiting
            if not waiting or not hmac.compare_digest(answer.get("state", "").encode(), waiting[0].encode()):
                raise ValueError("This LinkedIn answer was not asked for.")
            self._waiting = None
        try:
            if time.time() > waiting[2]:
                raise NotPosted("That took too long. Press Connect again.")
            if answer.get("error"):
                raise NotPosted("You cancelled the LinkedIn sign-in." if "cancel" in answer["error"]
                                else f"LinkedIn said no: {answer.get('error_description', answer['error'])[:200]}")
            keys = self.vault.read("app")
            token = self._form("/oauth/v2/accessToken", {
                "grant_type": "authorization_code", "code": answer.get("code", ""),
                "client_id": keys["id"], "client_secret": keys["secret"], "redirect_uri": waiting[1]})
            person = self._json(urllib.request.Request(
                f"{self.api}/v2/userinfo", headers={"Authorization": f"Bearer {token['access_token']}"}))
            self.vault.write("token", {"token": token["access_token"], "person": person["sub"],
                                       "name": str(person.get("name", ""))[:80],
                                       "ends": time.time() + int(token["expires_in"])})
            self.note = ""
        except NotPosted as error:
            self.note = str(error)
        except (KeyError, TypeError, ValueError):
            self.note = "LinkedIn gave an answer Bellproof does not understand."

    def _form(self, path, values):
        return self._json(urllib.request.Request(
            self.sign_in + path, data=urllib.parse.urlencode(values).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"}))

    def _json(self, request):
        try:
            with self._open(request, timeout=self.timeout) as reply:
                return json.loads(reply.read(1_000_000))
        except urllib.error.HTTPError as error:
            raise NotPosted(f"LinkedIn said no ({error.code}): {explain(error)}")
        except (OSError, ValueError):
            raise NotPosted("LinkedIn did not answer. Try again later.")

    # ---- posting: one call, one try ----

    def post(self, text, visible_to="PUBLIC"):
        """Returns the new post's id. Never tries twice."""
        token = self.vault.read("token")
        if not token or token["ends"] < time.time():
            raise NotPosted("LinkedIn is not connected, or the sign-in is too old. Connect again on the laptop.")
        if visible_to not in VISIBLE_TO:
            raise NotPosted("Pick who may see the post.")
        body = {
            "author": f"urn:li:person:{token['person']}", "commentary": escape(text), "visibility": visible_to,
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
        }
        request = urllib.request.Request(f"{self.api}/rest/posts", data=json.dumps(body).encode(), headers={
            "Authorization": f"Bearer {token['token']}", "Content-Type": "application/json",
            "Linkedin-Version": VERSION, "X-Restli-Protocol-Version": "2.0.0"})
        try:
            with self._open(request, timeout=self.timeout) as reply:
                if reply.status != 201:
                    raise Unsure(f"LinkedIn gave an unusual answer ({reply.status}).")
                return reply.headers.get("x-restli-id", "")
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise NotPosted("The LinkedIn sign-in is no longer valid. Connect again on the laptop.")
            if 400 <= error.code < 500 and error.code != 408:
                raise NotPosted(f"LinkedIn said no ({error.code}): {explain(error)}")
            raise Unsure(f"LinkedIn had a problem ({error.code}).")
        except urllib.error.URLError as error:
            if isinstance(error.reason, (socket.gaierror, ConnectionRefusedError)):
                raise NotPosted("LinkedIn could not be reached. Is the laptop online?")
            raise Unsure("The line to LinkedIn broke.")
        except OSError:  # a timeout or a cut line while waiting for the answer
            raise Unsure("LinkedIn did not answer in time.")


def explain(error):
    try:
        said = json.loads(error.read(20_000))
        return str(said.get("message") or said.get("error_description") or said.get("error") or "no reason given")[:300]
    except (ValueError, OSError, AttributeError):
        return "no reason given"


def post_url(post_id):
    return f"https://www.linkedin.com/feed/update/{post_id}/" if re.fullmatch(r"urn:li:(share|ugcPost):\d+", post_id or "") else ""
