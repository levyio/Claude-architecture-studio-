"""Append-only, hash-chained audit log for a project.

Each line is one JSON event. Every event stores the SHA-256 of the previous
line, and (when the install has an audit key) an HMAC signature. Editing or
deleting a past line breaks the chain, and `verify` reports where.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import secrets
from .common import now_iso
from .locking import locked

LOG = "_studio/audit.jsonl"


def _last_hash(path: Path) -> str:
    if not path.exists():
        return "0" * 64
    last = ""
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                last = line.rstrip("\n")
    return hashlib.sha256(last.encode()).hexdigest() if last else "0" * 64


@locked
def record(project: Path, event: str, data: dict[str, Any] | None = None,
           actor: str = "studio") -> dict[str, Any]:
    path = project / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": now_iso(), "event": event, "actor": actor, "data": data or {},
             "prev": _last_hash(path)}
    body = json.dumps(entry, sort_keys=True, ensure_ascii=False)
    entry["sig"] = secrets.sign(body)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
    return entry


def read(project: Path, limit: int | None = None) -> list[dict[str, Any]]:
    path = project / LOG
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows[-limit:] if limit else rows


def verify(project: Path) -> dict[str, Any]:
    path = project / LOG
    if not path.exists():
        return {"ok": True, "events": 0, "signed": 0, "problems": []}
    problems: list[str] = []
    prev = "0" * 64
    signed = 0
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    for number, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {number}: not valid JSON")
            prev = hashlib.sha256(line.encode()).hexdigest()
            continue
        if entry.get("prev") != prev:
            problems.append(f"line {number}: chain broken (an earlier line was changed or removed)")
        sig = entry.pop("sig", "")
        expected = secrets.sign(json.dumps(entry, sort_keys=True, ensure_ascii=False))
        if sig:
            if expected and expected != sig:
                problems.append(f"line {number}: signature does not match this install's audit key")
            signed += 1
        elif expected:
            # This install signs everything it writes, so an unsigned line was either written
            # before setup or had its signature removed. Neither can be vouched for.
            problems.append(f"line {number}: not signed (signature removed, or written before setup)")
        prev = hashlib.sha256(line.encode()).hexdigest()
    return {"ok": not problems, "events": len(lines), "signed": signed, "problems": problems}
