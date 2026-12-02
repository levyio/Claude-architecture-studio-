"""The architecture department: staged, multi-role workflow with a live board.

The work a practice does between "we have a client" and "the package is
issued" is modelled as tasks. Each task belongs to a stage and a role, lists
what it depends on, what it needs from the user, and what it must produce.

Three kinds of task:
    auto   - the studio does it itself, deterministically (no AI needed)
    agent  - an AI agent in that role does it, working from a written handoff
    gate   - a person signs off with the operator PIN; agents cannot

Tasks whose dependencies are all complete are READY together and may run in
parallel. The board shows this as waves: everything in one wave can run at
the same time; waves run one after another.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import audit, index, intake, secrets
from .common import StudioError, now_iso, read_json, write_json
from .locking import locked
from .paths import data_dir
from .project import STUDIO_DIR, load_project, save_project

STATE_FILE = f"{STUDIO_DIR}/workflow.json"
HANDOFF_DIR = f"{STUDIO_DIR}/handoffs"
SCOPE_ORDER = {"concept": 0, "developed": 1, "technical": 2}
CLOSED = ("done", "skipped", "out_of_scope")
SYMBOL = {"done": "✓", "skipped": "–", "out_of_scope": "·", "ready": "▶", "in_progress": "◐",
          "awaiting_info": "?", "awaiting_approval": "✋", "waiting": "○", "blocked": "✗", "failed": "✗"}

STANDING_RULES = [
    "Work only inside the project folder. Never modify anything in 01_survey/originals.",
    "Register every file you produce in the index (register_output) with the task id.",
    "Units are millimetres. Use the canonical model's axes and stable element ids.",
    "Mark geometry honestly: measured, inferred, approved, designed or synthetic. Photos alone give inferred geometry.",
    "If information is missing, raise an RFI. Do not guess and do not invent data, rates or regulations.",
    "Do not claim compliance. Regulatory, structural and safety matters are listed for professional review.",
    "Ask before running arbitrary code in a host application or sending project data over the network.",
]


def spec() -> dict[str, Any]:
    return read_json(data_dir() / "department.json")


def tasks() -> list[dict[str, Any]]:
    return spec()["tasks"]


def task_by_id(task_id: str) -> dict[str, Any]:
    for t in tasks():
        if t["id"].upper() == task_id.upper():
            return t
    raise StudioError(f"No such task: {task_id}. See: studio dept status")


def inputs_needed_by_task() -> dict[str, list[str]]:
    return {t["id"]: t.get("needs", []) for t in tasks()}


def waves() -> dict[str, int]:
    """Wave number per task: 1 + the longest chain of dependencies behind it."""
    by_id = {t["id"]: t for t in tasks()}
    memo: dict[str, int] = {}

    def depth(tid: str) -> int:
        if tid not in memo:
            deps = by_id[tid]["depends_on"]
            memo[tid] = 1 + max((depth(d) for d in deps), default=0)
        return memo[tid]

    return {tid: depth(tid) for tid in by_id}


# ── State ────────────────────────────────────────────────────────────────────

@locked
def init_state(project: Path) -> dict[str, Any]:
    state = {"schema_version": "1.0", "created": now_iso(), "tasks": {}}
    for t in tasks():
        state["tasks"][t["id"]] = {"status": "waiting", "started": "", "finished": "", "by": "",
                                   "outputs": [], "summary": "", "note": ""}
    write_json(project / STATE_FILE, state)
    return state


def load_state(project: Path) -> dict[str, Any]:
    state = read_json(project / STATE_FILE)
    if state is None:
        state = init_state(project)
    for t in tasks():  # tolerate a department definition that has grown since the project started
        state["tasks"].setdefault(t["id"], {"status": "waiting", "started": "", "finished": "", "by": "",
                                            "outputs": [], "summary": "", "note": ""})
    return state


def _save(project: Path, state: dict[str, Any]) -> None:
    state["updated"] = now_iso()
    write_json(project / STATE_FILE, state)


def _scope(project: Path) -> int:
    chosen = (load_project(project).get("brief") or {}).get("outputs.stage", "concept")
    return SCOPE_ORDER.get(chosen, 0)


@locked
def refresh(project: Path) -> dict[str, Any]:
    """Recompute which tasks are waiting, ready or out of scope. Idempotent."""
    state = load_state(project)
    scope = _scope(project)
    have = intake.answers(project)
    held: dict[str, list[str]] = {}          # task id -> open RFIs that name it in `blocks`
    for rfi in intake.open_rfis(project):
        for task_id in rfi.get("blocks", []):
            held.setdefault(task_id, []).append(rfi["id"])
    for t in tasks():
        st = state["tasks"][t["id"]]
        if SCOPE_ORDER[t["scope"]] > scope:
            if st["status"] in ("waiting", "ready", "awaiting_info"):
                st["status"] = "out_of_scope"
            continue
        if st["status"] == "out_of_scope":
            st["status"] = "waiting"
        if st["status"] == "in_progress" and t["id"] in held:
            # Work that was started and then hit a question stops until the answer arrives.
            st["status"] = "awaiting_info"
            st["note"] = "Waiting on " + ", ".join(held[t["id"]])
            continue
        if st["status"] not in ("waiting", "ready", "awaiting_info"):
            continue
        deps_closed = all(state["tasks"][d]["status"] in CLOSED for d in t["depends_on"])
        if not deps_closed:
            st["status"] = "waiting"
            continue
        if st.get("returned"):
            st["status"] = "waiting"
            st["note"] = (f"Returned: {st['returned']} — rework (studio dept reopen <task>), "
                          f"then: studio dept resubmit {t['id']}")
            continue
        missing = [q for q in t.get("needs", []) if have.get(q) in (None, "", [])]
        if missing or t["id"] in held:
            st["status"] = "awaiting_info"
            st["note"] = ("Missing: " + ", ".join(missing)) if missing else "Waiting on " + ", ".join(held[t["id"]])
        else:
            st["status"] = "awaiting_approval" if t["runner"] == "gate" else "ready"
            if st["note"].startswith(("Missing:", "Waiting on", "Returned:")):
                st["note"] = ""
    _save(project, state)
    return state


@locked
def set_status(project: Path, task_id: str, status: str, *, by: str = "", summary: str = "",
               note: str = "", outputs: list[str] | None = None,
               agent_needed: bool | None = None) -> dict[str, Any]:
    state = load_state(project)
    t = task_by_id(task_id)
    st = state["tasks"][t["id"]]
    st["status"] = status
    if agent_needed is not None:
        st["agent_needed"] = agent_needed
    if by: st["by"] = by
    if summary: st["summary"] = summary
    st["note"] = note
    if outputs is not None:
        st["outputs"] = outputs
    if status == "in_progress" and not st["started"]:
        st["started"] = now_iso()
    if status in CLOSED:
        st["finished"] = now_iso()
        st["started"] = st["started"] or st["finished"]
    _save(project, state)
    audit.record(project, f"task.{status}", {"task": t["id"], "outputs": outputs or []}, actor=by or "studio")
    return st


# ── Handoffs (the contract an agent works from) ──────────────────────────────

@locked
def handoff(project: Path, task_id: str) -> dict[str, Any]:
    t = task_by_id(task_id)
    state = load_state(project)
    record = load_project(project)
    role = next(r for r in spec()["roles"] if r["id"] == t["role"])
    inputs = []
    for dep in t["depends_on"]:
        dep_state = state["tasks"][dep]
        files = []
        for rel in dep_state.get("outputs", []):
            try:
                e = index.find(project, rel)
                files.append({"id": e["id"], "path": e["path"], "kind": e["kind"], "revision": e["revision"]})
            except StudioError:
                files.append({"id": "", "path": rel, "kind": "", "revision": ""})
        inputs.append({"from_task": dep, "title": task_by_id(dep)["title"], "status": dep_state["status"],
                       "summary": dep_state.get("summary", ""), "files": files})
    doc = {
        "contract": "archstudio.handoff/1.0",
        "task": t["id"], "title": t["title"], "stage": t["stage"],
        "role": {"id": role["id"], "name": role["name"], "purpose": role["purpose"]},
        "project": {"id": record["project_id"], "name": record["name"], "folder": str(project),
                    "units": record["units"], "coordinate_system": record["coordinate_system"],
                    "scale_calibration": record["scale_calibration"]},
        "what_to_do": t["brief"],
        "brief": record.get("brief", {}),
        "inputs": inputs,
        "required_outputs": t["outputs"],
        "acceptance": t["acceptance"],
        "suggested_tools": t["tools"],
        "rules": STANDING_RULES,
        "open_rfis": [{"id": r["id"], "question": r["question"]} for r in intake.open_rfis(project)],
        "when_done": f"Call task_complete (or: studio dept complete {t['id']} --agent {role['id']} --outputs a,b) "
                     "with a short summary and the files you produced.",
        "issued": now_iso(),
    }
    write_json(project / HANDOFF_DIR / f"{t['id']}.json", doc)
    return doc


@locked
def claim(project: Path, task_id: str, agent: str) -> dict[str, Any]:
    refresh(project)
    t = task_by_id(task_id)
    status = load_state(project)["tasks"][t["id"]]["status"]
    if t["runner"] == "gate":
        raise StudioError(f"{t['id']} is a sign-off. A person approves it with: studio approve {t['id']}")
    if status not in ("ready", "in_progress"):
        raise StudioError(f"{t['id']} is '{status}', not ready to start.")
    set_status(project, t["id"], "in_progress", by=agent)
    return handoff(project, t["id"])


@locked
def complete(project: Path, task_id: str, *, actor: str, summary: str,
             outputs: list[str] | None = None, skipped: bool = False) -> dict[str, Any]:
    t = task_by_id(task_id)
    if t["runner"] == "gate":
        raise StudioError(f"{t['id']} is a sign-off and can only be closed with: studio approve {t['id']}")
    status = refresh(project)["tasks"][t["id"]]["status"]
    if status in ("waiting", "out_of_scope", "awaiting_approval"):
        raise StudioError(f"{t['id']} is '{status}'; its dependencies are not complete.")
    if status == "awaiting_info" and not skipped:
        note = load_state(project)["tasks"][t["id"]]["note"]
        raise StudioError(f"{t['id']} cannot be completed while information is outstanding. {note}")
    produced = list(outputs or [])
    if not skipped:
        absent = [o for o in (produced or t["outputs"]) if not (project / o).is_file()]
        if absent:
            raise StudioError("Cannot complete: expected output(s) not found in the project: "
                              + ", ".join(absent))
        produced = produced or t["outputs"]
        for rel in produced:
            index.register(project, rel, actor=actor, task=t["id"])
    st = set_status(project, t["id"], "skipped" if skipped else "done", by=actor, summary=summary,
                    outputs=produced)
    refresh(project)
    return st


@locked
def approve(project: Path, task_id: str, pin: str, *, approved: bool = True, comment: str = "",
            actor: str = "user") -> dict[str, Any]:
    t = task_by_id(task_id)
    if t["runner"] != "gate":
        raise StudioError(f"{t['id']} is not a sign-off task.")
    refresh(project)
    status = load_state(project)["tasks"][t["id"]]["status"]
    if status != "awaiting_approval":
        raise StudioError(f"{t['id']} is '{status}'; nothing is waiting for approval yet.")
    if not secrets.verify_pin(pin):
        audit.record(project, "gate.pin_rejected", {"task": t["id"]}, actor=actor)
        raise StudioError("Wrong operator PIN. It is in your credentials file: studio secrets show STUDIO_OPERATOR_PIN")
    if approved:
        st = set_status(project, t["id"], "done", by=actor, summary=comment or "Approved")
        record = load_project(project)
        record["stage"] = str(min(int(t["stage"]) + 1, 4))
        save_project(project, record)
        if t["id"] == "S4-G":   # the issue sign-off publishes the package
            index.scan(project, actor=actor)
            for e in index.query(project):                    # query() leaves out files that are gone
                if e["path"].startswith("10_issue/"):
                    index.update(project, e["id"], actor=actor, state="PUBLISHED")
    else:
        # Sent back. Nothing is rerun automatically: regenerating the same files would put the
        # same package straight back in front of the person who rejected it. The gate stays
        # shut until the rework is done (reopen the tasks concerned) and it is resubmitted.
        if not comment.strip():
            raise StudioError("Say what needs to change when returning a stage.")
        st = set_status(project, t["id"], "waiting", by=actor, note=f"Returned: {comment}")
        state = load_state(project)
        state["tasks"][t["id"]]["returned"] = comment
        _save(project, state)
    audit.record(project, "gate.approved" if approved else "gate.returned",
                 {"task": t["id"], "comment": comment}, actor=actor)
    refresh(project)
    return st


@locked
def reopen(project: Path, task_id: str, *, reason: str, actor: str = "user") -> list[str]:
    """Send a finished task back for rework. Everything built on it reopens too."""
    t = task_by_id(task_id)
    if t["runner"] == "gate":
        raise StudioError(f"{t['id']} is a sign-off. Reopen the task that needs rework instead.")
    state = load_state(project)
    if state["tasks"][t["id"]]["status"] not in ("done", "skipped", "blocked", "failed"):
        raise StudioError(f"{t['id']} is '{state['tasks'][t['id']]['status']}'; there is nothing to reopen.")
    downstream: list[str] = []
    frontier = [t["id"]]
    while frontier:
        current = frontier.pop()
        for other in tasks():
            if current in other["depends_on"] and other["id"] not in downstream:
                downstream.append(other["id"])
                frontier.append(other["id"])
    set_status(project, t["id"], "ready", by=actor, note=f"Reopened: {reason}")
    reset = []
    for other_id in downstream:
        if state["tasks"][other_id]["status"] in ("done", "skipped", "in_progress", "blocked", "failed",
                                                   "awaiting_approval"):
            set_status(project, other_id, "waiting", note=f"Waiting on rework of {t['id']}")
            reset.append(other_id)
    audit.record(project, "task.reopened", {"task": t["id"], "reason": reason, "also_reset": reset}, actor=actor)
    refresh(project)
    return reset


@locked
def resubmit(project: Path, gate_id: str, *, summary: str, actor: str = "user") -> dict[str, Any]:
    """Put a returned stage back in front of the person signing off, saying what changed."""
    t = task_by_id(gate_id)
    state = load_state(project)
    st = state["tasks"][t["id"]]
    if t["runner"] != "gate" or not st.get("returned"):
        raise StudioError(f"{t['id']} has not been returned, so there is nothing to resubmit.")
    if not summary.strip():
        raise StudioError("Say what was changed in response to the comments.")
    returned = st.pop("returned")
    st["note"] = f"Resubmitted after '{returned}': {summary}"
    _save(project, state)
    audit.record(project, "gate.resubmitted", {"task": t["id"], "returned": returned, "summary": summary}, actor=actor)
    return refresh(project)["tasks"][t["id"]]


# ── Board ────────────────────────────────────────────────────────────────────

def board(project: Path) -> dict[str, Any]:
    state = refresh(project)
    sp = spec()
    wave_of = waves()
    rows = []
    for t in sp["tasks"]:
        st = state["tasks"][t["id"]]
        kind = "agent" if st.get("agent_needed") else t["runner"].split(":")[0]
        rows.append({"id": t["id"], "title": t["title"], "stage": t["stage"], "role": t["role"],
                     "runner": kind, "wave": wave_of[t["id"]],
                     "status": st["status"], "depends_on": t["depends_on"], "by": st["by"],
                     "summary": st["summary"], "note": st["note"], "outputs": st["outputs"]})
    in_scope = [r for r in rows if r["status"] != "out_of_scope"]
    closed = [r for r in in_scope if r["status"] in ("done", "skipped")]
    ready = [r for r in rows if r["status"] == "ready"]
    running = [r for r in rows if r["status"] == "in_progress"]
    return {
        "project": load_project(project)["name"],
        "stage": load_project(project)["stage"],
        "progress": {"closed": len(closed), "total": len(in_scope),
                     "percent": round(100 * len(closed) / len(in_scope)) if in_scope else 0},
        "stages": sp["stages"],
        "tasks": rows,
        "ready_now": [r["id"] for r in ready],
        "parallel_now": len(ready) + len(running) > 1,
        "running": [r["id"] for r in running],
        "awaiting_info": [r["id"] for r in rows if r["status"] == "awaiting_info"],
        "awaiting_approval": [r["id"] for r in rows if r["status"] == "awaiting_approval"],
        "open_rfis": intake.open_rfis(project),
    }


def next_actions(project: Path) -> dict[str, Any]:
    """What can happen right now, grouped by who has to do it."""
    b = board(project)
    by_id = {r["id"]: r for r in b["tasks"]}
    ready = [by_id[i] for i in b["ready_now"]]
    return {
        "auto": [r["id"] for r in ready if r["runner"] == "auto"],
        "agent": [{"task": r["id"], "title": r["title"], "role": r["role"]} for r in ready if r["runner"] == "agent"],
        "in_progress": b["running"],
        "run_in_parallel": len(ready) > 1,
        "needs_user": {
            "answers": [{"rfi": r["id"], "question": r["question"], "blocks": r["blocks"]} for r in b["open_rfis"]],
            "approvals": b["awaiting_approval"],
        },
        "progress": b["progress"],
    }


def render_board(project: Path, *, color: bool = True) -> str:
    from . import ui
    b = board(project)
    paint = {"done": ui.green, "skipped": ui.dim, "out_of_scope": ui.dim, "ready": ui.cyan,
             "in_progress": ui.yellow, "awaiting_info": ui.yellow, "awaiting_approval": ui.yellow,
             "waiting": ui.dim, "blocked": ui.red, "failed": ui.red}
    p = b["progress"]
    bar_len = 30
    filled = round(bar_len * p["percent"] / 100)
    lines = [f"{ui.bold(b['project'])} — department board",
             f"Progress {'█' * filled}{'░' * (bar_len - filled)} {p['percent']}%  ({p['closed']}/{p['total']} tasks in scope)",
             ""]
    for stage in b["stages"]:
        rows = [r for r in b["tasks"] if r["stage"] == stage["id"]]
        if all(r["status"] == "out_of_scope" for r in rows):
            lines.append(ui.dim(f"Stage {stage['id']} · {stage['name']} — outside the scope chosen at intake"))
            continue
        lines.append(ui.bold(f"Stage {stage['id']} · {stage['name']}"))
        current_wave = None
        for r in sorted(rows, key=lambda r: (r["wave"], r["id"])):
            if r["wave"] != current_wave:
                current_wave = r["wave"]
                peers = [x for x in rows if x["wave"] == current_wave]
                mode = f"parallel ×{len(peers)}" if len(peers) > 1 else "sequential"
                lines.append(ui.dim(f"  wave {current_wave} · {mode}"))
            fn = paint.get(r["status"], str) if color else str
            label = r["status"].replace("_", " ")
            who = {"auto": "auto", "agent": "agent", "gate": "sign-off"}[r["runner"]]
            line = f"    {fn(SYMBOL.get(r['status'], ' '))} {r['id']:<6} {r['title']:<38} {r['role']:<22} {who:<8} {fn(label)}"
            lines.append(line)
            detail = r["note"] or (r["summary"] if r["status"] in ("done", "skipped") else "")
            if detail:
                lines.append(ui.dim(f"             {detail[:110]}"))
        lines.append("")
    by_id = {r["id"]: r for r in b["tasks"]}
    auto_ready = [i for i in b["ready_now"] if by_id[i]["runner"] == "auto"]
    agent_ready = [i for i in b["ready_now"] if by_id[i]["runner"] == "agent"]
    if auto_ready:
        lines.append(f"Ready to run automatically: {', '.join(auto_ready)}   →  studio dept run")
    if agent_ready:
        how = " (these can run in parallel)" if len(agent_ready) > 1 else ""
        lines.append(f"Ready for an agent{how}: {', '.join(agent_ready)}   →  in Claude Code: /studio-run")
    if b["open_rfis"]:
        lines.append("Needs your answer:")
        for r in b["open_rfis"]:
            lines.append(f"  {r['id']}  {r['question']}" + (f"  (blocks {', '.join(r['blocks'])})" if r["blocks"] else ""))
        lines.append("  Answer with: studio intake   or   studio rfi answer RFI-001 \"...\"")
    stuck = [r["id"] for r in b["tasks"] if r["status"] in ("blocked", "failed")]
    if stuck:
        lines.append(f"Blocked: {', '.join(stuck)}   →  fix what the note says, then: studio dept run (it retries them)")
    if b["awaiting_approval"]:
        lines.append(f"Needs your sign-off: {', '.join(b['awaiting_approval'])}   →  studio approve {b['awaiting_approval'][0]}")
    return "\n".join(lines)


def board_markdown(project: Path) -> str:
    b = board(project)
    lines = [f"# Department board — {b['project']}", "",
             f"Progress: **{b['progress']['percent']}%** ({b['progress']['closed']}/{b['progress']['total']} tasks in scope)", ""]
    for stage in b["stages"]:
        rows = [r for r in b["tasks"] if r["stage"] == stage["id"]]
        lines += [f"## Stage {stage['id']} · {stage['name']}", "",
                  "| Wave | Task | Title | Role | Kind | Status | Notes |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for r in sorted(rows, key=lambda r: (r["wave"], r["id"])):
            lines.append(f"| {r['wave']} | {r['id']} | {r['title']} | {r['role']} | {r['runner']} | "
                         f"{r['status'].replace('_', ' ')} | {(r['note'] or r['summary'])[:90]} |")
        lines.append("")
    return "\n".join(lines)


# ── Running ──────────────────────────────────────────────────────────────────

def run_auto(project: Path, task_id: str) -> dict[str, Any]:
    from . import deliverables
    t = task_by_id(task_id)
    if not t["runner"].startswith("auto:"):
        raise StudioError(f"{t['id']} is not an automatic task.")
    runner = getattr(deliverables, "run_" + t["runner"].split(":", 1)[1])
    set_status(project, t["id"], "in_progress", by=t["role"])
    try:
        result = runner(project, t)
    except StudioError as exc:
        set_status(project, t["id"], "blocked", by=t["role"], note=str(exc))
        return {"task": t["id"], "status": "blocked", "note": str(exc)}
    except Exception as exc:  # A runner bug must not corrupt the board.
        set_status(project, t["id"], "failed", by=t["role"], note=f"{type(exc).__name__}: {exc}")
        return {"task": t["id"], "status": "failed", "note": f"{type(exc).__name__}: {exc}"}
    status = result.get("status", "done")
    outputs = result.get("outputs", [])
    for rel in outputs:
        index.register(project, rel, actor=t["role"], task=t["id"],
                       derived_from=result.get("derived_from"))
    if status == "needs_agent":
        # The automatic check is done; what is left is agent work from a handoff.
        set_status(project, t["id"], "ready", summary=result.get("summary", ""),
                   note=result.get("note", "Needs an agent"), outputs=outputs, agent_needed=True)
        handoff(project, t["id"])
    else:
        set_status(project, t["id"], status, by=t["role"], summary=result.get("summary", ""),
                   note=result.get("note", ""), outputs=outputs, agent_needed=False)
    return {"task": t["id"], "status": status, "summary": result.get("summary", ""),
            "note": result.get("note", ""), "outputs": outputs}


def run(project: Path, *, max_waves: int = 50, on_event=None) -> list[dict[str, Any]]:
    """Run every automatic task that is ready, wave after wave, until none is."""
    results: list[dict[str, Any]] = []
    attempted: set[str] = set()
    # A task that was blocked (say, Blender was not installed yet) or that failed gets
    # another go on every run: whatever stopped it may have been fixed since.
    state = load_state(project)
    for t in tasks():
        st = state["tasks"][t["id"]]
        if st["status"] in ("blocked", "failed") and t["runner"].startswith("auto:"):
            set_status(project, t["id"], "waiting", note=f"Retrying after: {st['note']}"[:300])
    for wave_no in range(1, max_waves + 1):
        intake.sync_rfis(project)
        state = refresh(project)
        # Tasks handed to an agent are re-checked once per run: if the agent has
        # produced the work, the automatic check now passes and the task closes.
        batch = [t for t in tasks()
                 if state["tasks"][t["id"]]["status"] == "ready" and t["runner"].startswith("auto:")
                 and t["id"] not in attempted]
        if not batch:
            break
        if on_event:
            on_event("wave", {"number": wave_no, "tasks": [t["id"] for t in batch]})
        for t in batch:
            attempted.add(t["id"])
            if on_event:
                on_event("start", {"task": t["id"], "title": t["title"], "role": t["role"]})
            result = run_auto(project, t["id"])
            results.append(result)
            if on_event:
                on_event("end", result)
    refresh(project)
    return results
