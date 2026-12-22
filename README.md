<div align="center">

# 🎬 MovieBox Morphe

**Automated MovieBox builds, patched with [hxreborn's Morphe patches](https://github.com/hxreborn/morphe-patches)**

[![Build](https://github.com/MrGodFavourite/MovieBox-Morphe/actions/workflows/build.yml/badge.svg)](https://github.com/MrGodFavourite/MovieBox-Morphe/actions/workflows/build.yml)
[![Latest release](https://img.shields.io/github/v/release/MrGodFavourite/MovieBox-Morphe?label=release)](https://github.com/MrGodFavourite/MovieBox-Morphe/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/MrGodFavourite/MovieBox-Morphe/total)](https://github.com/MrGodFavourite/MovieBox-Morphe/releases)

### [⬇️ Download the latest APK](https://github.com/MrGodFavourite/MovieBox-Morphe/releases/latest)

</div>

---

## ✨ Features

- **Automatic:** checks for new stable patches every 6 hours.
- **Selective:** builds only when the MovieBox phone patches change.
- **Verified:** checks the original APK's signing certificate before patching.
- **Universal:** one APK for both 64-bit and 32-bit ARM devices.

## 📱 Install

| Requirement | Details |
| --- | --- |
| Android | 10 or newer |
| CPU | `arm64-v8a` or `armeabi-v7a` |
| File | `MovieBox-…-universal.apk` |

1. Open the [latest release](https://github.com/MrGodFavourite/MovieBox-Morphe/releases/latest).
2. Download the APK and open it.
3. Allow installation from your browser if Android asks.

> [!NOTE]
> If you have the official MovieBox installed, uninstall it first. The signatures differ.

## 🔄 Updates

The app has no built-in updater. To get update notifications, add this repository to [Obtainium](https://github.com/ImranR98/Obtainium):

```
https://github.com/MrGodFavourite/MovieBox-Morphe
```

## ⚙️ How it works

```mermaid
flowchart TD
    A[New patch release] --> B{MovieBox changed?}
    B -- No --> C[Skip]
    B -- Yes --> D[Download supported APK]
    D --> E[Verify, patch and sign]
    E --> F[Publish release]
```

The patches decide which MovieBox version is used, so it may not be the newest one. The APK comes from [Uptodown](https://com-community-oneroom.en.uptodown.com/android).

## 🛠️ Manual build

Go to **Actions → Build MovieBox Morphe APK → Run workflow**.

| Option | Use |
| --- | --- |
| `force` | Rebuild even if nothing changed |
| `tag` | Build a specific patch version |
| `apk_url` | Direct link to the original APK, if Uptodown fails |
| `no_release` | Build without publishing a release |

## 🙏 Credits

- [hxreborn/morphe-patches](https://github.com/hxreborn/morphe-patches): patches
- [MorpheApp](https://github.com/MorpheApp): patcher

---

<div align="center">
<sub>Unofficial project, not affiliated with MovieBox or Morphe.</sub>
</div>
