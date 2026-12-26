"""Use the app on your phone: a second door that you open and close yourself."""

import hmac
import ipaddress
import secrets
import socket
import threading
import time

from . import qr

CODE_SECONDS = 300
WRONG_TRIES = 5
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def is_private(address):
    """Home networks, this computer, and Tailscale. Never the open internet."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and (ip.is_loopback or ip in TAILSCALE or (ip.is_private and not ip.is_unspecified))


def home_address():
    """The address this laptop has on the current Wi-Fi. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # a documentation-only address
            return probe.getsockname()[0]
        except OSError:
            return ""


def addresses():
    """Where a phone could reach this laptop."""
    found = []
    home = home_address()
    if home and is_private(home) and ipaddress.ip_address(home) not in TAILSCALE:
        found.append({"address": home, "kind": "home"})
    try:
        every = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        every = []
    found += [{"address": a, "kind": "tailscale"} for a in every if ipaddress.ip_address(a) in TAILSCALE]
    return [a for a in found if not a["address"].startswith("127.")]


class PhoneDoor:
    """Off until you turn it on, and off again when the app stops.

    open_server(address) -> a server that only knows that one address.
    """

    def __init__(self, doors, open_server, find=addresses):
        self.doors = doors
        self._open = open_server
        self._find = find
        self._lock = threading.RLock()
        self._server = None
        self._code = ""
        self._code_ends = 0.0
        self._wrong = 0

    def on(self, address):
        with self._lock:
            if address not in [a["address"] for a in self._find()]:
                raise ValueError("That address is not there any more. Is the laptop still on the same Wi-Fi?")
            self.off()
            try:
                self._server = self._open(address)
            except OSError as error:
                raise RuntimeError(f"Windows did not allow opening {address} ({error.strerror}).") from error
            threading.Thread(target=self._server.serve_forever, args=(0.1,), daemon=True).start()
            self.new_code()

    def off(self):
        with self._lock:
            server, self._server, self._code = self._server, None, ""
        if server:
            server.closed = True  # phones that are still connected are cut off too
            server.shutdown()
            server.server_close()

    def new_code(self):
        with self._lock:
            if not self._server:
                raise ValueError("Turn phone use on first.")
            self._code = f"{secrets.randbelow(10 ** 6):06d}"
            self._code_ends, self._wrong = time.time() + CODE_SECONDS, 0

    def pair(self, code, name):
        """One code lets in one phone, once. After a few wrong tries it is dead."""
        with self._lock:
            if not self._code or time.time() > self._code_ends:
                self._code = ""
                raise ValueError("No code is waiting. Press New code on the laptop.")
            if not hmac.compare_digest(str(code).strip().encode(), self._code.encode()):
                self._wrong += 1
                if self._wrong >= WRONG_TRIES:
                    self._code = ""
                    raise ValueError("Too many wrong tries. Press New code on the laptop.")
                raise ValueError("That is not the code on the laptop.")
            self._code = ""
        name = " ".join(str(name).split())[:40] or "Phone"
        return self.doors.let_in("phone", name)

    def view(self):
        with self._lock:
            left = max(0, int(self._code_ends - time.time())) if self._code else 0
            link = f"{self._server.url}/#/pair/{self._code}" if self._server and left else ""
            return {
                "on": bool(self._server), "url": self._server.url if self._server else "",
                "places": self._find(), "code": self._code if left else "", "seconds": left,
                "qr": qr.make(link) if link else [],
                "phones": self.doors.phones(),
            }
