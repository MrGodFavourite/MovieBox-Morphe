"""Builds MovieBox Miku from naitiktuxx/mikupatches and publishes it as its own release."""

from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

import requests

from builder import build_tool, sign_universal
from github_api import _api_headers, get_last_built_state, publish_release
from uptodown import EXPECTED_SIGNER_SHA256, _HttpClient

MIKU_REPO = "naitiktuxx/mikupatches"
PACKAGE = "com.community.newroom"
SRC = "work/mikupatches"
STATE_RE = re.compile(r"<!--\s*miku-state:\s*(\{.*?\})\s*-->", re.DOTALL)
# Skipped on purpose: it deletes the 32-bit libraries, and we ship a universal APK.
SKIP_PATCHES = ["optimize_arm64_size"]
FATAL_LOG_LINES = ("Hook script failed", "Patch overlay source not found")
METADATA_BRANCH = "miku-metadata"


def retarget_updater(own_repo: str) -> str:
    """Point Miku's in-app update check and website buttons at our repo. Returns the metadata URL."""
    repo_url = f"https://github.com/{own_repo}"
    metadata = f"https://raw.githubusercontent.com/{own_repo}/{METADATA_BRANCH}/latest.json"
    author = "naitiktuxx/miku-release"
    # The app's three update sources all read our one metadata file.
    swaps = [
        (f"https://raw.githubusercontent.com/{author}/metadata/latest.json", metadata),
        (f"https://api.github.com/repos/{author}/releases/latest", metadata),
        (f"https://github.com/{author}/releases/latest", metadata),
        (f"https://github.com/{author}/releases/tag/", f"{repo_url}/releases/tag/miku-"),
        ("https://naitiktuxx.github.io/mikupatches/", f"{repo_url}/releases?q=Miku"),
        ("naitiktuxx.github.io/mikupatches", f"github.com/{own_repo}"),
        ("naitiktuxx.github.io", "github.com"),
        (r"\u2022 naitiktuxx", r"\u2022 " + own_repo.split("/")[0]),
    ]
    seen = set()
    for path in glob.glob(f"{SRC}/patches/{PACKAGE}/**/*", recursive=True):
        if not path.endswith((".smali", ".xml", ".py")):
            continue
        with open(path, encoding="utf-8") as fh:
            old = text = fh.read()
        for find, replace in swaps:
            if find in text:
                seen.add(find)
                text = text.replace(find, replace)
        if text != old:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
    missing = [find for find, _ in swaps[:5] if find not in seen]
    if missing:
        raise RuntimeError(f"Miku's update links changed upstream, not found: {missing}")
    return metadata


def publish_metadata(own_repo: str, data: dict) -> None:
    """Write latest.json to the metadata branch, creating the branch on first use."""
    api = f"https://api.github.com/repos/{own_repo}"

    def call(method: str, path: str, ok: tuple = (200, 201), **kwargs):
        resp = requests.request(method, api + path, headers=_api_headers(), timeout=60, **kwargs)
        if resp.status_code not in ok:
            raise RuntimeError(f"GitHub {method} {path} failed: {resp.status_code} {resp.text[:200]}")
        return resp

    if call("GET", f"/git/ref/heads/{METADATA_BRANCH}", ok=(200, 404)).status_code == 404:
        default = call("GET", "").json()["default_branch"]
        sha = call("GET", f"/git/ref/heads/{default}").json()["object"]["sha"]
        call("POST", "/git/refs", json={"ref": f"refs/heads/{METADATA_BRANCH}", "sha": sha})
    old = call("GET", f"/contents/latest.json?ref={METADATA_BRANCH}", ok=(200, 404))
    body = {
        "message": f"Miku {data['version']}",
        "branch": METADATA_BRANCH,
        "content": base64.b64encode(json.dumps(data).encode()).decode(),
    }
    if old.status_code == 200:
        body["sha"] = old.json()["sha"]
    call("PUT", "/contents/latest.json", json=body)


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", SRC, *args], check=True, capture_output=True, text=True).stdout.strip()


def clone_patches() -> tuple[str, str]:
    """Clone the patch repo; return (commit, hash of only the files that affect MovieBox)."""
    shutil.rmtree(SRC, ignore_errors=True)
    subprocess.run(["git", "clone", "--depth=1", f"https://github.com/{MIKU_REPO}", SRC], check=True)
    trees = [git("rev-parse", f"HEAD:{p}") for p in (f"patches/{PACKAGE}", "mikupatches", "build.py")]
    return git("rev-parse", "HEAD"), hashlib.sha256("".join(trees).encode()).hexdigest()


def download_stock(url: str) -> str:
    folder = "work/miku-stock"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    if "mega.nz" in url:
        subprocess.run(["megatools", "dl", "--path", folder, url], check=True)
    else:
        _HttpClient().download_file(url, f"{folder}/stock.apk")
    files = glob.glob(f"{folder}/*")
    if len(files) != 1 or not files[0].lower().endswith(".apk"):
        raise RuntimeError(f"Expected one .apk from {url}, got: {files}")
    return files[0]


def signer_of(apk: str) -> str:
    res = subprocess.run(
        [build_tool("apksigner"), "verify", "--print-certs", apk], capture_output=True, text=True, errors="replace"
    )
    digests = re.findall(r"certificate SHA-256 digest:\s*([0-9a-f]{64})", res.stdout)
    if res.returncode != 0 or not digests:
        raise RuntimeError(f"Stock APK has no valid signature: {res.stderr.strip()}")
    return digests[0]


def run_patcher(stock: str, version_name: str, version_code: str) -> str:
    """Run mikupatches' own build.py without our tokens or keystore passwords in its environment."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "GH_", "KEYSTORE_"))}
    env.update(MIKU_VERSION_NAME=version_name, MIKU_VERSION_CODE=version_code)
    cmd = [
        sys.executable, "-u", "build.py", os.path.abspath(stock), "-a", PACKAGE,
        "--skip-patches", ",".join(SKIP_PATCHES), "--arch", "universal", "-O", "apk",
        "--keep-staging", "--no-color", "-y",
    ]
    log = []
    with subprocess.Popen(cmd, cwd=SRC, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as proc:
        for line in proc.stdout:
            print(line, end="")
            log.append(line)
    failed = [line.strip() for line in log if any(m in line for m in FATAL_LOG_LINES)]
    if proc.returncode != 0 or failed:
        raise RuntimeError(f"mikupatches build failed (exit {proc.returncode}): {failed[:5]}")
    apk = f"{SRC}/build_staging/staged_base.apk"
    if not os.path.exists(apk) or glob.glob(f"{SRC}/build_staging/bundle/split_*.apk"):
        raise RuntimeError("No single patched APK was produced.")
    return apk


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-release", action="store_true")
    parser.add_argument("--apk-url", default="")
    args = parser.parse_args()

    commit, patch_hash = clone_patches()
    own_repo = os.environ.get("GITHUB_REPOSITORY") or "MrGodFavourite/MovieBox-Morphe"
    last = get_last_built_state(own_repo, STATE_RE) or {}
    if last.get("patch_hash") == patch_hash and not (args.force or args.apk_url):
        print("[DONE] MovieBox Miku patches unchanged. Skipping.")
        return 0

    with open(f"{SRC}/patches/{PACKAGE}/config.json", encoding="utf-8") as fh:
        config = json.load(fh)
    version = config["target_version_name"]  # the patches decide the version
    stock = download_stock(args.apk_url or config["apkmirror_url"])

    signer = signer_of(stock)
    print(f"Stock APK signer SHA-256: {signer}")
    if last.get("signer") and last["signer"] != signer:
        raise RuntimeError(f"Stock APK signer changed ({last['signer']} -> {signer}). Refusing to publish.")

    # Our own app version, so the in-app updater compares against our releases.
    app_version = f"3.{os.environ.get('GITHUB_RUN_NUMBER', '0')}"
    version_code = str(900_000_000 + (int(time.time()) - 1_767_225_600) // 10)
    retarget_updater(own_repo)
    patched = run_patcher(stock, app_version, version_code)
    with zipfile.ZipFile(patched) as apk:
        abis = sorted({n.split("/")[1] for n in apk.namelist() if n.startswith("lib/")})
    universal = {"arm64-v8a", "armeabi-v7a"} <= set(abis)
    if not universal:
        print(f"[WARN] APK is not universal, it only has: {abis}")

    short = commit[:7]
    tag = f"miku-v{app_version}"
    output = sign_universal(patched, f"work/MovieBox-Miku-v{app_version}")
    if not args.no_release:
        match = "matches" if signer == EXPECTED_SIGNER_SHA256 else "does NOT match"
        state = json.dumps({"patch_hash": patch_hash, "signer": signer}, separators=(",", ":"))
        notes = (
            f"**MovieBox Miku**, patched with [{MIKU_REPO}@{short}](https://github.com/{MIKU_REPO}/commit/{commit}).\n\n"
            f"- **App version:** `{app_version}`\n"
            f"- **Base MovieBox version:** `{version}`\n"
            f"- **CPU:** {', '.join(abis) or 'any'}\n"
            f"- **Stock APK signer:** `{signer}` ({match} the known MovieBox certificate)\n\n"
            f"<!-- miku-state: {state} -->"
        )
        publish_release(tag, [output], title=f"MovieBox Miku v{app_version} (MovieBox {version})",
                        notes=notes, latest=False)
        publish_metadata(own_repo, {"version": app_version, "tag_name": tag, "name": tag,
                                    "version_code": version_code, "draft": False})
    print(f"[DONE] {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
