# EDF4.1 -> EDF6 MissionBundle — Audio R5 source-only checkpoint

Date: 2026-11-01
Status: **OFFLINE SOURCE CLOSURE PASS; USER-OWNED GAME INPUTS REQUIRED; EDF6 RUNTIME PENDING**

This checkpoint converts the mission audio resources required by the EDF4.1 MissionBundle from the user's own EDF4.1 and EDF6 installations. It contains no EDF4.1/EDF6 audio, subtitle, CPK, or voice-table payloads.

## Output closure

Four atomic groups, 10 files total:

- `weapon` — `SOUND/PC/EDF41_WEAPON_SE.ACB`
- `voice.JA` — `EDF41_VOICE.JA.AWB` + `_LIST.AWE`
- `voice.EN` — `EDF41_VOICE.EN.AWB` + `_LIST.AWE`
- `table` — five EDF6 voice tables: CN/EN/JA/KR/SC

The `weapon` group name is historical. `EDF41_WEAPON_SE.ACB` is retained as a shared EDF4.1 SE bank used by the compatibility sound layer; retaining it does **not** add EDF4.1 player weapons or playable-class models to the MissionBundle scope.

Voice-table extension preserves native EDF6 rows. EDF4.1 cue keys gain caption rows; one terminal `_E` or `_S` is removed exactly as the native lookup does. `MusenBegin` and `MusenEnd` use the native no-subtitle marker.

## Build

```bat
RUN_FULL_AUDIO_BUILD.cmd "D:\Path\EARTH DEFENSE FORCE 6" "D:\Path\EARTH DEFENSE FORCE 4.1" "D:\EDF41_AUDIO_OUTPUT"
```

The runner processes one group at a time so the ~1.6 GB pair of voice banks does not need to remain resident together. It checks source presence/integrity first, verifies the exact output set for each group, writes SHA-256 for every result, and fails closed on the first failed group.

An All Forces EDF4.1 asset-pack root accepted by `pylib/edf41src.py` can be used in place of a live EDF4.1 installation.

## Qualification boundary

Offline source/import/suffix contracts are qualified in this checkpoint. Actual audio conversion is not claimed here because the game payloads are intentionally absent from this source-only package. EDF6 playback, subtitle timing and multiplayer behavior remain runtime tests.

## Redistribution boundary

The package contains conversion source only, not original game media. The audited All Forces archive supplied for this project has no root license file, so this checkpoint is for project continuation/review and is **not** a statement that the incorporated All Forces source may be publicly redistributed under MIT.
