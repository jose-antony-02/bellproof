"""Start the app and open it in the browser."""

import http.client
import webbrowser

from .app import App
from .server import PORT, Doors, Server


def already_running(port):
    """Is the program on this port Bellproof itself?"""
    line = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        line.request("GET", "/api/me")
        return line.getresponse().getheader("Server", "").startswith("Bellproof")
    except (OSError, http.client.HTTPException):
        return False
    finally:
        line.close()


def find_door(app, doors):
    """Our usual port, or the next free one if another program has it."""
    for port in range(PORT, PORT + 10):
        try:
            return Server(app, doors, ("127.0.0.1", port))
        except OSError:
            if already_running(port):
                return port
    raise RuntimeError(f"Ports {PORT} to {PORT + 9} are all taken by other programs.")


def start(args):
    app = App()
    doors = Doors(app.store)
    server = find_door(app, doors)
    url = f"http://127.0.0.1:{server}" if isinstance(server, int) else server.url
    link = f"{url}/open?t={doors.ticket()}"
    if args.no_browser:
        print(f"Open this link once, within 2 minutes:\n{link}", flush=True)
    else:
        webbrowser.open(link)
    if isinstance(server, int):
        print("Bellproof was already running. I opened it again.")
        app.close()
        return
    app.store.after_a_crash()
    print(f"Bellproof is running at {url}\nKeep this window open. Close it to stop.", flush=True)
    try:
        server.serve_forever()
    finally:
        server.phone.off()
        server.server_close()
        app.close()
