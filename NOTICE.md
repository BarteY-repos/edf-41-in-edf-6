# Notice & Upstream License Status

## No Game Assets Included
This repository and its releases contain **no original game assets** from *Earth Defense Force 4.1: The Shadow of New Despair* or *Earth Defense Force 6* (no `.CPK`, `.MAC`, `.MAD`, `.RAB`, `.ACB`, `.AWB`, `.SGO`, `.BVM`, `.RMPA`, `.DDS`, etc.).

Users must supply their own legitimate PC installations of both games. All converted mission, map, object, and audio files are generated locally from the user's own game files.

## Bundled Python Runtime
The `runtime/` folder of the release ZIP contains unmodified files of Python 3.12.10 (PSF License), numpy, scipy, shapely (with GEOS, LGPL), Pillow, texture2ddecoder, and ispc_texcomp, plus the Microsoft Visual C++ runtime DLLs that ship with them. Their licenses are in `runtime/LICENSE.txt` and `runtime/Lib/site-packages/*.dist-info/`. `tools/make_portable_python.py` lists the exact sources and hashes.

## Shader Tools
`source/components/maps/vendor/edf6shader/` is from edf6-shader-tools (MIT License, see `LICENSE` in that folder).

## Upstream Source License Status
Portions of the EDF 4.1 compatibility plugin source (`source/components/compatibility/`) contain a narrowly selected and adapted subset of code derived from [`hajisensai/edf6-all-forces`](https://github.com/hajisensai/edf6-all-forces) (by **哈吉千歳 / `hajisensai`**).

As recorded in the project's provenance audit (`UPSTREAM_LICENSE_STATUS.md`):
- The audited `edf6-all-forces` archive does **not** include a repository-root `LICENSE` file (separate licenses exist only for certain bundled third-party subprojects).
- Therefore, this `v0.1.0-alpha` release **does not assert a blanket MIT/Apache license over the adapted upstream compatibility source**.
- Full credit is preserved for **哈吉千歳 (`hajisensai`)** and all additional contributors listed in [CREDITS.md](CREDITS.md).
- If you are an upstream author and have any request regarding attribution, licensing, or removal of specific files, please open an issue on this repository and we will address it promptly.

## Trademarks
*Earth Defense Force 4.1*, *Earth Defense Force 6*, and related assets and trademarks belong to SANDLOT / D3PUBLISHER. This is an unofficial, non-commercial fan modding project.
