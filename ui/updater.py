"""Self-update: ask the download site for the latest version; if newer, fetch
the exe next to ourselves and swap on relaunch via a helper .bat."""
import json, os, subprocess, sys, tempfile, threading, urllib.request
import paths
from ui import VERSION

SITE = os.environ.get("MAGNETO_SITE", "https://magneto-tracker.cale-briscoe.workers.dev")
_state = {"checking": False, "latest": None, "available": False, "downloading": False,
          "progress": 0, "error": None, "ready": None}


def _vt(v):
    return tuple(int(x) for x in str(v).lstrip("v").split(".") if x.isdigit())


def _get(url, timeout):
    # Cloudflare blocks the default "Python-urllib" agent with a 403
    return urllib.request.urlopen(urllib.request.Request(
        url, headers={"User-Agent": f"MagnetoTracker/{VERSION}"}), timeout=timeout)


def check():
    _state.update(checking=True, error=None)
    try:
        info = json.loads(_get(SITE + "/api/latest", 8).read())
        _state["latest"] = info
        _state["available"] = bool(info.get("url")) and _vt(info["version"]) > _vt(VERSION)
    except Exception as e:
        _state["error"] = f"update check failed: {e}"
    _state["checking"] = False
    return status()


def status():
    return dict(_state, current=VERSION, frozen=paths.FROZEN)


def download():
    if not paths.FROZEN:
        _state["error"] = "Self-update only works from the packaged exe (run `git pull` here)."
        return status()
    if _state["downloading"] or not _state.get("latest", {}).get("url"):
        return status()
    _state.update(downloading=True, progress=0, error=None)

    def run():
        try:
            url = _state["latest"]["url"]
            new = sys.executable + ".new"
            with _get(url, 30) as r, open(new, "wb") as f:
                total = int(r.headers.get("content-length") or 0); got = 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk: break
                    f.write(chunk); got += len(chunk)
                    if total: _state["progress"] = int(100 * got / total)
            _state["ready"] = new
        except Exception as e:
            _state["error"] = f"download failed: {e}"
        _state["downloading"] = False
    threading.Thread(target=run, daemon=True).start()
    return status()


def apply_and_restart():
    """Spawn a detached .bat that waits for us to exit, swaps the exe, relaunches."""
    new = _state.get("ready")
    if not new or not os.path.exists(new):
        return {"ok": False, "error": "no downloaded update"}
    exe = sys.executable
    bat = os.path.join(tempfile.gettempdir(), "magneto_update.bat")
    open(bat, "w").write(f"""@echo off
:wait
timeout /t 1 /nobreak >nul
tasklist /FI "PID eq {os.getpid()}" 2>nul | find "{os.getpid()}" >nul && goto wait
move /y "{new}" "{exe}" >nul
start "" "{exe}"
del "%~f0"
""")
    subprocess.Popen(["cmd", "/c", bat], creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_PROCESS_GROUP
    return {"ok": True}
