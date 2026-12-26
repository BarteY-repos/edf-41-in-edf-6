# Credits & Acknowledgements

**EDF 4.1 in EDF 6** stands on the shoulders of years of reverse engineering, tooling, and documentation shared by the Earth Defense Force modding community.

---

## Huge Thanks to 哈吉千歳 (`hajisensai`)

**First and foremost, a massive thank you to 哈吉千歳 (`hajisensai`)**, author of [`hajisensai/edf6-all-forces`](https://github.com/hajisensai/edf6-all-forces).

Our compatibility plugin is built on 哈吉千歳's All Forces code: the object framework, networking, and much of the boss, object, and audio code come from it. We also learned a great deal from the published format documentation (`map-format.md`, `fmb-format.md`, `edf41-*` reverse-engineering notes). Most of the mission, map, collision, navigation, and metadata conversion, and the parts added to the plugin for EDF 4.1, are this project's own work.

Thank you, 哈吉千歳 (`hajisensai`)!

---

## Additional Thanks

We are also deeply grateful to the following researchers, tool authors, and community contributors whose published tools, formats, documentation, or research informed the EDF 6 Mod Platform, knowledge base, and EDF 4.1 → EDF 6 pipeline:

- **BlueAmulet** — [`BlueAmulet/EDFModLoader`](https://github.com/BlueAmulet/EDFModLoader) / Patcher: foundational plugin ABI (`EML6_Load`), mod discovery, `Mods` redirection, and Patcher grammar baseline.
- **AUK233** — `AUK233/EDF6ModPlugin` (MPPP 1.0.2, MIT) and [`AUK233/edf-tools`](https://github.com/AUK233/edf-tools): MissionPack compatibility lineage and asset conversion tooling.
- **FevGrave (HAKKEN)** — Experimental Weapon Core (EWC 0.7), Experimental Mission Pack Core (EMPC 0.3), [`EDFMultiModLoader`](https://github.com/FevGrave/EDFMultiModLoader), and [`EDFSaveEditor`](https://github.com/FevGrave/EDFSaveEditor): MissionPack/weapon table semantics, locale fallback concepts, and modding references (with explicit permission noted for Mod Platform's bounded EWC/EMPC adaptation).
- **KittopiaCreator / KCreator** — [`github.com/KCreator`](https://github.com/KCreator), EDF Modding Wiki (Miraheze), earlier EDF Tools lineage, community patches (`OfflineArmourLimit`, `DeroyGeneratorFix`, `EDF6_GrandMotherShip_EX`, `MissionCommandExtension`, `RemoveLaserBullet02SkipCheck` — integrated with permission for Genocide Cannon explosions), and direct Discord research help.
- **zeddidragon / Tony Sæle** — [`zeddidragon/sgott`](https://github.com/zeddidragon/sgott): SGO Transformation Tool format reference.
- **Souzooka** — Upstream Patcher research and community patches.
- **mp-s** — [`mp-s/edftools`](https://github.com/mp-s/edftools): BVM/RMPA/AWE/RAB and broader EDF format reference.
- **toliner** — [`toliner/EDF-Modding-Helper-Sciprt`](https://github.com/toliner/EDF-Modding-Helper-Sciprt): practical EDF 6 authoring/build workflow reference.
- **novae (ajane)** — *EDF Knowledge Hub*: compiled community reverse-engineering knowledge base.
- **ktaro** — *mod製作メモ.xlsx*: Japanese community technical research notes on EDF mechanics.
- **metoxys** — Shader, map, foliage, and water rendering observations (and upstream Patcher ecosystem).
- **momotori01** — *EDF6VR*: archive and decompression format findings.
- **MoistGoat** — Upstream EDF modding ecosystem contributor (Advanced MissionPack Settings lineage).
- **The wider EDF modding Discord community** — years of shared discoveries, format notes, testing observations, and troubleshooting.

*Note: Being credited here acknowledges research, tools, or upstream lineage that informed this project. It does not imply endorsement by, affiliation with, or separate permission/licensing from every listed contributor. If any credit should be corrected, expanded, or removed, please open an issue.*
