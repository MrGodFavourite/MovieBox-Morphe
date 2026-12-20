"""Morphe CLI metadata extraction for MovieBox (com.community.oneroom)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from typing import Any

PACKAGE_NAME = "com.community.oneroom"


def extract_patches_metadata(cli_path: str, mpp_path: str) -> list[dict[str, Any]]:
    """Run `morphe-cli list-patches` and parse patch names and compatible packages/versions."""
    cmd = ["java", "-jar", cli_path, "list-patches", f"--patches={mpp_path}", "-p", "-v"]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"morphe-cli list-patches failed:\n{result.stdout}\n{result.stderr}")

    patches: list[dict[str, Any]] = []
    current_patch: dict[str, Any] | None = None
    current_pkg: dict[str, Any] | None = None
    in_versions = False

    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("Index:"):
            current_patch = {"name": "", "compatiblePackages": []}
            patches.append(current_patch)
            current_pkg = None
            in_versions = False
        elif line.startswith("Name:") and current_patch is not None:
            current_patch["name"] = line.split("Name:", 1)[1].strip()
        elif line.startswith("Package name:") and current_patch is not None:
            pkg_name = line.split("Package name:", 1)[1].strip()
            current_pkg = {"name": pkg_name, "versions": []}
            current_patch["compatiblePackages"].append(current_pkg)
            in_versions = False
        elif line.startswith("Compatible versions:"):
            in_versions = True
        elif in_versions and current_pkg is not None:
            if line[0].isdigit():
                current_pkg["versions"].append(line)
            else:
                in_versions = False

    if not patches:
        raise RuntimeError("Could not parse any patches from morphe-cli list-patches output.")
    return patches


def _version_sort_key(version: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", version)]


def get_moviebox_versions(patches_list: list[dict[str, Any]], package_name: str = PACKAGE_NAME) -> list[str]:
    """Return supported MovieBox versions sorted newest-first."""
    versions: set[str] = set()
    for patch in patches_list:
        for pkg in patch.get("compatiblePackages", []):
            if pkg.get("name") == package_name:
                versions.update(pkg.get("versions", []))
    return sorted(versions, key=_version_sort_key, reverse=True)


def get_moviebox_patches_for_version(
    patches_list: list[dict[str, Any]],
    version: str,
    package_name: str = PACKAGE_NAME,
) -> list[str]:
    """Return ALL MovieBox-specific patch names compatible with `version`."""
    selected: list[str] = []
    for patch in patches_list:
        name = patch.get("name", "").strip()
        if not name:
            continue
        for pkg in patch.get("compatiblePackages", []):
            if pkg.get("name") == package_name:
                compat_versions = pkg.get("versions", [])
                if not compat_versions or version in compat_versions:
                    selected.append(name)
                break
    return sorted(set(selected))


def compute_moviebox_metadata_hash(patches_list: list[dict[str, Any]], package_name: str = PACKAGE_NAME) -> str:
    """Compute a deterministic SHA-256 hash of MovieBox patch names and supported versions."""
    mb_entries = []
    for patch in patches_list:
        for pkg in patch.get("compatiblePackages", []):
            if pkg.get("name") == package_name:
                mb_entries.append({
                    "name": patch.get("name", ""),
                    "versions": sorted(pkg.get("versions", [])),
                })
                break
    mb_entries.sort(key=lambda x: x["name"])
    payload = json.dumps(mb_entries, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
