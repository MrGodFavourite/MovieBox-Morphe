# MovieBox Morphe APK Auto-Builder

Automatically builds a patched **MovieBox** (`com.community.oneroom`, phone) APK using the latest patches from [`hxreborn/morphe-patches`](https://github.com/hxreborn/morphe-patches) and publishes a GitHub Release **only when MovieBox patches actually change**.

## How It Works

1. Runs daily via GitHub Actions (or manually via **Actions → Build MovieBox Morphe APK → Run workflow**).
2. Checks the latest stable release of `hxreborn/morphe-patches`.
3. Compares it against your latest built release using the GitHub Compare API and skips the build if no MovieBox phone files (`patches/.../moviebox/`, `extensions/moviebox/`, `resources/moviebox/`, `shared/misc/ijiami/`, or `AppCompatibilities.kt` MovieBox target) changed.
4. Downloads the `.mpp` bundle and `morphe-cli.jar`, reads the exact supported `com.community.oneroom` version and **all** compatible MovieBox patches dynamically via `list-patches`.
5. Fetches that exact version from [Uptodown](https://com-community-oneroom.en.uptodown.com/android/versions) (with `curl_cffi` → `cloudscraper` → Playwright fallback) and verifies the stock APK's SHA-256 signing certificate.
6. Patches and signs the APK with your persistent keystore, then publishes a GitHub Release.

## One-Time Setup

### 1. Create a Private Repo & Push

A **private** GitHub repository is recommended to avoid DMCA takedowns while still using GitHub's free Actions minutes.

```bash
unzip moviebox-morphe-apk.zip
cd moviebox-morphe-apk
git init -b main
git add .
git commit -m "Initial MovieBox Morphe auto-builder"
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git push -u origin main
```

### 2. Add a Persistent Keystore (Recommended)

Generating one keystore and storing it in GitHub Secrets ensures every future release installs right over the previous one without uninstalling:

```bash
keytool -genkeypair -v   -keystore moviebox.keystore   -alias moviebox   -keyalg RSA -keysize 2048 -validity 10000   -storepass YOUR_PASSWORD -keypass YOUR_PASSWORD   -dname "CN=MovieBox, OU=Personal, O=Personal, L=Local, S=Local, C=US"

base64 -w 0 moviebox.keystore
```

Add these **Repository Secrets** under **Settings → Secrets and variables → Actions**:

| Secret | Value |
| --- | --- |
| `KEYSTORE_BASE64` | Base64 output from `base64 -w 0 moviebox.keystore` |
| `KEYSTORE_PASSWORD` | Your keystore password |
| `KEYSTORE_ALIAS` | `moviebox` |
| `KEYSTORE_KEY_PASSWORD` | Your key password (same as `KEYSTORE_PASSWORD`) |

*(If you skip this step for a quick test, the workflow automatically generates a temporary keystore, though updates signed with different keys will require uninstalling first.)*

### 3. Run Your First Build

Go to **Actions → Build MovieBox Morphe APK → Run workflow**. The first run will build and publish the latest MovieBox release immediately; after that, the daily schedule will only publish when `hxreborn/morphe-patches` changes MovieBox.
