# Example: the reference room

Outputs of `studio demo`, copied from the project folder it creates (`projects/reference-room/`). Nothing here was edited by hand except that the two renders were converted from PNG to JPEG to keep the repository small.

The room is synthetic, with known dimensions: 5000 × 4000 mm inside, 2700 mm high, 200 mm walls, one door (900 × 2100) centred in the south wall and one window (1500 × 1200, sill 900) centred in the north wall. Every output can be checked against those numbers.

| File | What it is |
| --- | --- |
| `building.model.json` | The canonical building model everything else is generated from |
| `studio.project.json` | The project record: units, axes, calibration, brief |
| `drawings/A-100_ground-floor-plan.svg` | Plan sheet, 1:50 on A3 |
| `drawings/A-100_ground-floor-plan.dxf` | The same plan as CAD, millimetres, AIA layers, real dimensions |
| `drawings/A-200_elevations.svg` | Four elevations |
| `drawings/plan.arch`, `drawings/drawing-checks.json` | ArchLang source used for the cross-check, and the check results |
| `bim/model.ifc`, `bim/ifc-check.json` | IFC4 model and its validation report |
| `visuals/` | Exterior and interior renders (Blender 5.3, Cycles, CPU) and the glTF |
| `analysis/` | Area schedule, climate baseline, solar study, cost table awaiting rates |
| `reports/` | Brief, execution plan, concept report, independent review |
| `studio/board.txt`, `studio/board.md` | The department board at the end of the run |
| `studio/file-register.md` | The project index |
| `studio/handoff-S1-05.json` | The written handoff waiting for the compliance-reviewer agent |
| `studio/rfi.json` | The one open request for information (cost rates) |

The run stops with one task ready for an agent (the regulatory register) and the Stage 2 sign-off waiting behind it. That is the intended state: the studio does not write a regulatory register without an agent researching it, and it does not sign off for you.
