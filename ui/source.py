"""SessionSource seam. The dashboard talks only to this interface.

SoftwareSource drives the existing session scripts (val_session /
magneto_session) as a child process and turns their stdout lines into events.
FakeSource scripts through the same state machine for UI work on any OS.
HardwareSource is the future on-mouse capture feed — stub only.
"""
from __future__ import annotations
import os, queue, subprocess, threading, time
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Iterator, Optional

import paths

STATES = ("idle", "armed", "in_match", "processing", "error")


@dataclass
class SourceStatus:
    state: str = "idle"
    game: Optional[str] = None
    session_started: Optional[float] = None
    session_hours: float = 0
    matches_this_session: int = 0
    map: Optional[str] = None
    round: Optional[int] = None
    score: Optional[str] = None
    detail: str = "Not running"
    reports: list = field(default_factory=list)   # report paths landed this session

    def to_json(self):
        d = asdict(self)
        d["elapsed_s"] = int(time.time() - self.session_started) if self.session_started else 0
        return d


@dataclass
class SourceEvent:
    type: str           # "status" | "report" | "log"
    data: dict
    t: float = field(default_factory=time.time)


class SessionSource(ABC):
    def __init__(self):
        self._status = SourceStatus()
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()

    @abstractmethod
    def start(self, game: str, hours: float) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    def status(self) -> SourceStatus:
        return self._status

    def events(self) -> Iterator[SourceEvent]:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._subs.append(q)
        try:
            yield SourceEvent("status", self._status.to_json())
            while True:
                try:
                    yield q.get(timeout=15)
                except queue.Empty:
                    yield SourceEvent("ping", {})
        finally:
            with self._lock:
                self._subs.remove(q)

    # -- helpers for subclasses --
    def _emit(self, ev: SourceEvent):
        with self._lock:
            for q in self._subs:
                q.put(ev)

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self._status, k, v)
        self._emit(SourceEvent("status", self._status.to_json()))

    def _report(self, path: str):
        self._status.matches_this_session += 1
        self._status.reports.append(path)
        self._emit(SourceEvent("report", {"path": path,
                                          "url": "/reports/" + os.path.basename(path)}))
        self._set(state="armed", map=None, round=None, score=None,
                  detail="Report ready — waiting for next match")


class SoftwareSource(SessionSource):
    """Runs val_session.py / magneto_session.py as a child, parses its stdout."""
    SCRIPT = {"valorant": "val_session", "cs2": "magneto_session"}

    def __init__(self):
        super().__init__()
        self._proc: Optional[subprocess.Popen] = None

    def start(self, game, hours):
        if self._proc and self._proc.poll() is None:
            raise RuntimeError("already running")
        if game not in self.SCRIPT:
            raise ValueError("game must be valorant or cs2")
        self._status = SourceStatus(state="armed", game=game,
                                    session_started=time.time(), session_hours=hours,
                                    detail="Starting…")
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        try: os.remove(paths.STOP_FLAG)
        except OSError: pass
        self._proc = subprocess.Popen(
            paths.child_argv(self.SCRIPT[game], hours),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            cwd=paths.BASE, env=env, **paths.popen_kwargs())
        threading.Thread(target=self._pump, daemon=True).start()
        self._set(detail="Waiting for game…")

    def stop(self):
        p = self._proc
        if not p or p.poll() is not None:
            self._set(state="idle", detail="Not running")
            return
        self._set(state="processing", detail="Stopping — finishing any in-flight report…")
        try:
            open(paths.STOP_FLAG, "w").close()   # session loop sees it, exits via `finally`
            p.wait(timeout=45)
        except Exception:
            p.kill()
        try: os.remove(paths.STOP_FLAG)
        except OSError: pass

    def _pump(self):
        p = self._proc
        for line in p.stdout:
            line = line.rstrip("\n")
            self._emit(SourceEvent("log", {"line": line}))
            self._handle(line)
        p.wait()
        self._status.session_started = None
        self._set(state="idle", map=None, round=None, score=None,
                  detail="Session ended" if p.returncode in (0, None, -15, -2, 3221225786)
                  else f"Session crashed (exit {p.returncode}) — see log")

    def _handle(self, line):
        if line.startswith("CAPTURE_START:"):
            parts = line.split(":")
            self._set(state="in_match", map=parts[1], round=None, score=None,
                      detail=f"In match — {parts[1]}")
        elif line.startswith("STATUS:round:"):
            self._set(round=int(line.rsplit(":", 1)[1]),
                      detail=f"In match — {self._status.map}, round {line.rsplit(':', 1)[1]}")
        elif line.startswith("STATUS:score:"):
            sc = line.rsplit(":", 1)[1]
            self._set(score=sc, detail=f"In match — {self._status.map}, {sc}")
        elif line.startswith("REPORT:"):
            self._report(line[len("REPORT:"):])
        elif line.startswith("REPORT_FAILED:"):
            self._set(state="armed", map=None, detail="Report failed: " + line[14:])
        elif "riot client detected" in line or "waiting for" in line.lower():
            self._set(state="armed", detail="Armed — waiting for a match")
        elif "riot client gone" in line:
            self._set(state="armed", detail="Riot client closed — waiting")
        elif line.startswith("POSTMATCH_SPAWN_FAILED"):
            self._emit(SourceEvent("log", {"line": line}))


class FakeSource(SessionSource):
    """Scripts idle → armed → in_match (rounds tick) → processing → report, forever."""
    def __init__(self, reports_dir=None):
        super().__init__()
        self._run = False
        self._dir = reports_dir or paths.REPORTS

    def start(self, game, hours):
        if self._run:
            raise RuntimeError("already running")
        self._run = True
        self._status = SourceStatus(state="armed", game=game, session_started=time.time(),
                                    session_hours=hours, detail="Armed — waiting for a match")
        threading.Thread(target=self._loop, daemon=True).start()
        self._set()

    def stop(self):
        self._run = False
        self._status.session_started = None
        self._set(state="idle", map=None, round=None, score=None, detail="Not running")

    def _loop(self):
        maps = ["Ascent", "Bind", "Haven"] if self._status.game == "valorant" else ["de_inferno", "de_mirage"]
        i = 0
        while self._run:
            time.sleep(4)
            if not self._run: break
            m = maps[i % len(maps)]; i += 1
            self._set(state="in_match", map=m, round=1, detail=f"In match — {m}, round 1")
            for r in range(2, 8):
                time.sleep(1.5)
                if not self._run: return
                self._set(round=r, score=f"{r//2}-{r-r//2}", detail=f"In match — {m}, round {r}")
            self._set(state="processing", detail="Generating report…")
            time.sleep(2)
            if not self._run: return
            existing = sorted(f for f in os.listdir(self._dir) if f.endswith(".html") and "index" not in f)
            path = os.path.join(self._dir, existing[i % len(existing)]) if existing else f"{m}.html"
            self._report(path)


class HardwareSource(SessionSource):
    """Future: event feed straight from the Magneto mouse (HID/serial)."""
    def start(self, game, hours):
        raise NotImplementedError("HardwareSource is not implemented yet")

    def stop(self):
        raise NotImplementedError
