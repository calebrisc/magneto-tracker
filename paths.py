"""Where the tracker keeps its data.

From source: next to the scripts (unchanged behaviour). Frozen exe: a onefile
build unpacks to a temp dir that is wiped on exit, so data lives in
%LOCALAPPDATA%\\MagnetoTracker instead. Override with MAGNETO_HOME.
"""
import os, sys, subprocess

FROZEN = getattr(sys, "frozen", False)
BASE = os.path.dirname(os.path.abspath(__file__))   # bundled scripts / cfg
if os.environ.get("MAGNETO_HOME"):
    DATA = os.environ["MAGNETO_HOME"]
elif FROZEN:
    DATA = os.path.join(os.environ.get("LOCALAPPDATA")
                        or os.path.expanduser("~"), "MagnetoTracker")
else:
    DATA = BASE
SESS = os.path.join(DATA, "sessions")
STOP_FLAG = os.path.join(DATA, "sessions", ".stop")   # dashboard asks the session loop to end
REPORTS = os.path.join(DATA, "reports")
os.makedirs(SESS, exist_ok=True)
os.makedirs(REPORTS, exist_ok=True)


def child_argv(script, *args):
    """argv to run one of the tracker scripts as a child process, whether we
    are plain python or the packaged exe (which dispatches via --run)."""
    script = script[:-3] if script.endswith(".py") else script
    if FROZEN:
        return [sys.executable, "--run", script, *map(str, args)]
    return [sys.executable, os.path.join(BASE, script + ".py"), *map(str, args)]


def popen_kwargs():
    """Hide child console windows on a console-less exe."""
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kw
