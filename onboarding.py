"""First-run setup and API-key validation.

On startup the CLI calls `ensure_configured()`, which:

  1. Loads `.env` (via dotenv, done by the caller).
  2. Validates any GEMINI_API_KEY / OPENAI_API_KEY it finds by making
     a tiny, cheap authenticated request.
  3. If neither provider is configured (no key, or all keys invalid), and
     the terminal is interactive, runs a wizard that collects keys, validates
     them, and writes them to `.env`.
  4. Returns the set of provider names that are now usable.

Setup is skipped when stdin isn't a TTY, when `AI_AGENT_SKIP_SETUP=1`, or
when `--json` mode is active (the caller passes `interactive=False`).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Literal


ENV_PATH = Path(__file__).resolve().parent / ".env"
ENV_EXAMPLE_PATH = Path(__file__).resolve().parent / ".env.example"

ProviderName = Literal["gemini", "openai"]


# ======================================================================
# Validators
# ======================================================================

def validate_gemini_key(key: str) -> tuple[bool, str]:
    """Return (is_valid, message). A 401/403 means bad key; network or
    quota errors are treated as 'valid enough to try' with a warning."""
    if not key:
        return False, "key is empty"
    # Google API keys typically start with "AIza" and are ~39 chars, but
    # we don't enforce that strictly — rely on the live check.
    try:
        from google import genai
    except ImportError:
        return True, "google-genai package not installed; skipped live check"
    try:
        client = genai.Client(api_key=key)
        # Listing models is free and validates auth.
        _ = list(client.models.list())
        return True, "ok"
    except Exception as e:  # noqa: BLE001
        msg = str(e).lower()
        if "api key" in msg or "unauthenticated" in msg or "permission" in msg or "403" in msg or "401" in msg:
            return False, f"authentication failed: {e}"
        return True, f"key looks structurally valid; live check skipped ({e})"


def validate_openai_key(key: str) -> tuple[bool, str]:
    if not key or not key.startswith("sk-"):
        return False, "key must start with 'sk-'"
    try:
        from openai import OpenAI, AuthenticationError, PermissionDeniedError
    except ImportError:
        return True, "openai package not installed; skipped live check"
    try:
        client = OpenAI(api_key=key)
        # `models.list` is free and validates auth.
        client.models.list()
        return True, "ok"
    except AuthenticationError as e:
        return False, f"authentication failed: {e}"
    except PermissionDeniedError as e:
        return False, f"permission denied: {e}"
    except Exception as e:  # noqa: BLE001
        return True, f"key looks structurally valid; live check skipped ({e})"


VALIDATORS = {
    "gemini": ("GEMINI_API_KEY", validate_gemini_key,
               "Google (Gemini)", "https://aistudio.google.com/apikey"),
    "openai": ("OPENAI_API_KEY", validate_openai_key,
               "OpenAI (ChatGPT)", "https://platform.openai.com/api-keys"),
}


# ======================================================================
# .env helpers
# ======================================================================

def _write_env_var(name: str, value: str) -> None:
    """Create/update a KEY=value line in .env (seeding from .env.example if missing)."""
    if not ENV_PATH.exists():
        if ENV_EXAMPLE_PATH.exists():
            ENV_PATH.write_text(ENV_EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            ENV_PATH.write_text("", encoding="utf-8")

    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    prefix = f"{name}="
    updated = False
    for i, line in enumerate(lines):
        stripped = line.lstrip("# ").rstrip()
        if stripped.startswith(prefix):
            lines[i] = f"{name}={value}"
            updated = True
            break
    if not updated:
        lines.append(f"{name}={value}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ[name] = value


# ======================================================================
# Public entry point
# ======================================================================

def ensure_configured(*, interactive: bool = True, console=None) -> set[ProviderName]:
    """Validate/collect API keys. Returns the set of usable provider names."""
    if os.getenv("AI_AGENT_SKIP_SETUP") == "1":
        return _present_providers()

    # Decide whether we can prompt. We need both a TTY AND caller permission.
    can_prompt = interactive and sys.stdin.isatty() and sys.stdout.isatty()

    usable: set[ProviderName] = set()
    problems: list[tuple[str, str]] = []  # (provider, reason)

    for name, (env_var, validator, _label, _url) in VALIDATORS.items():
        key = (os.getenv(env_var) or "").strip()
        if not key:
            continue
        ok, message = validator(key)
        if ok:
            usable.add(name)  # type: ignore[arg-type]
            _print(console, f"[green]✓[/] {env_var} valid ({message})")
        else:
            problems.append((name, message))
            _print(console, f"[red]✗[/] {env_var} invalid: {message}")

    if usable:
        # At least one provider works — any remaining problems are warnings.
        return usable

    # Nothing configured or everything invalid. Offer the wizard.
    if not can_prompt:
        hint = (
            "No valid API key found.\n"
            "Copy .env.example to .env and set GEMINI_API_KEY and/or OPENAI_API_KEY, "
            "or run `python agent.py` in an interactive terminal to be prompted."
        )
        if problems:
            hint += "\nIssues:\n  " + "\n  ".join(f"{n}: {m}" for n, m in problems)
        raise SystemExit(hint)

    _print(console, "\n[bold]First-run setup[/] — let's configure at least one API key.\n")
    for name, (env_var, validator, label, url) in VALIDATORS.items():
        if name in usable:
            continue
        _print(console, f"[bold]{label}[/]  (get a key: {url})")
        try:
            entered = input(f"  {env_var} (leave blank to skip): ").strip()
        except (EOFError, KeyboardInterrupt):
            _print(console, "\naborted.")
            raise SystemExit(1)
        if not entered:
            continue
        ok, message = validator(entered)
        if ok:
            _write_env_var(env_var, entered)
            usable.add(name)  # type: ignore[arg-type]
            _print(console, f"  [green]✓ saved to {ENV_PATH}[/] ({message})\n")
        else:
            _print(console, f"  [red]✗ rejected[/]: {message}\n")

    if not usable:
        raise SystemExit(
            "No valid API key was configured. Re-run the CLI when you have one."
        )
    return usable


def _present_providers() -> set[ProviderName]:
    """Used when setup is skipped: trust whatever is in the env."""
    out: set[ProviderName] = set()
    for name, (env_var, *_rest) in VALIDATORS.items():
        if os.getenv(env_var):
            out.add(name)  # type: ignore[arg-type]
    return out


def _print(console, message: str) -> None:
    if console is not None:
        console.print(message)
    else:
        # Strip rich markup for plain stdout.
        import re
        print(re.sub(r"\[/?[^\]]+\]", "", message))
