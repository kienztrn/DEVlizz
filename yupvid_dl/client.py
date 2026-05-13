"""YupVid API client with authentication and project management."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "https://yupvid.com"
SESSION_COOKIE = "newsvideo_session"
COOKIE_FILE = Path.home() / ".yupvid_session"


class AuthError(Exception):
    """Raised when authentication fails or session expires."""


class YupVidClient:
    """HTTP client for the YupVid API."""

    def __init__(
        self,
        *,
        email: str | None = None,
        password: str | None = None,
        session_cookie: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._email = email
        self._password = password
        self._session_cookie = session_cookie
        self._http = httpx.Client(
            base_url=BASE_URL,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "YupVid-Downloader/1.0"},
        )

    # ── auth ────────────────────────────────────────────────────────

    def login(self) -> str:
        """Authenticate with email/password and return the session cookie."""
        if not self._email or not self._password:
            raise AuthError("Email and password are required for login.")

        resp = self._http.post(
            "/api/auth/login",
            json={"email": self._email, "password": self._password},
        )
        if resp.status_code != 200:
            raise AuthError(f"Login failed: {resp.status_code} — {resp.text}")

        body = resp.json()
        if not body.get("ok"):
            raise AuthError(f"Login rejected: {body}")

        cookie = resp.cookies.get(SESSION_COOKIE)
        if not cookie:
            raise AuthError("Server did not return a session cookie.")

        self._session_cookie = cookie
        self._http.cookies.set(SESSION_COOKIE, cookie, domain="yupvid.com")
        return cookie

    def ensure_auth(self) -> None:
        """Make sure we have a valid session — login if needed."""
        if self._session_cookie:
            self._http.cookies.set(
                SESSION_COOKIE, self._session_cookie, domain="yupvid.com"
            )
            if self._check_session():
                return
        if self._email and self._password:
            self.login()
            return
        saved = self._load_saved_session()
        if saved:
            self._session_cookie = saved
            self._http.cookies.set(SESSION_COOKIE, saved, domain="yupvid.com")
            if self._check_session():
                return
        raise AuthError(
            "No valid session. Provide email/password or a session cookie."
        )

    def save_session(self) -> None:
        """Persist the current session cookie to disk."""
        if self._session_cookie:
            COOKIE_FILE.write_text(self._session_cookie)

    # ── user ────────────────────────────────────────────────────────

    def me(self) -> dict[str, Any]:
        """Return the authenticated user profile."""
        return self._get("/api/me")

    # ── projects ────────────────────────────────────────────────────

    def list_projects(
        self, *, take: int = 50, skip: int = 0
    ) -> dict[str, Any]:
        """Fetch a page of projects."""
        return self._get("/api/projects", params={"take": take, "skip": skip})

    def list_all_projects(self) -> list[dict[str, Any]]:
        """Iterate through all pages and return every project."""
        projects: list[dict[str, Any]] = []
        skip = 0
        take = 50
        while True:
            page = self.list_projects(take=take, skip=skip)
            batch = page.get("projects", [])
            projects.extend(batch)
            if not page.get("hasMore", False) or len(batch) == 0:
                break
            skip += take
        return projects

    def get_project(self, project_id: str) -> dict[str, Any]:
        """Fetch full details for a single project."""
        return self._get(f"/api/projects/{project_id}")

    # ── download ────────────────────────────────────────────────────

    def download_video(
        self,
        project_id: str,
        dest: Path,
        *,
        chunk_size: int = 1024 * 64,
    ) -> Path:
        """Download the rendered video for *project_id* into *dest*.

        If *dest* is a directory the file is named ``{project_id}.mp4``.
        Returns the final file path.
        """
        dest = Path(dest)
        if dest.is_dir():
            dest = dest / f"{project_id}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)

        resp = self._get_download(project_id)
        content_type = resp.headers.get("content-type", "")

        if "application/json" in content_type:
            body = resp.json()
            url = body.get("url") or body.get("downloadUrl") or body.get("videoUrl")
            if url:
                return self._stream_url(url, dest, chunk_size=chunk_size)
            raise RuntimeError(
                f"Download response has no URL: {json.dumps(body, indent=2)}"
            )

        if resp.status_code == 200 and (
            "video/" in content_type
            or "application/octet-stream" in content_type
            or "audio/" in content_type
        ):
            with open(dest, "wb") as f:
                f.write(resp.content)
            return dest

        raise RuntimeError(
            f"Unexpected download response ({resp.status_code}): "
            f"{content_type} — {resp.text[:500]}"
        )

    def get_download_url(self, project_id: str) -> str | None:
        """Return the CDN URL for the rendered video, or None."""
        project = self.get_project(project_id)
        proj = project.get("project", project)
        for key in ("videoUrl", "renderUrl", "outputUrl", "downloadUrl", "mediaUrl"):
            url = proj.get(key)
            if url and url.startswith("http"):
                return url
        scenes = proj.get("scenes", [])
        for scene in scenes:
            url = scene.get("mediaUrl")
            if url and url.startswith("http"):
                return url
        return None

    # ── internals ───────────────────────────────────────────────────

    def _check_session(self) -> bool:
        try:
            resp = self._http.get("/api/me")
            return resp.status_code == 200 and "user" in resp.json()
        except Exception:
            return False

    def _load_saved_session(self) -> str | None:
        if COOKIE_FILE.exists():
            token = COOKIE_FILE.read_text().strip()
            if token:
                return token
        return None

    def _get(self, path: str, **kwargs: Any) -> dict[str, Any]:
        resp = self._http.get(path, **kwargs)
        self._raise_for_auth(resp)
        resp.raise_for_status()
        return resp.json()

    def _get_download(self, project_id: str) -> httpx.Response:
        resp = self._http.get(
            "/api/projects/download", params={"id": project_id}
        )
        self._raise_for_auth(resp)
        return resp

    def _stream_url(
        self, url: str, dest: Path, *, chunk_size: int = 1024 * 64
    ) -> Path:
        with self._http.stream("GET", url) as stream:
            stream.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in stream.iter_bytes(chunk_size):
                    f.write(chunk)
        return dest

    def _raise_for_auth(self, resp: httpx.Response) -> None:
        if resp.status_code == 401:
            raise AuthError(
                "Session expired or invalid. Please re-authenticate."
            )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "YupVidClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
