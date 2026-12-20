"""Morphe CLI APK patching and signing wrapper."""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess


def ensure_keystore(
    keystore_path: str = "ks.keystore",
    password: str = "123456789",
    alias: str = "moviebox",
) -> tuple[str, str, str, str]:
    """
    Resolve keystore parameters from environment variables or generate a fallback keystore
    if none was provided via GitHub Secrets.
    """
    ks_pass = os.environ.get("KEYSTORE_PASSWORD") or password
    ks_alias = os.environ.get("KEYSTORE_ALIAS") or alias
    ks_key_pass = os.environ.get("KEYSTORE_KEY_PASSWORD") or ks_pass

    if not os.path.exists(keystore_path):
        print("  -> [WARN] No ks.keystore found (KEYSTORE_BASE64 secret not set). Generating temporary keystore...")
        subprocess.run(
            [
                "keytool", "-genkeypair", "-v",
                "-keystore", keystore_path,
                "-storepass", ks_pass,
                "-alias", ks_alias,
                "-keypass", ks_key_pass,
                "-keyalg", "RSA",
                "-keysize", "2048",
                "-validity", "10000",
                "-dname", "CN=MovieBoxMorphe, OU=Personal, O=Personal, L=Local, S=Local, C=US",
            ],
            check=True,
        )

    return keystore_path, ks_pass, ks_alias, ks_key_pass


def patch_moviebox_apk(
    cli_path: str,
    mpp_path: str,
    input_apk: str,
    patches: list[str],
    output_apk: str,
) -> str:
    """Apply all compatible MovieBox patches using Morphe CLI and move the signed APK to `output_apk`."""
    ks_path, ks_pass, ks_alias, ks_key_pass = ensure_keystore()

    cmd = [
        "java", "-jar", cli_path,
        "patch",
        "-p", mpp_path,
        "--keystore", ks_path,
        "--keystore-password", ks_pass,
        "--keystore-entry-alias", ks_alias,
        "--keystore-entry-password", ks_key_pass,
    ]
    for patch_name in patches:
        cmd += ["-e", patch_name]
    cmd.append(input_apk)

    print(f"  -> Running Morphe CLI with {len(patches)} patches:")
    for p in patches:
        print(f"       - {p}")

    before_apks = set(glob.glob("*.apk") + glob.glob("work/*.apk"))
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")

    if res.stdout:
        print(res.stdout)
    if res.returncode != 0:
        if res.stderr:
            print(res.stderr)
        raise RuntimeError(f"Morphe CLI patching failed with exit code {res.returncode}")

    combined = f"{res.stdout}\n{res.stderr}"
    match = re.search(r"Saved to\s+([^\r\n]+)", combined)
    cli_output = match.group(1).strip() if match else None

    if not cli_output or not os.path.exists(cli_output):
        after_apks = set(glob.glob("*.apk") + glob.glob("work/*.apk")) - before_apks
        candidates = [p for p in after_apks if os.path.abspath(p) != os.path.abspath(input_apk)]
        if not candidates:
            raise RuntimeError("Morphe CLI succeeded but output APK path could not be located.")
        cli_output = max(candidates, key=os.path.getmtime)

    os.makedirs(os.path.dirname(output_apk) or ".", exist_ok=True)
    if os.path.exists(output_apk):
        os.remove(output_apk)
    shutil.move(cli_output, output_apk)
    print(f"  -> [SUCCESS] Built {output_apk} ({os.path.getsize(output_apk) / (1024 * 1024):.2f} MB)")
    return output_apk
