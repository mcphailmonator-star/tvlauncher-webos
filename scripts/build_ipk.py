#!/usr/bin/env python3
"""Build a webOS pkgverifier-compliant .ipk wrapping Mokto/tvlauncher + Homebrew Channel feed JSONs."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import struct
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

DEFAULT_APP_ID = "com.mcphailmonator.tvlauncher"
DEFAULT_REPO = "mcphailmonator-star/tvlauncher-webos"
UPSTREAM_REPO = "Mokto/tvlauncher"
IPK_MTIME = int(os.environ.get("IPK_MTIME", "1704067200"))  # 2024-01-01 00:00:00 UTC

TEXT_EXTS = {".sh", ".html", ".js", ".css", ".json", ".md", ".txt"}
TEXT_NAMES = {"VERSION", "LICENSE", "NOTICE", "THIRD-PARTY-NOTICES.md"}


def gzip_unix_bytes(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=6) as gz:
        gz.write(raw)
    out = bytearray(buf.getvalue())
    out[9] = 3  # Unix OS byte matching gzip -n / ares-package
    return bytes(out)


def add_ustar_dir(tf: tarfile.TarFile, arcname: str, mode: int) -> None:
    ti = tarfile.TarInfo(arcname)
    ti.type = tarfile.DIRTYPE
    ti.mode = mode
    ti.uid = 0
    ti.gid = 0
    ti.uname = "root"
    ti.gname = "root"
    ti.mtime = IPK_MTIME
    ti.tobuf(tarfile.USTAR_FORMAT)
    tf.addfile(ti)


def add_ustar_file(tf: tarfile.TarFile, arcname: str, payload: bytes, mode: int) -> None:
    ti = tarfile.TarInfo(arcname)
    ti.type = tarfile.REGTYPE
    ti.mode = mode
    ti.uid = 0
    ti.gid = 0
    ti.uname = "root"
    ti.gname = "root"
    ti.mtime = IPK_MTIME
    ti.size = len(payload)
    ti.tobuf(tarfile.USTAR_FORMAT)
    tf.addfile(ti, io.BytesIO(payload))


def normalize_if_text(path: Path, data: bytes) -> bytes:
    if path.suffix.lower() in TEXT_EXTS or path.name in TEXT_NAMES:
        if b"\x00" not in data:
            return data.replace(b"\r\n", b"\n")
    return data


def github_get_json(url: str) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "tvlauncher-webos-builder",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dest: Path) -> None:
    headers = {"User-Agent": "tvlauncher-webos-builder"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and "github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as fh:
        shutil.copyfileobj(resp, fh)


def resolve_upstream_release(tag: str | None, work_dir: Path) -> tuple[str, str, Path, str]:
    """Download the requested (or latest) Mokto/tvlauncher webos-arm tarball and verify its SHA-256."""
    releases = github_get_json(f"https://api.github.com/repos/{UPSTREAM_REPO}/releases?per_page=20")
    assert isinstance(releases, list), "unexpected GitHub releases response"

    chosen = None
    for rel in releases:
        if tag and rel.get("tag_name") != tag:
            continue
        assets = rel.get("assets") or []
        tgz = next((a for a in assets if re.fullmatch(r"tvlauncher-[0-9.]+-webos-arm\.tar\.gz", a["name"])), None)
        if tgz:
            chosen = (rel, tgz, next((a for a in assets if a["name"] == tgz["name"] + ".sha256"), None))
            break
    if not chosen:
        raise RuntimeError(f"Could not find a tvlauncher-*-webos-arm.tar.gz release in {UPSTREAM_REPO} (tag={tag})")

    rel, tgz_asset, sha_asset = chosen
    upstream_tag = rel["tag_name"]
    m = re.fullmatch(r"tvlauncher-([0-9.]+)-webos-arm\.tar\.gz", tgz_asset["name"])
    assert m
    version = m.group(1)

    tgz_path = work_dir / tgz_asset["name"]
    print(f"Downloading {tgz_asset['browser_download_url']}...")
    download_file(tgz_asset["browser_download_url"], tgz_path)

    actual_sha = hashlib.sha256(tgz_path.read_bytes()).hexdigest()
    if sha_asset:
        sha_path = work_dir / sha_asset["name"]
        download_file(sha_asset["browser_download_url"], sha_path)
        expected_sha = sha_path.read_text(encoding="utf-8").strip().split()[0].lower()
        if actual_sha != expected_sha:
            raise RuntimeError(f"SHA-256 mismatch for {tgz_path.name}: expected {expected_sha}, got {actual_sha}")
        print(f"Verified upstream SHA-256: {actual_sha}")
    else:
        print(f"Computed upstream SHA-256 (no .sha256 asset): {actual_sha}")

    return upstream_tag, version, tgz_path, actual_sha


def extract_upstream_payload(tgz_path: Path, payload_dir: Path, version: str) -> None:
    payload_dir.mkdir(parents=True, exist_ok=True)
    skip_names = {"install.sh"}

    with tarfile.open(tgz_path, "r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if len(parts) < 2 or any(p in ("..", "") or p.startswith("/") for p in parts):
                raise RuntimeError(f"Unsafe path in upstream tarball: {member.name!r}")
            rel = Path(*parts[1:])
            if rel.as_posix() in skip_names:
                continue
            dest = payload_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = tf.extractfile(member).read()
            dest.write_bytes(data)

    (payload_dir / "VERSION").write_bytes(f"{version}\n".encode("utf-8"))

    for required in ("tvlauncher", "takeover.sh", "boot.sh", "debloat.sh"):
        if not (payload_dir / required).is_file():
            raise RuntimeError(f"Upstream tarball is missing required file: {required}")


def is_executable_entry(rel_posix: str) -> bool:
    name = rel_posix.rsplit("/", 1)[-1]
    if name.endswith(".sh"):
        return True
    if rel_posix.endswith("/payload/tvlauncher"):
        return True
    if "/payload/lib/" in rel_posix and ".so" in name:
        return True
    return False


def build_ipk(
    repo_root: Path,
    app_id: str,
    version: str,
    repo_slug: str,
    payload_stage: Path,
    out_ipk: Path,
) -> tuple[int, int]:
    app_src = repo_root / "app"
    stage_root = payload_stage.parent / "ipk_data"
    if stage_root.exists():
        shutil.rmtree(stage_root)

    app_dest = stage_root / "usr" / "palm" / "applications" / app_id
    pkg_dest = stage_root / "usr" / "palm" / "packages" / app_id
    app_dest.mkdir(parents=True, exist_ok=True)
    pkg_dest.mkdir(parents=True, exist_ok=True)

    # Copy manager web app files.
    for fname in ("index.html", "styles.css", "app.js", "manage.sh"):
        src = app_src / fname
        (app_dest / fname).write_bytes(normalize_if_text(src, src.read_bytes()))

    assets_dest = app_dest / "assets"
    assets_dest.mkdir(parents=True, exist_ok=True)
    for icon_name in ("icon80.png", "icon130.png", "icon160.png"):
        shutil.copy2(app_src / "assets" / icon_name, assets_dest / icon_name)

    # Render appinfo.json and packageinfo.json.
    appinfo_tpl = (app_src / "appinfo.json.in").read_text(encoding="utf-8")
    appinfo_text = (
        appinfo_tpl.replace("@APP_ID@", app_id)
        .replace("@APP_VERSION@", version)
        .replace("\r\n", "\n")
    )
    json.loads(appinfo_text)  # validate JSON
    (app_dest / "appinfo.json").write_bytes(appinfo_text.encode("utf-8"))

    packageinfo = {
        "id": app_id,
        "version": version,
        "app": app_id,
    }
    (pkg_dest / "packageinfo.json").write_bytes((json.dumps(packageinfo, indent=2) + "\n").encode("utf-8"))

    # Copy payload tree into usr/palm/applications/<app_id>/payload/.
    shutil.copytree(payload_stage, app_dest / "payload")

    # Walk usr/ deterministically matching ares-package and compute Installed-Size.
    usr_root = stage_root / "usr"
    file_bytes = 0
    dir_count = 1  # root '.' plus every directory under usr/
    entries: list[tuple[str, bool, Path | None, int]] = []

    for cur_dir, dirnames, filenames in os.walk(usr_root):
        dirnames.sort()
        filenames.sort()
        cur_path = Path(cur_dir)
        rel_dir = cur_path.relative_to(stage_root).as_posix()
        dir_count += 1
        entries.append((rel_dir, True, None, 0o755))
        for fname in filenames:
            fpath = cur_path / fname
            rel_file = fpath.relative_to(stage_root).as_posix()
            raw = normalize_if_text(fpath, fpath.read_bytes())
            fpath.write_bytes(raw)
            mode = 0o755 if is_executable_entry(rel_file) else 0o644
            file_bytes += len(raw)
            entries.append((rel_file, False, fpath, mode))

    installed_size = file_bytes + dir_count * 4096

    control_text = (
        f"Package: {app_id}\n"
        f"Version: {version}\n"
        f"Section: misc\n"
        f"Priority: optional\n"
        f"Architecture: all\n"
        f"Installed-Size: {installed_size}\n"
        f"Maintainer: {repo_slug.split('/')[0]} <https://github.com/{repo_slug}>\n"
        f"Description: Homebrew Channel installer & manager for Mokto/tvlauncher on rooted LG webOS TVs.\n"
        f"webOS-Package-Format-Version: 2\n"
        f"webOS-Packager-Version: x.y.x\n"
    )
    control_bytes = control_text.encode("utf-8")

    # Build POSIX ustar control.tar.gz.
    ctrl_buf = io.BytesIO()
    with tarfile.open(fileobj=ctrl_buf, mode="w:", format=tarfile.USTAR_FORMAT) as tf:
        add_ustar_file(tf, "control", control_bytes, 0o644)
    ctrl_raw = ctrl_buf.getvalue()
    assert ctrl_raw[257:263] == b"ustar\x00", "control tar is not POSIX ustar"
    control_tgz = gzip_unix_bytes(ctrl_raw)

    # Build POSIX ustar data.tar.gz.
    data_buf = io.BytesIO()
    with tarfile.open(fileobj=data_buf, mode="w:", format=tarfile.USTAR_FORMAT) as tf:
        for arcname, is_dir, fpath, mode in entries:
            if is_dir:
                add_ustar_dir(tf, arcname, mode)
            else:
                assert fpath is not None
                add_ustar_file(tf, arcname, fpath.read_bytes(), mode)
    data_raw = data_buf.getvalue()
    assert data_raw[257:263] == b"ustar\x00", "data tar is not POSIX ustar"
    data_tgz = gzip_unix_bytes(data_raw)

    debian_binary = b"2.0\n"

    ar_chunks = [b"!<arch>\n"]
    for name, payload in (
        ("debian-binary", debian_binary),
        ("control.tar.gz", control_tgz),
        ("data.tar.gz", data_tgz),
    ):
        hdr = (
            name.encode("ascii").ljust(16)
            + str(IPK_MTIME).encode("ascii").ljust(12)
            + b"0".ljust(6)
            + b"0".ljust(6)
            + b"100644".ljust(8)
            + str(len(payload)).encode("ascii").ljust(10)
            + b"`\n"
        )
        assert len(hdr) == 60
        ar_chunks.append(hdr)
        ar_chunks.append(payload)
        if len(payload) % 2:
            ar_chunks.append(b"\n")

    out_ipk.parent.mkdir(parents=True, exist_ok=True)
    ipk_bytes = b"".join(ar_chunks)
    out_ipk.write_bytes(ipk_bytes)

    verify_ipk(out_ipk, app_id, version, installed_size)
    return len(ipk_bytes), installed_size


def verify_ipk(ipk_path: Path, app_id: str, version: str, expected_installed_size: int) -> None:
    """Strictly verify generated IPK against LG webOS pkgverifier & ARM payload expectations."""
    raw = ipk_path.read_bytes()
    assert raw[:8] == b"!<arch>\n", "invalid ar magic"
    pos = 8
    order: list[str] = []
    parsed: dict[str, bytes] = {}
    while pos < len(raw):
        hdr = raw[pos : pos + 60]
        assert len(hdr) == 60 and hdr[58:60] == b"`\n", "corrupt ar header"
        raw_name = hdr[:16].decode("ascii").rstrip(" ")
        assert "/" not in raw_name, f"unexpected slash in ar member name: {raw_name!r}"
        ar_date = int(hdr[16:28].decode("ascii").strip())
        ar_mode = hdr[40:48].decode("ascii").strip()
        ar_size = int(hdr[48:58].decode("ascii").strip())
        assert ar_date == IPK_MTIME and ar_date > 0
        assert ar_mode == "100644", f"unexpected ar mode {ar_mode!r}"
        order.append(raw_name)
        parsed[raw_name] = raw[pos + 60 : pos + 60 + ar_size]
        pos += 60 + ar_size + (ar_size % 2)
    assert pos == len(raw), "trailing bytes in ar archive"
    assert order == ["debian-binary", "control.tar.gz", "data.tar.gz"], f"bad ar order: {order}"
    assert parsed["debian-binary"] == b"2.0\n"
    assert parsed["control.tar.gz"][9] == 3, "control.tar.gz missing Unix gzip OS byte"
    assert parsed["data.tar.gz"][9] == 3, "data.tar.gz missing Unix gzip OS byte"

    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(parsed["control.tar.gz"])), mode="r:") as tf:
        cm = tf.getmembers()
        assert [m.name for m in cm] == ["control"], f"unexpected control tar entries: {[m.name for m in cm]}"
        assert cm[0].mtime == IPK_MTIME and not cm[0].pax_headers
        ctext = tf.extractfile(cm[0]).read().decode("utf-8")
        assert "\r" not in ctext, "CRLF in control file"
        m_size = re.search(r"^Installed-Size:\s*(\d+)$", ctext, re.MULTILINE)
        assert m_size and int(m_size.group(1)) == expected_installed_size
        assert f"Package: {app_id}\n" in ctext
        assert f"Version: {version}\n" in ctext

    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(parsed["data.tar.gz"])), mode="r:") as tf:
        dm = tf.getmembers()
        names = {m.name: m for m in dm}
        for m in dm:
            assert m.name.startswith("usr"), f"bad tar path {m.name!r}"
            assert not m.pax_headers, f"PAX header present on {m.name!r}"
            assert 0 < m.mtime <= IPK_MTIME
            if m.isfile() and m.name.endswith(".sh"):
                content = tf.extractfile(m).read()
                assert b"\r\n" not in content, f"CRLF found in shell script {m.name}"
                assert (m.mode & 0o777) == 0o755, f"script not executable: {m.name} ({oct(m.mode)})"

        prefix = f"usr/palm/applications/{app_id}"
        for req in (
            f"{prefix}/appinfo.json",
            f"{prefix}/index.html",
            f"{prefix}/styles.css",
            f"{prefix}/app.js",
            f"{prefix}/manage.sh",
            f"{prefix}/assets/icon80.png",
            f"{prefix}/assets/icon130.png",
            f"{prefix}/assets/icon160.png",
            f"{prefix}/payload/VERSION",
            f"{prefix}/payload/tvlauncher",
            f"{prefix}/payload/takeover.sh",
            f"{prefix}/payload/boot.sh",
            f"{prefix}/payload/debloat.sh",
            f"usr/palm/packages/{app_id}/packageinfo.json",
        ):
            assert req in names, f"missing {req} in data.tar.gz"

        # Verify ARM ELF header on tvlauncher binary.
        bin_bytes = tf.extractfile(names[f"{prefix}/payload/tvlauncher"]).read(24)
        assert bin_bytes[:4] == b"\x7fELF", "payload/tvlauncher is not an ELF binary"
        assert bin_bytes[4] == 1 and bin_bytes[5] == 1, "payload/tvlauncher is not 32-bit little-endian ELF"
        e_machine = struct.unpack("<H", bin_bytes[18:20])[0]
        assert e_machine == 40, f"payload/tvlauncher is not ARM ELF (e_machine={e_machine})"
        assert (names[f"{prefix}/payload/tvlauncher"].mode & 0o777) == 0o755

        # Verify appinfo.json and packageinfo.json contents.
        appinfo = json.loads(tf.extractfile(names[f"{prefix}/appinfo.json"]).read().decode("utf-8"))
        assert appinfo["id"] == app_id and appinfo["version"] == version and appinfo["type"] == "web"
        pkginfo = json.loads(tf.extractfile(names[f"usr/palm/packages/{app_id}/packageinfo.json"]).read().decode("utf-8"))
        assert pkginfo["id"] == app_id and pkginfo["version"] == version and pkginfo["app"] == app_id

    print(
        f"Verified IPK {ipk_path.name}: {len(raw)} bytes, "
        f"Installed-Size={expected_installed_size}, entries={len(dm)}, mtime={IPK_MTIME}"
    )


def write_homebrew_feeds(
    out_dir: Path,
    ipk_path: Path,
    app_id: str,
    version: str,
    installed_size: int,
    repo_slug: str,
    release_tag: str,
    manifest_base_url: str,
    icon_uri: str,
) -> tuple[Path, Path]:
    ipk_bytes = ipk_path.read_bytes()
    sha256 = hashlib.sha256(ipk_bytes).hexdigest()
    (out_dir / f"{ipk_path.name}.sha256").write_text(
        f"{sha256}  {ipk_path.name}\n", encoding="utf-8", newline="\n"
    )

    title = "tvlauncher Manager"
    short_desc = f"Install & manage Mokto/tvlauncher v{version} (Root required)"
    full_desc = (
        f"Homebrew Channel installer and manager for Mokto/tvlauncher v{version} "
        "(native Rust + SDL2/GLES2 Android TV-style Home screen and Jellyfin/Plex/Live TV "
        "media player for rooted LG webOS TVs). Requires root and Homebrew Channel."
    )

    manifest = {
        "id": app_id,
        "version": version,
        "type": "web",
        "title": title,
        "appDescription": full_desc,
        "iconUri": icon_uri,
        "sourceUrl": f"https://github.com/{repo_slug}",
        "rootRequired": True,
        "ipkUrl": f"https://github.com/{repo_slug}/releases/download/{release_tag}/{ipk_path.name}",
        "ipkHash": {"sha256": sha256},
        "ipkSize": len(ipk_bytes),
        "installedSize": installed_size,
    }

    manifest_name = "tvlauncher.manifest.json"
    repo_name = "tvlauncher.repo.json"
    manifest_base = manifest_base_url.rstrip("/")

    repo_index = {
        "paging": {"page": 1, "count": 1, "maxPage": 1, "itemsTotal": 1},
        "packages": [
            {
                "id": app_id,
                "title": title,
                "shortDescription": short_desc,
                "iconUri": icon_uri,
                "manifestUrl": f"{manifest_base}/{manifest_name}",
                "manifest": manifest,
            }
        ],
    }

    manifest_path = out_dir / manifest_name
    repo_path = out_dir / repo_name
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    repo_path.write_text(json.dumps(repo_index, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {manifest_path.name} and {repo_path.name} (sha256={sha256})")
    return manifest_path, repo_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-tarball", type=Path, help="Local tvlauncher-*-webos-arm.tar.gz path")
    parser.add_argument("--upstream-sha256", help="Expected SHA-256 hex or path to .sha256 file")
    parser.add_argument("--upstream-tag", help="Upstream Mokto/tvlauncher tag (default: latest release with arm tarball)")
    parser.add_argument("--version", help="Override app version (default: inferred from tarball)")
    parser.add_argument("--app-id", default=DEFAULT_APP_ID)
    parser.add_argument("--repo", default=DEFAULT_REPO, help="GitHub owner/name hosting releases and hb-repo")
    parser.add_argument("--release-tag", help="Release tag (default: v<version>-webos.1)")
    parser.add_argument("--out-dir", type=Path, default=Path("dist"))
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    out_dir = args.out_dir if args.out_dir.is_absolute() else repo_root / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="tvlauncher-ipk-") as tmp:
        work_dir = Path(tmp)
        if args.upstream_tarball:
            tgz_path = args.upstream_tarball.resolve()
            if not tgz_path.is_file():
                raise RuntimeError(f"Tarball not found: {tgz_path}")
            actual_sha = hashlib.sha256(tgz_path.read_bytes()).hexdigest()
            if args.upstream_sha256:
                sha_arg = Path(args.upstream_sha256)
                expected = (
                    sha_arg.read_text(encoding="utf-8").strip().split()[0].lower()
                    if sha_arg.is_file()
                    else args.upstream_sha256.strip().lower()
                )
                if actual_sha != expected:
                    raise RuntimeError(f"Upstream SHA-256 mismatch: expected {expected}, got {actual_sha}")
            m = re.search(r"tvlauncher-([0-9.]+)-webos-arm\.tar\.gz$", tgz_path.name)
            version = args.version or (m.group(1) if m else None)
            if not version:
                raise RuntimeError("Could not infer version from tarball name; pass --version")
            upstream_tag = args.upstream_tag or f"v{version}"
        else:
            upstream_tag, version, tgz_path, actual_sha = resolve_upstream_release(args.upstream_tag, work_dir)
            if args.version:
                version = args.version

        release_tag = args.release_tag or f"v{version}-webos.1"
        payload_stage = work_dir / "payload"
        extract_upstream_payload(tgz_path, payload_stage, version)

        ipk_name = f"{args.app_id}_{version}_all.ipk"
        ipk_path = out_dir / ipk_name
        ipk_size, installed_size = build_ipk(
            repo_root=repo_root,
            app_id=args.app_id,
            version=version,
            repo_slug=args.repo,
            payload_stage=payload_stage,
            out_ipk=ipk_path,
        )

        hb_repo_base = f"https://raw.githubusercontent.com/{args.repo}/hb-repo"
        icon_uri = f"{hb_repo_base}/icon160.png"
        shutil.copy2(repo_root / "app" / "assets" / "icon160.png", out_dir / "icon160.png")

        write_homebrew_feeds(
            out_dir=out_dir,
            ipk_path=ipk_path,
            app_id=args.app_id,
            version=version,
            installed_size=installed_size,
            repo_slug=args.repo,
            release_tag=release_tag,
            manifest_base_url=hb_repo_base,
            icon_uri=icon_uri,
        )

        # Write build summary JSON for CI scripts.
        summary = {
            "upstreamRepo": UPSTREAM_REPO,
            "upstreamTag": upstream_tag,
            "upstreamTarball": tgz_path.name,
            "upstreamSha256": actual_sha,
            "appId": args.app_id,
            "version": version,
            "releaseTag": release_tag,
            "ipkName": ipk_name,
            "ipkSize": ipk_size,
            "installedSize": installed_size,
            "hbRepoUrl": f"{hb_repo_base}/tvlauncher.repo.json",
        }
        (out_dir / "build-summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
