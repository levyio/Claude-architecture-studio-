"""Check studio data against its published JSON Schemas (data/schemas/)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import read_json
from .paths import data_dir

SCHEMAS = ("project", "building-model", "index", "handoff", "rfi", "workflow", "integration")


def schema(name: str) -> dict[str, Any]:
    return read_json(data_dir() / "schemas" / f"{name}.schema.json")


def problems(name: str, data: Any) -> list[str]:
    """Human-readable schema violations; an empty list means the data conforms."""
    from jsonschema import Draft202012Validator
    validator = Draft202012Validator(schema(name))
    out = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(root)"
        out.append(f"{where}: {err.message}")
    return out


def check_project(project: Path) -> dict[str, list[str]]:
    """Validate every contract-bearing file in a project. Missing files are skipped."""
    from .geometry.model import MODEL_FILE
    targets = {
        "project": project / "studio.project.json",
        "building-model": project / MODEL_FILE,
        "index": project / "_studio/index.json",
        "rfi": project / "_studio/rfi.json",
        "workflow": project / "_studio/workflow.json",
    }
    report: dict[str, list[str]] = {}
    for name, path in targets.items():
        if path.is_file():
            report[path.relative_to(project).as_posix()] = problems(name, read_json(path))
    for path in sorted((project / "_studio/handoffs").glob("*.json")):
        report[path.relative_to(project).as_posix()] = problems("handoff", read_json(path))
    return report


def check_registry() -> dict[str, list[str]]:
    from .registry import integrations
    return {e["id"]: problems("integration", e) for e in integrations()}
