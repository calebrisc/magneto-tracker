# PyInstaller spec — build on Windows: pyinstaller magneto-tracker.spec
import glob
scripts = [(f, ".") for f in glob.glob("*.py") if f != "magneto_ui.py"]
a = Analysis(
    ["magneto_ui.py"],
    datas=[("ui/static", "ui/static"), ("gamestate_integration_magneto.cfg", ".")] + scripts,
    hiddenimports=[f[0][:-3] for f in scripts] + ["ui", "ui.source", "ui.setup", "ui.winsys", "ui.updater",
                   "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
                   "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
                   "pystray._win32", "PIL.Image", "PIL.ImageDraw"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="magneto-tracker",
          console=False, upx=False, icon=None)
