"""Uptodown downloader for exact MovieBox (com.community.oneroom) APK versions."""

from __future__ import annotations

import os
import re
import subprocess
import time
import urllib.parse
from typing import Any

import requests
from bs4 import BeautifulSoup

UPTODOWN_BASE = "https://com-community-oneroom.en.uptodown.com"
UPTODOWN_VERSIONS_URL = f"{UPTODOWN_BASE}/android/versions"
EXPECTED_SIGNER_SHA256 = "03d4b741632d136bc23e2de4c6adcdb7712f1980b619c183221801730bbd0410"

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

        # 1. curl_cffi
        try:
            client = self._get_curl()
            if client is not None:
                resp = client.get(url, headers=req_headers, timeout=45)
                if not self._is_blocked(resp):
                    return resp.text
        except Exception as exc:
            print(f"  -> [uptodown] curl_cffi failed for {url}: {exc}")

        # 2. cloudscraper
        try:
            resp = self._get_cloudscraper().get(url, headers=req_headers, timeout=45)
            if not self._is_blocked(resp):
                return resp.text
        except Exception as exc:
            print(f"  -> [uptodown] cloudscraper failed for {url}: {exc}")

        # 3. Playwright headless Chromium fallback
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

    def download_file(self, url: str, dest_path: str, referer: str) -> None:
        headers = {"User-Agent": CHROME_UA, "Referer": referer}
        os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)

        # Try curl_cffi first, then plain requests
        for mode in ("curl_cffi", "requests"):
            try:
                if mode == "curl_cffi":
                    client = self._get_curl()
                    if client is None:
                        continue
                    resp = client.get(url, headers=headers, stream=True, timeout=180)
                else:
                    resp = requests.get(url, headers=headers, stream=True, timeout=180)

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
    Returns (app_id, {version_string: download_page_url}).
    """
    soup = BeautifulSoup(html, "html.parser")
    app_id = None
    code_el = soup.select_one("[data-code]")
    if code_el and code_el.get("data-code"):
        app_id = str(code_el["data-code"]).strip()

    versions: dict[str, str] = {}
    for row in soup.select("#versions-items-list [data-url], div.version[data-url], div[data-url]"):
        raw_url = (row.get("data-url") or "").strip()
        if not raw_url or "/android/download/" not in raw_url:
            continue
        ver_el = row.select_one("span.version, .version")
        if not ver_el:
            continue
        ver_text = ver_el.get_text(strip=True)
        if ver_text:
            versions[ver_text] = urllib.parse.urljoin(base_url, raw_url)

    # Secondary pattern: anchor links directly pointing to /android/download/<id>
    if not versions:
        for link in soup.select('a[href*="/android/download/"]'):
            href = (link.get("href") or "").strip()
            ver_el = link.select_one(".version")
            ver_text = ver_el.get_text(strip=True) if ver_el else ""
            if ver_text and href:
                versions[ver_text] = urllib.parse.urljoin(base_url, href)

    return app_id, versions


def parse_versions_json(payload: dict[str, Any], base_url: str = UPTODOWN_BASE) -> dict[str, str]:
    """Parse Uptodown's paginated JSON endpoint /android/apps/<app_id>/versions/<page>."""
    versions: dict[str, str] = {}
    for item in payload.get("data") or []:
        ver = str(item.get("version") or "").strip()
        url = str(item.get("versionURL") or item.get("url") or "").strip()
        file_id = item.get("fileID") or item.get("file_id")
        if not url and file_id:
            url = f"{base_url}/android/download/{file_id}"
        if ver and url:
            versions[ver] = urllib.parse.urljoin(base_url, url)
    return versions


def parse_download_token_url(download_page_html: str) -> str | None:
    """Extract the CDN download URL from Uptodown's version download page."""
    soup = BeautifulSoup(download_page_html, "html.parser")
    btn = soup.select_one("#detail-download-button")
    if btn:
        data_url = (btn.get("data-url") or "").strip()
        if data_url:
            if data_url.startswith("http://") or data_url.startswith("https://"):
                return data_url
            return f"https://dw.uptodown.net/dwn/{data_url.lstrip('/')}"

    match = re.search(r'https://dw\.uptodown\.(?:net|com)/dwn/[^"\x27\s<>]+', download_page_html)
    if match:
        return match.group(0)
    return None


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
    max_pages: int = 8,
    verify_signature: bool = True,
) -> str:
    """Find and download an exact MovieBox version from Uptodown."""
    client = _HttpClient()

    print(f"  -> Fetching Uptodown version list: {UPTODOWN_VERSIONS_URL}")
    versions_html = client.get_text(UPTODOWN_VERSIONS_URL)
    app_id, versions_map = parse_versions_html(versions_html)
    print(f"  -> Page 1 listed {len(versions_map)} versions (app_id={app_id}).")

    download_page_url = versions_map.get(target_version)

    # Paginate Uptodown's JSON versions endpoint if not on page 1
    if not download_page_url and app_id:
        for page in range(2, max_pages + 1):
            api_url = f"{UPTODOWN_BASE}/android/apps/{app_id}/versions/{page}"
            print(f"  -> Checking Uptodown versions page {page}: {api_url}")
            try:
                raw_json = client.get_text(api_url, headers={"Accept": "application/json"})
                import json
                page_map = parse_versions_json(json.loads(raw_json))
                if not page_map:
                    break
                if target_version in page_map:
                    download_page_url = page_map[target_version]
                    break
            except Exception as exc:
                print(f"  -> [uptodown] Pagination page {page} failed: {exc}")
                break
            time.sleep(1.0)

    if not download_page_url:
        sample = ", ".join(list(versions_map.keys())[:5])
        raise RuntimeError(
            f"MovieBox version {target_version} not found on Uptodown (latest seen: {sample})."
        )

    print(f"  -> Found version {target_version} page: {download_page_url}")
    dl_page_html = client.get_text(download_page_url, headers={"Referer": UPTODOWN_VERSIONS_URL})
    cdn_url = parse_download_token_url(dl_page_html)
    if not cdn_url:
        raise RuntimeError(f"Could not extract CDN download URL from {download_page_url}")

    print(f"  -> Downloading MovieBox v{target_version} APK from Uptodown CDN...")
    client.download_file(cdn_url, dest_path, referer=download_page_url)

    size_mb = os.path.getsize(dest_path) / (1024 * 1024)
    print(f"  -> Downloaded {dest_path} ({size_mb:.2f} MB)")

    if verify_signature and not verify_apk_signer(dest_path):
        os.remove(dest_path)
        raise RuntimeError("Downloaded APK failed signing certificate verification.")

    return dest_path
