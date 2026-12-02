# Security

## Credentials

- All generated passwords and keys are in **one file**, `credentials.env`, in your user config folder (`studio secrets path`). It is created with mode 0600 inside a 0700 folder.
- It is **outside the repository and outside every project**, so it cannot be committed or issued by accident. `.mcp.json` and every file in the repo are secret-free; a test checks this.
- Values come from the operating system's secure random source (`secrets` in Python).
- `studio setup` never overwrites an existing value. You change values with `studio secrets set` or `rotate`, or by editing the file.
- `studio secrets list` masks values. `studio secrets show NAME` prints one, on purpose.
- Encrypted backups use scrypt (n=2¹⁵) to derive a key and Fernet (AES-128-CBC with HMAC-SHA256) to encrypt, from the `cryptography` package.
- An environment variable with the same name overrides the file, so you can inject secrets from a keychain or a CI secret store instead.

Limits you should know:

- The file is plain text protected by file permissions. Anyone who can read your user account's files can read it, as with SSH keys. Use full-disk encryption.
- An AI agent with unrestricted shell access under your user account could read the file. By default Claude Code asks before reading outside the project folder; keep that prompt on, and do not approve reads of the config folder.
- On Windows the file's access control list is not checked by the studio.

## Sign-offs

Stage sign-offs need `STUDIO_OPERATOR_PIN`. The MCP server has no approve tool, `task_complete` refuses sign-off tasks, and a wrong PIN is logged. This keeps a person in the loop; it is a procedural control, not protection against a hostile process running as you.

## Audit log

Each project has an append-only log (`_studio/audit.jsonl`). Every line stores the hash of the line before it and an HMAC made with `STUDIO_AUDIT_KEY`. `studio audit verify` reports a broken chain or a signature that does not match. An entry with no signature is reported too, so a signature cannot simply be deleted. If you rotate the audit key, older entries no longer verify as signed by this installation; the chain check still works.

Limits: the log proves that what is there was not altered. It cannot prove that the most recent entries were not cut off the end, and someone holding your audit key can write a valid log. Copy the log elsewhere if you need stronger evidence.

## Network

- The studio's MCP server uses **stdio only**. It opens no port.
- The core pipeline (model, plans, IFC, renders, schedules, reports) makes **no network requests**.
- Network use, all optional and all off or explicit by default:

  | What | When | What leaves your machine |
  | --- | --- | --- |
  | `uv sync`, `uvx`, `npx` | install, and first run of an npx tool | package names and versions |
  | ArchLang / ifc-lite cross-checks | only after `studio tools enable` | nothing from the project (the tools run locally once downloaded) |
  | BlenderGIS, QGIS | when an agent fetches terrain or maps | the site location, to map and elevation services |
  | Roomsmith renders | when used with a cloud backend | room photos and prompts, to that backend |
  | Hosted editors (Pascal hosted mode) | only if you choose the hosted workspace | the model |

- Local HTTP MCP endpoints of desktop apps (3D New Era AI, OpenConstructionDesign) bind to loopback. Keep them there.

## Running third-party tools

- Read the integration's entry first: `studio tools show <id>` gives licence, host, network use and notes.
- **Blender MCP executes arbitrary Python inside Blender.** Leave the client's approval prompt on.
- The registry pins the commit and package version that were checked. A newer upstream version has not been reviewed.
- Files you import are treated as data. The studio hashes and copies them; it does not execute them.

## Reporting a problem

Open an issue on the repository. Do not include the contents of your credentials file.
