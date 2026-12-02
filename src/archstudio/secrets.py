"""The credentials file: every password and key the installation generates.

One file, outside the repo, owner-readable only (0600):

    ~/.config/archstudio/credentials.env      (Linux / macOS)
    %APPDATA%\\archstudio\\credentials.env    (Windows)

Rules this module enforces:
  * Secrets never go into the repo, the project folder, .mcp.json or logs.
  * Generated values come from the OS CSPRNG (the `secrets` module).
  * Everything can be changed later: `studio secrets set|rotate`.
  * Third-party keys are never created for the user. The studio cannot sign
    you up to someone else's service; it lists the slot, the sign-up link and
    stores what you paste.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets as pysecrets
import stat
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

from .common import StudioError, now_iso
from .paths import credentials_path, ensure_config_dir


@dataclass(frozen=True)
class SecretSpec:
    name: str
    kind: str            # "generated" (made by the installer) | "external" (you paste it)
    description: str
    used_by: str
    signup_url: str = ""
    optional: bool = True


def _gen_token() -> str:
    return pysecrets.token_urlsafe(32)


def _gen_pin() -> str:
    # 8 digits: short enough to type at an approval prompt, 10^8 space, local use only.
    return "".join(pysecrets.choice("0123456789") for _ in range(8))


def _gen_passphrase() -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "-".join("".join(pysecrets.choice(alphabet) for _ in range(5)) for _ in range(5))


GENERATORS = {
    "STUDIO_INSTALL_ID": lambda: str(uuid.uuid4()),
    "STUDIO_AUDIT_KEY": _gen_token,
    "STUDIO_OPERATOR_PIN": _gen_pin,
    "STUDIO_BACKUP_PASSPHRASE": _gen_passphrase,
}

SPECS: list[SecretSpec] = [
    SecretSpec("STUDIO_INSTALL_ID", "generated",
               "Random ID of this installation. Stamped into provenance records.",
               "project index, audit log", optional=False),
    SecretSpec("STUDIO_AUDIT_KEY", "generated",
               "HMAC key that signs the audit log and approvals so edits are detectable.",
               "audit log, approval gates", optional=False),
    SecretSpec("STUDIO_OPERATOR_PIN", "generated",
               "PIN you type to approve a gated step (stage sign-off, code execution, "
               "network transfer). Agents are never given it.",
               "studio approve", optional=False),
    SecretSpec("STUDIO_BACKUP_PASSPHRASE", "generated",
               "Default passphrase for `studio secrets export` encrypted backups.",
               "studio secrets export/import", optional=False),
    SecretSpec("OPENTOPOGRAPHY_API_KEY", "external",
               "Free key for terrain (SRTM/DEM) downloads.",
               "BlenderGIS terrain import", "https://opentopography.org/"),
    SecretSpec("HF_TOKEN", "external",
               "Hugging Face token for model weights (SpatialLM and similar).",
               "SpatialLM (GPU profile)", "https://huggingface.co/settings/tokens"),
    SecretSpec("OPENROUTER_API_KEY", "external",
               "Paid image-render backend. Roomsmith has a free backend too.",
               "Roomsmith renders (optional, paid)", "https://openrouter.ai/keys"),
    SecretSpec("PASCAL_API_KEY", "external",
               "Only for Pascal's hosted workspace. The local editor needs no key.",
               "Pascal editor (hosted mode only)", "https://editor.pascal.app/settings"),
    SecretSpec("DDC_AUTH", "external",
               "Auth header value shown by the OpenConstructionDesign app for its local MCP.",
               "OpenConstructionDesign editor", ""),
    SecretSpec("SKETCHUP_MCP_TOKEN", "external",
               "Token the SketchUp extension creates on first start.",
               "sketchup-mcp2", ""),
]
SPEC_BY_NAME = {s.name: s for s in SPECS}

_HEADER = """\
# ─────────────────────────────────────────────────────────────────────────────
#  AI Architecture Studio — credentials file
#  Created by `studio setup`. Last written: {when}
#
#  KEEP THIS FILE PRIVATE. It is readable only by your user account (0600) and
#  lives outside the repo and outside every project, so it is never committed
#  or shared with a design package.
#
#  Change a value:        studio secrets set NAME        (prompts, hidden input)
#  Make a new random one: studio secrets rotate NAME
#  See what is set:       studio secrets list            (values masked)
#  Encrypted backup:      studio secrets export FILE     (then keep FILE safe)
#
#  You may also edit this file by hand: NAME=value, one per line.
#  Empty values are fine: that integration simply stays switched off.
# ─────────────────────────────────────────────────────────────────────────────
"""


def _parse(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load(path: Path | None = None) -> dict[str, str]:
    path = path or credentials_path()
    if not path.exists():
        return {}
    return _parse(path.read_text(encoding="utf-8"))


def _render(values: dict[str, str]) -> str:
    out = [_HEADER.format(when=now_iso())]
    known = [s for s in SPECS]
    sections = [("Generated by the installer (change them any time)", "generated"),
                ("Third-party keys (optional — you sign up, then paste the key)", "external")]
    for title, kind in sections:
        out.append(f"\n# ── {title} ──\n")
        for spec in known:
            if spec.kind != kind:
                continue
            out.append(f"# {spec.description}")
            out.append(f"# Used by: {spec.used_by}")
            if spec.signup_url:
                out.append(f"# Get one: {spec.signup_url}")
            out.append(f"{spec.name}={values.get(spec.name, '')}\n")
    extra = {k: v for k, v in values.items() if k not in SPEC_BY_NAME}
    if extra:
        out.append("\n# ── Your own entries ──\n")
        for key in sorted(extra):
            out.append(f"{key}={extra[key]}")
    return "\n".join(out).rstrip() + "\n"


def save(values: dict[str, str], path: Path | None = None) -> Path:
    """Write the file atomically with owner-only permissions from the first byte."""
    path = path or credentials_path()
    if path == credentials_path():
        ensure_config_dir()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if tmp.exists():
        tmp.unlink()
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(_render(values))
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def ensure_generated(path: Path | None = None) -> tuple[Path, list[str]]:
    """Create any missing generated secrets. Existing values are never replaced."""
    values = load(path)
    created = []
    for name, gen in GENERATORS.items():
        if not values.get(name):
            values[name] = gen()
            created.append(name)
    target = save(values, path)
    return target, created


def set_value(name: str, value: str, path: Path | None = None) -> None:
    if not name.replace("_", "").isalnum() or not name[0].isalpha():
        raise StudioError(f"Invalid secret name: {name!r} (use LETTERS_AND_UNDERSCORES)")
    if "\n" in value or "\r" in value:
        raise StudioError("Secret values must be a single line.")
    values = load(path)
    values[name.upper()] = value
    save(values, path)


def rotate(name: str, path: Path | None = None) -> None:
    name = name.upper()
    if name not in GENERATORS:
        raise StudioError(
            f"{name} is not generated by the studio, so it cannot be rotated here. "
            f"Use: studio secrets set {name}")
    set_value(name, GENERATORS[name](), path)


def get(name: str, path: Path | None = None) -> str | None:
    """Environment wins over the file so CI or a keychain wrapper can inject values."""
    return os.environ.get(name) or load(path).get(name) or None


def mask(value: str) -> str:
    if not value:
        return "(not set)"
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:3]}{'•' * 8}{value[-2:]}"


def permissions_ok(path: Path | None = None) -> tuple[bool, str]:
    path = path or credentials_path()
    if not path.exists():
        return False, "missing — run: studio setup"
    if sys.platform == "win32":
        return True, "present (Windows ACLs not inspected)"
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        return False, f"too open ({oct(mode)}) — fix with: chmod 600 {path}"
    return True, f"owner-only ({oct(mode)})"


def child_env(names: list[str] | None = None, path: Path | None = None) -> dict[str, str]:
    """Environment for a third-party process the studio starts.

    It gets the normal environment plus ONLY the credentials named (the ones its
    registry entry declares). The studio's own generated secrets (operator PIN,
    audit key, backup passphrase) are removed even if they are in the environment.
    """
    env = {k: v for k, v in os.environ.items() if k not in GENERATORS}
    stored = load(path)
    for name in names or []:
        if name in GENERATORS:
            continue
        value = stored.get(name)
        if value and name not in env:
            env[name] = value
    return env


# ── Signing (audit log, approvals) ───────────────────────────────────────────

def sign(message: str, path: Path | None = None) -> str:
    key = get("STUDIO_AUDIT_KEY", path)
    if not key:
        return ""
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


def verify_pin(candidate: str, path: Path | None = None) -> bool:
    pin = get("STUDIO_OPERATOR_PIN", path)
    return bool(pin) and hmac.compare_digest(pin, candidate.strip())


# ── Encrypted backup ─────────────────────────────────────────────────────────

_MAGIC = b"ARCHSTUDIO-VAULT-1\n"


def _fernet(passphrase: str, salt: bytes):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(passphrase.encode())))


def export_encrypted(dest: Path, passphrase: str, path: Path | None = None) -> Path:
    """scrypt + Fernet (AES-128-CBC with HMAC-SHA256) from the `cryptography` package."""
    source = path or credentials_path()
    if not source.exists():
        raise StudioError("No credentials file yet. Run: studio setup")
    salt = os.urandom(16)
    token = _fernet(passphrase, salt).encrypt(source.read_bytes())
    fd = os.open(str(dest), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(_MAGIC + base64.b64encode(salt) + b"\n" + token + b"\n")
    return dest


def import_encrypted(src: Path, passphrase: str, path: Path | None = None) -> Path:
    from cryptography.fernet import InvalidToken
    raw = src.read_bytes()
    if not raw.startswith(_MAGIC):
        raise StudioError(f"{src} is not a studio credentials backup.")
    salt_b64, _, token = raw[len(_MAGIC):].partition(b"\n")
    try:
        plain = _fernet(passphrase, base64.b64decode(salt_b64)).decrypt(token.strip())
    except InvalidToken as exc:
        raise StudioError("Wrong passphrase, or the backup file is damaged.") from exc
    return save(_parse(plain.decode("utf-8")), path)
