# AI Architecture Studio — Claude Code build brief

Build me a complete AI-driven architecture studio by integrating these 17 free GitHub repos that plug into Claude Code via MCP. Focus on photo-to-3D, floor-plan-as-code, scan-to-BIM, CAD/BIM driving, rendering, and environmental tools. Architects won't like this — make the full stack work end-to-end.

Here are the repos (install/configure as MCP servers or skills where applicable):

1. https://github.com/yunfanye/openhouse-3d — Listing photos to walkthrough video
2. https://github.com/Rumeasiyan/roomsmith — Room photos to measured plans + renders
3. https://github.com/ChanMeng666/archlang — Floor plans as code (SVG/DXF/PDF)
4. https://github.com/manycore-research/SpatialLM — Room scans to walls/doors/furniture
5. https://github.com/pascalorg/editor — Editable 3D building / scan-to-BIM
6. https://github.com/leandrodaf/3d-new-era-ai — Claude draws walls and furnishes rooms
7. https://github.com/ahujasid/mcp-for-blender — Model the house in Blender
8. https://github.com/EL4CTEO/blender-skills — Professional Blender workflows
9. SketchUp MCP (search zinin/sketchup-mcp2 or equivalent)
10. AutoCAD MCP (search thewisekape/autocad-mcp)
11. https://github.com/neka-nat/freecad-mcp — Parametric parts
12. BIMwright / rvt-mcp for Revit
13. https://github.com/LTplus-AG/ifc-lite — Open/check BIM files
14. https://github.com/datadrivenconstruction/OpenConstructionDesign — CAD-BIM AI can drive
15. mesh2cad (scans to editable CAD)
16. https://github.com/domlysz/BlenderGIS — Real site terrain
17. https://github.com/ladybug-tools/ladybug — Environmental analysis

Steps I want:
- Clone/install the relevant ones and set them up as MCP servers or Claude skills.
- Create a .mcp.json or equivalent config that wires them together.
- Demonstrate a sample workflow: e.g. phone video/photo → SpatialLM/Roomsmith → ArchLang plan → Pascal or 3D New Era AI model → Blender MCP + Skills for rendering/walkthrough → IFC/Revit/AutoCAD export if possible.
- Prefer free/MIT-licensed paths and local/offline where possible.
- Document installation notes and any required host software (Blender, FreeCAD, Revit, etc.).

Start by listing the exact MCP install commands and a minimal working config.

## Implementation contract

- Inspect the upstream source, licenses (including weights/assets), releases, platform support and documented installation before running any code. Treat the list above as candidate capabilities, not verified claims. Resolve missing repository identities and distinguish native MCP servers, skills, libraries, CLI tools and GUI applications. Do not invent endpoints or package names.
- Build a provider-neutral local orchestration layer with typed, documented tool contracts usable by Claude Code and other MCP clients. Keep proprietary hosts optional. Never assume a free connector makes its host application free.
- Use isolated environments, pinned versions/commits, a dependency inventory, a secrets-free configuration and local-only service bindings by default. Review generated scripts before execution; retain approval gates for arbitrary code execution and network transfers.
- Maintain a canonical project model with explicit units, coordinate systems, scale calibration, stable object IDs, source provenance and confidence estimates. Preserve originals. Distinguish measured, inferred and user-approved geometry; a single photograph cannot guarantee accurate dimensions.
- Implement a synthetic reference room with known dimensions, then test reconstruction from real or consented imagery. Produce editable source geometry, dimensioned plans, renders, walkthrough, and validated IFC/DXF outputs where supported. Do not claim successful integration without running tests. Architectural, structural and regulatory compliance requires professional review.
- Start with a free Blender/FreeCAD/IFC path; investigate optional SketchUp, Revit and AutoCAD profiles separately. Support macOS arm64 and Linux where practical, and isolate Windows-only adapters. Identify CPU/GPU/CUDA constraints and paid/cloud dependencies.
- Deliver a reproducible installation guide, architecture diagram, integration matrix for all 17 candidates, staged implementation, executable smoke tests, example project, and clear record of what is working, blocked, or untested. Commit incremental working changes; do not overwrite existing user work.
- Begin with the upstream-verified starter in README.md; expand .mcp.json only when each integration has a confirmed launch command. Verify with claude mcp list and actual tool calls, not merely server registration.

## Working in this repository (added with the studio foundation)

The brief above is the goal. This section is how the repository works now. Status against the brief is in `docs/STATUS.md`; keep it truthful.

- Run things with `uv run studio …` and tests with `uv run pytest`. Both must pass before a commit.
- The integration registry is `src/archstudio/data/integrations.json`. Change a tool's `state` to `working` only after running it, and say what was run in `evidence`. Then regenerate the matrix: `uv run studio tools matrix --write`.
- The department is `src/archstudio/data/department.json`. After changing it run `uv run studio agents`, which regenerates `.claude/agents/`, `.claude/commands/` and `docs/DEPARTMENT.md`. A test fails if they are stale.
- Add an entry to `.mcp.json` only when its launch command is confirmed upstream and recorded in the registry (`uv run studio tools mcp-config <id> --write`).
- `uv run studio tools verify` starts each wired MCP server and lists its tools. Record what happened in the entry's `mcp_check`. A server that starts but needs a host program is `launches`, and the tool stays `untested`.
- `docs/INTEGRATIONS.md`, `docs/MCP-SETUP.md` and `config/mcp.full.json` are generated by `uv run studio tools matrix --write`. A test fails if they are stale.
- Never write secrets into the repository. The credentials file lives in the user's config folder; do not read it, and do not add tools that expose it.
- Stage sign-offs are for a person. Do not add an approve tool to the MCP server or pass the operator PIN on the user's behalf.
- User projects live in `projects/` (git-ignored). Do not modify files under any project's `01_survey/originals/`.

To run a project as the department: `/studio-start` for a new one, `/studio-run` to continue, `/studio-status` for the board.
