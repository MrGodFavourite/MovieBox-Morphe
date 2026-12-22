# MovieBox Morphe Builder

Builds patched **MovieBox** phone APKs (`com.community.oneroom`) with [hxreborn/morphe-patches](https://github.com/hxreborn/morphe-patches), automatically, on GitHub Actions.

## Download

Open the **Releases** page and get the `universal.apk` file. It works on both 64-bit and 32-bit ARM devices. The patches require Android 10 or newer.

## What it does

1. Checks for new stable patches every 6 hours.
2. Builds only when MovieBox phone patches changed.
3. Reads the supported MovieBox version from the patches (not always the newest app).
4. Downloads that version from [Uptodown](https://com-community-oneroom.en.uptodown.com/android) and verifies its signature.
5. Applies all compatible patches, signs a universal APK and publishes a release.

## Updates on your phone

The app has no built-in updater. Install [Obtainium](https://github.com/ImranR98/Obtainium), add this repository's URL. It tells you when a new release is out.

## Signing key (set up once)

Without a fixed key, each build is signed differently and you must uninstall before updating. In Termux:

```bash
pkg update
pkg install openjdk-17 gh
keytool -genkeypair -keystore moviebox.keystore -alias moviebox -keyalg RSA -keysize 2048 -validity 10000
gh auth login
base64 -w 0 moviebox.keystore | gh secret set KEYSTORE_BASE64 -R MrGodFavourite/MovieBox-Morphe
gh secret set KEYSTORE_PASSWORD -R MrGodFavourite/MovieBox-Morphe
gh secret set KEYSTORE_ALIAS -b moviebox -R MrGodFavourite/MovieBox-Morphe
```

When asked for a password, use the same one each time. Back up `moviebox.keystore` and never commit it.

## Run manually

**Actions → Build MovieBox Morphe APK → Run workflow.** Turn on `force` to rebuild. If Uptodown fails, paste a direct link to the stock APK in `apk_url`.
