#!/bin/sh
# Root helper executed via luna://org.webosbrew.hbchannel.service/exec.
# Installs, updates, activates, reverts, and manages Mokto/tvlauncher in /media/developer/tvlauncher.
export PATH=/usr/bin:/usr/sbin:/bin:/sbin:$PATH

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
PAYLOAD=${PAYLOAD:-$SCRIPT_DIR/payload}
DEST=${DEST:-/media/developer/tvlauncher}
MARK=${MARK:-/tmp/tvlauncher-home}
HOOK=${HOOK:-/var/lib/webosbrew/init.d/20-tvlauncher-home}
WEBOSBREW=${WEBOSBREW:-/var/lib/webosbrew}
EARLY_SH=${EARLY_SH:-/var/lib/tvlauncher/early.sh}
HOME_EXE=${HOME_EXE:-/usr/bin/com.webos.app.home}
ACTION_LOG=${ACTION_LOG:-/tmp/tvlauncher-hb-action.log}
CRASHES=${CRASHES:-/tmp/tvlauncher-crashes}
LUNA_SEND=${LUNA_SEND:-luna-send}

bundled_version() {
  if [ -f "$PAYLOAD/VERSION" ]; then
    tr -d '\r\n' < "$PAYLOAD/VERSION"
  else
    echo "unknown"
  fi
}

require_root() {
  uid=$(id -u 2>/dev/null || echo 1)
  if [ "${ALLOW_NONROOT:-0}" != "1" ] && [ "$uid" != "0" ]; then
    echo "ERROR: Root privileges required (uid=$uid). Enable Root Execution in Homebrew Channel."
    exit 1
  fi
}

# Capture takeover.sh output via a regular file so spawned background watchers
# never inherit hbchannel.service/exec stdout/stderr pipes and cause a hang.
run_takeover() {
  rm -f "$ACTION_LOG"
  sh "$DEST/takeover.sh" "$@" </dev/null >"$ACTION_LOG" 2>&1
  rc=$?
  if [ -f "$ACTION_LOG" ]; then
    cat "$ACTION_LOG"
    rm -f "$ACTION_LOG"
  fi
  return $rc
}

crashes_1m() {
  n=0
  [ -f "$CRASHES" ] || { echo 0; return; }
  now=$(date +%s 2>/dev/null || echo 0)
  while read -r t; do
    case "$t" in
      ''|*[!0-9]*) continue ;;
    esac
    if [ $((now - t)) -le 60 ]; then
      n=$((n + 1))
    fi
  done < "$CRASHES"
  echo "$n"
}

detect_os_info() {
  if [ -f /etc/starfish-release ]; then
    tr '\n' ' ' < /etc/starfish-release | sed 's/[[:space:]][[:space:]]*/ /g; s/^ //; s/ $//'
  elif [ -f /etc/os-release ]; then
    sed -n 's/^PRETTY_NAME="\([^"]*\)".*/\1/p' /etc/os-release | head -n 1
  else
    uname -sr 2>/dev/null || echo "unknown"
  fi
}

do_status() {
  uid=$(id -u 2>/dev/null || echo 1)
  bver=$(bundled_version)
  installed=0
  iver=""
  if [ -x "$DEST/tvlauncher" ] && [ -f "$DEST/takeover.sh" ]; then
    installed=1
    if [ -f "$DEST/.hb-version" ]; then
      iver=$(tr -d '\r\n' < "$DEST/.hb-version")
    else
      iver="manual"
    fi
  fi
  active=0
  [ -f "$MARK" ] && active=1
  boot_on=0
  if [ -L "$HOOK" ] || [ -f "$HOOK" ]; then
    boot_on=1
  fi
  early_on=0
  [ -f "$EARLY_SH" ] && early_on=1
  noboot=0
  [ -e "$DEST/NOBOOT" ] && noboot=1
  wb_present=0
  [ -d "$WEBOSBREW" ] && wb_present=1
  home_bin=0
  [ -e "$HOME_EXE" ] && home_bin=1
  crashes=$(crashes_1m)
  osinfo=$(detect_os_info)

  printf 'UID=%s\n' "$uid"
  printf 'BUNDLED_VERSION=%s\n' "$bver"
  printf 'INSTALLED=%s\n' "$installed"
  printf 'INSTALLED_VERSION=%s\n' "$iver"
  printf 'ACTIVE=%s\n' "$active"
  printf 'BOOT_ENABLED=%s\n' "$boot_on"
  printf 'EARLY_BOOT=%s\n' "$early_on"
  printf 'NOBOOT=%s\n' "$noboot"
  printf 'WEBOSBREW_PRESENT=%s\n' "$wb_present"
  printf 'HOME_BIN_EXISTS=%s\n' "$home_bin"
  printf 'CRASHES_1M=%s\n' "$crashes"
  printf 'DEST=%s\n' "$DEST"
  printf 'OS_INFO=%s\n' "$osinfo"
}

do_install() {
  require_root
  bver=$(bundled_version)

  for f in tvlauncher takeover.sh debloat.sh boot.sh; do
    if [ ! -f "$PAYLOAD/$f" ]; then
      echo "ERROR: Missing $f in bundled payload ($PAYLOAD)."
      exit 1
    fi
  done

  mkdir -p "$DEST" || exit 1
  rm -f "$DEST/tvlauncher.new"

  # Stage binary under a new name so an active bind-mount is never overwritten in place.
  cp "$PAYLOAD/tvlauncher" "$DEST/tvlauncher.new" || exit 1
  chmod 755 "$DEST/tvlauncher.new" || exit 1

  cp "$PAYLOAD/takeover.sh" "$PAYLOAD/debloat.sh" "$PAYLOAD/boot.sh" "$DEST/" || exit 1
  chmod 755 "$DEST/takeover.sh" "$DEST/boot.sh" "$DEST/debloat.sh" || exit 1

  if [ -d "$PAYLOAD/lib" ]; then
    mkdir -p "$DEST/lib" || exit 1
    for so in "$PAYLOAD"/lib/*.so*; do
      [ -f "$so" ] || continue
      base=$(basename "$so")
      cp "$so" "$DEST/lib/$base.new" || exit 1
      chmod 755 "$DEST/lib/$base.new" || exit 1
      mv "$DEST/lib/$base.new" "$DEST/lib/$base" || exit 1
    done
  fi

  if [ -d "$PAYLOAD/hbr" ]; then
    mkdir -p "$DEST/hbr" || exit 1
    for hf in "$PAYLOAD"/hbr/*; do
      [ -f "$hf" ] || continue
      cp "$hf" "$DEST/hbr/" || exit 1
    done
    for hs in "$DEST"/hbr/*.sh; do
      [ -f "$hs" ] && chmod 755 "$hs"
    done
  fi

  for doc in LICENSE THIRD-PARTY-NOTICES.md README.md; do
    [ -f "$PAYLOAD/$doc" ] && cp "$PAYLOAD/$doc" "$DEST/"
  done
  for src in "$PAYLOAD"/earc_route-*-source.tar.gz; do
    [ -f "$src" ] && cp "$src" "$DEST/"
  done

  mv "$DEST/tvlauncher.new" "$DEST/tvlauncher" || exit 1
  printf '%s\n' "$bver" > "$DEST/.hb-version"

  # If tvlauncher is currently active as Home, cycle takeover so the bind-mount switches to the new binary.
  if [ -f "$MARK" ]; then
    echo "Installed v$bver; restarting active Home takeover..."
    run_takeover off || true
    run_takeover on || exit 1
    echo "Updated and restarted tvlauncher v$bver."
  else
    echo "Installed tvlauncher v$bver to $DEST."
  fi
}

do_on() {
  require_root
  if [ ! -x "$DEST/tvlauncher" ] || [ ! -f "$DEST/takeover.sh" ]; then
    echo "ERROR: tvlauncher is not installed in $DEST. Run install first."
    exit 1
  fi
  if [ ! -e "$HOME_EXE" ]; then
    echo "ERROR: $HOME_EXE does not exist on this TV firmware. tvlauncher takeover is unsupported here."
    exit 1
  fi
  if [ -f "$MARK" ]; then
    echo "tvlauncher is already active as Home; bringing Home to foreground."
    "$LUNA_SEND" -n 1 -w 5000 luna://com.webos.applicationManager/launch '{"id":"com.webos.app.home"}' </dev/null >/dev/null 2>&1 || true
    return 0
  fi
  run_takeover on || exit 1
  echo "tvlauncher is now active as Home until reboot."
}

do_off() {
  require_root
  if [ ! -f "$MARK" ]; then
    echo "tvlauncher is not currently active as Home."
    return 0
  fi
  if [ ! -f "$DEST/takeover.sh" ]; then
    echo "ERROR: $DEST/takeover.sh is missing; cannot revert cleanly."
    exit 1
  fi
  run_takeover off || exit 1
  echo "Reverted to stock LG Home."
}

do_boot_on() {
  require_root
  if [ ! -x "$DEST/tvlauncher" ] || [ ! -f "$DEST/takeover.sh" ]; then
    echo "ERROR: Install tvlauncher before enabling Start at Boot."
    exit 1
  fi
  if [ ! -e "$HOME_EXE" ]; then
    echo "ERROR: $HOME_EXE does not exist on this TV; refusing to enable boot takeover."
    exit 1
  fi
  rm -f "$DEST/NOBOOT"
  run_takeover boot on || exit 1
  echo "Start at Boot enabled (webosbrew init.d + early start)."
}

do_boot_off() {
  require_root
  if [ -f "$DEST/takeover.sh" ]; then
    run_takeover boot off || true
  fi
  rm -f "$HOOK"
  echo "Start at Boot disabled."
}

do_uninstall() {
  mode=$1
  require_root
  do_boot_off
  if [ -f "$MARK" ]; then
    do_off
  fi
  if [ -f "$MARK" ]; then
    echo "ERROR: Home takeover is still active ($MARK exists). Refusing to delete $DEST."
    exit 1
  fi
  if [ "$mode" = "keep-data" ]; then
    rm -rf "$DEST/tvlauncher" "$DEST/tvlauncher.new" "$DEST/takeover.sh" "$DEST/boot.sh" \
      "$DEST/debloat.sh" "$DEST/lib" "$DEST/hbr" "$DEST/.hb-version" \
      "$DEST/LICENSE" "$DEST/THIRD-PARTY-NOTICES.md" "$DEST/README.md" \
      "$DEST"/earc_route-*-source.tar.gz "$DEST/stub-noop"
    echo "Removed tvlauncher binaries and scripts (kept user settings and logins in $DEST)."
  else
    rm -rf "$DEST"
    echo "Completely removed $DEST."
  fi
}

case "$1" in
  status)
    do_status
    ;;
  install)
    do_install
    ;;
  install-and-on)
    do_install
    if [ ! -f "$MARK" ]; then
      do_on
    fi
    ;;
  on)
    do_on
    ;;
  off)
    do_off
    ;;
  boot-on)
    do_boot_on
    ;;
  boot-off)
    do_boot_off
    ;;
  uninstall)
    do_uninstall full
    ;;
  uninstall-keep-data)
    do_uninstall keep-data
    ;;
  *)
    echo "usage: $0 status|install|install-and-on|on|off|boot-on|boot-off|uninstall|uninstall-keep-data"
    exit 2
    ;;
esac
