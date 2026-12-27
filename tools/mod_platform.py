"""EDF 6 Mod Platform: find it in an EDF 6 folder, and install the newest release when it is missing.

The platform loads the finished bundle; without it the game never sees EDF 4.1. It is three DLLs. Only these are
written, and a file already in their place (for example the winmm.dll of an older mod loader) is copied to
Mods\\_EDF41_Backups first. Mods and saves are not touched.
"""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import re
import shutil
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

RELEASES = "https://github.com/BarteY-repos/EDF6-Mod-Platform/releases/latest"
API = "https://api.github.com/repos/BarteY-repos/EDF6-Mod-Platform/releases/latest"
ASSET = re.compile(r"EDF6-Mod-Platform-[0-9.]+-win-x64\.zip")
FILES = ("winmm.dll", "Mods/Plugins/Patcher.dll", "Mods/.edf6ml/EDF6MLCore.dll")
GOOD_SINCE = (1, 2, 4)  # older ones can close the game at the start
MAX_BYTES = 64 * 1024 * 1024
VERSION = re.compile(rb"mod-platform version (\d+\.\d+\.\d+[-.\w]*)")


class PlatformError(Exception):
    pass


def installed_version(edf6: Path) -> str | None:
    """The version, "unknown" for a platform too old to name it, None when it is missing or incomplete."""
    if not all((edf6 / name).is_file() for name in FILES):
        return None
    data = (edf6 / FILES[0]).read_bytes()
    found = VERSION.search(data)
    if found:
        return found[1].decode("ascii")
    return "unknown" if b"EDF6ML" in data else None


def is_old(version: str) -> bool:
    numbers = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    return numbers is None or tuple(map(int, numbers.groups())) < GOOD_SINCE


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "edf-41-in-edf-6-installer"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        data = reply.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise PlatformError("the download is larger than expected")
    return data


def download(api: str = API) -> tuple[str, dict[str, bytes]]:
    """Version tag and the three DLLs of the newest release, checked against the SHA-256 that GitHub lists."""
    release = json.loads(fetch(api))
    assets = [a for a in release.get("assets", ()) if ASSET.fullmatch(a.get("name", ""))]
    if len(assets) != 1:
        raise PlatformError("the newest release has no Windows ZIP")
    digest = assets[0].get("digest") or ""
    data = fetch(assets[0]["browser_download_url"])
    if digest != "sha256:" + hashlib.sha256(data).hexdigest():
        raise PlatformError("the downloaded ZIP does not match its SHA-256")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = {name: archive.read(name) for name in FILES}
    except (KeyError, zipfile.BadZipFile) as exc:
        raise PlatformError(f"unexpected content of the ZIP ({exc})") from exc
    if any(not content.startswith(b"MZ") for content in files.values()):
        raise PlatformError("the ZIP holds a file that is not a DLL")
    return release["tag_name"], files


def install(edf6: Path, files: dict[str, bytes]) -> Path | None:
    """Write the DLLs, all or none. Returns the backup folder when something was there before."""
    backup = edf6 / "Mods" / "_EDF41_Backups" / f"mod_loader_{datetime.now():%Y%m%d_%H%M%S}"
    old = [name for name in files if (edf6 / name).is_file()]
    done: list[str] = []
    try:
        for name in old:
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(edf6 / name, backup / name)
        for name, content in files.items():
            target = edf6 / name
            target.parent.mkdir(parents=True, exist_ok=True)
            fresh = target.with_name(target.name + ".new")
            fresh.write_bytes(content)
            os.replace(fresh, target)
            done.append(name)
    except OSError as exc:
        for name in files:
            (edf6 / (name + ".new")).unlink(missing_ok=True)
        for name in done:
            if name in old:
                shutil.copy2(backup / name, edf6 / name)
            else:
                (edf6 / name).unlink()
        raise PlatformError(f"cannot write {exc.filename or edf6} ({exc.strerror}). Is EDF 6 running?") from exc
    return backup if old else None


def ensure(edf6: Path, api: str = API) -> bool:
    """Install the platform if it is missing. False: the player has to do it by hand (already printed)."""
    if installed_version(edf6) is not None:
        return True
    print("\n=== EDF 6 Mod Platform ===")
    print("  EDF 6 cannot load EDF 4.1 without the EDF 6 Mod Platform, and it is not installed.")
    print("  Installing the newest version now. It takes the place of the older mod loader (winmm.dll and Patcher.dll)")
    print("  and also loads mods made for it: your Mods folder and saves stay as they are.")
    try:
        tag, files = download(api)
        backup = install(edf6, files)
    except (OSError, http.client.HTTPException, ValueError, KeyError, PlatformError) as exc:
        print(f"  [WARN] The automatic installation failed: {exc}")
        print_manual()
        return False
    print(f"  [OK] EDF 6 Mod Platform {tag} installed (SHA-256 checked).")
    if backup:
        print(f"  [OK] The files it replaced are in: {backup}")
    return True


def print_manual() -> None:
    print(f"  Install it yourself: close EDF 6, download EDF6-Mod-Platform-...-win-x64.zip from\n    {RELEASES}")
    print("  and extract it into the EDF 6 folder, next to EDF6.exe. Replace files if Windows asks.")
