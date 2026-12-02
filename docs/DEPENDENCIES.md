# Dependency inventory

Exact versions of everything, including transitive packages, are pinned in [`uv.lock`](../uv.lock). `uv sync` installs exactly that set into `.venv` inside the repository.

## Python packages the studio imports

| Package | Version installed here | Licence (from package metadata) | Used for | Installed by |
| --- | --- | --- | --- | --- |
| jsonschema | 4.26.0 | MIT | contract validation | default |
| ezdxf | 1.4.5 | MIT License | DXF write, read-back and audit | default |
| ifcopenshell | 0.9.0.post1 | LGPL-3.0-or-later | IFC4 authoring and validation | default |
| mcp | 2.3.0 | MIT | MCP server and test client | default |
| cryptography | 51.0.0 | Apache-2.0 OR BSD-3-Clause | encrypted credential backups | default |
| bpy | 5.3.0 | GPL-3.0 | headless Blender: scene, renders, glTF | render extra |
| ladybug-core | not installed here | AGPL-3.0 (PyPI) | optional environmental analysis | analysis extra |
| pytest | 9.2.0 | MIT | tests | dev extra |

Licence notes:

- `bpy` is GPL-3.0. The studio runs its Blender script in a separate process and does not import `bpy` into the studio package.
- `ifcopenshell` is LGPL-3.0-or-later.
- `ladybug-core` is AGPL-3.0 and is optional.
- This repository has no licence file yet (see STATUS.md); the owner's choice should take these into account.

## Tools run on demand, not installed

| Tool | Pinned version | How | When |
| --- | --- | --- | --- |
| ArchLang CLI | `@chanmeng666/archlang@1.69.0` | `npx -y` | plan cross-check, only after `studio tools enable archlang` |
| ifc-lite CLI | `@ifc-lite/cli@0.49.4` | `npx -y` | IFC cross-check, only after `studio tools enable ifc-lite` |

## External programs

Found on PATH or in standard locations; never installed by the studio (except uv, with consent).

| Program | Needed | Version used in testing |
| --- | --- | --- |
| uv | yes | uv 0.11.32 (x86_64-unknown-linux-gnu) |
| Python | provided by uv | 3.13 (`.python-version`) |
| Blender | optional (bpy is the alternative) | bpy 5.3.0 |
| Node.js / npx | optional | v22.23.5 |
| ffmpeg | optional | present |

## Upstream integrations

Each integration's repository, pinned commit and package version are in [INTEGRATIONS.md](INTEGRATIONS.md), generated from `src/archstudio/data/integrations.json`.
