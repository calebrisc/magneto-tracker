"""Windows-only system helpers. Every function is safe to call on other OSes
and reports 'unavailable' instead of raising."""
import os, re

IS_WIN = os.name == "nt"
GSI_CFG = "gamestate_integration_magneto.cfg"


def _reg_read(root, path, name):
    import winreg
    with winreg.OpenKey(root, path) as k:
        return winreg.QueryValueEx(k, name)[0]


def steam_path():
    if not IS_WIN:
        return None
    import winreg
    for root, p in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
        try:
            v = _reg_read(root, p, "SteamPath" if root == winreg.HKEY_CURRENT_USER else "InstallPath")
            if v and os.path.isdir(v):
                return os.path.normpath(v)
        except OSError:
            continue
    return None


def steam_libraries(steam=None):
    steam = steam or steam_path()
    if not steam:
        return []
    libs = [steam]
    vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
    try:
        for m in re.finditer(r'"path"\s+"([^"]+)"', open(vdf, encoding="utf-8", errors="ignore").read()):
            p = os.path.normpath(m.group(1).replace("\\\\", "\\"))
            if p not in libs and os.path.isdir(p):
                libs.append(p)
    except OSError:
        pass
    return libs


def cs2_cfg_dir():
    """…\\Counter-Strike Global Offensive\\game\\csgo\\cfg if CS2 is installed."""
    for lib in steam_libraries():
        d = os.path.join(lib, "steamapps", "common", "Counter-Strike Global Offensive",
                         "game", "csgo", "cfg")
        if os.path.isdir(d):
            return d
    return None


def gsi_state():
    d = cs2_cfg_dir()
    if not d:
        return {"available": IS_WIN, "installed": False, "cfg_dir": None,
                "detail": "CS2 install not found" if IS_WIN else "Windows only"}
    return {"available": True, "installed": os.path.exists(os.path.join(d, GSI_CFG)),
            "cfg_dir": d, "detail": d}


def install_gsi(src, cfg_dir=None):
    import shutil
    d = cfg_dir or cs2_cfg_dir()
    if not d or not os.path.isdir(d):
        raise FileNotFoundError("CS2 cfg folder not found — pick it manually")
    dst = os.path.join(d, GSI_CFG)
    shutil.copyfile(src, dst)
    return dst


def pointer_precision():
    """True = 'Enhance pointer precision' is ON (bad). None = unknown/unavailable."""
    if not IS_WIN:
        return None
    try:
        vals = [_reg_read(__import__("winreg").HKEY_CURRENT_USER, r"Control Panel\Mouse", n)
                for n in ("MouseSpeed", "MouseThreshold1", "MouseThreshold2")]
        return not all(str(v) == "0" for v in vals)
    except OSError:
        return None


def fix_pointer_precision():
    import ctypes, winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Mouse", 0, winreg.KEY_SET_VALUE) as k:
        for n in ("MouseSpeed", "MouseThreshold1", "MouseThreshold2"):
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, "0")
    # apply live too (SPI_SETMOUSE = 4), so no re-login needed in most cases
    try:
        arr = (ctypes.c_int * 3)(0, 0, 0)
        ctypes.windll.user32.SystemParametersInfoW(4, 0, arr, 3)
    except Exception:
        pass
    return pointer_precision() is False


def riot_running():
    lock = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Riot Games", "Riot Client",
                        "Config", "lockfile")
    return os.path.exists(lock)


def shortcut_paths():
    home = os.path.expanduser("~")
    return {"desktop": os.path.join(home, "Desktop", "Magneto Tracker.lnk"),
            "startmenu": os.path.join(os.environ.get("APPDATA", home), "Microsoft", "Windows",
                                      "Start Menu", "Programs", "Magneto Tracker.lnk")}


def shortcuts_state():
    if not IS_WIN:
        return {"available": False, "installed": False}
    p = shortcut_paths()
    return {"available": True, "installed": all(os.path.exists(x) for x in p.values())}


def install_shortcuts(target):
    """Desktop + Start Menu .lnk pointing at the exe (via PowerShell/WScript)."""
    import subprocess
    p = shortcut_paths()
    ps = "$w = New-Object -ComObject WScript.Shell\n"
    for lnk in p.values():
        ps += (f'$s = $w.CreateShortcut("{lnk}"); $s.TargetPath = "{target}"; '
               f'$s.WorkingDirectory = "{os.path.dirname(target)}"; $s.Description = "Magneto Tracker"; $s.Save()\n')
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], check=True,
                   capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return shortcuts_state()
