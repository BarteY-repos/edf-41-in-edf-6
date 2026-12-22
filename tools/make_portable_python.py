#!/usr/bin/env python3
"""Build runtime/ for the release ZIP: official Python 3.12 x64 plus the packages in requirements.txt.

Players then need no Python, pip, PATH change or internet access. Run it with any Python 3.12 x64:
    python tools/make_portable_python.py --downloads <folder>
Missing downloads are fetched from nuget.org and PyPI; every file is checked against the hashes below.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_URL = "https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg"
SHA256 = {
    "python.3.12.10.nupkg": "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8",
    "ispc_texcomp-1.0.1-cp311-abi3-win_amd64.whl": "08ef519036b6229e7e207106cdc9a19101deb46cbf105ca8ec9e10d59cc69ac8",
    "numpy-2.3.5-cp312-cp312-win_amd64.whl": "86945f2ee6d10cdfd67bcb4069c1662dd711f7e2a4343db5cecec06b87cf31aa",
    "pillow-13.0.0-cp312-cp312-win_amd64.whl": "ff3fe9eb621fbb9db4c4be33ab946f6bac5f98ab50ca8d3260503653656c961b",
    "scipy-1.16.3-cp312-cp312-win_amd64.whl": "56edc65510d1331dae01ef9b658d428e33ed48b4f77b1d51caf479a0253f96dc",
    "shapely-2.1.2-cp312-cp312-win_amd64.whl": "743044b4cfb34f9a67205cee9279feaf60ba7d02e69febc2afc609047cb49179",
    "texture2ddecoder-1.0.6-cp311-abi3-win_amd64.whl": "1bad8209d9dfbfc7daf13ea2e545236ea2bbc1e423b2992b6e7563909975a47b",
}
SKIP_LIB = ("ensurepip", "idlelib", "test", "tkinter", "turtledemo", "lib2to3", "venv")
SKIP_FILES = ("_tkinter.pyd", "tcl86t.dll", "tk86t.dll")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--downloads", type=Path, required=True, help="Folder with the downloaded files (outside this repository)")
    ap.add_argument("--output", type=Path, default=ROOT / "runtime")
    args = ap.parse_args()
    args.downloads.mkdir(parents=True, exist_ok=True)
    nupkg = args.downloads / PYTHON_URL.rsplit("/", 1)[1]
    if not nupkg.is_file():
        urllib.request.urlretrieve(PYTHON_URL, nupkg)
    if any(not (args.downloads / name).is_file() for name in SHA256):
        subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:", "--python-version", "3.12",
                        "--platform", "win_amd64", "-d", str(args.downloads), "-r", str(ROOT / "requirements.txt")], check=True)
    for name, wanted in SHA256.items():
        if hashlib.sha256((args.downloads / name).read_bytes()).hexdigest() != wanted:
            raise SystemExit(f"SHA-256 mismatch: {name}")

    if args.output.exists():
        shutil.rmtree(args.output)
    with zipfile.ZipFile(nupkg) as z:
        for info in z.infolist():
            parts = info.filename.split("/")
            if parts[0] != "tools" or info.is_dir() or parts[1] in ("include", "libs") or parts[-1] in SKIP_FILES:
                continue
            if parts[1] == "Lib" and parts[2] in SKIP_LIB:
                continue
            target = args.output.joinpath(*parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
    site = args.output / "Lib" / "site-packages"
    for name in SHA256:
        if name.endswith(".whl"):
            with zipfile.ZipFile(args.downloads / name) as z:
                z.extractall(site, [n for n in z.namelist() if "/tests/" not in n])
    # ispc_texcomp needs msvcp140.dll, which a fresh Windows may not have: use the copy numpy ships.
    msvcp = list((site / "numpy.libs").glob("msvcp140-*.dll"))
    if len(msvcp) != 1:
        raise SystemExit("msvcp140 not found in numpy.libs")
    shutil.copyfile(msvcp[0], args.output / "msvcp140.dll")
    # Hash-based .pyc files stay valid whatever file times the ZIP tool sets.
    python = args.output / "python.exe"
    subprocess.run([str(python), "-I", "-B", "-m", "compileall", "-q", "-f", "-j", "0", "--invalidation-mode", "unchecked-hash",
                    "-s", str(args.output), "-p", "runtime",
                    str(args.output / "Lib")], check=True)
    subprocess.run([str(python), "-I", "-B", "-c", "import ctypes, multiprocessing, sqlite3, ssl, PIL.Image, numpy, scipy.spatial, shapely, "
                    "texture2ddecoder, ispc_texcomp, sys; print('runtime OK:', sys.version)"], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
