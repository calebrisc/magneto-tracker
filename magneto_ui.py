#!/usr/bin/env python3
"""Magneto Tracker dashboard — local web UI + tray wrapper around the scripts.

  python magneto_ui.py            serve on http://127.0.0.1:7460 and open browser
  python magneto_ui.py --fake     drive the UI with FakeSource (any OS)
  python magneto_ui.py --no-tray  skip the tray icon (dev)
  magneto-tracker.exe --run <script> [args]   internal: run a bundled script
"""
import os, sys, json, socket, threading, webbrowser, runpy, asyncio

PORT = 7460
URL = f"http://127.0.0.1:{PORT}"


def _dispatch_run():
    """`--run <script> args…` executes a bundled script as __main__ (used by the
    frozen exe so children don't need a python interpreter)."""
    i = sys.argv.index("--run")
    script = sys.argv[i + 1]
    sys.argv = [script + ".py"] + sys.argv[i + 2:]
    runpy.run_module(script, run_name="__main__", alter_sys=True)


import paths

if paths.FROZEN or sys.stdout is None or sys.stderr is None:
    # console-less exe: nowhere for prints/tracebacks to go → log file
    _log = open(os.path.join(paths.DATA, "magneto.log"), "a", buffering=1, encoding="utf-8")
    if sys.stdout is None or paths.FROZEN and "--run" not in sys.argv:
        sys.stdout = _log
    if sys.stderr is None or paths.FROZEN:
        sys.stderr = _log

if "--run" in sys.argv:
    _dispatch_run()
    sys.exit(0)
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from ui import VERSION, setup as setup_mod, updater
from ui.source import SoftwareSource, FakeSource
import report_index

STATIC = os.path.join(paths.BASE, "ui", "static")
FAKE = "--fake" in sys.argv or os.environ.get("MAGNETO_FAKE") == "1"
source = FakeSource() if FAKE else SoftwareSource()

app = FastAPI(title="Magneto Tracker", version=VERSION)

from ui.share import Sharer
sharer = Sharer(lambda: source.status().state, setup_mod.load_settings)


def _watch_reports():
    """Nudge the sharer when a report lands so uploads don't wait for the next tick."""
    for ev in source.events():
        if ev.type == "report":
            sharer.poke()
threading.Thread(target=_watch_reports, daemon=True).start()


@app.get("/api/share/state")
def api_share_state():
    return sharer.status()


@app.post("/api/share/enable")
def api_share_enable(body: dict):
    s = setup_mod.load_settings()
    s["share"] = {**(s.get("share") or {}), "enabled": bool(body.get("enabled"))}
    setup_mod.save_settings(s)
    sharer.poke()
    return sharer.status()


# ---------- session ----------
@app.get("/api/status")
def api_status():
    return source.status().to_json()


@app.get("/api/events")
async def api_events(request: Request):
    loop = asyncio.get_event_loop()
    gen = source.events()

    async def stream():
        try:
            while True:
                if await request.is_disconnected():
                    break
                ev = await loop.run_in_executor(None, next, gen)
                yield f"event: {ev.type}\ndata: {json.dumps(ev.data)}\n\n"
        finally:
            gen.close()
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/session/start")
async def api_start(body: dict):
    game = body.get("game")
    hours = float(body.get("hours") or 6)
    if source.status().state != "idle":
        raise HTTPException(409, "session already running")
    try:
        source.start(game, hours)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(409, str(e))
    s = setup_mod.load_settings(); s["last_game"] = game; s["hours"] = hours
    setup_mod.save_settings(s)
    return source.status().to_json()


@app.post("/api/session/stop")
def api_stop():
    threading.Thread(target=source.stop, daemon=True).start()
    return {"ok": True}


# ---------- setup ----------
@app.get("/api/setup/state")
def api_setup_state():
    return setup_mod.state()


@app.post("/api/setup/games")
def api_setup_games(body: dict):
    s = setup_mod.load_settings()
    s["games"] = [g for g in body.get("games", []) if g in ("valorant", "cs2")]
    setup_mod.save_settings(s)
    return setup_mod.state()


@app.post("/api/setup/fetch-binds")
def api_fetch_binds():
    try:
        return setup_mod.fetch_binds()
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/setup/install-gsi")
def api_install_gsi(body: dict = None):
    try:
        return setup_mod.install_gsi((body or {}).get("cfg_dir"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/setup/fix-pointer-precision")
def api_fix_pp():
    from ui import winsys
    try:
        return {"ok": winsys.fix_pointer_precision()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/setup/install-shortcuts")
def api_install_shortcuts():
    from ui import winsys
    try:
        return {"ok": True, **winsys.install_shortcuts(sys.executable)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------- data ----------
@app.get("/api/matches")
def api_matches():
    return report_index.matches()


@app.get("/api/review")
def api_review():
    import subprocess
    b = setup_mod.binds_state()
    puuid = b.get("player")
    if not puuid:
        return {"error": "Fetch your Valorant binds first (Setup) — that's where your player id comes from."}
    r = subprocess.run(paths.child_argv("val_review", puuid), capture_output=True, text=True,
                       timeout=120, cwd=paths.BASE, **paths.popen_kwargs())
    if r.returncode != 0:
        return {"error": "Review failed: " + (r.stderr.strip()[-800:] or "unknown")}
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"error": "Review produced no data yet — play a few ranked matches first."}


# ---------- update ----------
@app.get("/api/update")
def api_update():
    return updater.status()


@app.post("/api/update/check")
def api_update_check():
    return updater.check()


@app.post("/api/update/download")
def api_update_download():
    return updater.download()


@app.post("/api/update/apply")
def api_update_apply():
    if not updater.status().get("ready"):
        return {"ok": False, "error": "no downloaded update"}

    def go():
        try:
            source.stop()                 # finish any in-flight report, don't orphan the child
        except Exception:
            pass
        r = updater.apply_and_restart()
        if r.get("ok"):
            os._exit(0)
    threading.Thread(target=go, daemon=True).start()
    return {"ok": True}


@app.get("/api/meta")
def api_meta():
    return {"version": VERSION, "fake": FAKE, "frozen": paths.FROZEN, "data_dir": paths.DATA,
            "os": os.name}


app.mount("/reports", StaticFiles(directory=paths.REPORTS), name="reports")
app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")


# ---------- process plumbing ----------
def _port_free():
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", PORT)); return True
        except OSError:
            return False


def _tray():
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    img = Image.new("RGB", (64, 64), "#0f8f8a")
    d = ImageDraw.Draw(img); d.ellipse((14, 14, 50, 50), fill="white"); d.ellipse((26, 26, 38, 38), fill="#0f8f8a")

    def start(_i, _it):
        s = setup_mod.load_settings()
        g = s.get("last_game") or (s.get("games") or ["valorant"])[0]
        try: source.start(g, float(s.get("hours") or 6))
        except Exception: pass

    icon = pystray.Icon("magneto", img, "Magneto Tracker", menu=pystray.Menu(
        pystray.MenuItem("Open Dashboard", lambda *_: webbrowser.open(URL), default=True),
        pystray.MenuItem("Start Session", start),
        pystray.MenuItem("Stop Session", lambda *_: source.stop()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", lambda i, _: (source.stop(), i.stop(), os._exit(0)))))
    return icon


def main():
    if not _port_free():
        webbrowser.open(URL); return
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(URL)).start()
    threading.Thread(target=updater.check, daemon=True).start()
    server = threading.Thread(target=lambda: uvicorn.run(app, host="127.0.0.1", port=PORT,
                                                         log_config=None, log_level="warning"), daemon=True)
    server.start()
    icon = None if "--no-tray" in sys.argv else _tray()
    if icon:
        icon.run()          # blocks on the tray's main loop
    else:
        server.join()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback; traceback.print_exc()
        raise
