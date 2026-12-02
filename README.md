# Claude-architecture-studio-
Open-source, local-first AI architecture studio integrating Claude Code, MCP and 17 architectural tools for photo-to-3D, floor plans, scan-to-BIM, CAD, parametric design, rendering, GIS and environmental analysis. Model-agnostic, modular and interoperable.

## Project status

Initial build brief and MCP starter only; runtime integrations have not yet been tested. [CLAUDE.md](CLAUDE.md) contains the full 17-project brief and implementation contract.

## Quick start (macOS / Linux)

Install Git, Claude Code, Blender, FreeCAD and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
git clone https://github.com/levyio/Claude-architecture-studio-.git
cd Claude-architecture-studio-
uvx mcp-for-blender setup
```

The Blender setup wizard can install its addon and configure selected MCP clients. Review changes and keep Blender open with the addon server active. See https://github.com/ahujasid/mcp-for-blender for manual setup.

For FreeCAD:

```sh
git clone https://github.com/neka-nat/freecad-mcp.git
```

Copy `addon/FreeCADMCP` into the FreeCAD user addon directory, restart FreeCAD, select the MCP Addon workbench and start the RPC server. See https://github.com/neka-nat/freecad-mcp for platform-specific instructions.

The included [.mcp.json](.mcp.json) uses the upstream documented server commands. If registering manually instead of using the included configuration, run:

```sh
claude mcp add --scope project --transport stdio blender -- uvx mcp-for-blender
claude mcp add --scope project --transport stdio freecad -- uvx freecad-mcp
```

Avoid duplicate registrations. Review and approve the project servers, then verify:

```sh
claude mcp list
claude
```

Ask Claude to follow CLAUDE.md, beginning with an upstream audit and measured synthetic-room smoke test. Verify real tool calls and resulting geometry.

## Intended pipeline

Photo/video/scan → calibrated reconstruction → canonical building model → editable floor plan → CAD/BIM and visualization → IFC/DXF and environmental analysis.

## Constraints

- Free/open-source-first; proprietary CAD hosts are optional.
- Keep local services on loopback and retain approvals for arbitrary code execution.
- Package versions are unpinned; audit and pin before production.
- Inferred geometry is not a measured survey; qualified review is required for construction and compliance.
- The other 15 candidate tools require upstream verification, adapter selection and runtime testing.
