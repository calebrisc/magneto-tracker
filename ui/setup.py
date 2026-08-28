"""Setup state + actions behind /api/setup/*."""
import json, os, subprocess
import paths
from ui import winsys

BINDS = os.path.join(paths.SESS, "binds.json")
SETTINGS = os.path.join(paths.DATA, "settings.json")


def load_settings():
    try:
        return json.load(open(SETTINGS))
    except Exception:
        return {"games": [], "hours": 6}


def save_settings(s):
    json.dump(s, open(SETTINGS, "w"), indent=1)
    return s


def binds_state():
    try:
        b = json.load(open(BINDS))
    except Exception:
        return {"fetched": False}
    return {"fetched": True, "sens": b.get("sens"), "player": b.get("player"),
            "equips": b.get("equips"), "uncaptured": b.get("uncaptured_ability_keys") or []}


def state():
    s = load_settings()
    games = s.get("games") or []
    b = binds_state()
    pp = winsys.pointer_precision()
    gsi = winsys.gsi_state()
    sc = winsys.shortcuts_state()
    items = {"games": {"done": bool(games), "value": games},
             "binds": {"done": b["fetched"], "needed": "valorant" in games, **b,
                       "riot_running": winsys.riot_running()},
             "gsi": {"done": gsi["installed"], "needed": "cs2" in games, **gsi},
             "pointer": {"done": pp is False, "on": pp, "available": pp is not None,
                         "needed": pp is not None},
             "shortcut": {**winsys.shortcuts_state(), "needed": paths.FROZEN and os.name == "nt"}}
    items["shortcut"]["done"] = items["shortcut"]["installed"]
    complete = all(v["done"] for v in items.values() if v.get("needed"))
    return {"complete": complete, "items": items, "settings": s, "os": os.name,
            "data_dir": paths.DATA}


def fetch_binds():
    r = subprocess.run(paths.child_argv("fetch_binds"), capture_output=True, text=True,
                       timeout=90, cwd=paths.BASE, **paths.popen_kwargs())
    out = binds_state()
    out["log"] = (r.stdout + r.stderr).strip()[-2000:]
    out["ok"] = r.returncode == 0 and out["fetched"]
    if not out["ok"] and not winsys.riot_running():
        out["error"] = "Riot client isn't running. Open VALORANT (to the lobby) and try again."
    elif not out["ok"]:
        out["error"] = "Couldn't read your settings from Riot. Make sure you're signed in."
    out["warnings"] = [f"Casts bound to {list(u.values())[0]!r} ({list(u.keys())[0].replace('Activate_', '')}) won't be tracked"
                       for u in out.get("uncaptured") or []]
    return out


def install_gsi(cfg_dir=None):
    src = os.path.join(paths.BASE, winsys.GSI_CFG)
    dst = winsys.install_gsi(src, cfg_dir)
    return {"ok": True, "path": dst}
