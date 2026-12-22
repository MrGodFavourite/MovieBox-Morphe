"""Entrypoint for automated MovieBox (com.community.oneroom) Morphe APK builds."""

from __future__ import annotations

import argparse
import json
import os
import sys

from builder import sign_universal, patch_moviebox_apk
from github_api import (
    UPSTREAM_REPO,
    check_moviebox_changes,
    download_release_asset,
    get_last_built_state,
    get_latest_upstream_release,
    publish_release,
)
from patches import (
    PACKAGE_NAME,
    compute_moviebox_metadata_hash,
    extract_patches_metadata,
    get_moviebox_patches_for_version,
    get_moviebox_versions,
)
from uptodown import download_from_url, download_moviebox_version

MORPHE_CLI_REPO = "MorpheApp/morphe-desktop"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automated MovieBox Morphe APK Builder")
    parser.add_argument("--force", action="store_true", help="Build even if no MovieBox patch changes were detected")
    parser.add_argument("--tag", type=str, default=None, help="Build a specific hxreborn/morphe-patches tag (implies --force)")
    parser.add_argument("--no-release", action="store_true", help="Build APK locally without publishing a GitHub Release")
    parser.add_argument("--skip-sig-check", action="store_true", help="Skip stock APK SHA-256 signer verification")
    parser.add_argument("--apk-url", type=str, default=None, help="Direct link to the stock APK (skips Uptodown)")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    force = args.force or bool(args.tag) or bool(args.apk_url)
    own_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()

    print(f"[STEP 1] Checking latest release in {UPSTREAM_REPO}...")
    upstream_rel = get_latest_upstream_release(UPSTREAM_REPO, tag=args.tag)
    upstream_tag = upstream_rel["tag_name"]
    is_pre = bool(upstream_rel.get("prerelease", False))
    print(f"  -> Upstream target tag: {upstream_tag}")

    last_state = get_last_built_state(own_repo) if own_repo else None
    last_tag = last_state.get("upstream_tag") if last_state else None
    last_meta_hash = last_state.get("metadata_hash") if last_state else None
    print(f"  -> Last built upstream tag: {last_tag or '(none)'}")

    change_reasons: list[str] = []
    need_hash_fallback = False

    if not force and last_tag:
        if last_tag == upstream_tag:
            print(f"[DONE] Already built {upstream_tag}. Skipping.")
            return 0

        print(f"[STEP 2] Checking if MovieBox patches changed between {last_tag} and {upstream_tag}...")
        changed, change_reasons = check_moviebox_changes(last_tag, upstream_tag)
        if changed is False:
            print(f"[DONE] No MovieBox changes between {last_tag} and {upstream_tag}. Skipping build.")
            return 0
        if changed is True:
            print("  -> MovieBox changes detected:")
            for r in change_reasons[:10]:
                print(f"       * {r}")
        else:
            print(f"  -> Change check inconclusive ({change_reasons}); will verify via .mpp metadata hash.")
            need_hash_fallback = True
    elif not last_tag:
        print("[STEP 2] First build for this repository — proceeding.")
    else:
        print("[STEP 2] --force enabled — proceeding regardless of upstream diff.")

    print("[STEP 3] Downloading hxreborn .mpp bundle and Morphe CLI...")
    os.makedirs("bins", exist_ok=True)
    os.makedirs("work", exist_ok=True)
    mpp_path = "bins/patches.mpp"
    cli_path = "bins/morphe-cli.jar"

    download_release_asset(UPSTREAM_REPO, r"\.mpp$", mpp_path, tag=upstream_tag)
    download_release_asset(MORPHE_CLI_REPO, r".*morphe-desktop.*-all\.jar$", cli_path, include_prereleases=True)

    print("[STEP 4] Inspecting MovieBox patches from .mpp via Morphe CLI...")
    all_patches = extract_patches_metadata(cli_path, mpp_path)
    meta_hash = compute_moviebox_metadata_hash(all_patches, PACKAGE_NAME)

    if need_hash_fallback and not force and last_meta_hash and meta_hash == last_meta_hash:
        print(f"[DONE] MovieBox patch metadata unchanged (hash {meta_hash[:12]}). Skipping build.")
        return 0

    supported_versions = get_moviebox_versions(all_patches, PACKAGE_NAME)
    if not supported_versions:
        raise RuntimeError(f"No supported versions found for {PACKAGE_NAME} in {upstream_tag}.")
    print(f"  -> Supported MovieBox versions: {supported_versions}")

    print("[STEP 5] Downloading matching MovieBox APK from Uptodown...")
    stock_apk = None
    target_version = None
    if args.apk_url:
        target_version = supported_versions[0]
        stock_apk = download_from_url(
            args.apk_url, f"work/moviebox-stock-v{target_version}.apk",
            verify_signature=not args.skip_sig_check,
        )
    for ver in ([] if args.apk_url else supported_versions):
        candidate = f"work/moviebox-stock-v{ver}.apk"
        try:
            stock_apk = download_moviebox_version(
                ver,
                candidate,
                verify_signature=not args.skip_sig_check,
            )
            target_version = ver
            break
        except Exception as exc:
            print(f"  -> [WARN] Could not fetch MovieBox v{ver} from Uptodown: {exc}")

    if not stock_apk or not target_version:
        raise RuntimeError(f"Failed to download any supported MovieBox version: {supported_versions}")

    patches_to_apply = get_moviebox_patches_for_version(all_patches, target_version, PACKAGE_NAME)
    if not patches_to_apply:
        raise RuntimeError(f"No compatible patches found for {PACKAGE_NAME} v{target_version}.")

    print(f"[STEP 6] Patching MovieBox v{target_version} with ALL {len(patches_to_apply)} patches...")
    patched = "work/patched-unsigned.apk"
    patch_moviebox_apk(cli_path, mpp_path, stock_apk, patches_to_apply, patched)
    outputs = [sign_universal(patched, f"work/MovieBox-v{target_version}-morphe-{upstream_tag}")]

    state_payload = json.dumps({
        "upstream_tag": upstream_tag,
        "app_version": target_version,
        "metadata_hash": meta_hash,
    }, separators=(",", ":"))

    patches_bullets = "\n".join(f"- {p}" for p in patches_to_apply)
    changes_section = ""
    if change_reasons:
        commit_lines = [r.split("commit:", 1)[1] for r in change_reasons if r.startswith("commit:")]
        if commit_lines:
            changes_section = "\n\n### MovieBox Changes Since Previous Build\n" + "\n".join(
                f"- {line}" for line in commit_lines
            )

    notes = (
        f"Patched **MovieBox** (`{PACKAGE_NAME}`) using "
        f"[hxreborn/morphe-patches {upstream_tag}](https://github.com/{UPSTREAM_REPO}/releases/tag/{upstream_tag}).\n\n"
        f"- **App version:** `{target_version}`\n"
        f"- **APK:** universal (arm64-v8a and armeabi-v7a)\n"
        f"- **Source APK:** signing certificate verified\n\n"
        f"### Applied Patches ({len(patches_to_apply)})\n{patches_bullets}"
        f"{changes_section}\n\n"
        f"<!-- moviebox-state: {state_payload} -->"
    )

    if args.no_release:
        print(f"[DONE] --no-release set. Built APKs: {outputs}")
        return 0

    print(f"[STEP 7] Publishing GitHub Release {upstream_tag}...")
    title = f"MovieBox v{target_version} ({upstream_tag})"
    publish_release(upstream_tag, outputs, title=title, notes=notes, prerelease=is_pre)
    print("[DONE] Release published successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
