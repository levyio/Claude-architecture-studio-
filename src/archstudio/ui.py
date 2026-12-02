"""Terminal prompts that degrade cleanly when nobody is at the keyboard.

Interactive: asks. Non-interactive (no TTY, --yes, or STUDIO_NONINTERACTIVE=1):
takes the default and never blocks, so the same commands work for people,
scripts and agents.
"""
from __future__ import annotations

import getpass
import os
import sys

_FORCE_NONINTERACTIVE = False


def set_noninteractive(value: bool) -> None:
    global _FORCE_NONINTERACTIVE
    _FORCE_NONINTERACTIVE = value


def interactive() -> bool:
    if _FORCE_NONINTERACTIVE or os.environ.get("STUDIO_NONINTERACTIVE") == "1":
        return False
    return sys.stdin.isatty() and sys.stdout.isatty()


def _c(code: str, text: str) -> str:
    if sys.stdout.isatty() and not os.environ.get("NO_COLOR"):
        return f"\033[{code}m{text}\033[0m"
    return text


def bold(t: str) -> str: return _c("1", t)
def dim(t: str) -> str: return _c("2", t)
def green(t: str) -> str: return _c("32", t)
def yellow(t: str) -> str: return _c("33", t)
def red(t: str) -> str: return _c("31", t)
def cyan(t: str) -> str: return _c("36", t)


def heading(text: str) -> None:
    print()
    print(bold(text))
    print(dim("─" * min(len(text), 72)))


def info(text: str = "") -> None:
    print(text)


def ok(text: str) -> None:
    print(f"{green('✓')} {text}")


def warn(text: str) -> None:
    print(f"{yellow('!')} {text}")


def fail(text: str) -> None:
    print(f"{red('✗')} {text}")


def ask(prompt: str, default: str | None = None, *, choices: list[str] | None = None,
        secret: bool = False, help_text: str | None = None) -> str | None:
    """Ask one question. Returns the default (possibly None) when non-interactive."""
    if not interactive():
        return default
    if help_text:
        print(dim(f"  {help_text}"))
    suffix = ""
    if choices:
        suffix += f" ({'/'.join(choices)})"
    if default not in (None, ""):
        suffix += f" [{default}]"
    while True:
        try:
            raw = getpass.getpass(f"{prompt}{suffix}: ") if secret else input(f"{prompt}{suffix}: ")
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        raw = raw.strip()
        if not raw:
            return default
        if choices and raw not in choices:
            print(f"  Please answer one of: {', '.join(choices)}")
            continue
        return raw


def confirm(prompt: str, default: bool = True) -> bool:
    answer = ask(prompt, "y" if default else "n", choices=["y", "n"])
    return (answer or ("y" if default else "n")) == "y"
