#!/bin/sh
# Unit tests for app/manage.sh against a temporary mock TV filesystem.
set -eu

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

PAYLOAD="$TMP/app/payload"
DEST="$TMP/dest/tvlauncher"
MARK="$TMP/tmp/tvlauncher-home"
WEBOSBREW="$TMP/var/lib/webosbrew"
HOOK="$WEBOSBREW/init.d/20-tvlauncher-home"
EARLY_SH="$TMP/var/lib/tvlauncher/early.sh"
HOME_EXE="$TMP/usr/bin/com.webos.app.home"
ACTION_LOG="$TMP/tmp/action.log"
CRASHES="$TMP/tmp/crashes"
CALL_LOG="$TMP/tmp/takeover-calls.log"
FAKE_LUNA="$TMP/bin/luna-send"

mkdir -p "$PAYLOAD/lib" "$PAYLOAD/hbr" "$TMP/tmp" "$WEBOSBREW/init.d" "$TMP/usr/bin" "$TMP/bin"
cp "$REPO_ROOT/app/manage.sh" "$TMP/app/manage.sh"
chmod 755 "$TMP/app/manage.sh"

printf '#!/bin/sh\necho fake-tvlauncher\n' > "$PAYLOAD/tvlauncher"
printf '0.6.0\n' > "$PAYLOAD/VERSION"
printf '#!/bin/sh\necho boot\n' > "$PAYLOAD/boot.sh"
printf '#!/bin/sh\necho debloat\n' > "$PAYLOAD/debloat.sh"
printf 'so-bytes' > "$PAYLOAD/lib/libavformat-plx.so.63"
printf '#!/bin/sh\necho hbr\n' > "$PAYLOAD/hbr/hbr.sh"
printf 'license' > "$PAYLOAD/LICENSE"
printf 'fake-home' > "$HOME_EXE"
printf '#!/bin/sh\necho "luna:$*" >> "%s"\n' "$CALL_LOG" > "$FAKE_LUNA"
chmod 755 "$FAKE_LUNA"

cat > "$PAYLOAD/takeover.sh" <<EOF
#!/bin/sh
echo "takeover:\$*" >> "$CALL_LOG"
case "\$1" in
  on)
    touch "$MARK"
    echo "mock takeover on"
    ;;
  off)
    rm -f "$MARK"
    echo "mock takeover off"
    ;;
  boot)
    if [ "\$2" = "on" ]; then
      ln -sf "$DEST/boot.sh" "$HOOK"
      mkdir -p "$(dirname "$EARLY_SH")"
      echo "#!/bin/sh" > "$EARLY_SH"
      echo "mock boot on"
    elif [ "\$2" = "off" ]; then
      rm -f "$HOOK" "$EARLY_SH"
      echo "mock boot off"
    fi
    ;;
esac
EOF

run_mgr() {
  ALLOW_NONROOT=1 \
  PAYLOAD="$PAYLOAD" \
  DEST="$DEST" \
  MARK="$MARK" \
  HOOK="$HOOK" \
  WEBOSBREW="$WEBOSBREW" \
  EARLY_SH="$EARLY_SH" \
  HOME_EXE="$HOME_EXE" \
  ACTION_LOG="$ACTION_LOG" \
  CRASHES="$CRASHES" \
  LUNA_SEND="$FAKE_LUNA" \
  sh "$TMP/app/manage.sh" "$@"
}

assert_contains() {
  haystack=$1
  needle=$2
  case "$haystack" in
    *"$needle"*) ;;
    *)
      echo "ASSERTION FAILED: expected to find '$needle' in:" >&2
      echo "$haystack" >&2
      exit 1
      ;;
  esac
}

# 1. Initial status (not installed).
st=$(run_mgr status)
assert_contains "$st" "BUNDLED_VERSION=0.6.0"
assert_contains "$st" "INSTALLED=0"
assert_contains "$st" "ACTIVE=0"
assert_contains "$st" "BOOT_ENABLED=0"
assert_contains "$st" "HOME_BIN_EXISTS=1"

# 2. Install & activate.
out=$(run_mgr install-and-on)
assert_contains "$out" "Installed tvlauncher v0.6.0"
assert_contains "$out" "tvlauncher is now active as Home"
[ -x "$DEST/tvlauncher" ]
[ -x "$DEST/takeover.sh" ]
[ -f "$DEST/lib/libavformat-plx.so.63" ]
[ -x "$DEST/hbr/hbr.sh" ]
[ -f "$MARK" ]

# 3. Create user config file and verify update preserves it & restarts active Home.
printf '{"profile":"owner"}\n' > "$DEST/state.json"
printf '0.7.0\n' > "$PAYLOAD/VERSION"
out=$(run_mgr install)
assert_contains "$out" "Updated and restarted tvlauncher v0.7.0"
[ "$(cat "$DEST/state.json")" = '{"profile":"owner"}' ]
[ "$(cat "$DEST/.hb-version")" = "0.7.0" ]

# 4. Enable boot & check status.
out=$(run_mgr boot-on)
assert_contains "$out" "Start at Boot enabled"
st=$(run_mgr status)
assert_contains "$st" "INSTALLED=1"
assert_contains "$st" "INSTALLED_VERSION=0.7.0"
assert_contains "$st" "ACTIVE=1"
assert_contains "$st" "BOOT_ENABLED=1"
assert_contains "$st" "EARLY_BOOT=1"

# 5. Revert Home (off) and verify status.
out=$(run_mgr off)
assert_contains "$out" "Reverted to stock LG Home"
[ ! -f "$MARK" ]

# 6. Re-activate then uninstall keeping data.
run_mgr on >/dev/null
[ -f "$MARK" ]
out=$(run_mgr uninstall-keep-data)
assert_contains "$out" "kept user settings"
[ ! -f "$MARK" ]
[ ! -e "$HOOK" ]
[ ! -e "$DEST/tvlauncher" ]
[ -f "$DEST/state.json" ]

# 7. Reinstall and full uninstall.
run_mgr install-and-on >/dev/null
run_mgr boot-on >/dev/null
out=$(run_mgr uninstall)
assert_contains "$out" "Completely removed"
[ ! -d "$DEST" ]
[ ! -f "$MARK" ]
[ ! -e "$HOOK" ]

echo "ALL manage.sh TESTS PASSED"
