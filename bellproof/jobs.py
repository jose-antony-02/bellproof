"""One slow job at a time in the background, so the page can show progress."""

import threading
import traceback

from .backends import BackendError, ClaudeMissing, NotSignedIn, Pause

MESSAGES = {
    "limit": "You reached your Claude plan limit. Everything so far is saved. "
             "Wait until the limit resets, then press the same button again. It carries on where it stopped.",
    "missing": "Claude Code was not found on the laptop. Install it from claude.com/claude-code, "
               "sign in once, then try again.",
    "signin": "Claude Code is not signed in on the laptop. Open a terminal there, type claude, "
              "sign in, then try again.",
    "ai": "Claude did not give a usable answer. Try again.",
    "stopped": "Stopped. Your text is saved.",
    "bug": "Something broke in Bellproof. The black window on the laptop shows the details.",
}


class Stopped(Exception):
    pass


class Busy(Exception):
    pass


class Job:
    def __init__(self, kind, ref):
        self.kind, self.ref = kind, ref
        self.state, self.step, self.done, self.total = "running", "Starting", 0, 0
        self.error = self.message = self.detail = ""
        self.result = None
        self._stop = threading.Event()

    def progress(self, step, done=0, total=0):
        if self._stop.is_set():
            raise Stopped
        self.step, self.done, self.total = step, done, total

    def stop(self):
        self._stop.set()

    def fail(self, error, detail=""):
        self.error, self.detail = error, str(detail)[:400]
        self.message = MESSAGES.get(error) or self.detail
        self.state = "failed"  # last, so the page never sees a failure without its reason

    def view(self):
        return {name: getattr(self, name) for name in
                ("kind", "ref", "state", "step", "done", "total", "error", "message", "detail", "result")}


class Jobs:
    def __init__(self):
        self._lock = threading.Lock()
        self.current = None
        self._thread = None

    def start(self, kind, ref, work):
        """work(job) runs in the background. Its return value becomes job.result."""
        with self._lock:
            if self.current and self.current.state == "running":
                raise Busy("Still busy with the last thing. Wait for it, or press Stop.")
            job = self.current = Job(kind, ref)
        self._thread = threading.Thread(target=self._run, args=(job, work), daemon=True)
        self._thread.start()
        return job

    def _run(self, job, work):
        try:
            job.result = work(job)
            job.state = "done"
        except Pause as error:
            job.fail("limit", error)
        except ClaudeMissing as error:
            job.fail("missing", error)
        except NotSignedIn as error:
            job.fail("signin", error)
        except BackendError as error:
            job.fail("ai", error)
        except Stopped:
            job.fail("stopped")
        except (RuntimeError, ValueError, OSError) as error:
            job.fail("other", error)
        except Exception as error:  # never leave the page waiting for ever
            traceback.print_exc()
            job.fail("bug", type(error).__name__)

    def wait(self, seconds=30):
        if self._thread:
            self._thread.join(seconds)

    def view(self):
        return self.current.view() if self.current else None
