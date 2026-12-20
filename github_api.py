"""GitHub API helpers for release tracking, MovieBox change detection, and publishing."""

from __future__ import annotations

import json
import os
import re
import subprocess
from typing import Any

import requests

UPSTREAM_REPO = "hxreborn/morphe-patches"
STATE_MARKER_RE = re.compile(r"<!--\s*moviebox-state:\s*(\{.*?\})\s*-->", re.DOTALL)

# Files in hxreborn/morphe-patches that affect MovieBox (com.community.oneroom)
MOVIEBOX_PATH_PREFIXES = (
    "patches/src/main/kotlin/app/morphe/patches/moviebox/",
    "extensions/moviebox/",
    "patches/src/main/resources/moviebox/",
    "patches/src/main/kotlin/app/morphe/patches/shared/misc/ijiami/",
)

APP_COMPAT_PATH = "patches/src/main/kotlin/app/morphe/patches/shared/compat/AppCompatibilities.kt"


def _api_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "moviebox-morphe-apk-builder",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def get_latest_upstream_release(
    repo: str = UPSTREAM_REPO,
    tag: str | None = None,
    include_prereleases: bool = False,
) -> dict[str, Any]:
    """Return the target (or latest stable) GitHub release that contains a .mpp asset."""
    if tag:
        url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
        resp = requests.get(url, headers=_api_headers(), timeout=60)
        resp.raise_for_status()
        rel = resp.json()
        if not any(a.get("name", "").endswith(".mpp") for a in rel.get("assets", [])):
            raise RuntimeError(f"Upstream release {tag} in {repo} has no .mpp asset.")
        return rel

    url = f"https://api.github.com/repos/{repo}/releases?per_page=30"
    resp = requests.get(url, headers=_api_headers(), timeout=60)
    resp.raise_for_status()
    releases = resp.json()

    for rel in releases:
        if rel.get("draft"):
            continue
        if not include_prereleases and rel.get("prerelease"):
            continue
        if any(a.get("name", "").endswith(".mpp") for a in rel.get("assets", [])):
            return rel

    raise RuntimeError(f"No suitable release with a .mpp asset found in {repo}.")


def get_last_built_state(own_repo: str) -> dict[str, Any] | None:
    """Inspect the latest release in our own repository to find the last built upstream tag."""
    if not own_repo:
        return None

    url = f"https://api.github.com/repos/{own_repo}/releases?per_page=10"
    resp = requests.get(url, headers=_api_headers(), timeout=60)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    releases = resp.json()

    for rel in releases:
        if rel.get("draft"):
            continue
        body = rel.get("body") or ""
        match = STATE_MARKER_RE.search(body)
        if match:
            try:
                data = json.loads(match.group(1))
                data.setdefault("upstream_tag", rel.get("tag_name"))
                return data
            except json.JSONDecodeError:
                pass
        return {
            "upstream_tag": rel.get("tag_name"),
            "app_version": None,
            "metadata_hash": None,
        }

    return None


def _is_moviebox_phone_commit(message: str) -> bool:
    first_line = (message or "").splitlines()[0].lower()
    if "moviebox" not in first_line and "oneroom" not in first_line:
        return False
    # Ignore commits explicitly scoped only to MovieBox TV
    if re.search(r"moviebox[\s_-]*tv", first_line) and not re.search(r"moviebox(?!\s*tv|[_-]tv)", first_line):
        return False
    return True


def _compat_diff_touches_moviebox(patch_text: str) -> bool:
    if not patch_text:
        return False
    return "com.community.oneroom" in patch_text or bool(re.search(r"MOVIEBOX(?!_TV)", patch_text))


def check_moviebox_changes(
    base_tag: str,
    head_tag: str,
    repo: str = UPSTREAM_REPO,
) -> tuple[bool | None, list[str]]:
    """
    Compare two upstream tags via the GitHub Compare API to determine whether
    MovieBox (phone, com.community.oneroom) patches changed.

    Returns:
      (True, reasons)  -> MovieBox definitely changed
      (False, [])      -> MovieBox definitely did NOT change
      (None, reasons)  -> Uncertain (truncated diff or API error); caller should fall back to .mpp hash check
    """
    url = f"https://api.github.com/repos/{repo}/compare/{base_tag}...{head_tag}"
    try:
        resp = requests.get(url, headers=_api_headers(), timeout=60)
        if resp.status_code != 200:
            return None, [f"Compare API returned HTTP {resp.status_code}"]
        data = resp.json()
    except Exception as exc:
        return None, [f"Compare API error: {exc}"]

    files = data.get("files") or []
    commits = data.get("commits") or []
    reasons: list[str] = []

    for f in files:
        filename = f.get("filename", "")
        if filename.startswith(MOVIEBOX_PATH_PREFIXES):
            reasons.append(f"file:{filename}")
        elif filename == APP_COMPAT_PATH and _compat_diff_touches_moviebox(f.get("patch", "")):
            reasons.append(f"compat:{filename}")

    for c in commits:
        msg = (c.get("commit") or {}).get("message", "")
        if _is_moviebox_phone_commit(msg):
            sha = (c.get("sha") or "")[:7]
            summary = msg.splitlines()[0].strip()
            reasons.append(f"commit:{sha} {summary}")

    if reasons:
        return True, reasons

    # GitHub Compare API caps files at 300; if hit, fall back to .mpp metadata hash check
    if len(files) >= 300 or data.get("status") == "diverged":
        return None, [f"Compare diff too large or diverged ({len(files)} files)"]

    return False, []


def download_release_asset(
    repo: str,
    asset_regex: str,
    dest_path: str,
    tag: str | None = None,
    include_prereleases: bool = False,
) -> dict[str, Any]:
    """Download a matching asset from a GitHub release."""
    if tag:
        url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
        resp = requests.get(url, headers=_api_headers(), timeout=60)
        resp.raise_for_status()
        releases = [resp.json()]
    else:
        url = f"https://api.github.com/repos/{repo}/releases?per_page=20"
        resp = requests.get(url, headers=_api_headers(), timeout=60)
        resp.raise_for_status()
        releases = [
            r for r in resp.json()
            if not r.get("draft") and (include_prereleases or not r.get("prerelease"))
        ]

    pattern = re.compile(asset_regex)
    for rel in releases:
        for asset in rel.get("assets", []):
            if pattern.search(asset.get("name", "")):
                dl_url = asset["browser_download_url"]
                os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
                with requests.get(dl_url, headers=_api_headers(), stream=True, timeout=180) as r:
                    r.raise_for_status()
                    with open(dest_path, "wb") as fh:
                        for chunk in r.iter_content(chunk_size=65536):
                            if chunk:
                                fh.write(chunk)
                return rel

    raise RuntimeError(f"No asset matching /{asset_regex}/ found in {repo} (tag={tag or 'latest'}).")


def publish_release(
    tag: str,
    apk_path: str,
    title: str,
    notes: str,
    prerelease: bool = False,
) -> None:
    """Create or update a GitHub Release using the `gh` CLI."""
    view = subprocess.run(["gh", "release", "view", tag], capture_output=True, text=True)
    if view.returncode == 0:
        print(f"  -> Release {tag} already exists; updating asset and notes...")
        subprocess.run(["gh", "release", "upload", tag, apk_path, "--clobber"], check=True)
        subprocess.run(["gh", "release", "edit", tag, "--title", title, "--notes", notes], check=True)
        return

    cmd = ["gh", "release", "create", tag, apk_path, "--title", title, "--notes", notes]
    if prerelease:
        cmd.append("--prerelease")
    subprocess.run(cmd, check=True)
