"""Morphe CLI APK patching and signing wrapper."""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess


def build_tool(name: str) -> str:
    """Locate zipalign/apksigner in the Android SDK preinstalled on GitHub runners."""
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
    found = glob.glob(os.path.join(home, "build-tools", "*", name))
    if found:
        return max(found, key=lambda p: [int(x) for x in re.findall(r"\d+", p.split(os.sep)[-2])])
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} not found. Install Android build-tools.")
    return path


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


def patch_moviebox_apk(cli_path, mpp_path, input_apk, patches, output_apk):
    """Patch the universal APK once, leaving it unsigned."""
    cmd = ["java", "-jar", cli_path, "patch", "-p", mpp_path, "--unsigned", "-o", output_apk]
    for name in patches:
        cmd += ["-e", name]
    cmd.append(input_apk)
    subprocess.run(cmd, check=True)
    if not os.path.exists(output_apk):
        raise RuntimeError("Morphe CLI finished but produced no APK.")
    return output_apk


def sign_universal(patched_apk, prefix):
    """Align and sign the patched APK as a single universal APK."""
    ks_path, ks_pass, ks_alias, ks_key_pass = ensure_keystore()
    out = f"{prefix}-universal.apk"
    subprocess.run([build_tool("zipalign"), "-f", "-P", "16", "4", patched_apk, out], check=True)
    subprocess.run(
        [build_tool("apksigner"), "sign", "--ks", ks_path, "--ks-key-alias", ks_alias,
         "--ks-pass", "env:KS_PASS", "--key-pass", "env:KEY_PASS", out],
        check=True, env={**os.environ, "KS_PASS": ks_pass, "KEY_PASS": ks_key_pass},
    )
    print(f"  -> [SUCCESS] {out} ({os.path.getsize(out) / 1048576:.1f} MB)")
    return out
