"""The integration registry: every external tool, what it is, and how far it was verified.

`data/integrations.json` is the single source for the integration matrix in
the docs, for `studio tools`, and for generating MCP client configuration.
An entry only carries an `mcp` launch block when upstream documents that
command. `state` says plainly what was run here:

    working  - executed in this repository's tests or pipeline
    untested - launch command and package confirmed upstream, not run here
    blocked  - cannot be part of the free local path (reason in `evidence`)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .common import StudioError, read_json, write_json
from .paths import data_dir, repo_root

HOSTS = {
    "uv": ["uv"], "node": ["node"], "npx": ["npx"], "git": ["git"], "docker": ["docker"],
    "ffmpeg": ["ffmpeg"], "blender": ["blender"], "freecad": ["freecad", "FreeCAD", "FreeCADCmd"],
    "openscad": ["openscad"], "qgis": ["qgis"], "ollama": ["ollama"], "claude": ["claude"],
}
APP_PATHS = {
    "blender": ["/Applications/Blender.app"], "freecad": ["/Applications/FreeCAD.app"],
    "qgis": ["/Applications/QGIS.app", "/Applications/QGIS-LTR.app"],
    "sketchup": ["/Applications/SketchUp 2026", "/Applications/SketchUp 2025"],
    "rhino": ["/Applications/Rhino 8.app"], "openscad": ["/Applications/OpenSCAD.app"],
}


def registry() -> dict[str, Any]:
    return read_json(data_dir() / "integrations.json")


def integrations() -> list[dict[str, Any]]:
    return registry()["integrations"]


def integration(tool_id: str) -> dict[str, Any]:
    for entry in integrations():
        if entry["id"] == tool_id:
            return entry
    raise StudioError(f"Unknown integration: {tool_id}. See: studio tools list")


def detect_hosts() -> dict[str, str]:
    """Which host programs are on this machine. Values are a path or ''."""
    found: dict[str, str] = {}
    for name, binaries in HOSTS.items():
        found[name] = next((p for p in (shutil.which(b) for b in binaries) if p), "")
    for name, paths in APP_PATHS.items():
        if not found.get(name):
            found[name] = next((p for p in paths if Path(p).exists()), "")
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10)
        found["nvidia_gpu"] = gpu.stdout.strip().splitlines()[0] if gpu.returncode == 0 and gpu.stdout.strip() else ""
    except (FileNotFoundError, subprocess.TimeoutExpired, IndexError):
        found["nvidia_gpu"] = ""
    found["platform"] = sys.platform
    return found


PROFILES = {
    # What Claude Code starts when you open the folder. Kept small on purpose:
    # every server here adds its tools to the agent's context.
    "minimal": ["studio", "archlang", "blender-mcp", "freecad-mcp"],
    # Everything on the free path: no paid host program, no account.
    "free": ["studio", "archlang", "blender-mcp", "freecad-mcp", "pascal-editor", "ifc-lite",
             "mesh2cad", "build123d-mcp", "newera", "ddc-editor"],
    # Everything with a known launch command, including connectors to paid hosts.
    "full": ["studio", "archlang", "blender-mcp", "freecad-mcp", "pascal-editor", "ifc-lite",
             "mesh2cad", "build123d-mcp", "newera", "ddc-editor", "sketchup-mcp2", "rhinomcp"],
}
SERVER_NAMES = {"blender-mcp": "blender", "freecad-mcp": "freecad", "pascal-editor": "pascal",
                "sketchup-mcp2": "sketchup", "rhinomcp": "rhino", "build123d-mcp": "build123d"}


def server_name(tool_id: str) -> str:
    return SERVER_NAMES.get(tool_id, tool_id)


def mcp_entry(tool_id: str) -> dict[str, Any]:
    """The MCP client block for one integration.

    Plain entries are exactly the command upstream documents. An integration
    that needs a credential is started through `studio tools launch`, which
    hands it that one value from the credentials file, so the config itself
    never contains a secret.
    """
    entry = integration(tool_id)
    block = entry.get("mcp")
    if not block:
        raise StudioError(
            f"{entry['name']} has no ready-made MCP launch command. {entry.get('notes', '')}".strip())
    if block.get("type") == "http":
        out = {"type": "http", "url": block["url"]}
        if block.get("headers"):
            out["headers"] = block["headers"]
        return out
    if block.get("inject_secrets"):
        return {"type": "stdio", "command": "uv", "args": ["run", "--quiet", "studio", "tools", "launch", tool_id]}
    return {"type": "stdio", "command": block["command"], "args": list(block["args"])}


def claude_add_command(tool_id: str) -> str:
    """The `claude mcp add` line that registers this integration by hand."""
    block = mcp_entry(tool_id)
    name = server_name(tool_id)
    if block["type"] == "http":
        header = "".join(f' --header "{k}: {v}"' for k, v in block.get("headers", {}).items())
        return f"claude mcp add --scope project --transport http {name} {block['url']}{header}"
    args = " ".join(f'"{a}"' if any(ch in a for ch in "[]= ") else a for a in block["args"])
    return f"claude mcp add --scope project --transport stdio {name} -- {block['command']} {args}"


def config_for(tool_ids: list[str]) -> dict[str, Any]:
    return {"mcpServers": {server_name(i): mcp_entry(i) for i in tool_ids}}


def write_mcp_config(tool_ids: list[str], path: Path | None = None) -> dict[str, Any]:
    """Add integrations to .mcp.json. Existing entries are kept as they are."""
    path = path or repo_root() / ".mcp.json"
    config = read_json(path, {}) or {}
    servers = config.setdefault("mcpServers", {})
    added, kept, skipped = [], [], []
    for tool_id in tool_ids:
        name = server_name(tool_id)
        if name in servers:
            kept.append(name)
            continue
        try:
            servers[name] = mcp_entry(tool_id)
            added.append(name)
        except StudioError as exc:
            skipped.append({"id": tool_id, "why": str(exc)})
    write_json(path, config)
    return {"path": str(path), "added": added, "already_present": kept, "skipped": skipped}


def verify(tool_ids: list[str] | None = None, timeout: float = 300) -> list[dict[str, Any]]:
    """Start each integration's MCP server for real and list its tools.

    This proves the launch command works on this machine. It does not prove the
    host program behind it is running: call one of the listed tools for that.
    """
    from . import mcpclient, secrets
    rows = []
    for entry in integrations():
        if tool_ids and entry["id"] not in tool_ids:
            continue
        block = entry.get("mcp") or {}
        row = {"id": entry["id"], "name": entry["name"], "host": entry["host"]}
        if "command" not in block:
            if tool_ids:
                row.update(ok=False, detail="no stdio launch command (HTTP endpoint of a desktop app, or none)")
                rows.append(row)
            continue
        command, args = block["command"], list(block["args"])
        if entry["id"] == "studio":
            import sys
            command, args = sys.executable, ["-m", "archstudio.mcp_server"]
        try:
            result = mcpclient.session(command, args, env=secrets.child_env(entry.get("secrets", [])),
                                       timeout=timeout)
            row.update(ok=True, server=result["server"], version=result["version"],
                       tools=len(result["tools"]), sample=result["tools"][:6])
        except StudioError as exc:
            row.update(ok=False, detail=str(exc)[:300])
        rows.append(row)
    return rows


def matrix_markdown() -> str:
    reg = registry()
    rows = integrations()
    state_word = {"working": "**Working**", "untested": "Untested", "blocked": "**Blocked**"}
    lines = [
        "<!-- Generated by `studio tools matrix --write`. Edit src/archstudio/data/integrations.json instead. -->",
        "# Integration matrix", "",
        f"Checked on {reg['checked']}. *Working* means it ran in this repository's tests or pipeline. "
        "*Untested* means the repository, licence and launch command were confirmed upstream but the tool was "
        "not run here, usually because it needs a desktop application. *Blocked* means it cannot be part of the "
        "free, local path.", "",
        "A free connector does not make its host application free: see the Host column.", "",
        "The *MCP server here* column records what happened when the server itself was started in this "
        "repository's workspace: *calls OK* means tools were listed and real calls returned correct results; "
        "*starts* means it launches and lists its tools but they need a host program that was not available.", "",
        "## The 17 candidates from the brief", "",
        "| # | Tool | What it is | Licence | Host needed | Platforms | GPU | MCP server here | State |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]

    def mcp_cell(e: dict) -> str:
        check = e.get("mcp_check")
        if check:
            word = "calls OK" if check["result"] == "calls-ok" else "starts"
            return f"{word}, {check['tools']} tools"
        return "not run" if e.get("mcp") else "no MCP server"

    for e in sorted((r for r in rows if r["candidate"]), key=lambda r: r["candidate"]):
        host = (e["host"] or "none") + (f" ({e['host_cost']})" if e["host"] else "")
        lines.append(f"| {e['candidate']} | [{e['name']}]({e['repo']}) | {e['kind']} | {e['license']} | {host} | "
                     f"{e['platforms']} | {e['gpu']} | {mcp_cell(e)} | {state_word[e['state']]} |")
    lines += ["", "## Added by this repository", "",
              "| Tool | What it is | Licence | Host needed | MCP server here | State |", "| --- | --- | --- | --- | --- | --- |"]
    for e in (r for r in rows if not r["candidate"]):
        name = f"[{e['name']}]({e['repo']})" if e["repo"] else e["name"]
        host = (e["host"] or "none") + (f" ({e['host_cost']})" if e["host"] else "")
        lines.append(f"| {name} | {e['kind']} | {e['license']} | {host} | {mcp_cell(e)} | {state_word[e['state']]} |")
    lines += ["", "## Detail", ""]
    for e in rows:
        lines += [f"### {e['name']}", "",
                  f"- **Does:** {e['capability']}",
                  f"- **State:** {e['state']} — {e['evidence']}"]
        if e["pinned_commit"]:
            lines.append(f"- **Pinned commit:** `{e['pinned_commit'][:12]}`")
        if e["package"]:
            lines.append(f"- **Package:** `{e['package']['name']}` {e['package']['version']} ({e['package']['registry']})")
        if e["install"]:
            lines.append("- **Install:** " + " · ".join(f"`{c}`" if not c[0].isupper() else c for c in e["install"]))
        if e["mcp"]:
            if e["mcp"].get("type") == "http":
                lines.append(f"- **MCP:** HTTP at `{e['mcp']['url']}`")
            else:
                lines.append(f"- **MCP:** `{e['mcp']['command']} {' '.join(e['mcp']['args'])}`")
        else:
            lines.append("- **MCP:** none ready-made")
        if e.get("mcp_check"):
            lines.append(f"- **MCP server started here ({e['mcp_check']['date']}):** {e['mcp_check']['detail']}")
        lines.append(f"- **Network:** {e['network']}")
        if e["secrets"]:
            lines.append("- **Credentials slot:** " + ", ".join(f"`{s}`" for s in e["secrets"]))
        if e["notes"]:
            lines.append(f"- **Notes:** {e['notes']}")
        lines.append("")
    return "\n".join(lines)


def setup_markdown() -> str:
    """docs/MCP-SETUP.md: the exact install and registration commands, and the configs."""
    import json as _json
    rows = integrations()
    by = {e["id"]: e for e in rows}
    lines = [
        "<!-- Generated by `studio tools matrix --write`. Edit src/archstudio/data/integrations.json instead. -->",
        "# MCP setup: exact commands and configs", "",
        "Three ways to wire the tools into an MCP client, smallest first. Each command is the one upstream "
        "documents, or the same server started through `uvx`/`npx` with the version that was checked here; "
        "none is invented. What actually ran here is stated per tool.", "",
        "## 1 · Minimal working config", "",
        "This is the repository's [`.mcp.json`](../.mcp.json). Claude Code reads it when you open the folder "
        "and asks you to approve each server.", "",
        "```json", _json.dumps(config_for(PROFILES["minimal"]), indent=2), "```", "",
        "| Server | Needs | Checked here |", "| --- | --- | --- |",
    ]
    for tool_id in PROFILES["minimal"]:
        e = by[tool_id]
        check = e.get("mcp_check") or {}
        lines.append(f"| `{server_name(tool_id)}` | {e['host'] or 'nothing else'} | {check.get('detail', 'not run')} |")
    lines += ["", "Verify on your machine:", "", "```sh",
              "claude mcp list            # the servers Claude Code sees",
              "uv run studio tools verify # starts each server and lists its tools", "```", "",
              "## 2 · Everything on the free path", "",
              "No paid host program and no account. Adds Pascal, ifc-lite, mesh2cad, build123d and the local "
              "endpoints of two desktop apps.", "", "```sh",
              "uv run studio tools mcp-config --profile free --write     # merges into .mcp.json, keeps what is there",
              "```", "",
              "## 3 · Full wiring", "",
              "Everything with a known launch command, including connectors to paid programs (SketchUp, Rhino). "
              "The same content is kept in [`config/mcp.full.json`](../config/mcp.full.json).", "", "```sh",
              "uv run studio tools mcp-config --profile full --write", "```", "",
              "A connector that needs a token (SketchUp) is started through `studio tools launch`, which hands it "
              "that one value from your credentials file. The config never contains a secret, and the studio's own "
              "PIN and audit key are never passed to another program.", "",
              "More servers mean more tools in the agent's context: ifc-lite alone lists 161, Pascal 89. Add what "
              "the project needs rather than everything.", "",
              "## Exact commands, tool by tool", "",
              "For each of the 17 candidates: what it is, how to install it, and how to register it by hand "
              "instead of using the configs above.", ""]
    for e in sorted((r for r in rows if r["candidate"]), key=lambda r: r["candidate"]) + [r for r in rows if not r["candidate"] and r.get("mcp") and r["id"] != "studio"]:
        number = f"{e['candidate']} · " if e["candidate"] else ""
        lines += [f"### {number}{e['name']}", "",
                  f"{e['kind']}. {e['capability']}. Host: {e['host'] or 'none'}"
                  + (f" ({e['host_cost']})" if e["host"] else "") + f". State: **{e['state']}**.", "", "```sh"]
        shell = ("claude", "npx", "uvx", "uv", "pip", "git", "npm", "python", "docker")
        for cmd in e["install"]:
            if cmd.startswith("/plugin"):
                lines.append(f"# inside Claude Code:  {cmd}")
            else:
                lines.append(cmd if cmd.split()[0] in shell else f"# {cmd}")
        if e.get("mcp"):
            lines.append(f"# this repository's pinned, project-scoped form:\n{claude_add_command(e['id'])}")
        lines.append("```")
        if not e.get("mcp"):
            lines += ["", f"No MCP server to register. {e['notes']}".strip()]
        if e.get("mcp_check"):
            lines += ["", f"Started here: {e['mcp_check']['detail']}"]
        elif e.get("mcp"):
            lines += ["", "Not started here: " + ("it is the local endpoint of a desktop app." if e["mcp"].get("type") == "http" else "see the integration matrix.")]
        lines.append("")
    lines += ["## Skills", "",
              "Three of the tools also ship agent skills. They are installed into Claude Code, not into `.mcp.json`:", "",
              "```sh",
              "npx -y skills add ChanMeng666/archlang --yes          # ArchLang",
              "npx @el4cteo/blender-skills                           # Blender Skills",
              "# in Claude Code:",
              "/plugin marketplace add pascalorg/editor              # Pascal",
              "/plugin marketplace add EL4CTEO/blender-skills",
              "```", "",
              "These commands are upstream's and were not run here.", ""]
    return "\n".join(lines)


def generated_files(repo: Path) -> dict[Path, str]:
    """Every file that is generated from the registry, with its content."""
    import json as _json
    return {
        repo / "docs" / "INTEGRATIONS.md": matrix_markdown(),
        repo / "docs" / "MCP-SETUP.md": setup_markdown(),
        repo / "config" / "mcp.full.json": _json.dumps(config_for(PROFILES["full"]), indent=2) + "\n",
    }


def launch(tool_id: str, extra: list[str]) -> int:
    """Run an integration's stdio command, giving it only the credentials its entry declares."""
    from . import secrets
    block = integration(tool_id).get("mcp") or {}
    if "command" not in block:
        raise StudioError(f"{tool_id} is not a stdio command the studio can launch.")
    cmd = [block["command"], *block["args"], *extra]
    if not shutil.which(cmd[0]):
        raise StudioError(f"`{cmd[0]}` is not installed or not on PATH.")
    os.execvpe(cmd[0], cmd, secrets.child_env(integration(tool_id).get("secrets", [])))
    return 0  # pragma: no cover
