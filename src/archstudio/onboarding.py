"""First-run setup: sign-up, credentials, tool detection, first project.

"Sign-up" here means registering you with your own installation: a local
profile and a set of freshly generated credentials. Nothing is sent anywhere
and no online account is created. For the few optional third-party services,
setup tells you where to get a key and stores what you paste; it cannot
create those accounts on your behalf.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import __version__, secrets, ui
from .common import now_iso, read_json, slugify, write_json
from .paths import credentials_path, ensure_config_dir, profile_path
from .registry import detect_hosts


def load_profile() -> dict[str, Any]:
    return read_json(profile_path(), {}) or {}


def save_profile(profile: dict[str, Any]) -> None:
    ensure_config_dir()
    write_json(profile_path(), profile, private=True)


def setup(*, name: str | None = None, practice: str | None = None, email: str | None = None,
          country: str | None = None, units: str | None = None,
          enable_tools: list[str] | None = None) -> dict[str, Any]:
    profile = load_profile()
    first_run = not profile
    ui.heading("AI Architecture Studio — setup")
    ui.info("This registers you with your own installation. Everything stays on this computer.")

    ui.heading("1 of 4 · Your details")
    profile["name"] = name or ui.ask("Your name", profile.get("name") or "Studio user") or "Studio user"
    profile["practice"] = practice or ui.ask("Practice or studio name", profile.get("practice") or "My studio") or "My studio"
    profile["email"] = email if email is not None else (ui.ask("Email (optional, stays local)", profile.get("email") or "") or "")
    profile["country"] = country or ui.ask("Country you usually work in", profile.get("country") or "") or ""
    profile["units"] = units or ui.ask("Units", profile.get("units") or "metric", choices=["metric", "imperial"]) or "metric"
    profile["practice_code"] = (slugify(profile["practice"]).replace("-", "")[:3] or "STU").upper()
    profile.setdefault("registered", now_iso())
    profile["studio_version"] = __version__
    profile.setdefault("enabled_tools", [])

    ui.heading("2 of 4 · Credentials")
    path, created = secrets.ensure_generated()
    if created:
        ui.ok(f"Generated {len(created)} credential(s): {', '.join(created)}")
    else:
        ui.ok("Existing credentials kept (nothing was overwritten).")
    ok, detail = secrets.permissions_ok(path)
    (ui.ok if ok else ui.warn)(f"Credentials file: {path}  [{detail}]")
    ui.info("  Open it to see your operator PIN and keys. Change anything later with: studio secrets set NAME")

    ui.heading("3 of 4 · Programs on this computer")
    hosts = detect_hosts()
    labels = [("uv", "uv (Python tools)"), ("npx", "Node.js / npx"), ("blender", "Blender"),
              ("freecad", "FreeCAD"), ("openscad", "OpenSCAD"), ("qgis", "QGIS"), ("sketchup", "SketchUp"),
              ("rhino", "Rhino"), ("docker", "Docker"), ("ffmpeg", "ffmpeg"), ("ollama", "Ollama"),
              ("claude", "Claude Code"), ("nvidia_gpu", "NVIDIA GPU")]
    for key, label in labels:
        if hosts.get(key):
            ui.ok(f"{label}: {hosts[key]}")
        else:
            ui.info(ui.dim(f"  – {label}: not found"))
    profile["hosts"] = {k: bool(v) for k, v in hosts.items() if k != "platform"}
    if enable_tools is None and hosts.get("npx"):
        ui.info("")
        ui.info("Two optional checkers run through npx, which downloads them from the npm registry on first use:")
        ui.info("  archlang  second opinion on plan areas     ifc-lite  second opinion on IFC geometry")
        if ui.interactive() and ui.confirm("Switch both on?", default=False):
            enable_tools = ["archlang", "ifc-lite"]
    if enable_tools:
        profile["enabled_tools"] = sorted(set(profile["enabled_tools"]) | set(enable_tools))
        ui.ok("Enabled: " + ", ".join(profile["enabled_tools"]))

    ui.heading("4 of 4 · Optional third-party keys")
    values = secrets.load()
    external = [s for s in secrets.SPECS if s.kind == "external"]
    ui.info("None of these is needed for the free local path. Add one only if you use that tool.")
    for spec in external:
        state = "set" if values.get(spec.name) else "empty"
        where = f"  {spec.signup_url}" if spec.signup_url else ""
        ui.info(f"  {spec.name:<24} {state:<6} {spec.used_by}{ui.dim(where)}")
    if ui.interactive() and ui.confirm("Paste any of these keys now?", default=False):
        for spec in external:
            value = ui.ask(f"{spec.name} (Enter to skip)", secret=True)
            if value:
                secrets.set_value(spec.name, value)
                ui.ok(f"{spec.name} stored.")

    save_profile(profile)
    ui.heading("Setup complete")
    ui.info(f"Profile:      {profile_path()}")
    ui.info(f"Credentials:  {credentials_path()}")
    ui.info("")
    ui.info("Next:")
    ui.info("  studio demo            build the reference room end to end (about a minute)")
    ui.info("  studio start           begin your own project: it asks for your files and brief")
    ui.info("  studio doctor          check the installation")
    return {"first_run": first_run, "profile": str(profile_path()), "credentials": str(path),
            "generated": created, "hosts": profile["hosts"], "enabled_tools": profile["enabled_tools"]}


def doctor() -> list[tuple[str, bool, str]]:
    """Health checks. Each row: (what, ok, detail)."""
    import importlib
    import sys

    from .render import find_blender
    rows: list[tuple[str, bool, str]] = []
    rows.append(("Python", sys.version_info >= (3, 10), sys.version.split()[0]))
    for module, label in (("ezdxf", "DXF export"), ("ifcopenshell", "IFC export"),
                          ("mcp", "MCP server"), ("jsonschema", "contract validation"),
                          ("cryptography", "encrypted backups")):
        try:
            mod = importlib.import_module(module)
            rows.append((f"{label} ({module})", True, getattr(mod, "__version__", "installed")))
        except ImportError:
            rows.append((f"{label} ({module})", False, "not installed — run ./install.sh"))
    blender = find_blender()
    rows.append(("Blender for renders", blender["mode"] != "none",
                 {"app": f"desktop Blender at {blender['path']}", "bpy": "headless bpy module",
                  "none": "not found — install Blender or run: uv sync --extra render"}[blender["mode"]]))
    rows.append(("Profile", profile_path().exists(), str(profile_path()) if profile_path().exists() else "run: studio setup"))
    ok, detail = secrets.permissions_ok()
    rows.append(("Credentials file", ok, detail))
    missing = [n for n in secrets.GENERATORS if not secrets.load().get(n)]
    rows.append(("Generated credentials", not missing, "all present" if not missing else "missing: " + ", ".join(missing)))
    import shutil
    rows.append(("ffmpeg for walkthrough video", bool(shutil.which("ffmpeg")), shutil.which("ffmpeg") or "optional — install ffmpeg"))
    return rows
