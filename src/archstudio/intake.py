"""Guided intake and the RFI register.

Intake is the orderly way the studio asks for what it needs: project basics,
the brief, files to point at, site and climate, and the outputs wanted. Every
answer is stored in the project record; every file the user points to is
copied into the project and indexed.

Anything still missing becomes a Request For Information (RFI). An RFI names
the question, who raised it and which tasks it blocks, so nothing is silently
assumed. Agents raise RFIs instead of guessing; a person answers them (or
explicitly accepts an assumption).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import audit, index, ui
from .common import StudioError, now_iso, read_json, write_json
from .locking import locked
from .paths import data_dir
from .project import STUDIO_DIR, load_project, save_project

RFI_FILE = f"{STUDIO_DIR}/rfi.json"


def questions() -> list[dict[str, Any]]:
    spec = read_json(data_dir() / "intake.json")
    out = []
    for group in spec["groups"]:
        for q in group["questions"]:
            out.append({**q, "group": group["id"], "group_title": group["title"]})
    return out


def answers(project: Path) -> dict[str, Any]:
    return load_project(project).get("brief", {})


def _coerce(q: dict[str, Any], raw: Any) -> Any:
    if raw is None:
        return None
    if q["type"] == "number":
        try:
            return float(str(raw).replace(",", "."))
        except ValueError as exc:
            raise StudioError(f"{q['id']} needs a number (got {raw!r})") from exc
    if q["type"] == "bool":
        return str(raw).strip().lower() in ("y", "yes", "true", "1", "oui")
    if q["type"] == "choice":
        if raw not in q["choices"]:
            raise StudioError(f"{q['id']} must be one of: {', '.join(q['choices'])}")
        return raw
    if q["type"] == "paths":
        return [s.strip() for s in str(raw).split(",") if s.strip()] if isinstance(raw, str) else list(raw)
    return str(raw).strip()


@locked
def set_answer(project: Path, question_id: str, raw: Any, actor: str = "user") -> Any:
    by_id = {q["id"]: q for q in questions()}
    q = by_id.get(question_id)
    if q is None:
        raise StudioError(f"Unknown intake question: {question_id}. See: studio intake --list")
    value = _coerce(q, raw)
    record = load_project(project)
    brief = record.setdefault("brief", {})
    if q["type"] == "paths":
        imported = []
        for item in value:
            for entry in index.import_path(project, Path(item), q.get("dest", "01_survey/originals"), actor=actor):
                imported.append(entry["id"])
        record = load_project(project)
        brief = record.setdefault("brief", {})
        value = sorted(set(brief.get(question_id, []) + imported))
    brief[question_id] = value
    # Mirror the few answers the canonical record uses directly.
    if question_id == "project.client": record["client"] = value
    if question_id == "project.address": record["address"] = value
    if question_id == "project.country": record["jurisdiction"]["country"] = value
    if question_id == "site.true_north": record["coordinate_system"]["true_north_deg"] = value
    if question_id in ("site.latitude", "site.longitude"):
        origin = record["coordinate_system"].get("site_origin") or {}
        origin["lat" if question_id.endswith("latitude") else "lon"] = value
        record["coordinate_system"]["site_origin"] = origin
    if question_id == "survey.reference_dimension" and value:
        record["scale_calibration"].update({"method": "tape-measurement", "reference": value,
                                            "confidence": 0.9, "note": "User-supplied site measurement."})
    save_project(project, record)
    audit.record(project, "intake.answer", {"question": question_id}, actor=actor)
    # An answer closes any RFI that was open on the same question.
    for rfi in load_rfis(project)["items"]:
        if rfi["status"] == "open" and rfi.get("question_id") == question_id:
            answer_rfi(project, rfi["id"], str(raw), actor=actor, _from_intake=True)
    return value


def status(project: Path) -> dict[str, Any]:
    have = answers(project)
    rows, missing_required, missing_optional = [], [], []
    for q in questions():
        answered = q["id"] in have and have[q["id"]] not in (None, "", [])
        rows.append({"id": q["id"], "group": q["group_title"], "prompt": q["prompt"],
                     "required": q.get("required", False), "answered": answered,
                     "value": have.get(q["id"])})
        if not answered:
            (missing_required if q.get("required") else missing_optional).append(q["id"])
    total = len(rows)
    done = sum(1 for r in rows if r["answered"])
    return {"answered": done, "total": total, "missing_required": missing_required,
            "missing_optional": missing_optional, "questions": rows,
            "complete": not missing_required}


def run_interactive(project: Path, only_missing: bool = True) -> dict[str, Any]:
    """Walk the user through the questions, group by group."""
    have = answers(project)
    current_group = None
    for q in questions():
        if only_missing and have.get(q["id"]) not in (None, "", []):
            continue
        if q["group_title"] != current_group:
            current_group = q["group_title"]
            ui.heading(current_group)
        label = q["prompt"] + ("" if q.get("required") else ui.dim(" (optional, Enter to skip)"))
        default = q.get("default")
        choices = q.get("choices") if q["type"] == "choice" else (["y", "n"] if q["type"] == "bool" else None)
        while True:
            raw = ui.ask(label, default, choices=choices, help_text=q.get("help"))
            if raw in (None, ""):
                break
            try:
                set_answer(project, q["id"], raw)
                if q["type"] == "paths":
                    ui.ok("Copied into the project and indexed.")
                break
            except StudioError as exc:
                ui.warn(str(exc))
                if not ui.interactive():
                    break
    report = status(project)
    sync_rfis(project)
    return report


# ── RFI register ─────────────────────────────────────────────────────────────

def load_rfis(project: Path) -> dict[str, Any]:
    return read_json(project / RFI_FILE, None) or {"schema_version": "1.0", "next": 1, "items": []}


def _save_rfis(project: Path, data: dict[str, Any]) -> None:
    write_json(project / RFI_FILE, data)


@locked
def raise_rfi(project: Path, question: str, *, raised_by: str, blocks: list[str] | None = None,
              question_id: str = "", suggestion: str = "") -> dict[str, Any]:
    data = load_rfis(project)
    for item in data["items"]:
        if item["status"] == "open" and (
                (question_id and item.get("question_id") == question_id) or item["question"] == question):
            merged = sorted(set(item.get("blocks", [])) | set(blocks or []))
            if merged != item.get("blocks", []):
                item["blocks"] = merged
                _save_rfis(project, data)
            return item
    item = {"id": f"RFI-{data['next']:03d}", "question": question, "question_id": question_id,
            "raised_by": raised_by, "blocks": sorted(blocks or []), "suggestion": suggestion,
            "status": "open", "raised": now_iso(), "answer": "", "answered_by": "", "answered": ""}
    data["next"] += 1
    data["items"].append(item)
    _save_rfis(project, data)
    audit.record(project, "rfi.raised", {"id": item["id"], "blocks": item["blocks"]}, actor=raised_by)
    return item


@locked
def answer_rfi(project: Path, rfi_id: str, answer: str, *, actor: str = "user",
               assumption: bool = False, _from_intake: bool = False) -> dict[str, Any]:
    data = load_rfis(project)
    for item in data["items"]:
        if item["id"].upper() == rfi_id.upper():
            if not answer.strip():
                raise StudioError("An RFI answer cannot be empty.")
            item.update({"status": "assumed" if assumption else "answered", "answer": answer.strip(),
                         "answered_by": actor, "answered": now_iso()})
            _save_rfis(project, data)
            audit.record(project, "rfi.answered", {"id": item["id"], "assumption": assumption}, actor=actor)
            if item.get("question_id") and not _from_intake and not assumption:
                try:
                    set_answer(project, item["question_id"], answer, actor=actor)
                except StudioError:
                    pass  # Free-text answers that do not fit the question type stay on the RFI.
            return item
    raise StudioError(f"No such RFI: {rfi_id}")


def open_rfis(project: Path) -> list[dict[str, Any]]:
    return [i for i in load_rfis(project)["items"] if i["status"] == "open"]


@locked
def sync_rfis(project: Path) -> list[dict[str, Any]]:
    """Open an RFI for every required intake answer that is still missing."""
    from . import department
    report = status(project)
    by_id = {q["id"]: q for q in questions()}
    needs = department.inputs_needed_by_task()
    raised = []
    for qid in report["missing_required"]:
        blocks = [task for task, ids in needs.items() if qid in ids]
        raised.append(raise_rfi(project, by_id[qid]["prompt"], raised_by="brief-manager",
                                blocks=blocks, question_id=qid))
    return raised


def register_markdown(project: Path) -> str:
    items = load_rfis(project)["items"]
    lines = ["# RFI register", "",
             "| RFI | Status | Question | Raised by | Blocks | Answer |", "| --- | --- | --- | --- | --- | --- |"]
    for i in items:
        lines.append(f"| {i['id']} | {i['status']} | {i['question']} | {i['raised_by']} | "
                     f"{', '.join(i['blocks']) or '-'} | {i['answer'] or '-'} |")
    if not items:
        lines.append("| - | - | No requests for information yet | - | - | - |")
    return "\n".join(lines) + "\n"
