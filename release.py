"""Publishes one GitHub Release holding both apps: MovieBox Morphe and MovieBox Miku."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys

import requests

from github_api import _api_headers, publish_release

PARTS = "parts"  # downloaded build results
APPS = {
    "morphe": ("MovieBox Morphe", re.compile(r"(MovieBox-Morphe-|-morphe-).*\.apk$")),
    "miku": ("MovieBox Miku", re.compile(r"MovieBox-Miku-.*\.apk$")),
}


def save_part(app: str, apks: list[str], notes: str, **extra) -> None:
    """Called by a build script: hand its APK and notes over to the release job."""
    folder = f"out/{app}"
    os.makedirs(folder, exist_ok=True)
    for apk in apks:
        shutil.copy(apk, folder)
    with open(f"{folder}/part.json", "w", encoding="utf-8") as fh:
        json.dump({"files": [os.path.basename(a) for a in apks], "notes": notes, **extra}, fh)


def new_part(app: str) -> dict | None:
    folder = f"{PARTS}/{app}"
    if not os.path.exists(f"{folder}/part.json"):
        return None
    with open(f"{folder}/part.json", encoding="utf-8") as fh:
        part = json.load(fh)
    part["files"] = [f"{folder}/{name}" for name in part["files"]]
    return part


def previous_part(app: str, releases: list[dict]) -> dict | None:
    """This app was not rebuilt: reuse its APK and notes from the newest release that has it."""
    pattern = APPS[app][1]
    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        assets = [a for a in rel.get("assets", []) if pattern.search(a["name"])]
        if not assets:
            continue
        body = (rel.get("body") or "").replace("\r\n", "\n")
        section = re.search(rf"<!-- begin:{app} -->\n(.*?)\n<!-- end:{app} -->", body, re.DOTALL)
        os.makedirs(f"{PARTS}/previous", exist_ok=True)
        path = f"{PARTS}/previous/{assets[0]['name']}"
        with requests.get(assets[0]["browser_download_url"], stream=True, timeout=300) as resp:
            resp.raise_for_status()
            with open(path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    fh.write(chunk)
        return {"files": [path], "notes": section.group(1) if section else body}
    return None


def main() -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    parts = {app: new_part(app) for app in APPS}
    if not any(parts.values()):
        print("[DONE] Nothing new was built. No release.")
        return 0

    resp = requests.get(f"https://api.github.com/repos/{repo}/releases?per_page=100",
                        headers=_api_headers(), timeout=60)
    resp.raise_for_status()
    releases = resp.json()
    new_miku = parts["miku"]
    for app in APPS:
        parts[app] = parts[app] or previous_part(app, releases)

    tag = f"moviebox-{os.environ['GITHUB_RUN_NUMBER']}"
    files, links, sections, names = [], [], [], []
    for app, (name, _) in APPS.items():
        part = parts[app]
        if not part:
            continue
        names.append(name.split()[-1])
        files += part["files"]
        for path in part["files"]:
            url = f"https://github.com/{repo}/releases/download/{tag}/{os.path.basename(path)}"
            links.append(f"### [⬇️ Download {name}]({url})")
        sections.append(f"## {name}\n<!-- begin:{app} -->\n{part['notes']}\n<!-- end:{app} -->")

    prerelease = any(p and p.get("prerelease") for p in parts.values())
    publish_release(tag, files, title=f"MovieBox ({' + '.join(names)})",
                    notes="\n\n".join(links + sections), prerelease=prerelease, latest=not prerelease)

    if new_miku:
        from miku import publish_metadata  # only after the download is live

        publish_metadata(repo, new_miku["metadata"])
    print(f"[DONE] Published {tag}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
