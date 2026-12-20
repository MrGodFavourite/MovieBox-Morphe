"""Uptodown downloader for exact MovieBox (com.community.oneroom) APK versions.

Uses Uptodown's catalog HTML/JSON to discover (app_id, file_id) for the exact
supported version, then resolves the direct APK download URL through Uptodown's
mobile eAPI (bypassing the Cloudflare Turnstile widget on the web download page).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import time
import urllib.parse
from typing import Any

import requests
from bs4 import BeautifulSoup

UPTODOWN_BASE = "https://com-community-oneroom.en.uptodown.com"
UPTODOWN_VERSIONS_URL = f"{UPTODOWN_BASE}/android/versions"
EXPECTED_SIGNER_SHA256 = "03d4b741632d136bc23e2de4c6adcdb7712f1980b619c183221801730bbd0410"

# Uptodown mobile eAPI defaults (overridable via env vars if Uptodown rotates credentials)
DEFAULT_API_HOST = "https://www.uptodown.app"
DEFAULT_CLIENT_VERSION = "739"
DEFAULT_HMAC_KEY = "MDGMXUMdvHJBG/vjdFgmqX6LUdy7ecfwvYNd0gyfOCs="
DEFAULT_MOBILE_UA = "Dalvik/2.1.0 (Linux; U; Android 14; Pixel 8 Build/UQ1A.240205.004)"

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class _HttpClient:
    """Resilient HTTP client: curl_cffi -> cloudscraper -> Playwright HTML fallback."""

    def __init__(self) -> None:
        self._curl = None
        self._cs = None

    def _get_curl(self):
        if self._curl is None:
            from curl_cffi import requests as curl_requests
            for imp in ("chrome", "chrome131", "safari17_0"):
                try:
                    self._curl = curl_requests.Session(impersonate=imp)
                    break
                except Exception:
                    continue
        return self._curl

    def _get_cloudscraper(self):
        if self._cs is None:
            import cloudscraper
            self._cs = cloudscraper.create_scraper()
            self._cs.headers.update({"User-Agent": CHROME_UA})
        return self._cs

    @staticmethod
    def _is_blocked(resp) -> bool:
        if resp is None or getattr(resp, "status_code", 0) in (403, 429, 503):
            return True
        if resp.status_code != 200:
            return True
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "html" in ctype:
            snippet = (resp.text or "")[:4000]
            if any(m in snippet for m in ("Just a moment", "cf-chl-", "challenge-platform")):
                return True
        return False

    def get_text(self, url: str, headers: dict[str, str] | None = None) -> str:
        req_headers = {"User-Agent": CHROME_UA, "Accept-Language": "en-US,en;q=0.9"}
        if headers:
            req_headers.update(headers)

        try:
            client = self._get_curl()
            if client is not None:
                resp = client.get(url, headers=req_headers, timeout=45)
                if not self._is_blocked(resp):
                    return resp.text
        except Exception as exc:
            print(f"  -> [uptodown] curl_cffi failed for {url}: {exc}")

        try:
            resp = self._get_cloudscraper().get(url, headers=req_headers, timeout=45)
            if not self._is_blocked(resp):
                return resp.text
        except Exception as exc:
            print(f"  -> [uptodown] cloudscraper failed for {url}: {exc}")

        print(f"  -> [uptodown] Falling back to Playwright for {url}...")
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=CHROME_UA)
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
                return page.content()
            finally:
                browser.close()

    def download_file(self, url: str, dest_path: str, headers: dict[str, str] | None = None) -> None:
        req_headers = {"User-Agent": DEFAULT_MOBILE_UA}
        if headers:
            req_headers.update(headers)
        os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)

        for mode in ("requests", "curl_cffi"):
            try:
                if mode == "curl_cffi":
                    client = self._get_curl()
                    if client is None:
                        continue
                    resp = client.get(url, headers=req_headers, stream=True, timeout=180)
                else:
                    resp = requests.get(url, headers=req_headers, stream=True, timeout=180)

                if resp.status_code != 200:
                    print(f"  -> [uptodown] {mode} download HTTP {resp.status_code}")
                    continue

                with open(dest_path, "wb") as fh:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if chunk:
                            fh.write(chunk)

                if _is_valid_apk(dest_path):
                    return
                print(f"  -> [uptodown] {mode} downloaded non-APK content; retrying...")
                os.remove(dest_path)
            except Exception as exc:
                print(f"  -> [uptodown] {mode} download error: {exc}")
                if os.path.exists(dest_path):
                    os.remove(dest_path)

        raise RuntimeError(f"Failed to download valid APK from {url}")


def _is_valid_apk(path: str) -> bool:
    """Verify the file exists, is >5 MB, and starts with ZIP/APK magic bytes."""
    if not os.path.exists(path) or os.path.getsize(path) < 5 * 1024 * 1024:
        return False
    with open(path, "rb") as fh:
        return fh.read(4) == b"PK\x03\x04"


def parse_versions_html(html: str, base_url: str = UPTODOWN_BASE) -> tuple[str | None, dict[str, str]]:
    """
    Parse Uptodown's /android/versions HTML.
    Returns (app_id, {version_string: file_id}).
    """
    soup = BeautifulSoup(html, "html.parser")
    app_id = None
    app_el = soup.select_one("#detail-app-name[data-code], [data-code]")
    if app_el and app_el.get("data-code"):
        app_id = str(app_el["data-code"]).strip()

    versions: dict[str, str] = {}
    # Current Uptodown layout: <div data-url=".../android" data-version-id="1229268575">
    for row in soup.select("[data-version-id]"):
        file_id = str(row.get("data-version-id") or "").strip()
        if not file_id.isdigit():
            continue
        ver_el = row.select_one("span.version, .version")
        if ver_el:
            ver_text = ver_el.get_text(strip=True)
        else:
            m = re.search(r"\b(\d+\.\d+(?:\.\d+)+)\b", row.get_text(" ", strip=True))
            ver_text = m.group(1) if m else ""
        if ver_text:
            versions[ver_text] = file_id

    # Fallback: anchor or data-url containing /android/download/<file_id>
    if not versions:
        for el in soup.select('[data-url*="/android/download/"], a[href*="/android/download/"]'):
            raw = (el.get("data-url") or el.get("href") or "").strip()
            m_id = re.search(r"/download/(\d+)", raw)
            if not m_id:
                continue
            ver_el = el.select_one("span.version, .version")
            ver_text = ver_el.get_text(strip=True) if ver_el else ""
            if ver_text:
                versions[ver_text] = m_id.group(1)

    return app_id, versions


def parse_versions_json(payload: dict[str, Any]) -> dict[str, str]:
    """Parse Uptodown's paginated JSON endpoint /android/apps/<app_id>/versions/<page> -> {version: file_id}."""
    versions: dict[str, str] = {}
    for item in payload.get("data") or []:
        ver = str(item.get("version") or "").strip()
        file_id = item.get("fileID") or item.get("file_id")
        raw_vurl = item.get("versionURL")
        if not file_id and isinstance(raw_vurl, dict):
            file_id = raw_vurl.get("versionID") or raw_vurl.get("fileID")
        if not file_id and isinstance(raw_vurl, str):
            m = re.search(r"/download/(\d+)", raw_vurl)
            if m:
                file_id = m.group(1)
        if ver and file_id:
            versions[ver] = str(file_id).strip()
    return versions


def resolve_download_url_via_eapi(app_id: str, file_id: str) -> str:
    """Resolve an Uptodown (app_id, file_id) to a direct APK URL via Uptodown's mobile eAPI."""
    api_host = (os.environ.get("UPTODOWN_API_HOST") or DEFAULT_API_HOST).rstrip("/")
    client_ver = os.environ.get("UPTODOWN_API_CLIENT_VERSION") or DEFAULT_CLIENT_VERSION
    hmac_key = os.environ.get("UPTODOWN_API_HMAC_KEY") or DEFAULT_HMAC_KEY
    mobile_ua = os.environ.get("UPTODOWN_API_USER_AGENT") or DEFAULT_MOBILE_UA

    base_headers = {
        "User-Agent": mobile_ua,
        "Identificador": "Uptodown_Android",
        "Identificador-Version": client_ver,
        "Accept": "application/json",
    }

    token = None
    last_err = None
    # Try signing timestamp (documented by Morphe-AutoBuilds/Obtainium), with identifier+timestamp fallback
    for sign_mode in ("timestamp", "id_ts", "ts_id"):
        identifier = secrets.token_hex(8)
        ts = str(int(time.time()))
        if sign_mode == "timestamp":
            msg = ts
        elif sign_mode == "id_ts":
            msg = f"{identifier}{ts}"
        else:
            msg = f"{ts}{identifier}"

        signature = hmac.new(hmac_key.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
        auth_headers = {
            **base_headers,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        form_data = {"identifier": identifier, "timestamp": ts, "hmac": signature}
        try:
            resp = requests.post(
                f"{api_host}/eapi/auth/token?identifier={identifier}",
                headers=auth_headers,
                data=form_data,
                timeout=30,
            )
            if resp.status_code == 200:
                body = resp.json()
                data = body.get("data") if isinstance(body.get("data"), dict) else body
                tok = (data or {}).get("token") or (data or {}).get("access_token")
                if tok:
                    token = str(tok)
                    print(f"  -> [uptodown-eapi] Acquired anonymous bearer token (mode={sign_mode}).")
                    break
            last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            last_err = str(exc)

    if not token:
        raise RuntimeError(f"Uptodown eAPI auth failed: {last_err}")

    dl_url_endpoint = f"{api_host}/eapi/apps/{app_id}/file/{file_id}/downloadUrl"
    dl_headers = {
        **base_headers,
        "Authorization": f"Bearer {token}",
    }
    resp = requests.get(dl_url_endpoint, headers=dl_headers, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(f"Uptodown eAPI downloadUrl returned HTTP {resp.status_code}: {resp.text[:200]}")

    body = resp.json()
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    download_url = (data or {}).get("downloadURL") or (data or {}).get("downloadUrl")
    if not download_url:
        raise RuntimeError(f"Uptodown eAPI response missing downloadURL: {str(body)[:200]}")

    return str(download_url)


def verify_apk_signer(apk_path: str, expected_sha256: str = EXPECTED_SIGNER_SHA256) -> bool:
    """Verify the stock APK's signing certificate SHA-256 matches hxreborn's expected MovieBox signer."""
    res = subprocess.run(
        ["keytool", "-printcert", "-jarfile", apk_path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        print(f"  -> [WARN] keytool failed to inspect {apk_path}: {res.stderr.strip()}")
        return False

    match = re.search(r"SHA256:\s*([0-9A-Fa-f:]+)", res.stdout)
    if not match:
        print("  -> [WARN] Could not find SHA256 certificate digest in keytool output.")
        return False

    actual = match.group(1).replace(":", "").lower()
    if actual != expected_sha256.lower():
        print(f"  -> [ERROR] APK signer mismatch! Expected {expected_sha256}, got {actual}")
        return False
    print(f"  -> [OK] Verified stock MovieBox signing certificate ({actual[:16]}...).")
    return True


def download_moviebox_version(
    target_version: str,
    dest_path: str,
    max_pages: int = 12,
    verify_signature: bool = True,
) -> str:
    """Find and download an exact MovieBox version from Uptodown via mobile eAPI."""
    client = _HttpClient()

    print(f"  -> Fetching Uptodown version list: {UPTODOWN_VERSIONS_URL}")
    versions_html = client.get_text(UPTODOWN_VERSIONS_URL)
    app_id, versions_map = parse_versions_html(versions_html)
    print(f"  -> HTML page listed {len(versions_map)} versions (app_id={app_id}).")

    file_id = versions_map.get(target_version)
    seen_versions = list(versions_map.keys())

    if not file_id and app_id:
        for page in range(1, max_pages + 1):
            api_url = f"{UPTODOWN_BASE}/android/apps/{app_id}/versions/{page}"
            print(f"  -> Checking Uptodown versions page {page}: {api_url}")
            try:
                raw_json = client.get_text(api_url, headers={"Accept": "application/json"})
                page_map = parse_versions_json(json.loads(raw_json))
                if not page_map:
                    break
                seen_versions.extend(page_map.keys())
                if target_version in page_map:
                    file_id = page_map[target_version]
                    break
            except Exception as exc:
                print(f"  -> [uptodown] Pagination page {page} failed: {exc}")
                break
            time.sleep(1.0)

    if not app_id or not file_id:
        sample = ", ".join(seen_versions[:5])
        raise RuntimeError(
            f"MovieBox version {target_version} not found on Uptodown (app_id={app_id}, latest seen: {sample})."
        )

    print(f"  -> Found MovieBox v{target_version}: app_id={app_id}, file_id={file_id}")
    cdn_url = resolve_download_url_via_eapi(app_id, file_id)
    print(f"  -> Resolved direct APK URL via Uptodown mobile eAPI.")

    print(f"  -> Downloading MovieBox v{target_version} APK...")
    client.download_file(cdn_url, dest_path)

    size_mb = os.path.getsize(dest_path) / (1024 * 1024)
    print(f"  -> Downloaded {dest_path} ({size_mb:.2f} MB)")

    if verify_signature and not verify_apk_signer(dest_path):
        os.remove(dest_path)
        raise RuntimeError("Downloaded APK failed signing certificate verification.")

    return dest_path