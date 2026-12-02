"""Where things live: the install (repo), the per-user config, and projects."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .common import StudioError, read_json, write_json

PROJECT_FILE = "studio.project.json"


def repo_root() -> Path:
    """The studio checkout (the folder that holds .mcp.json and pyproject.toml)."""
    env = os.environ.get("ARCHSTUDIO_REPO")
    if env:
        return Path(env).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists() and (parent / "src" / "archstudio").exists():
            return parent
    return Path.cwd()


def data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


def config_dir() -> Path:
    """Per-user config, kept OUTSIDE any repo or project so it is never committed."""
    env = os.environ.get("ARCHSTUDIO_HOME")
    if env:
        return Path(env).expanduser()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "archstudio"


def ensure_config_dir() -> Path:
    d = config_dir()
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def profile_path() -> Path:
    return config_dir() / "profile.json"


def credentials_path() -> Path:
    return config_dir() / "credentials.env"


def state_path() -> Path:
    return config_dir() / "state.json"


def default_projects_dir() -> Path:
    env = os.environ.get("ARCHSTUDIO_PROJECTS")
    return Path(env).expanduser() if env else repo_root() / "projects"


def set_active_project(path: Path) -> None:
    ensure_config_dir()
    state = read_json(state_path(), {}) or {}
    state["active_project"] = str(path.resolve())
    write_json(state_path(), state, private=True)


def find_project(explicit: str | None = None) -> Path:
    """Resolve the project folder: flag > env > cwd (walking up) > last active."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    if os.environ.get("STUDIO_PROJECT"):
        candidates.append(Path(os.environ["STUDIO_PROJECT"]).expanduser())
    for cand in candidates:
        if (cand / PROJECT_FILE).exists():
            return cand.resolve()
        raise StudioError(f"No {PROJECT_FILE} in {cand}. Run: studio project new")
    cwd = Path.cwd().resolve()
    for parent in [cwd, *cwd.parents]:
        if (parent / PROJECT_FILE).exists():
            return parent
    state = read_json(state_path(), {}) or {}
    active = state.get("active_project")
    if active and (Path(active) / PROJECT_FILE).exists():
        return Path(active)
    raise StudioError("No project found. Create one with: studio project new")
