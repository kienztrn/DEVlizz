"""CLI entry-point for the YupVid bulk video downloader."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .client import AuthError, YupVidClient
from .downloader import BulkDownloader

console = Console()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="yupvid-dl",
        description="YupVid bulk video downloader — download rendered videos from yupvid.com",
    )
    sub = p.add_subparsers(dest="command", required=True)

    # ── login ───────────────────────────────────────────────────
    login_p = sub.add_parser("login", help="Authenticate and save session")
    login_p.add_argument("--email", required=True, help="YupVid account email")
    login_p.add_argument("--password", required=True, help="YupVid account password")

    # ── me ──────────────────────────────────────────────────────
    sub.add_parser("me", help="Show current user info")

    # ── list ────────────────────────────────────────────────────
    list_p = sub.add_parser("list", help="List all projects")
    list_p.add_argument(
        "--status",
        default=None,
        help="Filter by render status (e.g. rendered, idle, queued)",
    )

    # ── download ────────────────────────────────────────────────
    dl_p = sub.add_parser("download", help="Download videos (bulk)")
    dl_p.add_argument(
        "--ids",
        nargs="*",
        default=None,
        help="Specific project IDs to download (omit for all)",
    )
    dl_p.add_argument(
        "--status",
        default=None,
        help="Only download projects with this render status",
    )
    dl_p.add_argument(
        "-o", "--output",
        default="./downloads",
        help="Output directory (default: ./downloads)",
    )
    dl_p.add_argument(
        "-w", "--workers",
        type=int,
        default=3,
        help="Concurrent download workers (default: 3)",
    )
    dl_p.add_argument(
        "--retries",
        type=int,
        default=2,
        help="Retry count per download (default: 2)",
    )

    # ── auth options (global) ───────────────────────────────────
    for sp in (list_p, dl_p):
        sp.add_argument("--email", default=None, help="YupVid email")
        sp.add_argument("--password", default=None, help="YupVid password")
        sp.add_argument("--cookie", default=None, help="Session cookie value")

    return p


def _make_client(args: argparse.Namespace) -> YupVidClient:
    return YupVidClient(
        email=getattr(args, "email", None),
        password=getattr(args, "password", None),
        session_cookie=getattr(args, "cookie", None),
    )


def cmd_login(args: argparse.Namespace) -> None:
    client = YupVidClient(email=args.email, password=args.password)
    try:
        cookie = client.login()
        client.save_session()
        console.print(f"[bold green]Login successful![/bold green]")
        console.print(f"Session saved to [cyan]~/.yupvid_session[/cyan]")
        user = client.me().get("user", {})
        console.print(
            f"  Name: {user.get('name')}  |  "
            f"Plan: {user.get('planTier')}  |  "
            f"Credits: {user.get('creditBalance')}"
        )
    except AuthError as exc:
        console.print(f"[bold red]Login failed:[/bold red] {exc}")
        sys.exit(1)
    finally:
        client.close()


def cmd_me(args: argparse.Namespace) -> None:
    client = _make_client(args)
    try:
        client.ensure_auth()
        data = client.me()
        user = data.get("user", {})

        table = Table(title="YupVid Account")
        table.add_column("Field", style="bold")
        table.add_column("Value")
        table.add_row("ID", user.get("id", "—"))
        table.add_row("Name", user.get("name", "—"))
        table.add_row("Email", user.get("email", "—"))
        table.add_row("Plan", user.get("planTier", "—"))
        table.add_row("Credits", str(user.get("creditBalance", "—")))
        table.add_row("Watermark", str(user.get("watermarkEnabled", "—")))
        console.print(table)
    except AuthError as exc:
        console.print(f"[bold red]Auth error:[/bold red] {exc}")
        sys.exit(1)
    finally:
        client.close()


def cmd_list(args: argparse.Namespace) -> None:
    client = _make_client(args)
    try:
        client.ensure_auth()
        projects = client.list_all_projects()

        if args.status:
            projects = [
                p
                for p in projects
                if p.get("renderStatus", "").lower() == args.status.lower()
            ]

        if not projects:
            console.print("[yellow]No projects found.[/yellow]")
            return

        table = Table(title=f"Projects ({len(projects)})")
        table.add_column("ID", style="dim")
        table.add_column("Name")
        table.add_column("Status")
        table.add_column("Language")
        table.add_column("Created")

        for p in projects:
            status = p.get("renderStatus", "—")
            style = "green" if status == "rendered" else "yellow"
            table.add_row(
                p.get("id", "—"),
                p.get("projectName") or p.get("name") or "—",
                f"[{style}]{status}[/{style}]",
                p.get("language", "—"),
                p.get("createdAt", "—")[:10],
            )

        console.print(table)
    except AuthError as exc:
        console.print(f"[bold red]Auth error:[/bold red] {exc}")
        sys.exit(1)
    finally:
        client.close()


def cmd_download(args: argparse.Namespace) -> None:
    client = _make_client(args)
    try:
        client.ensure_auth()
        dl = BulkDownloader(
            client=client,
            output_dir=Path(args.output),
            max_workers=args.workers,
            retry_count=args.retries,
        )
        results = dl.download_all(
            project_ids=args.ids,
            status_filter=args.status,
        )
        failed = [r for r in results if not r.success]
        if failed:
            sys.exit(1)
    except AuthError as exc:
        console.print(f"[bold red]Auth error:[/bold red] {exc}")
        sys.exit(1)
    finally:
        client.close()


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        "login": cmd_login,
        "me": cmd_me,
        "list": cmd_list,
        "download": cmd_download,
    }
    handler = dispatch.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
