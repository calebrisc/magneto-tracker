"""Opt-in match-data sharing (Setup → "Share match data to help improve the tracker").

Once enabled, finished matches' files (sessions/ + reports/) are uploaded to
the project bucket in the background. Rules that keep this harmless on a bad
connection:

  * runs in its own daemon thread; nothing in the session/report pipeline
    waits on it or can be broken by it
  * never touches the network while a match is live (state in_match/processing)
  * one file at a time, short timeouts, exponential backoff 1 min → 30 min
    after any failure; a dead connection just means "try again later"
  * skips files still being written (mtime < 2 min old) and anything the
    server already has (manifest diff), so retries never duplicate
  * every failure is logged; the dashboard shows pending/uploaded/last error
"""
from __future__ import annotations
import json, os, threading, time, urllib.request, urllib.error
import paths
from ui import VERSION

SITE = os.environ.get("MAGNETO_SITE", "https://magneto-tracker.cale-briscoe.workers.dev")
# _UNSET is split so the build-time sed (which replaces the literal placeholder
# on the next line) can never touch it — only the assignment gets stamped.
_UNSET = "__UPLOAD" + "_KEY__"
UPLOAD_KEY = os.environ.get("MAGNETO_UPLOAD_KEY") or "__UPLOAD_KEY__"   # stamped at build
if len(UPLOAD_KEY) < 16:            # empty/short = stamping failed → behave as unconfigured
    UPLOAD_KEY = _UNSET
STATE = os.path.join(paths.DATA, "share_state.json")
SETTLE_S = 120            # don't touch files modified more recently than this
MAX_FILE = 100 * 1024 * 1024
BACKOFF_MIN, BACKOFF_MAX = 60, 1800
SHARE_EXT = (".cap.csv", ".anchor", ".val.jsonl", ".gsi.jsonl", ".match.json", ".html", "index.jsonl", "binds.json")


def _log(msg):
    print(f"[share] {msg}", flush=True)


class Sharer:
    def __init__(self, get_source_state, get_settings):
        self._state_of_source = get_source_state     # () -> "idle"|"armed"|"in_match"|...
        self._settings = get_settings                # () -> dict
        self._done: dict[str, int] = {}              # relpath -> size uploaded
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self.last_error: str | None = None
        self.last_ok: float | None = None
        self.backoff = BACKOFF_MIN
        self._manifest_loaded = False
        self._load()
        threading.Thread(target=self._loop, daemon=True, name="share").start()

    # ---------- public ----------
    def enabled(self):
        return bool((self._settings().get("share") or {}).get("enabled")) and UPLOAD_KEY != _UNSET

    def player_tag(self):
        s = self._settings()
        tag = (s.get("share") or {}).get("tag")
        if not tag:
            try:
                b = json.load(open(os.path.join(paths.SESS, "binds.json")))
                tag = "p_" + (b.get("player") or "")[:8]
            except Exception:
                tag = "p_" + hex(abs(hash(paths.DATA)) & 0xffffff)[2:]
        return tag

    def status(self):
        pend = self._pending() if self.enabled() else []
        return {"enabled": self.enabled(), "configured": UPLOAD_KEY != _UNSET,
                "pending": len(pend), "uploaded": len(self._done),
                "last_error": self.last_error, "last_ok": self.last_ok,
                "in_backoff_s": max(0, int(self._next_try - time.time())) if self.last_error else 0}

    def poke(self):
        """Something new landed (a report) — try soon rather than next tick."""
        self._wake.set()

    # ---------- internals ----------
    _next_try = 0.0

    def _load(self):
        try:
            self._done = json.load(open(STATE)).get("done", {})
        except Exception:
            self._done = {}

    def _save(self):
        try:
            json.dump({"done": self._done}, open(STATE, "w"))
        except Exception as e:
            _log(f"state save failed: {e}")

    def _candidates(self):
        now = time.time()
        for root, rel in ((paths.SESS, "sessions"), (paths.REPORTS, "reports"),
                          (os.path.join(paths.SESS, "valmatches"), "valmatches")):
            try:
                names = os.listdir(root)
            except OSError:
                continue
            for n in names:
                p = os.path.join(root, n)
                if not os.path.isfile(p) or n.startswith((".", "_")):
                    continue
                if not (n.endswith(SHARE_EXT) or n in SHARE_EXT
                        or (rel == "valmatches" and n.endswith(".json"))):
                    continue
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_size == 0 or st.st_size > MAX_FILE or now - st.st_mtime < SETTLE_S:
                    continue
                yield f"{rel}/{n}", p, st.st_size

    def _pending(self):
        return [(k, p, sz) for k, p, sz in self._candidates() if self._done.get(k) != sz]

    def _req(self, path, method="GET", data=None, headers=None, timeout=20):
        h = {"User-Agent": f"MagnetoTracker/{VERSION}", "x-magneto-key": UPLOAD_KEY,
             "x-magneto-player": self.player_tag()}
        h.update(headers or {})
        r = urllib.request.Request(SITE + path, data=data, method=method, headers=h)
        return urllib.request.urlopen(r, timeout=timeout)

    def _load_manifest(self):
        with self._req("/upload/manifest") as r:
            files = json.loads(r.read()).get("files", [])
        # server has them; trust the sizes we recorded or mark as done at current size
        for k, p, sz in self._candidates():
            if k.replace("/", "__") in files and k not in self._done:
                self._done[k] = sz
        self._manifest_loaded = True
        self._save()

    def _upload_one(self, key, path, size):
        with open(path, "rb") as f:
            data = f.read()
        with self._req("/upload", "PUT", data, {"x-magneto-file": key.replace("/", "__"),
                                               "Content-Type": "application/octet-stream",
                                               "Content-Length": str(len(data))},
                       timeout=max(30, len(data) // (50 * 1024))) as r:   # ≥50 KB/s or give up
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
        with self._lock:
            self._done[key] = size
            self._save()

    def _loop(self):
        while True:
            self._wake.wait(timeout=60)
            self._wake.clear()
            try:
                self._tick()
            except Exception as e:           # belt and braces: the thread must never die
                _log(f"tick crashed: {e!r}")

    def _tick(self):
        if not self.enabled():
            return
        if self._state_of_source() in ("in_match", "processing"):
            return                            # network silence during play
        if time.time() < self._next_try:
            return
        try:
            if not self._manifest_loaded:
                self._load_manifest()
            for key, path, size in self._pending():
                if self._state_of_source() in ("in_match", "processing"):
                    return                    # a match started mid-batch — stop immediately
                self._upload_one(key, path, size)
                _log(f"uploaded {key} ({size} B)")
            self.last_error, self.last_ok, self.backoff = None, time.time(), BACKOFF_MIN
        except urllib.error.HTTPError as e:
            self._fail(f"server said {e.code}", permanent=e.code in (401, 403, 413))
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            self._fail(f"network: {getattr(e, 'reason', e)}")
        except Exception as e:
            self._fail(f"{e!r}")

    def _fail(self, msg, permanent=False):
        self.last_error = msg
        self._next_try = time.time() + (BACKOFF_MAX if permanent else self.backoff)
        _log(f"failed: {msg}; next try in {int(self._next_try - time.time())}s")
        self.backoff = min(self.backoff * 2, BACKOFF_MAX)
