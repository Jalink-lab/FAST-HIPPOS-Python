"""The program around the window: a browser window of its own, and the problem report.

The window is Edge or Chrome started as an "app" (`--app=<url>`): a window with only a title bar and a taskbar entry
of its own, like a normal program. Firefox has no such mode, and some users prefer a tab: then the default browser
opens a tab (Preferences: "Open in a window of its own").

The problem report is one text file with what is needed to find out why something does not work: versions, the
computer, the Cellpose environments, the settings (without the file names) and the end of the logs. Nothing is sent:
the user saves or copies it, reads it, and sends it to whoever helps.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from . import __version__


# ---------------------------------------------------------------- the window
def app_browser() -> str | None:
    """Edge or Chrome, for an app window: the default browser when it is one of the two, else whichever is there."""
    found: dict[str, str] = {}
    if sys.platform == "win32":
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env)
            for name, rel in (("edge", "Microsoft/Edge/Application/msedge.exe"), ("chrome", "Google/Chrome/Application/chrome.exe")):
                if base and name not in found and (Path(base) / rel).is_file():
                    found[name] = str(Path(base) / rel)
        default = ""
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice") as k:
                default = str(winreg.QueryValueEx(k, "ProgId")[0]).lower()
        except OSError:
            pass
        order = ["chrome", "edge"] if "chrome" in default else ["edge", "chrome"]
    elif sys.platform == "darwin":
        for name, p in (("chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                        ("edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                        ("chromium", "/Applications/Chromium.app/Contents/MacOS/Chromium")):
            if Path(p).is_file():
                found[name] = p
        order = ["chrome", "edge", "chromium"]
    else:
        for name, exe in (("chrome", "google-chrome"), ("chrome", "google-chrome-stable"), ("chromium", "chromium"),
                          ("chromium", "chromium-browser"), ("edge", "microsoft-edge")):
            if name not in found and (p := shutil.which(exe)):
                found[name] = p
        order = ["chrome", "chromium", "edge"]
    return next((found[n] for n in order if n in found), None)


def window_place() -> tuple[int, int, int, int] | None:
    """Where the window opens: as high as the screen's work area (without the taskbar) and wide enough for the Setup
    page with the Run panel beside the settings (about 1700 px; the dashboards use what they get), in the middle.
    In the screen's own units (scaled, as the page's CSS pixels). The page computes the same and only corrects a
    window that opened elsewhere (fitWindow in gui.html); None where the screen cannot be asked (not Windows)."""
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        r = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0):  # SPI_GETWORKAREA
            return None
        sw, sh = r.right - r.left, r.bottom - r.top
    except (AttributeError, OSError):
        return None
    w = min(sw, max(1720, round(sw * 0.9)))
    return r.left + (sw - w) // 2, r.top, w, sh


def open_window(url: str, own: bool = True) -> str:
    """Show the window: a browser window of its own when wanted and possible, else a tab. Returns "window" or "tab".

    The window opens at its final size and place (window_place); `?window` lets the page correct it when the
    browser put it elsewhere (a size it remembered, or a screen that could not be asked)."""
    exe = app_browser() if own else None
    if exe:
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                 if sys.platform == "win32" else 0)
        try:
            place = window_place()  # at its size and place from the start: nothing moves or grows after it opens
            where = [f"--window-position={place[0]},{place[1]}", f"--window-size={place[2]},{place[3]}"] if place else ["--window-size=1720,1000"]
            subprocess.Popen([exe, f"--app={url}?window", *where], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags,
                             start_new_session=sys.platform != "win32")
            return "window"
        except OSError:
            pass
    webbrowser.open(url)
    return "tab"


# ---------------------------------------------------------------- the problem report
def _anonymous(text: str) -> str:
    """The user's name out of paths (home folder -> ~, user name -> <user>)."""
    home = str(Path.home())
    forms = {home}
    if sys.platform == "win32":  # also its short form (C:\Users\ABCDEF~1), as in some temporary paths
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(home, buf, 1024):
            forms.add(buf.value)
    for h in sorted({f for x in forms for f in (x, x.replace("\\", "/"), x.replace("\\", "\\\\"))}, key=len, reverse=True):
        text = text.replace(h, "~")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    # (only as a word of its own: a name such as "hippo" must not change FAST-HIPPOS)
    return re.sub(rf"(?<![A-Za-z0-9]){re.escape(user)}(?![A-Za-z0-9])", "<user>", text, flags=re.IGNORECASE) if len(user) > 2 else text


def _memory_gb() -> float | None:
    try:
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("tpage", ctypes.c_ulonglong), ("apage", ctypes.c_ulonglong),
                            ("tvirt", ctypes.c_ulonglong), ("avirt", ctypes.c_ulonglong), ("aext", ctypes.c_ulonglong)]
            s = Status()
            s.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.total / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (AttributeError, OSError, ValueError):
        return None


def _gpus() -> str:
    if not shutil.which("nvidia-smi"):
        return "no NVIDIA graphics card found (nvidia-smi is not there)"
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=10, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "; ".join(line.strip() for line in r.stdout.splitlines() if line.strip()) or r.stderr.strip()[:200]
    except (OSError, subprocess.SubprocessError) as e:
        return f"nvidia-smi failed: {e}"


def _tail(path: Path, lines: int) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return "(none)"


# what a report leaves out of the settings: the images and folders (their names)
_PRIVATE = {"input": ("files", "output", "experiment", "readout_files", "sample_label"),
            "segmentation": ("labelmap", "classifier"), "fdflim": ("reference", "background"),
            "screening": ("manual_hits", "stage_positions_file")}


def problem_report(settings: dict | None, state_dir: Path, cellpose_cache: Path, installation: str) -> str:
    """The text of a problem report (see the module notes)."""
    from .gui import to_toml  # (late: gui imports this module)

    out = [f"FAST-HIPPOS problem report, {datetime.now().astimezone():%Y-%m-%d %H:%M %z}", "",
           "## Program", f"FAST-HIPPOS {__version__} ({installation})",
           f"Python {platform.python_version()} at {sys.executable}", ""]
    mem = _memory_gb()
    cpu = f"processor: {platform.processor() or platform.machine()}, {os.cpu_count()} logical cores"
    out += ["## Computer", platform.platform(), cpu, f"memory: {mem:.0f} GB" if mem else "memory: unknown",
            f"graphics card: {_gpus()}", ""]
    out.append("## Cellpose environments (as last asked)")
    try:
        probes = json.loads(cellpose_cache.read_text(encoding="utf-8"))
        out += [f"{exe}: {json.dumps(r)}" for exe, r in probes.items()] or ["(none asked yet)"]
    except (OSError, ValueError):
        out.append("(none asked yet)")
    out.append("")
    if settings:
        plain = json.loads(json.dumps(settings, default=str))
        files = plain.get("input", {}).get("files") or []
        kinds: dict[str, int] = {}
        for f in files:
            ext = Path(str(f).split(" (series")[0]).suffix.lower() or "(folder)"
            kinds[ext] = kinds.get(ext, 0) + 1
        for section, keys in _PRIVATE.items():
            for k in keys:
                if plain.get(section, {}).get(k):
                    plain[section][k] = "(left out)"
        plain.pop("image", None)  # (keyed by image name)
        names = {}  # (a hit criterion names the readout it is about: by its channel here)
        for r in plain.get("input", {}).get("readouts") or []:
            names[r.pop("name", None)] = f"ch{r.get('channel')}"
        screening = plain.get("screening", {})
        for d, k in [*((c, k) for c in screening.get("criteria") or [] for k in ("metric", "metric2")), (screening, "sort_by")]:
            name, dot, metric = str(d.get(k) or "").partition(".")
            if dot:
                d[k] = f"{names.get(name, 'readout')}.{metric}"
        out += ["## Images", ", ".join(f"{n} × {k}" for k, n in sorted(kinds.items())) or "none", "",
                "## Settings (file and folder names left out)", to_toml(plain).strip(), ""]
    out += ["## The end of the window's log (gui.log)", _tail(state_dir / "gui.log", 150), ""]
    exp = (settings or {}).get("input", {}).get("experiment")
    if exp:
        out += ["## The end of the experiment's log (experiment_log.txt; it can hold image names)",
                _tail(Path(exp) / "experiment_log.txt", 150), ""]
    return _anonymous("\n".join(out))
