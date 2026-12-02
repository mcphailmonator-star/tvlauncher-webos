/* tvlauncher Manager for LG webOS Homebrew Channel (ES5-compatible for webOS 4-26). */
(function () {
  'use strict';

  var APP_ID = 'com.mcphailmonator.tvlauncher';
  var HB_SERVICE = 'luna://org.webosbrew.hbchannel.service';
  var DEFAULT_TIMEOUT_MS = 45000;

  var state = {
    busy: false,
    modalOpen: false,
    focusIdx: 0,
    modalFocusIdx: 0,
    rootOk: false,
    status: null,
    logs: []
  };

  var el = {
    rootPill: document.getElementById('root-pill'),
    alertBanner: document.getElementById('alert-banner'),
    statBundled: document.getElementById('stat-bundled'),
    statInstalled: document.getElementById('stat-installed'),
    statActive: document.getElementById('stat-active'),
    statBoot: document.getElementById('stat-boot'),
    statHomeBin: document.getElementById('stat-homebin'),
    statOs: document.getElementById('stat-os'),
    logBox: document.getElementById('log-box'),
    btnPrimary: document.getElementById('btn-primary'),
    btnPrimaryTitle: document.getElementById('btn-primary-title'),
    btnPrimaryDesc: document.getElementById('btn-primary-desc'),
    btnInstallOnly: document.getElementById('btn-install-only'),
    btnInstallTitle: document.getElementById('btn-install-title'),
    btnToggleHome: document.getElementById('btn-toggle-home'),
    btnHomeTitle: document.getElementById('btn-home-title'),
    btnHomeDesc: document.getElementById('btn-home-desc'),
    btnToggleBoot: document.getElementById('btn-toggle-boot'),
    btnBootTitle: document.getElementById('btn-boot-title'),
    btnBootDesc: document.getElementById('btn-boot-desc'),
    btnRefresh: document.getElementById('btn-refresh'),
    btnUninstall: document.getElementById('btn-uninstall'),
    modalBackdrop: document.getElementById('modal-backdrop'),
    modalTitle: document.getElementById('modal-title'),
    modalBody: document.getElementById('modal-body'),
    modalActions: document.getElementById('modal-actions'),
    busyOverlay: document.getElementById('busy-overlay'),
    busyText: document.getElementById('busy-text')
  };

  var actionButtons = [
    el.btnPrimary,
    el.btnInstallOnly,
    el.btnToggleHome,
    el.btnToggleBoot,
    el.btnRefresh,
    el.btnUninstall
  ];

  function appendLog(line) {
    if (!line) return;
    var now = new Date();
    var hh = ('0' + now.getHours()).slice(-2);
    var mm = ('0' + now.getMinutes()).slice(-2);
    var ss = ('0' + now.getSeconds()).slice(-2);
    var lines = String(line).replace(/\r\n/g, '\n').split('\n');
    for (var i = 0; i < lines.length; i++) {
      var trimmed = lines[i].replace(/\s+$/, '');
      if (trimmed.length > 0) {
        state.logs.push('[' + hh + ':' + mm + ':' + ss + '] ' + trimmed);
      }
    }
    if (state.logs.length > 120) {
      state.logs = state.logs.slice(state.logs.length - 120);
    }
    el.logBox.textContent = state.logs.join('\n');
    el.logBox.scrollTop = el.logBox.scrollHeight;
  }

  function setBanner(text, kind) {
    if (!text) {
      el.alertBanner.className = 'banner hidden';
      el.alertBanner.textContent = '';
      return;
    }
    el.alertBanner.textContent = text;
    el.alertBanner.className = 'banner' + (kind ? ' banner-' + kind : '');
  }

  function setBusy(busy, message) {
    state.busy = busy;
    if (busy) {
      el.busyText.textContent = message || 'Working...';
      el.busyOverlay.className = 'busy-overlay';
    } else {
      el.busyOverlay.className = 'busy-overlay hidden';
    }
  }

  function detectAppDir() {
    try {
      var p = decodeURIComponent(window.location.pathname || '');
      var dir = p.replace(/\/[^\/]*$/, '');
      if (/^\/(media|usr|var)\/[A-Za-z0-9._\/-]+$/.test(dir)) {
        return dir;
      }
    } catch (e) {
      // Fall back to default developer install path.
    }
    return '/media/developer/apps/usr/palm/applications/' + APP_ID;
  }

  function buildManageCommand(subcmd) {
    var appDir = detectAppDir();
    var fallback1 = '/media/developer/apps/usr/palm/applications/' + APP_ID;
    var fallback2 = '/media/cryptofs/apps/usr/palm/applications/' + APP_ID;
    return (
      'for d in "' + appDir + '" "' + fallback1 + '" "' + fallback2 + '"; do ' +
      'if [ -f "$d/manage.sh" ]; then exec /bin/sh "$d/manage.sh" ' + subcmd + '; fi; ' +
      'done; echo "ERROR: manage.sh not found in app directory"; exit 1'
    );
  }

  function lunaCall(uri, payload, timeoutMs, cb) {
    var BridgeClass = window.WebOSServiceBridge || window.PalmServiceBridge || null;
    if (!BridgeClass) {
      cb({
        returnValue: false,
        errorText: 'No webOS service bridge detected (open this app on an LG webOS TV).'
      });
      return;
    }

    var done = false;
    var timer = setTimeout(function () {
      if (done) return;
      done = true;
      try {
        if (bridge && typeof bridge.cancel === 'function') bridge.cancel();
      } catch (e) {}
      cb({ returnValue: false, errorText: 'Service call timed out after ' + timeoutMs + ' ms' });
    }, timeoutMs || DEFAULT_TIMEOUT_MS);

    var bridge = new BridgeClass();
    bridge.onservicecallback = function (msg) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      try {
        if (typeof bridge.cancel === 'function') bridge.cancel();
      } catch (e) {}
      try {
        cb(JSON.parse(msg));
      } catch (e) {
        cb({ returnValue: false, errorText: 'Invalid JSON reply: ' + msg });
      }
    };

    try {
      bridge.call(uri, JSON.stringify(payload || {}));
    } catch (e) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      cb({ returnValue: false, errorText: String(e) });
    }
  }

  function hbExec(subcmd, cb) {
    lunaCall(HB_SERVICE + '/exec', { command: buildManageCommand(subcmd) }, DEFAULT_TIMEOUT_MS, function (res) {
      cb(res || { returnValue: false, errorText: 'Empty response' });
    });
  }

  function parseKeyValues(text) {
    var out = {};
    var lines = String(text || '').replace(/\r\n/g, '\n').split('\n');
    for (var i = 0; i < lines.length; i++) {
      var idx = lines[i].indexOf('=');
      if (idx > 0) {
        out[lines[i].slice(0, idx)] = lines[i].slice(idx + 1);
      }
    }
    return out;
  }

  function renderStatus(st) {
    state.status = st;

    var bundled = st.BUNDLED_VERSION || 'unknown';
    var installed = st.INSTALLED === '1';
    var installedVer = st.INSTALLED_VERSION || '';
    var active = st.ACTIVE === '1';
    var bootEnabled = st.BOOT_ENABLED === '1';
    var earlyBoot = st.EARLY_BOOT === '1';
    var homeBin = st.HOME_BIN_EXISTS === '1';
    var isRoot = st.UID === '0';
    var updateAvailable = installed && installedVer && installedVer !== bundled;

    state.rootOk = isRoot;

    if (isRoot) {
      el.rootPill.className = 'pill pill-ok';
      el.rootPill.textContent = 'Root Ready (uid=0)';
    } else {
      el.rootPill.className = 'pill pill-err';
      el.rootPill.textContent = 'No Root Access';
    }

    el.statBundled.textContent = 'v' + bundled;
    el.statBundled.className = 'stat-value';

    if (!installed) {
      el.statInstalled.textContent = 'Not installed';
      el.statInstalled.className = 'stat-value val-warn';
    } else if (updateAvailable) {
      el.statInstalled.textContent = (installedVer === 'manual' ? 'Manual install' : 'v' + installedVer) + ' (Update ready)';
      el.statInstalled.className = 'stat-value val-warn';
    } else {
      el.statInstalled.textContent = 'v' + installedVer;
      el.statInstalled.className = 'stat-value val-ok';
    }

    if (active) {
      el.statActive.textContent = 'tvlauncher (Active)';
      el.statActive.className = 'stat-value val-ok';
    } else {
      el.statActive.textContent = 'Stock LG Home';
      el.statActive.className = 'stat-value';
    }

    if (bootEnabled) {
      el.statBoot.textContent = earlyBoot ? 'Enabled (Early + init.d)' : 'Enabled (init.d)';
      el.statBoot.className = 'stat-value val-ok';
    } else {
      el.statBoot.textContent = 'Disabled (manual)';
      el.statBoot.className = 'stat-value';
    }

    if (homeBin) {
      el.statHomeBin.textContent = '/usr/bin/com.webos.app.home OK';
      el.statHomeBin.className = 'stat-value val-ok';
    } else {
      el.statHomeBin.textContent = 'Missing (unsupported firmware)';
      el.statHomeBin.className = 'stat-value val-err';
    }

    el.statOs.textContent = st.OS_INFO || 'Unknown';

    // Update contextual banner.
    if (!isRoot) {
      setBanner(
        'Homebrew Channel is not executing commands as root. Open Homebrew Channel and ensure Root Execution is enabled.',
        'error'
      );
    } else if (!homeBin) {
      setBanner(
        '/usr/bin/com.webos.app.home was not found on this TV. Mokto/tvlauncher requires this LG Home binary (developed on webOS 6 / LG C1).',
        'error'
      );
    } else if (updateAvailable) {
      setBanner(
        'A newer tvlauncher payload (v' + bundled + ') is bundled in this app. Select "Update & Restart tvlauncher" to apply it while keeping all settings.',
        'info'
      );
    } else if (st.NOBOOT === '1') {
      setBanner('NOBOOT file is present in /media/developer/tvlauncher — boot takeover is currently bypassed.', '');
    } else {
      setBanner('', '');
    }

    // Update button labels & actions dynamically.
    if (!installed) {
      el.btnPrimary.setAttribute('data-action', 'install-and-on');
      el.btnPrimaryTitle.textContent = 'Install & Activate tvlauncher v' + bundled;
      el.btnPrimaryDesc.textContent = 'Copies files to /media/developer/tvlauncher and starts tvlauncher as Home for this boot';
      el.btnInstallTitle.textContent = 'Install Files Only (Do Not Activate)';
    } else if (updateAvailable) {
      el.btnPrimary.setAttribute('data-action', 'install-and-on');
      el.btnPrimaryTitle.textContent = 'Update & Restart tvlauncher (v' + bundled + ')';
      el.btnPrimaryDesc.textContent = 'Replaces binaries & scripts cleanly while keeping your profiles, Jellyfin, and Plex logins';
      el.btnInstallTitle.textContent = 'Update Files Only (v' + bundled + ')';
    } else if (!active) {
      el.btnPrimary.setAttribute('data-action', 'on');
      el.btnPrimaryTitle.textContent = 'Activate tvlauncher Now';
      el.btnPrimaryDesc.textContent = 'Switches Home to tvlauncher v' + bundled + ' for this boot (press Home anytime)';
      el.btnInstallTitle.textContent = 'Reinstall Bundled Files (v' + bundled + ')';
    } else {
      el.btnPrimary.setAttribute('data-action', 'on');
      el.btnPrimaryTitle.textContent = 'Open tvlauncher Home';
      el.btnPrimaryDesc.textContent = 'tvlauncher v' + bundled + ' is active — jump directly to Home';
      el.btnInstallTitle.textContent = 'Reinstall & Restart (v' + bundled + ')';
    }

    if (active) {
      el.btnToggleHome.setAttribute('data-action', 'off');
      el.btnHomeTitle.textContent = 'Revert to Stock LG Home (This Boot)';
      el.btnHomeDesc.textContent = 'Unmounts tvlauncher and restores LG Home immediately without rebooting';
    } else {
      el.btnToggleHome.setAttribute('data-action', 'on');
      el.btnHomeTitle.textContent = 'Activate as Home (This Boot)';
      el.btnHomeDesc.textContent = 'RAM-only bind mount over LG Home; reboot restores stock Home unless Start at Boot is enabled';
    }

    if (bootEnabled) {
      el.btnToggleBoot.setAttribute('data-action', 'boot-off');
      el.btnBootTitle.textContent = 'Disable Start at Boot';
      el.btnBootDesc.textContent = 'Removes webosbrew init.d hook and early-start service so reboot returns to stock LG Home';
    } else {
      el.btnToggleBoot.setAttribute('data-action', 'boot-on');
      el.btnBootTitle.textContent = 'Enable Start at Boot';
      el.btnBootDesc.textContent = 'Runs tvlauncher automatically after every reboot. Verify manual activation works first!';
    }
  }

  function refreshStatus(silent) {
    if (!silent) setBusy(true, 'Checking TV status...');
    lunaCall(HB_SERVICE + '/checkRoot', {}, 10000, function (rootRes) {
      if (!rootRes || rootRes.returnValue !== true) {
        setBusy(false);
        el.rootPill.className = 'pill pill-err';
        var hasErrText = rootRes && rootRes.errorText;
        if (rootRes && rootRes.returnValue === false && !hasErrText) {
          el.rootPill.textContent = 'Not Rooted';
          setBanner(
            'Homebrew Channel is running without root privileges. Root your TV and ensure Root Execution is enabled in Homebrew Channel.',
            'error'
          );
          appendLog('checkRoot returned false (Homebrew Channel service is not running as root).');
        } else {
          el.rootPill.textContent = 'HBChannel Unavailable';
          var errMsg = hasErrText ? rootRes.errorText : 'Cannot reach org.webosbrew.hbchannel.service';
          if (errMsg.indexOf('Denied') !== -1) {
            setBanner(
              'Permission denied calling org.webosbrew.hbchannel.service. Update Homebrew Channel to v0.8.0+ and ensure Root Execution is active.',
              'error'
            );
          } else {
            setBanner(errMsg, 'error');
          }
          appendLog('checkRoot failed: ' + errMsg);
        }
        return;
      }

      hbExec('status', function (res) {
        setBusy(false);
        if (!res || res.returnValue !== true) {
          el.rootPill.className = 'pill pill-err';
          el.rootPill.textContent = 'Exec Failed';
          var e = (res && (res.stderrString || res.errorText || res.error)) || 'Unknown error';
          setBanner('Failed to query tvlauncher status: ' + e, 'error');
          appendLog('status error: ' + e);
          return;
        }
        var parsed = parseKeyValues(res.stdoutString || '');
        renderStatus(parsed);
        appendLog('Status refreshed (bundled v' + (parsed.BUNDLED_VERSION || '?') + ', active=' + (parsed.ACTIVE || '0') + ', boot=' + (parsed.BOOT_ENABLED || '0') + ').');
      });
    });
  }

  function runManagedAction(subcmd, busyMsg) {
    if (state.busy) return;
    setBusy(true, busyMsg);
    appendLog('Running: manage.sh ' + subcmd);
    hbExec(subcmd, function (res) {
      setBusy(false);
      if (res && res.stdoutString) appendLog(res.stdoutString);
      if (res && res.stderrString) appendLog(res.stderrString);
      if (!res || res.returnValue !== true) {
        var err = (res && (res.errorText || res.error || res.stderrString)) || 'Command failed';
        setBanner('Action failed: ' + err, 'error');
        appendLog('FAILED (' + subcmd + '): ' + err);
      } else {
        setBanner('', '');
      }
      refreshStatus(true);
    });
  }

  function openModal(title, body, choices) {
    state.modalOpen = true;
    state.modalFocusIdx = 0;
    el.modalTitle.textContent = title;
    el.modalBody.textContent = body;
    el.modalActions.innerHTML = '';

    for (var i = 0; i < choices.length; i++) {
      (function (choice, idx) {
        var btn = document.createElement('button');
        btn.className = 'modal-btn' + (choice.danger ? ' modal-danger' : '');
        btn.textContent = choice.label;
        btn.setAttribute('tabindex', '0');
        btn.addEventListener('click', function () {
          closeModal();
          if (choice.onSelect) choice.onSelect();
        });
        btn.addEventListener('mouseenter', function () {
          setModalFocus(idx);
        });
        el.modalActions.appendChild(btn);
      })(choices[i], i);
    }

    el.modalBackdrop.className = 'modal-backdrop';
    setModalFocus(0);
  }

  function closeModal() {
    state.modalOpen = false;
    el.modalBackdrop.className = 'modal-backdrop hidden';
    el.modalActions.innerHTML = '';
    setFocus(state.focusIdx);
  }

  function setModalFocus(idx) {
    var btns = el.modalActions.querySelectorAll('.modal-btn');
    if (!btns.length) return;
    if (idx < 0) idx = btns.length - 1;
    if (idx >= btns.length) idx = 0;
    state.modalFocusIdx = idx;
    for (var i = 0; i < btns.length; i++) {
      if (i === idx) {
        btns[i].className = btns[i].className.replace(/\bfocused\b/g, '').trim() + ' focused';
        btns[i].focus();
      } else {
        btns[i].className = btns[i].className.replace(/\bfocused\b/g, '').trim();
      }
    }
  }

  function setFocus(idx) {
    if (idx < 0) idx = actionButtons.length - 1;
    if (idx >= actionButtons.length) idx = 0;
    state.focusIdx = idx;
    for (var i = 0; i < actionButtons.length; i++) {
      var cls = actionButtons[i].className.replace(/\bfocused\b/g, '').replace(/\s+/g, ' ').trim();
      if (i === idx) {
        actionButtons[i].className = cls + ' focused';
        actionButtons[i].focus();
      } else {
        actionButtons[i].className = cls;
      }
    }
  }

  function handleAction(action) {
    if (state.busy) return;
    if (action === 'refresh') {
      refreshStatus(false);
      return;
    }
    if (action === 'install') {
      runManagedAction('install', 'Installing tvlauncher files...');
      return;
    }
    if (action === 'install-and-on') {
      runManagedAction('install-and-on', 'Installing and activating tvlauncher...');
      return;
    }
    if (action === 'on') {
      runManagedAction('on', 'Activating tvlauncher as Home...');
      return;
    }
    if (action === 'off') {
      runManagedAction('off', 'Restoring stock LG Home...');
      return;
    }
    if (action === 'boot-on') {
      openModal(
        'Enable Start at Boot?',
        'tvlauncher will automatically take over Home on every TV reboot. Make sure manual activation works on your TV first and keep SSH enabled in Homebrew Channel as a safety net.',
        [
          {
            label: 'Enable Start at Boot',
            onSelect: function () {
              runManagedAction('boot-on', 'Enabling Start at Boot...');
            }
          },
          { label: 'Cancel' }
        ]
      );
      return;
    }
    if (action === 'boot-off') {
      runManagedAction('boot-off', 'Disabling Start at Boot...');
      return;
    }
    if (action === 'uninstall-prompt') {
      openModal(
        'Uninstall tvlauncher?',
        'This disables Start at Boot, restores stock LG Home, and removes tvlauncher from /media/developer/tvlauncher. Choose whether to keep your profiles and Jellyfin/Plex logins.',
        [
          {
            label: 'Remove Binaries Only (Keep Settings & Logins)',
            onSelect: function () {
              runManagedAction('uninstall-keep-data', 'Removing tvlauncher binaries...');
            }
          },
          {
            label: 'Full Uninstall (Delete Everything)',
            danger: true,
            onSelect: function () {
              runManagedAction('uninstall', 'Uninstalling tvlauncher completely...');
            }
          },
          { label: 'Cancel' }
        ]
      );
    }
  }

  function bindEvents() {
    for (var i = 0; i < actionButtons.length; i++) {
      (function (btn, idx) {
        btn.addEventListener('click', function () {
          handleAction(btn.getAttribute('data-action'));
        });
        btn.addEventListener('mouseenter', function () {
          if (!state.modalOpen && !state.busy) setFocus(idx);
        });
      })(actionButtons[i], i);
    }

    document.addEventListener('keydown', function (ev) {
      var code = ev.keyCode || ev.which;

      if (state.busy) {
        ev.preventDefault();
        return;
      }

      if (state.modalOpen) {
        if (code === 38) {
          ev.preventDefault();
          setModalFocus(state.modalFocusIdx - 1);
        } else if (code === 40) {
          ev.preventDefault();
          setModalFocus(state.modalFocusIdx + 1);
        } else if (code === 13) {
          ev.preventDefault();
          var btns = el.modalActions.querySelectorAll('.modal-btn');
          if (btns[state.modalFocusIdx]) btns[state.modalFocusIdx].click();
        } else if (code === 461 || code === 27 || code === 8) {
          ev.preventDefault();
          closeModal();
        }
        return;
      }

      if (code === 38) {
        ev.preventDefault();
        setFocus(state.focusIdx - 1);
      } else if (code === 40) {
        ev.preventDefault();
        setFocus(state.focusIdx + 1);
      } else if (code === 13) {
        ev.preventDefault();
        var activeBtn = actionButtons[state.focusIdx];
        if (activeBtn) handleAction(activeBtn.getAttribute('data-action'));
      } else if (code === 461 || code === 27) {
        ev.preventDefault();
        if (window.webOSSystem && typeof window.webOSSystem.close === 'function') {
          window.webOSSystem.close();
        } else {
          window.close();
        }
      }
    });
  }

  bindEvents();
  setFocus(0);
  refreshStatus(false);
})();
