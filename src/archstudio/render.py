"""Find a Blender to render with, and run the scene script in it.

Order of preference:
  1. STUDIO_BLENDER (an explicit path you set)
  2. `blender` on PATH, or the standard macOS / Windows install locations
  3. the `bpy` Python wheel in this environment (install extra: render)
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .common import StudioError

SCRIPT = Path(__file__).resolve().parent / "geometry" / "blender_scene.py"
_COMMON_PATHS = [
    "/Applications/Blender.app/Contents/MacOS/Blender",
    str(Path.home() / "Applications/Blender.app/Contents/MacOS/Blender"),
    "/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender",
    "/var/lib/flatpak/exports/bin/org.blender.Blender",
]


def find_blender() -> dict[str, Any]:
    explicit = os.environ.get("STUDIO_BLENDER")
    if explicit and Path(explicit).exists():
        return {"mode": "app", "path": explicit}
    found = shutil.which("blender")
    if found:
        return {"mode": "app", "path": found}
    for candidate in _COMMON_PATHS:
        if Path(candidate).exists():
            return {"mode": "app", "path": candidate}
    if sys.platform == "win32":
        base = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Blender Foundation"
        for exe in sorted(base.glob("Blender*/blender.exe"), reverse=True):
            return {"mode": "app", "path": str(exe)}
    if importlib.util.find_spec("bpy") is not None:
        return {"mode": "bpy", "path": sys.executable}
    return {"mode": "none", "path": ""}


def render(model_path: Path, outdir: Path, *, samples: int = 24, width: int = 960, height: int = 540,
           walkthrough: int = 0, device: str = "CPU", timeout: int = 3600) -> dict[str, Any]:
    blender = find_blender()
    if blender["mode"] == "none":
        raise StudioError(
            "No Blender found. Install Blender 5.x (https://www.blender.org/download/) or run "
            "`uv sync --extra render` for the headless bpy module, then run this task again.")
    options = ["--samples", str(samples), "--width", str(width), "--height", str(height),
               "--walkthrough", str(walkthrough), "--device", device]
    if blender["mode"] == "app":
        cmd = [blender["path"], "-b", "--python-exit-code", "1", "--python", str(SCRIPT), "--",
               str(model_path), str(outdir), *options]
    else:
        cmd = [blender["path"], str(SCRIPT), str(model_path), str(outdir), *options]
    from . import secrets
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=secrets.child_env([]))
    marker = [l for l in proc.stdout.splitlines() if l.startswith("STUDIO_RENDER_RESULT ")]
    if proc.returncode != 0 or not marker:
        tail = (proc.stderr or proc.stdout)[-600:]
        raise StudioError(f"Blender render failed (exit {proc.returncode}): {tail}")
    result = json.loads(marker[-1].split(" ", 1)[1])
    result["engine"] = blender
    return result
