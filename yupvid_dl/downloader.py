"""Bulk download orchestrator for YupVid videos."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table

from .client import AuthError, YupVidClient

console = Console()


@dataclass
class DownloadResult:
    project_id: str
    project_name: str
    success: bool
    path: Path | None = None
    error: str | None = None
    size_bytes: int = 0


@dataclass
class BulkDownloader:
    """Download multiple YupVid project videos concurrently."""

    client: YupVidClient
    output_dir: Path = field(default_factory=lambda: Path("./downloads"))
    max_workers: int = 3
    retry_count: int = 2
    retry_delay: float = 2.0

    def download_all(
        self,
        *,
        project_ids: list[str] | None = None,
        status_filter: str | None = None,
    ) -> list[DownloadResult]:
        """Download videos for the given project IDs, or all projects.

        Parameters
        ----------
        project_ids:
            Explicit list of project IDs to download. If ``None``, all
            projects belonging to the user are downloaded.
        status_filter:
            Optional render-status filter (e.g. ``"rendered"``).
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)

        if project_ids:
            projects = self._resolve_projects(project_ids)
        else:
            projects = self._fetch_all_projects(status_filter)

        if not projects:
            console.print("[yellow]No projects found to download.[/yellow]")
            return []

        console.print(
            f"[bold green]Found {len(projects)} project(s) to download.[/bold green]"
        )

        results = self._bulk_download(projects)
        self._print_summary(results)
        return results

    # ── internal ────────────────────────────────────────────────────

    def _resolve_projects(
        self, ids: list[str]
    ) -> list[dict[str, Any]]:
        projects: list[dict[str, Any]] = []
        for pid in ids:
            try:
                data = self.client.get_project(pid)
                proj = data.get("project", data)
                projects.append(proj)
            except Exception as exc:
                console.print(
                    f"[red]Could not fetch project {pid}: {exc}[/red]"
                )
        return projects

    def _fetch_all_projects(
        self, status_filter: str | None
    ) -> list[dict[str, Any]]:
        with console.status("Fetching project list…"):
            all_projects = self.client.list_all_projects()

        if status_filter:
            all_projects = [
                p
                for p in all_projects
                if p.get("renderStatus", "").lower() == status_filter.lower()
            ]
        return all_projects

    def _bulk_download(
        self, projects: list[dict[str, Any]]
    ) -> list[DownloadResult]:
        results: list[DownloadResult] = []

        progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=console,
        )

        with progress:
            task = progress.add_task("Downloading…", total=len(projects))

            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                futures = {
                    pool.submit(self._download_one, proj): proj
                    for proj in projects
                }
                for future in as_completed(futures):
                    result = future.result()
                    results.append(result)
                    status = (
                        "[green]OK[/green]"
                        if result.success
                        else f"[red]FAIL: {result.error}[/red]"
                    )
                    progress.console.print(
                        f"  {result.project_name} — {status}"
                    )
                    progress.advance(task)

        return results

    def _download_one(self, project: dict[str, Any]) -> DownloadResult:
        pid = project.get("id", "unknown")
        name = project.get("projectName") or project.get("name") or pid

        for attempt in range(1, self.retry_count + 2):
            try:
                dest = self.output_dir / _safe_filename(name, pid)
                path = self.client.download_video(pid, dest)
                size = path.stat().st_size if path.exists() else 0
                return DownloadResult(
                    project_id=pid,
                    project_name=name,
                    success=True,
                    path=path,
                    size_bytes=size,
                )
            except AuthError:
                try:
                    self.client.login()
                except Exception:
                    pass
            except Exception as exc:
                if attempt <= self.retry_count:
                    time.sleep(self.retry_delay * attempt)
                    continue
                return DownloadResult(
                    project_id=pid,
                    project_name=name,
                    success=False,
                    error=str(exc),
                )

        return DownloadResult(
            project_id=pid,
            project_name=name,
            success=False,
            error="Max retries exceeded",
        )

    def _print_summary(self, results: list[DownloadResult]) -> None:
        ok = [r for r in results if r.success]
        fail = [r for r in results if not r.success]
        total_bytes = sum(r.size_bytes for r in ok)

        console.print()
        table = Table(title="Download Summary")
        table.add_column("Metric", style="bold")
        table.add_column("Value")
        table.add_row("Total projects", str(len(results)))
        table.add_row("Succeeded", f"[green]{len(ok)}[/green]")
        table.add_row("Failed", f"[red]{len(fail)}[/red]")
        table.add_row("Total size", _human_size(total_bytes))
        table.add_row("Output dir", str(self.output_dir.resolve()))
        console.print(table)

        if fail:
            console.print("\n[bold red]Failed downloads:[/bold red]")
            for r in fail:
                console.print(f"  • {r.project_name} ({r.project_id}): {r.error}")


def _safe_filename(name: str, pid: str) -> str:
    safe = "".join(c if c.isalnum() or c in " -_." else "_" for c in name)
    safe = safe.strip()[:80] or pid
    return f"{safe}_{pid[:8]}.mp4"


def _human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024  # type: ignore[assignment]
    return f"{n:.1f} TB"
