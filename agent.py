"""CLI entry point for the multi-provider tool-using agent."""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime

from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from onboarding import ensure_configured
from providers import PROVIDERS
from session import Session, latest_session, list_sessions, load_session, new_session
from tools import TOOLS, get_policy, get_tool

console = Console()


def make_tool_handler(auto_approve: bool):
    def handler(name: str, args: dict) -> str:
        fn = get_tool(name)
        if fn is None:
            return f"ERROR: unknown tool {name}"

        console.print(
            Panel.fit(
                f"[bold cyan]tool[/]: {name}\n[bold cyan]args[/]: {args}",
                border_style="cyan",
            )
        )

        policy_fn = get_policy(name)
        if policy_fn and not auto_approve:
            decision = policy_fn(args)
            if decision == "deny":
                return f"ERROR: tool call blocked by policy (tool={name})"
            if decision == "ask":
                console.print(f"[yellow]Tool[/] [bold]{name}[/] needs approval")
                ans = input("Approve? [y/N] ").strip().lower()
                if ans != "y":
                    return "ERROR: user denied tool call"

        try:
            result = fn(args)
        except Exception as e:  # noqa: BLE001
            result = f"ERROR: tool raised exception: {e}"

        preview = result if len(result) < 600 else result[:600] + "\n... [truncated]"
        console.print(Panel(preview, title=f"{name} result", border_style="green"))
        return result

    return handler


def choose_provider(preferred: str | None, usable: set[str]) -> str:
    if preferred:
        if preferred not in usable:
            sys.exit(
                f"Provider '{preferred}' is not configured or its key is invalid. "
                f"Available: {sorted(usable) or 'none'}"
            )
        return preferred
    if "gemini" in usable:
        return "gemini"
    if "openai" in usable:
        return "openai"
    sys.exit("No usable provider. Run `python agent.py --setup` to configure keys.")


def cmd_sessions_list() -> None:
    table = Table(title="Sessions", show_lines=False)
    table.add_column("id", style="cyan")
    table.add_column("provider")
    table.add_column("created")
    table.add_column("msgs", justify="right")
    table.add_column("tokens (in/out)", justify="right")
    table.add_column("cost ($)", justify="right")
    for s in list_sessions():
        table.add_row(
            s.id, s.provider,
            datetime.fromtimestamp(s.created).strftime("%Y-%m-%d %H:%M"),
            str(len(s.messages)),
            f"{s.total_input_tokens}/{s.total_output_tokens}",
            f"{s.total_cost_usd:.4f}",
        )
    console.print(table)


def resolve_session(args, provider: str) -> Session:
    if args.resume:
        return load_session(args.resume)
    if args.continue_:
        latest = latest_session(provider=provider)
        if latest:
            console.print(f"[dim]Continuing session {latest.id}[/]")
            return latest
        console.print("[yellow]No prior session found; starting a new one.[/]")
    return new_session(provider)


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Multi-provider AI agent CLI")
    parser.add_argument("--provider", choices=["gemini", "openai"])
    parser.add_argument("--yes", action="store_true", help="Auto-approve all tool calls")
    parser.add_argument("--no-stream", action="store_true", help="Disable token streaming")
    parser.add_argument("--continue", dest="continue_", action="store_true",
                        help="Continue the most recent session for this provider")
    parser.add_argument("--resume", metavar="ID", help="Resume a specific session by ID")
    parser.add_argument("--list-sessions", action="store_true", help="List saved sessions and exit")
    parser.add_argument("--json", action="store_true",
                        help="Machine-readable single-shot output (prints JSON on stdout)")
    parser.add_argument("--setup", action="store_true",
                        help="Force-run the interactive API key setup wizard and exit")
    parser.add_argument("prompt", nargs="*", help="Single-shot prompt. Omit for interactive.")
    args = parser.parse_args()

    if args.list_sessions:
        cmd_sessions_list()
        return

    if args.setup:
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("OPENAI_API_KEY", None)
        usable = ensure_configured(interactive=True, console=console)
        console.print(f"[green]Done.[/] Configured providers: {', '.join(sorted(usable)) or 'none'}")
        return

    usable = ensure_configured(interactive=not args.json, console=console)
    provider = choose_provider(args.provider, usable)
    run = PROVIDERS[provider]
    handler = make_tool_handler(args.yes)
    session = resolve_session(args, provider)

    if session.provider != provider:
        sys.exit(
            f"session {session.id} was created with provider={session.provider}, "
            f"cannot run with {provider}"
        )

    stream = not args.no_stream and not args.json

    if not args.json:
        console.print(
            Panel.fit(
                f"[bold]AI Agent[/]  provider=[magenta]{provider}[/]  "
                f"session=[cyan]{session.id}[/]  stream={'on' if stream else 'off'}\n"
                f"tools=[green]{len(TOOLS)}[/]",
                border_style="magenta",
            )
        )

    def one_turn(prompt: str) -> None:
        t0 = time.time()
        result = run(prompt, handler, session, stream=stream)
        elapsed = time.time() - t0

        if args.json:
            import json as _json
            sys.stdout.write(_json.dumps({
                "session_id": session.id,
                "provider": provider,
                "answer": result.answer,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "cost_usd": result.cost_usd,
                "elapsed_s": round(elapsed, 2),
            }) + "\n")
            return

        if not stream:
            console.print(Panel(Markdown(result.answer), title="agent", border_style="bold blue"))
        stats = (
            f"[dim]tokens: {result.input_tokens} in / {result.output_tokens} out · "
            f"cost: ${result.cost_usd:.4f} · time: {elapsed:.1f}s · "
            f"session total: ${session.total_cost_usd:.4f}[/]"
        )
        console.print(stats)

    if args.prompt:
        one_turn(" ".join(args.prompt))
        return

    if not args.json:
        console.print("Type your message. Ctrl-C or empty line to exit.\n")
    while True:
        try:
            user_input = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nbye.")
            return
        if not user_input:
            return
        one_turn(user_input)


if __name__ == "__main__":
    main()
