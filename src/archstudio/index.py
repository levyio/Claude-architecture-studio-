"""The project index: one register for every file, whichever program made it.

A design project ends up spread across Blender, FreeCAD, IFC viewers, CAD,
GIS and render folders. The index is the single place that says what each file
is, which program it belongs to, which stage and discipline it serves, what it
was derived from, and whether it has changed.

Each entry has a stable id (F-0001 ...) that never changes when the file is
renamed, revised or moved, so other records can refer to it safely.

Information states follow the ISO 19650 common data environment:
    WIP -> SHARED -> PUBLISHED -> ARCHIVED
Originals (01_survey/originals) are recorded with their hash and must never
change; `verify` reports any that did.
"""
from __future__ import annotations

import csv
import io
import shutil
from pathlib import Path
from typing import Any

from . import audit
from .common import StudioError, now_iso, read_json, sha256_file, write_json
from .locking import locked
from .project import STUDIO_DIR, load_project

INDEX_FILE = f"{STUDIO_DIR}/index.json"
STATES = ("WIP", "SHARED", "PUBLISHED", "ARCHIVED")
IGNORE_NAMES = {".DS_Store", "Thumbs.db", ".gitignore", "README.md"}
IGNORE_DIRS = {STUDIO_DIR, ".git", "__pycache__", "frames"}

# extension -> (kind, program that normally owns the file)
KINDS: dict[str, tuple[str, str]] = {
    ".json": ("data", "studio"), ".md": ("document", "studio"), ".txt": ("document", ""),
    ".pdf": ("document", ""), ".docx": ("document", "Word"), ".csv": ("schedule", "studio"),
    ".xlsx": ("schedule", "Excel"),
    ".svg": ("drawing", "studio"), ".dxf": ("drawing", "CAD (DXF)"), ".dwg": ("drawing", "AutoCAD"),
    ".arch": ("plan-source", "ArchLang"),
    ".ifc": ("bim", "IFC"), ".ifczip": ("bim", "IFC"), ".ids": ("bim-requirements", "IDS"),
    ".bcf": ("bim-issues", "BCF"), ".bcfzip": ("bim-issues", "BCF"),
    ".rvt": ("bim-native", "Revit"), ".rfa": ("bim-native", "Revit"),
    ".blend": ("model-native", "Blender"), ".fcstd": ("model-native", "FreeCAD"),
    ".skp": ("model-native", "SketchUp"), ".3dm": ("model-native", "Rhino"),
    ".gh": ("model-native", "Grasshopper"), ".scad": ("model-source", "OpenSCAD"),
    ".newera": ("model-native", "3D New Era AI"), ".sh3d": ("model-native", "Sweet Home 3D"),
    ".step": ("cad-exchange", "STEP"), ".stp": ("cad-exchange", "STEP"),
    ".glb": ("mesh", "glTF"), ".gltf": ("mesh", "glTF"), ".obj": ("mesh", "OBJ"),
    ".fbx": ("mesh", "FBX"), ".stl": ("mesh", "STL"), ".usd": ("mesh", "USD"), ".usdz": ("mesh", "USD"),
    ".ply": ("scan", "point cloud"), ".e57": ("scan", "point cloud"), ".las": ("scan", "point cloud"),
    ".laz": ("scan", "point cloud"), ".pcd": ("scan", "point cloud"),
    ".jpg": ("image", ""), ".jpeg": ("image", ""), ".png": ("image", ""), ".heic": ("image", ""),
    ".tif": ("image", ""), ".tiff": ("image", ""), ".webp": ("image", ""),
    ".mp4": ("video", ""), ".mov": ("video", ""),
    ".epw": ("weather", "EnergyPlus weather"), ".idf": ("energy-model", "EnergyPlus"),
    ".osm": ("energy-model", "OpenStudio"), ".hbjson": ("energy-model", "Honeybee"),
    ".geojson": ("gis", "GIS"), ".gpkg": ("gis", "QGIS"), ".shp": ("gis", "GIS"),
    ".qgz": ("gis", "QGIS"), ".kml": ("gis", "GIS"),
}
# top-level folder -> (discipline, default stage note)
FOLDER_DISCIPLINE = {
    "00_brief": "brief", "01_survey": "survey", "02_site": "site", "03_model": "model",
    "04_drawings": "drawings", "05_bim": "bim", "06_visuals": "visualisation",
    "07_analysis": "analysis", "08_specification": "specification", "09_reports": "reports",
    "10_issue": "issue",
}


def _path(project: Path) -> Path:
    return project / INDEX_FILE


def load(project: Path) -> dict[str, Any]:
    return read_json(_path(project), None) or {"schema_version": "1.0", "next": 1, "files": []}


def _save(project: Path, data: dict[str, Any]) -> None:
    data["updated"] = now_iso()
    write_json(_path(project), data)


def classify(rel: str) -> dict[str, str]:
    p = Path(rel)
    kind, program = KINDS.get(p.suffix.lower(), ("other", ""))
    top = p.parts[0] if p.parts else ""
    role = "original" if rel.startswith("01_survey/originals/") else (
        "issued" if top == "10_issue" else "working")
    return {"kind": kind, "program": program, "discipline": FOLDER_DISCIPLINE.get(top, "general"),
            "role": role}


def _walk(project: Path):
    for path in sorted(project.rglob("*")):
        if not path.is_file() or path.name in IGNORE_NAMES or path.name == "studio.project.json":
            continue
        rel = path.relative_to(project)
        if any(part in IGNORE_DIRS for part in rel.parts[:-1]):
            continue
        yield path, rel.as_posix()


def _next_revision(rev: str) -> str:
    prefix, digits = rev[0], rev[1:]
    return f"{prefix}{int(digits) + 1:02d}" if digits.isdigit() else "P02"


@locked
def scan(project: Path, actor: str = "document-controller") -> dict[str, list[str]]:
    """Reconcile the index with what is on disk. Safe to run at any time.

    A file that was renamed or moved keeps its id and its history: an entry
    whose path has gone is matched to a new path with the same content.
    Originals keep the checksum they were imported with, so a modified
    original stays flagged until the original content is restored.
    """
    data = load(project)
    by_path = {f["path"]: f for f in data["files"]}
    on_disk = {rel: path for path, rel in _walk(project)}
    added, changed, missing, moved, violated = [], [], [], [], []

    for rel, path in on_disk.items():
        entry = by_path.get(rel)
        if entry is None:
            continue
        entry["missing"] = False
        digest = sha256_file(path)
        if entry["role"] == "original":
            if entry["sha256"] != digest:
                if entry.get("integrity") != "ORIGINAL MODIFIED":
                    entry["integrity"] = "ORIGINAL MODIFIED"
                    entry["modified"] = now_iso()
                    changed.append(rel)
                violated.append(rel)
            elif entry.pop("integrity", None):
                entry["modified"] = now_iso()      # the original content is back
        elif entry["sha256"] != digest:
            entry["revision"] = _next_revision(entry["revision"])
            entry["sha256"] = digest
            entry["size"] = path.stat().st_size
            entry["modified"] = now_iso()
            changed.append(rel)

    gone: dict[str, list[dict[str, Any]]] = {}
    for entry in data["files"]:
        if entry["path"] not in on_disk:
            gone.setdefault(entry["sha256"], []).append(entry)

    stage = load_project(project).get("stage", "0")
    for rel, path in on_disk.items():
        if rel in by_path:
            continue
        digest = sha256_file(path)
        candidates = gone.get(digest)
        if candidates:
            entry = candidates.pop(0)               # same content, old path gone: it moved
            moved.append({"id": entry["id"], "from": entry["path"], "to": rel})
            entry["moved_from"] = entry["path"]
            entry["path"] = rel
            entry["missing"] = False
            entry["modified"] = now_iso()
            if entry["role"] != "original":
                entry["discipline"] = classify(rel)["discipline"]
            continue
        entry = {"id": f"F-{data['next']:04d}", "path": rel, "sha256": digest,
                 "size": path.stat().st_size, "state": "WIP", "revision": "P01", "stage": stage,
                 "title": "", "created_by": actor, "task": "", "derived_from": [],
                 "added": now_iso(), "modified": now_iso(), "missing": False, **classify(rel)}
        data["next"] += 1
        data["files"].append(entry)
        added.append(rel)

    for entries in gone.values():
        for entry in entries:
            if not entry.get("missing"):
                entry["missing"] = True
                missing.append(entry["path"])
    _save(project, data)
    if added or changed or missing or moved:
        audit.record(project, "index.scan", {"added": len(added), "changed": len(changed),
                                             "missing": len(missing), "moved": moved,
                                             "originals_modified": violated}, actor=actor)
    return {"added": added, "changed": changed, "missing": missing, "moved": moved,
            "originals_modified": violated}


def find(project: Path, entry_id_or_path: str) -> dict[str, Any]:
    for entry in load(project)["files"]:
        if entry["id"] == entry_id_or_path or entry["path"] == entry_id_or_path:
            return entry
    raise StudioError(f"Not in the index: {entry_id_or_path}")


@locked
def update(project: Path, entry_id: str, actor: str = "document-controller", **fields: Any) -> dict[str, Any]:
    allowed = {"title", "state", "stage", "discipline", "program", "kind", "task",
               "derived_from", "created_by", "notes", "revision"}
    bad = set(fields) - allowed
    if bad:
        raise StudioError(f"Cannot set {sorted(bad)} on an index entry.")
    if "state" in fields and fields["state"] not in STATES:
        raise StudioError(f"state must be one of {STATES}")
    data = load(project)
    for entry in data["files"]:
        if entry["id"] == entry_id or entry["path"] == entry_id:
            entry.update({k: v for k, v in fields.items() if v is not None})
            entry["modified"] = now_iso()
            _save(project, data)
            audit.record(project, "index.update", {"id": entry["id"], "fields": sorted(fields)}, actor=actor)
            return entry
    raise StudioError(f"Not in the index: {entry_id}")


@locked
def register(project: Path, rel_path: str, *, actor: str, task: str = "", title: str = "",
             derived_from: list[str] | None = None, program: str | None = None) -> dict[str, Any]:
    """Record a file a task has just written, with who made it and from what."""
    if not (project / rel_path).is_file():
        raise StudioError(f"Cannot register {rel_path}: the file does not exist in the project.")
    scan(project, actor=actor)
    return update(project, rel_path, actor=actor, task=task or None, title=title or None,
                  derived_from=derived_from, program=program, created_by=actor)


def _check_source(source: Path) -> None:
    from .paths import config_dir
    if not source.is_file():
        raise StudioError(f"File not found: {source}")
    if config_dir().resolve() in source.resolve().parents:
        raise StudioError("Files in the studio's config folder (profile, credentials) cannot be imported into a project.")


def _record_imports(project: Path, pairs: list[tuple[Path, Path]], actor: str, title: str = "") -> list[dict[str, Any]]:
    scan(project, actor=actor)
    entries = []
    for source, target in pairs:
        rel = target.relative_to(project).as_posix()
        entry = update(project, rel, actor=actor, title=title or source.name)
        audit.record(project, "index.import", {"id": entry["id"], "from": str(source), "to": rel}, actor=actor)
        entries.append(entry)
    return entries


@locked
def import_file(project: Path, source: Path, dest_folder: str = "01_survey/originals",
                *, actor: str = "user", title: str = "") -> dict[str, Any]:
    """Copy one outside file into the project. The source is left untouched."""
    source = source.expanduser()
    _check_source(source)
    target_dir = project / dest_folder
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / source.name
    n = 1
    while target.exists() and sha256_file(target) != sha256_file(source):
        target = target_dir / f"{source.stem}_{n}{source.suffix}"
        n += 1
    if not target.exists():
        shutil.copy2(source, target)
    return _record_imports(project, [(source, target)], actor, title)[0]


@locked
def import_path(project: Path, source: Path, dest_folder: str = "01_survey/originals",
                *, actor: str = "user") -> list[dict[str, Any]]:
    """Copy a file or a whole folder into the project.

    A folder is imported as one bundle that keeps its internal structure, so
    files that refer to each other by relative path (a .gltf and its buffers,
    a model and its textures) still do. If a bundle of the same name already
    exists with different content, the new one goes beside it as name_1, name_2…
    """
    source = source.expanduser()
    if not source.is_dir():
        return [import_file(project, source, dest_folder, actor=actor)]
    # Same exclusions as the index itself, so everything copied in is also indexed.
    files = [p for p in sorted(source.rglob("*")) if p.is_file() and p.name not in IGNORE_NAMES
             and p.name != "studio.project.json"
             and not any(part in IGNORE_DIRS for part in p.relative_to(source).parts[:-1])]
    if not files:
        raise StudioError(f"Nothing to import in {source} (it is empty, or holds only ignored files).")
    for f in files:
        _check_source(f)
    base = project / dest_folder
    name = source.resolve().name or "import"
    bundle, n = base / name, 1

    def clashes(folder: Path) -> bool:
        return any((folder / f.relative_to(source)).exists()
                   and sha256_file(folder / f.relative_to(source)) != sha256_file(f) for f in files)

    while clashes(bundle):
        bundle = base / f"{name}_{n}"
        n += 1
    pairs = []
    for f in files:
        target = bundle / f.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(f, target)
        pairs.append((f, target))
    return _record_imports(project, pairs, actor)


def query(project: Path, *, kind: str | None = None, discipline: str | None = None,
          program: str | None = None, state: str | None = None, text: str | None = None,
          task: str | None = None, include_missing: bool = False) -> list[dict[str, Any]]:
    rows = []
    for e in load(project)["files"]:
        if e.get("missing") and not include_missing:
            continue
        if kind and e["kind"] != kind: continue
        if discipline and e["discipline"] != discipline: continue
        if program and program.lower() not in e.get("program", "").lower(): continue
        if state and e["state"] != state: continue
        if task and e.get("task") != task: continue
        if text and text.lower() not in (e["path"] + " " + e.get("title", "")).lower(): continue
        rows.append(e)
    return rows


def verify(project: Path) -> dict[str, Any]:
    """Re-hash everything. Reports missing files, changed files and touched originals."""
    problems = []
    for e in load(project)["files"]:
        path = project / e["path"]
        if not path.exists():
            problems.append({"id": e["id"], "path": e["path"], "problem": "missing"})
        elif sha256_file(path) != e["sha256"]:
            problem = "ORIGINAL MODIFIED" if e["role"] == "original" else "changed since last scan"
            problems.append({"id": e["id"], "path": e["path"], "problem": problem})
    unindexed = [rel for _, rel in _walk(project) if rel not in {e["path"] for e in load(project)["files"]}]
    return {"ok": not problems and not unindexed, "problems": problems, "unindexed": unindexed,
            "files": len(load(project)["files"])}


def summary(project: Path) -> dict[str, Any]:
    rows = query(project)
    def count(key: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            out[r.get(key) or "-"] = out.get(r.get(key) or "-", 0) + 1
        return dict(sorted(out.items()))
    return {"files": len(rows), "by_discipline": count("discipline"), "by_kind": count("kind"),
            "by_program": count("program"), "by_state": count("state")}


def suggest_name(project: Path, *, type_code: str, number: int, level: str = "00",
                 volume: str = "ZZ", role: str = "A", ext: str = "") -> str:
    """ISO 19650-style file name: Project-Originator-Volume-Level-Type-Role-Number."""
    record = load_project(project)
    name = "-".join([record.get("code", "PRJ"), record.get("originator", "STU"), volume, level,
                     type_code.upper(), role.upper(), f"{number:04d}"])
    return name + (ext if ext.startswith(".") or not ext else "." + ext)


def export_register(project: Path, fmt: str = "md") -> str:
    rows = query(project)
    cols = ["id", "path", "kind", "program", "discipline", "stage", "state", "revision", "task", "created_by"]
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()
    lines = ["| " + " | ".join(c.replace("_", " ").title() for c in cols) + " |",
             "| " + " | ".join("---" for _ in cols) + " |"]
    for r in rows:
        lines.append("| " + " | ".join(str(r.get(c, "") or "") for c in cols) + " |")
    return "\n".join(lines) + "\n"
