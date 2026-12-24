<div align="center">

<img src="assets/logo.png" alt="MovieBox logo" width="96" />

# MovieBox Morphe

**Automated MovieBox builds from two patch sources**

[![Build](https://github.com/MrGodFavourite/MovieBox-Morphe/actions/workflows/build.yml/badge.svg)](https://github.com/MrGodFavourite/MovieBox-Morphe/actions/workflows/build.yml)
[![Downloads](https://img.shields.io/github/downloads/MrGodFavourite/MovieBox-Morphe/total)](https://github.com/MrGodFavourite/MovieBox-Morphe/releases)

### [⬇️ MovieBox Morphe](https://github.com/MrGodFavourite/MovieBox-Morphe/releases/latest) · [⬇️ MovieBox Miku](https://github.com/MrGodFavourite/MovieBox-Morphe/releases/latest)

</div>

---

## 📦 The two apps

Every release has both apps, each with its own download link.

| App | Patches | MovieBox version | File name |
| --- | --- | --- | --- |
| MovieBox Morphe | [hxreborn/morphe-patches](https://github.com/hxreborn/morphe-patches) | Chosen by the patches | `MovieBox-Morphe-…apk` |
| MovieBox Miku | [naitiktuxx/mikupatches](https://github.com/naitiktuxx/mikupatches) (MovieBox only) | Chosen by the patches | `MovieBox-Miku-…apk` |

MovieBox Miku appears as **Miku** on your phone. Its built-in update button checks this repository, so the repository must be public for it to work. It gets the default patches except `optimize_arm64_size`, which would remove 32-bit support.

## 📸 Screenshots

### MovieBox Morphe

<p align="center">
  <img src="assets/morphe-home.jpg" alt="MovieBox Morphe Home" width="240" />
  <img src="assets/morphe-profile.jpg" alt="MovieBox Morphe Profile" width="240" />
</p>

### MovieBox Miku

<p align="center">
  <img src="assets/miku-home.jpg" alt="MovieBox Miku Home" width="240" />
  <img src="assets/miku-settings.jpg" alt="MovieBox Miku Settings" width="240" />
</p>

## ✨ Features

- **Automatic:** checks both patch sources every 6 hours, including Morphe pre-release patches.
- **Selective:** builds an app only when its MovieBox patches change.
- **Signature checks:** Morphe requires the known MovieBox certificate. Miku records the signer of its first build and stops if it changes.
- **Universal:** one APK per app for 64-bit and 32-bit ARM, when the stock APK includes both.

## 📱 Install

| Requirement | Details |
| --- | --- |
| Android | 10 or newer |
| CPU | `arm64-v8a` or `armeabi-v7a` |
| File | `MovieBox-Morphe-…apk` or `MovieBox-Miku-…apk` |

1. Open the [releases page](https://github.com/MrGodFavourite/MovieBox-Morphe/releases) and pick the app you want.
2. Download the APK and open it.
3. Allow installation from your browser if Android asks.

> [!NOTE]
> If you have the official MovieBox installed, uninstall it first. The signatures differ.

## 🔄 Updates

For update notifications, add this repository to [Obtainium](https://github.com/ImranR98/Obtainium), with an APK filter so it picks the right app:

| App | APK filter |
| --- | --- |
| MovieBox Morphe | `Morphe` |
| MovieBox Miku | `Miku` |

```
https://github.com/MrGodFavourite/MovieBox-Morphe
```

Keep "Fallback to older releases" turned on. To add both apps, give the second entry its own app ID in Obtainium's settings if it asks.

## ⚙️ How it works

```mermaid
flowchart TD
    A[New patch release] --> B{MovieBox changed?}
    B -- No --> C[Skip]
    B -- Yes --> D[Download supported APK]
    D --> E[Verify, patch and sign]
    E --> F[Publish release]
```

The patches decide which MovieBox version is used, so it may not be the newest one. The Morphe APK comes from [Uptodown](https://com-community-oneroom.en.uptodown.com/android). The Miku APK comes from the MEGA link in the Miku patch settings, which is a third-party, already modified APK. Uptodown cannot replace it, because the Miku patches only work on that exact file.

## 🛠️ Manual build

Go to **Actions → Build MovieBox APKs → Run workflow**.

| Option | Use |
| --- | --- |
| `app` | `both`, `morphe` or `miku` |
| `force` | Rebuild even if nothing changed |
| `miku_apk_url` | Direct link to the Miku stock APK, if MEGA fails |
| `tag` | Build a specific Morphe patch version |
| `apk_url` | Direct link to the Morphe stock APK, if Uptodown fails |
| `no_release` | Build without publishing a release |

## 🙏 Credits

- [hxreborn/morphe-patches](https://github.com/hxreborn/morphe-patches): patches
- [naitiktuxx/mikupatches](https://github.com/naitiktuxx/mikupatches): Miku patches
- [MorpheApp](https://github.com/MorpheApp): patcher

---

<div align="center">
<sub>Unofficial project, not affiliated with MovieBox or Morphe.</sub>
</div>
