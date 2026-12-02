# Example: a plan written as code, taken through the chain

Outputs of the sequence in [docs/WORKFLOW.md](../../docs/WORKFLOW.md): an ArchLang plan becomes the building model, goes into Pascal, and comes out as drawings, IFC and a render. Nothing was edited by hand; the render was converted from PNG to JPEG.

| File | What it is | Made by |
| --- | --- | --- |
| `plan.arch` | The plan as code: studio, store and entry | written by hand |
| `building.model.json` | The canonical building model, geometry marked `designed` | `studio model import-arch` |
| `pascal-scene.json` | The same building as a Pascal scene | `studio export pascal` (Pascal's MCP server, headless) |
| `pascal-check.json` | Read-back from Pascal: 8 walls, 5 openings, lengths match | same |
| `A-100_ground-floor-plan.svg`, `.dxf` | Plan sheet and CAD file | `studio dept run` |
| `model.ifc`, `ifc-check.json` | IFC4 model and its validation, with the ifc-lite cross-check | same |
| `render_exterior.jpg` | Blender 5.3, Cycles, CPU | same |
| `stage-2-review.md` | The independent review: 9 of 9 checks pass | same |
| `board.txt` | The department board at the end of the run | `studio dept status` |

Known cosmetic limit: on small rooms the per-room dimension chains run through the room label.
