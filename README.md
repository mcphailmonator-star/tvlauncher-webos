# tvlauncher-webos

Homebrew Channel installer and manager `.ipk` wrapper for [**Mokto/tvlauncher**](https://github.com/Mokto/tvlauncher) — a native Rust + SDL2/GLES2 Android TV-style Home screen and Jellyfin/Plex/Live TV media player for rooted LG webOS TVs.

> **Why a wrapper app?**
> Sideloaded webOS apps run jailed as `prisoner` and cannot query system launch points or bind-mount over `/usr/bin/com.webos.app.home`. This package (`com.mcphailmonator.tvlauncher`) bundles the official prebuilt `Mokto/tvlauncher` release inside a TV-remote-friendly manager web app and uses the Homebrew Channel's root execution service (`luna://org.webosbrew.hbchannel.service/exec`) to install, update, activate, revert, and toggle Start at Boot directly from your TV — no computer or SSH required for routine installs and updates.

---

## Install via Homebrew Channel or Glasshouse

1. Open **Homebrew Channel** (or **Glasshouse**) on your rooted LG webOS TV.
2. Go to **Settings → Repositories → Add Repository** and enter:
   ```
   https://raw.githubusercontent.com/mcphailmonator-star/tvlauncher-webos/hb-repo/tvlauncher.repo.json
   ```
3. Return to the main catalog, select **tvlauncher Manager**, and press **Install**.
4. Open **tvlauncher Manager** from your TV's app bar.
5. Select **Install & Activate tvlauncher** to copy the bundled payload into `/media/developer/tvlauncher` and switch Home for the current boot.
6. Test navigation, apps, and HDMI inputs first. Once confirmed working on your TV, select **Enable Start at Boot** (or enable **Settings → This TV → Startup → Start as Home** inside tvlauncher).

### Manual `.ipk` Sideload

Download the latest `.ipk` from [Releases](https://github.com/mcphailmonator-star/tvlauncher-webos/releases/latest) and install it via **webOS Dev Manager** or `ares-install`.

---

## Updating & Rollback

- **Updating:** Update **tvlauncher Manager** inside Homebrew Channel, open it once, and click **Update & Restart tvlauncher**. Your profiles, Jellyfin/Plex/YouTube/IPTV credentials, settings, and poster caches in `/media/developer/tvlauncher` are preserved.
- **Reverting to Stock LG Home:**
  - Press **Revert to Stock LG Home (This Boot)** inside **tvlauncher Manager**, **or**
  - Reboot the TV (if **Start at Boot** is disabled), **or**
  - Over SSH: `ssh root@<tv-ip> sh /media/developer/tvlauncher/takeover.sh off` (and `takeover.sh boot off` to disable boot takeover).
- **Safety Fallback:** Upstream `tvlauncher` automatically restores stock LG Home if it crashes 3 times within 60 seconds. Keeping SSH enabled in Homebrew Channel is still strongly recommended when testing on a new TV model or firmware.

---

## Requirements & Compatibility

- **Rooted LG webOS TV** with **webOS Homebrew Channel** (`Root Execution` enabled; Homebrew Channel v0.8.0+ recommended on webOS 11+ / webOS 25–26).
- Upstream `Mokto/tvlauncher` is developed and verified on an **LG C1 (webOS 6.5.3)** and requires `/usr/bin/com.webos.app.home`. **tvlauncher Manager** checks for `/usr/bin/com.webos.app.home` on startup and warns you before attempting takeover if your firmware differs.

---

## Building Locally

```bash
python3 scripts/build_ipk.py --out-dir dist
```

Outputs in `dist/`:
- `com.mcphailmonator.tvlauncher_<version>_all.ipk` + `.sha256`
- `tvlauncher.manifest.json`
- `tvlauncher.repo.json`

## Automated Upstream Releases

`.github/workflows/release.yml` checks [`Mokto/tvlauncher`](https://github.com/Mokto/tvlauncher/releases) daily (and supports manual `workflow_dispatch`), verifies the upstream tarball SHA-256, builds the `.ipk`, updates the `hb-repo` branch, and publishes a new GitHub Release automatically.

## License & Credits

- Wrapper scripts and manager UI are licensed under [GPL-3.0-or-later](LICENSE), matching upstream [`Mokto/tvlauncher`](https://github.com/Mokto/tvlauncher).
- All `tvlauncher` binaries, scripts, FFmpeg/libass libraries, and optional `earc_route` kernel module are unmodified upstream artifacts from [Mokto/tvlauncher Releases](https://github.com/Mokto/tvlauncher/releases) (where full GPL/LGPL source archives are published alongside each release).
