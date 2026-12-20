# EDF4.1 → EDF6 Full MissionPack — plan wykonawczy do grywalnej bety

**Wydanie:** BETA-ROADMAP 1.0 · 25.11.2026  
**Punkt startowy:** R185 / WIP67 · **Cel:** 147 oryginalnych misji EDF4.1, każda dostępna i grywalna w OFFLINE i ONLINE, na 16 rodzinach map EDF4.1, bez donorów zawartości map z EDF6.  
**Rodzaj dokumentu:** obowiązująca kolejność prac i kontrakt odbioru, a nie kolejna analiza architektury.  
**Nadrzędna prawda historyczna:** ten sam `EDF41_EDF6_FULL_MISSIONPACK_MASTER_PROJECT_BASELINE_V1_2026-11-18.md`, od 25.11.2026 także jego **v2.17 „Stały indeks źródeł technicznych”** / Library ID `libfile_35c2401ddd548191a2234b4c76a58547`. Niniejszy dokument **nie zastępuje Mastera**; ustanawia konkretny harmonogram zależności, kryteria DONE i rejestr wykonania.  
**Punkt odtworzenia:** `EDF41_R114_R185_M304_R58_MASKED_MAPB_DETOURS_CUMULATIVE_WIP67_2026-11-25.zip`, Library v67, SHA-256 `4754ec39300c1f6eb96be41e78c07097074656e501863aa214194b91a521d8e6`. Bazę trzeba odtwarzać jako istniejący skumulowany overlay, bez powtórnego opracowywania R38–R185.

**NIEZMIENNA REGUŁA REALIZACJI (zaakceptowana 25.11.2026): TEN PLAN JEST ZAMROŻONY. W kolejnych sesjach tylko odznaczamy poniższe B00–B16 po faktycznym spełnieniu ich kryteriów i dopisujemy dowód do istniejącego rejestru. Nie tworzymy kolejnego planu, nie przepisujemy jego etapów, nie przeprowadzamy na nowo zamkniętych badań.** Ponowne otwarcie tematu wymaga konkretnego, reprodukowalnego FAIL/regresji oraz wskazania powiązanej wersji/SHA. Ewentualna zmiana kryteriów lub kolejności wymaga wyraźnej decyzji użytkownika. Ta sama reguła znajduje się na początku kanonicznego Mastera v2.11.

> **OBOWIĄZKOWO PRZED KAŻDĄ IMPLEMENTACJĄ:** w §10.1 poniżej jest indeks **Ktaro / EDFModelUtility**, obu repozytoriów hajisensai, All Forces, obu megawiki, Map Tools, oryginalnych danych Library i symboli naszego kodu, z podziałem na Bxx. To aktualizacja *referencji* wyraźnie zlecona przez użytkownika; **nie** zmienia żadnego gate/checklist B00–B16. Najpierw `EXISTING_CODE` i `WIKI_EVIDENCE`, następnie `EXTERNAL_SOURCE` / `ORIGINAL_LIBRARY_INPUT`, dopiero przy dowiedzionej luce nowa funkcja.

> **Najważniejszy status:** 147 prawdziwych oryginalnych skryptów BVM/RMPA zostało przekształconych offline w AC/RMPA bez błędów/warnings w dotychczasowym prywatnym przebiegu. To **nie** znaczy, że istnieje grywalny, zainstalowany pakiet. R185 był 128m ROI; R186/WIP71 naprawdę wygenerował **pełnoobszarowy oryginalny HillyCity LOW/HIGH HKT + neutral NVMD**, lecz **nie** aktywne B/C, ruch NPC ani instalowalną mapę. Produkcyjny konwerter map wciąż ma donorowe zasoby. **BETA = wynik testów w grze, nie nazwa ZIP-a ani PASS walidatora statycznego.**

## 1. Niezmienne granice projektu

1. **147 odrębnych misji:** kampania **98** (89 dostępnych oryginalnie offline + 9 oryginalnych online-only), DLC1 **26**, DLC2 **23**. Dziewięć online-only **musi** występować też w OFFLINE edycji EDF6: `M410`, `M407`, `M504`, `M512`, `M302`, `M310`, `M204`, `M208`, `M209`. Żadna z tych dziewięciu nie może zostać zastąpiona wariantem wygenerowanym z innej misji.
2. **294 sloty grywalności:** 147 OFFLINE + 147 ONLINE, tożsame w tożsamości misji i źródłowych przebiegach zdarzeń, z mode-aware metadanymi i balansem. Nie liczymy jako dwóch różnych misji dwóch trybów tej samej pozycji.
3. **16 nazw map oryginalnego EDF4.1**, nie 16 przypadkowych wariantów EDF6. Nie wolno zamieniać źródłowej mapy misji na „podobną” mapę EDF6 ani wykorzystywać geometrii zastępczej jako DONE.
4. **Bez donorów z EDF6:** końcowe `MAP/<EDF4.1-map>.*` nie może zawierać skopiowanych z map EDF6: świata, HKT/NVMD, terenu, pogody MAE/RAB, sky/texture payloadów, colliderów, plantów, mapowych propsów i zasobów, które oddają cudzą scenę. EDF6 może służyć jako **oracle formatu/ABI** i silnik docelowy; ogólne reguły serializacji, enumy i konstrukcje struktur są dopuszczalne. Jeśli któryś binarny wzorzec zawiera realny payload mapy EDF6 (także ukryty w FMB albo normal.RAB), pozostaje donorowy i nie zalicza bramki. **Nie wystarczy przemianować pliku ani zmienić statusu.**
5. NPC muszą **rzeczywiście** chodzić po źródłowym świecie: Ranger/Fencer/Hector, rekrutowani Ranger/Wing Diver, układy wielopoziomowe jaskiń, kolizje przeszkód, dynamiczne wydarzenia. Sam serializowalny HKT lub „6/6 route PASS” nie oznacza NPC runtime PASS.
6. Wszystkie scenariusze misji zachowują podstawowe zdarzenia, wrogów, sojuszników, pojazdy, misję `CLEAR`, możliwość restartu, spawn, dźwięki, efekty i znaczącą pogodę. Znane defekty z testera mają osobne scenariusze blokujące betę.
7. **Brak udawania**: rozróżniamy `SOURCE_OFFLINE`, `BUILD_WINDOWS`, `MENU_LOAD`, `GAMEPLAY`, `NPC_RUNTIME`, `CLEAR`, `ONLINE_TWO_CLIENTS`, `PERF`. Nie wolno automatycznie awansować statusu na podstawie podzbioru.
8. Oddzielny projekt EDF6 Map Editor / Authoring Suite może dostarczać kod i testy. Jego własne wydanie beta **nie** jest wydaniem bety Full MissionPack.

### 1.1 Co dokładnie jest produktem

Na komputerze właściciela legalnej instalacji EDF4.1 i EDF6 narzędzie buduje źródłowy pakiet EDF4.1 zgodny z EDF6: oryginalne mapy, misje, mapowo zależne obiekty, audio, opisy, miniatury, listy trybów/difficulty, kompatybilność runtime. Instalacja ma właściciela zasobów, manifest SHA, atomowe wdrożenie i rollback. Prywatne/retailowe źródła nie są publikowane jako otwarty kod. Beta musi być powtarzalnie budowalna przez posiadacza tych źródeł.

## 2. Stan na starcie — bez zaniżania dorobku i bez zawyżania grywalności

| Obszar | Już jest, należy użyć | Brakująca rzecz do BETA |
|---|---|---|
| Misje | Prywatny rebuild 147 oryginalnych BVM/RMPA → AC/RMPA; dotychczas 147/147 bez warnings; `build_raw_edf41_missions.py`, `build_online_extra_missions.py`, R157–R183 map/route/NPC-source guards | Produkcyjny build pod Windows, 294 sloty z prawdziwymi metadanymi i 294 dowody gameplay/clear/restart |
| Listy, biblioteki, DLC | Ścieżka `build_full_missionbundle.py`, 138+9, source map transfer, BEFORE, obiekty/audio/metadane, walidacja, staging | Źródłowy balans OFFLINE/ONLINE, thumbnails, pełna instalacja, brak błędów ABI/runtime |
| Siedem map `SK_*` | Źródłowe FMB / heightfield 4 m, źródłowe collidery R120 oraz LOW/HIGH z R97–R113/HF50; istotne badania HKT/Havok | Wdrożenie source collider + prawidłowy aktywny NAV B/C/agent/filters i komplet źródłowej pogody na każdej z 7 map; gameplay |
| Dziewięć map non-SK | MAD2020, R129 full4m tiling, R142 2 profile MOPP, R145 full Hornetcave, R184–R185 HillyCity lokalne przeszkody i maski | Produkcyjny pełny NAV dla dziewięciu map (bez luk ROI), poprawne oryginalne static bodies, owner/pose/filter/agent; runtime |
| Pogoda | EDF5→EDF6 **R72 DSGO compiler**, **R73 source MAE/RAB**, **R74 `_brightnessFog`**, R74 M020_5 **rzeczywisty load + widoczna burza piaskowa**; EDF6 Map Tools v0.5 **Source-derived Weather** integrowane w full-map offline; EDF4.1 R1D/A1 | Odzyskanie i adaptacja **istniejących** backendów dla 63 profili EDF4.1, podłączenie do produkcji, indywidualne testy wyglądu i scen w EDF6. **Nie zaczynać od reverse-engineeringu DSGO.** |
| Produkcyjna mapa | `components/maps/upstream/edf41_maps.py` + `tools/edf41_maps_r4.py` + `run_full_map_conversion.py`; `r4.convert()` zastępuje HillyCity NAV źródłowym **R6 pilotem** | Pozostałe **15 map** ma donorowe NAV; wszystkie **63** pary MAE/RAB nadal kopiowane z EDF6; SK pipeline sięga do donorowego FMB/normal RAB, więc potrzebny pełny source-only kontrakt |
| Aktywny NAV | Backendy `active_nvmd_b_from_physics.py`, `active_nvmd_c_face_links.py`, fresh-nav, multi-tile, kontrole native HKT, przykłady B/C oraz R185 detour | Zintegrowany i kwalifikowany w silniku produkt LOW/HIGH; świadome capsule/step/filter/agent i postawione realnie kolizje; 16× NPC runtime PASS |
| Wydanie/testy | `validate_bundle.py`, `stage_runtime_bundle.ps1`, `RUN_FULL147_RUNTIME_MATRIX_R115.cmd`, `RUNTIME_FIRST_PASS.md`; transakcyjna publikacja i restore | Produkcyjny walidator bez donor fallback; prawdziwy Windows build, instalacja, logi, wideo/telemetria, 147×2 i multi-client |

### 2.1 Ważne korekty interpretacji kodu

- W `upstream.edf41_maps.convert()` występuje ogólny odczyt `e6.read()` donorowego NAV oraz donorowych weather MAE/RAB. **Ale `edf41_maps_r4.convert()` po wykonaniu upstream podmienia cztery pliki NAV HillyCity (`hillynav.build`)**. Stąd uczciwy status produkcji: **HillyCity R6 pilot, pozostałe 15 NAV donorowe**, nie „16 donorowych NAV”. R6 nadal nie ma certyfikacji NPC runtime.
- `run_full_map_conversion.py` emituje politykę `EDF6_DONOR_FALLBACK_PENDING_EXACT_R1D_A1_RECOVERY`, a `validate_bundle.py` ją wręcz **wymaga**. Oznacza to, że obecny `PASS` walidatora **nie może** być nazwany source-only/BETA. Zmiana walidatora musi nastąpić razem z rzeczywistymi produktami, a nie przez kosmetyczną zmianę stringów.
- R185 to **ROI**, nie pełna mapa: po masce R58 około 982/5268 oryginalnych facets odpada; w badanym obszarze 4/9 friend-spawn jest geometrycznie podpartych; 6/6 tras face-link może istnieć mimo przecięcia przez przeszkody (3/6 shortest candidate przecinało MAPB), a zero-radius detour **nie sprawdza kapsuły NPC**. Pozostałych kotwic i pełnego świata nie wolno zaksięgować jako DONE.
- „Source-only” dla silnika oznacza również brak ukrytych donorów: `sk_map.py` używa `IG_HAIKYOPLANE01.FMB` jako szablonu i `IG_CAVE603.RAB` jako materiału flat-normal. Trzeba sprawdzić **przeniesione bajty** i generować własną treść; sam fakt używania EDF6 jako wzorca specyfikacji nie jest problemem.

## 3. Zamrożona lista 16 map i wymaganych wariantów

Źródło prawdy dla nazw i profili: `components/maps/upstream/edf41_maps.py::MAPS`, nie luźna lista w rozmowie. Mapy `SK` mają heightfield/FMB, `non-SK` używają `MAD2020` i często szczególnie trudnych colliderów miejskich/jaskiniowych.

| Nr | Mapa | Klasa | Profile pogody | Reuse istniejącego NAV/collision | Finalny gate |
|---:|---|---|---:|---|---|
| 01 | `IG_CAVE01` | non-SK / jaskinia | 1 | R129 multi-level + native MAD | pełne trasy 3D, strop/ściany, bez przeskoków warstw |
| 02 | `IG_HORNETCAVE01` | non-SK / jaskinia | 1 | R145 full LOW/HIGH; R129 | pełna geometryczna i runtime zgodność |
| 03 | `NW_UNDERGROUND01` | non-SK / podziemia | 1 | R129 + source MAD | wiele kondygnacji i tunele |
| 04 | `IG_WRECKTOWN01` | non-SK / ruiny | 6 | R129 tiling + collision | budynki i MAPO/MAPB przeszkody |
| 05 | `NW_HILLYCITY_LIGHT` | non-SK / miasto | 6 | R6 NAV pilot, R184/185 ROI | **pełna mapa** + agent/filters + runtime M304 |
| 06 | `NW_KASENJIKI01` | non-SK / nadrzecze | 6 | R129 tiling + source MAD | źródłowe brzegi/przejścia, NPC runtime |
| 07 | `NW_KOUSOUBLD01` | non-SK / wysokościowce | 6 | R129 tiling + source MAD | pionowe przeszkody i przejścia |
| 08 | `NW_SINSUIKOUEN` | non-SK / park | 6 | R129 tiling + source MAD | woda/wyspy/mosty, NPC runtime |
| 09 | `NW_SOUKOGAI01` | non-SK / magazyny | 4 | R129 tiling + source MAD | hale, props, collision |
| 10 | `SK_HEIGEN02` | SK / równina | 3 | R97–113 LOW/HIGH; R114/R120 colliders | oryginalna powierzchnia + agent |
| 11 | `SK_VALLEY01` | SK / dolina | 3 | R97–113 + R120 | przejścia po zboczach i blokady |
| 12 | `SK_KAIGAN01` | SK / wybrzeże | 4 | R97–113 + R120 | brzeg, obiekty, wysokości |
| 13 | `SK_SANGAKU01` | SK / góry | 5 | R97–113 + R120 | strome tereny, no-path tam gdzie potrzeba |
| 14 | `SK_SANGAKU02` | SK / góry | 4 | R97–113 + R120 | samodzielna mapa, nie alias `01` |
| 15 | `SK_STEPMOUNTAIN01` | SK / stopniowane góry | 5 | R97–113 + R120 | stopnie/klify, właściciel colliderów |
| 16 | `SK_CRATER01` | SK / krater | 2 | R97–113 + R120 | ściany i dno, NPC runtime |
| **Razem** | **16** | **9 non-SK + 7 SK** | **63** | | **16 niezależnych map PASS** |

Minimalny obecny kontrakt plikowy wynikający z `files_of(map)`: **16×3=48** głównych `MAC/MAD/RAB`, **63×2=126** par pogody `MAE/RAB`, **16×4=64** `NAVMESH[_H].HKT/NVMD` i **7** FMB = **245 nazw wynikowych**. To **liczba wymaganych wpisów z obecnego manifestu**, nie potwierdzenie, że 245 produktów source-only już istnieje. Nowy kod może produkować dodatkowe zależności — wtedy weryfikujemy transytywne domknięcie odwołań i nie obniżamy licznika bazowego.

## 4. Zasada pracy: kończymy produkt, nie mnożymy analizy

Każda kolejna sesja wykonuje **pierwszą niedomkniętą pozycję Bxx** poniżej. Przed dotknięciem kodu tylko szybki check aktualnego Mastera, WIP, manifestu artefaktów i już istniejącej implementacji danego fragmentu. Rozwinięte badania R38–R185, EDF5→EDF6, megawiki, prywatny oracle Havok i Map Editor to **reuse-first**. Nie robimy „R186 kolejny AST audit” jako substytutu działającego HKT/MAE/mission install.

**Twarde reguły wykonania:**

- Nie przenosić punktu startowego do nowego źródłowego ZIP-a bez SHA, clean replay i zapisu delty.
- Nie zmieniać równocześnie kilku niepowiązanych etapów; utrzymywać odwracalne, małe patche prowadzące do **następnej bramki**.
- W przypadku blokady Windows/retail/oracle oznaczać dokładnie „BLOCKED_EXTERNAL” i realizować tylko te następne etapy, które nie zależą od brakującego testu. Nie raportować ich jako runtime PASS.
- `DONE` wymaga: **istniejących plików wynikowych**, ścieżek źródłowych, SHA, konkretnego testu z wynikiem i w razie wymagania nagrania/logu z gry.
- Po FAIL naprawiać problem na granicy pierwszego źródłowego niepowodzenia; nie zalepiać go licznikiem, wygładzonym stringiem walidatora ani donor fallback.
- Nie wracać do zaliczonej bramki bez nowego regresyjnego FAIL lub zmiany hasha jej zależności. Kolejne „reconciliation” bez produkcyjnego skutku nie są zadaniem.

## 5. Ścieżka krytyczna — kolejność bramek B00–B16

Wszystkie etapy z outputem gry wymagają jawnego `OFFLINE_SOURCE` i późniejszego `WINDOWS_GAMEPLAY`. Jedna bramka może wymagać szeregu krótkich zmian, ale **nie wolno** jej zamknąć pojedynczym testem strukturalnym.

### Jedyna lista do odznaczania — stan początkowy 25.11.2026

**Poniższe pola są jedyną częścią tego planu, którą wolno aktualizować w miarę pracy.** `- [x]` oznacza, że **cała** bramka Bxx spełnia poniższe kryteria, w tym test gry/Windows, jeśli jest wymagany. Częściowy postęp (np. `OFFLINE_PASS` bez runtime) wpisujemy **tylko** do rejestru wykonania; pozostawiamy `[ ]`. Prace R38–R185, ukończony source rebuild 147 i EDF5 pogodowy R72–R74 nie są odhaczane jako nowe zadania: to zastane wejścia.

- [x] **B00** — raz potwierdzona baza WIP67, źródła i SHA
- [ ] **B01** — pełna HillyCity/M304 z oryginalnymi colliderami, aktywnym NAV i gameplay
- [ ] **B02** — 63 source-only weather profiles z odzyskanej technologii EDF5 i testami
- [ ] **B03** — własny teren/FMB/kolizje 7 map SK, bez payloadów EDF6
- [ ] **B04** — aktywny source NAV LOW/HIGH i NPC runtime na 7 mapach SK
- [ ] **B05** — źródłowe pełne sceny i kolizje 9 map non-SK
- [ ] **B06** — aktywny full-world NAV LOW/HIGH i NPC runtime na 9 mapach non-SK
- [ ] **B07** — jeden produkcyjny konwerter 16 map, zero donorów, strict validator
- [ ] **B08** — prawdziwy Windows build, instalacja, 147+147 slotów i poprawne metadane
- [ ] **B09** — reprezentatywne misje startują i kończą się w grze
- [ ] **B10** — NPC P0: Ranger/Fencer/Hector, rekrutacja i poprawny pathfinding
- [ ] **B11** — eventy, bossowie, pojazdy, obiekty, audio/VFX P0/P1
- [ ] **B12** — source profiles OFFLINE/ONLINE i rzeczywisty multiplayer
- [ ] **B13** — 294/294 gameplay, w tym 147/147 ONLINE na 2 klientach; 16 map i 63 pogody
- [ ] **B14** — stabilność, wydajność, zgodność instalacji i rollback
- [ ] **B15** — niezależna finalna weryfikacja 0 donorów oraz wszystkich kryteriów
- [ ] **B16** — grywalna beta, manifest, instalacja, instrukcja i raport odbioru

**Każdy następny krok:** wybrać pierwszą nieukończoną zależność, wykonać realną zmianę, zapisać SHA i test w `EDF41_EDF6_BETA147_EXECUTION_LEDGER_V1_2026-11-25.json`, odznaczyć checkbox **dopiero po pełnym PASS**; następnie przejść do kolejnego Bxx. Nie zmieniać listy ani treści roadmapy.

### B00 — zamrożenie odtworzenia, zrobione raz

**Wejście:** Master v2.10, skumulowany WIP67, prywatny oryginalny pakiet EDF4.1 BVM/RMPA, R97–R185 evidence, `EXPECTED_MISSION_ORDER.json`, `edf41_online_98_reference.json`, źródła MAP.  
**Praca:** upewnić się, że bieżąca kopia odpowiada WIP67 i że prywatne pliki mają oczekiwane SHA. Zapisać krótki `B00_INPUT_LOCK.json` z wersjami (bez kopiowania prywatnych payloadów). **Nie powtarzać pełnego reconcile.**  
**Wyjście:** jedna tabela SHA + lokalizacja build workspace.  
**PASS:** 16 map / 147 misji w autorytatywnych manifestach, zgodność tożsamości źródeł i nazw; jeśli pliku brakuje, konkretny blocker.  
**Status na dzień planu:** wymagane jako kontrola przed zmianą, nie jako nowa runda badań.

### B01 — pierwsza produkcyjna mapa: pełne `NW_HILLYCITY_LIGHT` i M304

**Cel:** realna pionowa próbka „oryginalny świat → native collision + aktywny NAV → M304 i NPC w EDF6”, **nie** kolejny statyczny ROI.

**Wykonać w istniejącym kodzie:**

1. Podpiąć aktualny pipeline R129/R145/R184/R185 do produktu `r4.convert`/`run_full_map_conversion` tak, aby mapa pobierała **źródłowy pełny obszar**, a nie jedynie R185 ROI lub 0-radius route. Znormalizować układ współrzędnych world/actor pose, MAPB/MAPO placement i źródłowe collidery.
2. Wykorzystać już istniejące `native_hkt_*`, `active_nvmd_b_from_physics.py`, `active_nvmd_c_face_links.py`, `fresh_navmesh_product_pipeline.py` / `fresh_navmesh_multitile_bundle.py` do emisji **czterech** plików LOW/HIGH HKT/NVMD. Obsłużyć B physics owner, active agent/capsule, filters i C links; tylko jeśli dana cecha została potwierdzona na konkretnej wersji EDF6 oracle.
3. Ująć MAPO/MAPB jako fizyczne przeszkody, pozycjonować ciała i maski na mapie, weryfikować łączność i przecięcia **objętościową kapsułą NPC**, nie punktem. Zamknąć dziewięć znanych kotwic friend-spawn M304 i pełne potrzebne trasy, bez „4/9 wystarcza”.
4. Zintegrować źródłową pogodę dla profilu M304 przez B02 (można prototypować B01 geometrycznie przed B02, ale **B01 jako full-map DONE** wymaga kompletnej pogody i braku donorów).
5. Zbudować produkt końcowy, przejść od symulacji i structural readback do realnego Windows `MENU_LOAD`, `NPC_RUNTIME`, `CLEAR`, `RESTART` na M304. Rzeczywiste trasy Ranger, Fencer i Hector obejmują objazd MAPB. Dostarczyć źródłowy manifest tras i raport `blocked/unreachable` dla miejsc rzeczywiście nieprzechodnich.

**Artefakt:** `MAP/NW_HILLYCITY_LIGHT.*` + ledger `B01_M304_MAP_PRODUCT.json` + log z Windows.  
**PASS:** pełna mapa, poprawne źródłowe kolizje i nawierzchnie, 4 NAV pliki bez donora, zero wymuszonych przebiegów przez budynki, wymagane 9 kotwic resolved albo jawnie uzasadnione nieużywane, aktywne B/C/agent, runtime M304 pozytywny.  
**Blokada:** brak exact oracle Havok, brak Windows build lub brak dostępnego checkpointu źródłowego. **Nie** obchodzić blokady przez kopiowanie donor HKT.

### B02 — pogoda 63/63: port technologii z EDF5, bez ponownego RE formatu

**Wejście/reuse:** EDF5→EDF6 `weather_dsgo_min.py` (R72), source MAE/RMPA/RAB R73, modern `_brightnessFog` R74, faktyczny R74 `M020_5` widoczny efekt burzy piaskowej, `EDF6 Map Tools Blender v0.5` z `Source-derived Weather` działającym w offline full-map builderze, EDF4.1 R1D/A1. Wymagane konkretne źródła/hashe podane w §10.

**Wykonać:**

1. Zlokalizować **dokładne pliki implementacji i fixtures**, porównać SHA z dokumentacją. Jeśli brak ostatniego snapshotu, odszukać go w Library przed jakimkolwiek pisaniem nowej implementacji. Nie odtwarzać z pamięci.
2. Przenieść parser/kompilator source weather do `components/maps/` jako jeden backend używany przez `run_full_map_conversion.py`; źródłem semantyki są rzeczywiste EDF4.1 MAC/MAPB/weather i oryginalne grafy pogodowe, nie stałe ze skyboxu EDF6.
3. Wygenerować `MAE` z `weathers.dsgo` i własnym weather RMPA/logic oraz `RAB` z teksturami właściwymi oryginalnej mapie. Bez `e6.read(donor_weather)`. Zachować nazwy wariantów `FINE`, `CLOUDY`, `CLOUDY2`, `FINECLOUD`, `EVENING`, `SUNSET` tylko tam, gdzie są w `MAPS`.
4. Zastosować w pełni znany wymagany target ABI węzłów, szczególnie `_brightnessFog` (bez surowego kopiowania donor DSGO). Testować deterministyczny roundtrip, graph closure, external resources, `weathers.dsgo`, runtime loader, przejścia oświetlenia, mgły, sky, sunset. Nie „wyrównywać koloru na oko” przed testem referencyjnym.
5. Usunąć zależności importu donorowych MAE/RAB w całej ścieżce produkcyjnej. **63/63** par mają source-provenance + hashe. Wybrać najpierw trzy reprezentatywne profile: M304 miasto, Heigen SK, Hornetcave jaskinia; potem pełna matryca.

**Artefakt:** `B02_WEATHER63_SOURCE_MANIFEST.json` + 126 source-built produktów + testy.  
**PASS:** 63/63 source-provenance, brak donor weather payload, structural/graph/DSGO PASS i reprezentatywne pozytywne runtime sceny; końcowy scenariusz pogodowy każdej wymaganej mapy musi przejść także B13.  
**Uwagi:** R74 udowodnił uruchomienie jednej pogody w **projekcie EDF5**, nie automatycznie 63 profili EDF4.1. Map Tools v0.5 potwierdza integrację offline, nie wszystkie wizualne testy w EDF6.

### B03 — własne SK FMB, tekstury i pełna kolizja bez kopiowanego świata EDF6

**Wykonać:** zachować source SHFB 4m, heightfield, layers, roślinność i props z EDF4.1. Przenieść i domknąć R120 7× source collider do produkcyjnego `MAD2020` wraz z oryginalnymi owner pose/material/filter. Zastąpić kopiowany payload `DONOR_FMB='IG_HAIKYOPLANE01.FMB'` i `FLAT_NORMAL_RAB='IG_CAVE603.RAB'` generowaniem map-specific zasobów z EDF4.1. Jeśli szablon przenosi tylko abstrakcyjną tabelę ABI, udowodnić nieobecność scene payload i wygenerować własną tabelę; nie zostawiać niezweryfikowanego wyjątku.  
**Wyjście:** 7 własnych FMB, 7 skompletowanych MAC/MAD/RAB, source textures, provenance transytywne.  
**PASS:** 7× geometry/placement/collision/fidelity/pass; brak treści źródłowej z EDF6; poza pionowym pilotażem sprawdzenie podczas gry gruntu, barier, stromizn i roślin.  
**Regresja zakazana:** ponowna implementacja już zamkniętego R97–R113 4m bake albo R120 od zera.

### B04 — aktywny source NAV wszystkich 7 SK map

**Wykonać:** zaadaptować istniejące 7 LOW/HIGH HKT jako geometrię, dołączyć aktywne NVMD B z rzeczywistych static owners, NVMD C links + agent/capsule/filter; powiązać z aktualnymi colliderami B03, w tym `SK_HEIGEN02` i trudnymi powierzchniami górskimi. Badać kontrolne trasy NPC na obiektach i realnych spawnach misji, uwzględniać slope, step, forbidden areas i stopnie.  
**Wyjście:** 7×4 HKT/NVMD + raporty path/profile/agent + 7 runtime scenariuszy.  
**PASS:** 7/7 map ma własny kompletny, **aktywny** source NAV, bez donut/no-path wokół potrzebnych misji, z udowodnionym NPC runtime; brak przekroczeń colliderów.  
**Nie wystarcza:** `TagReader PASS` albo `zero-radius path PASS`.

### B05 — dziewięć non-SK: pełna scena, oryginalne ciała, multi-level

**Wykonać:** wykorzystać istniejący `MAD2020` i source-only konwersję, R142 exact MOPP profiles tam, gdzie są rzeczywiście kwalifikowane, R145 całego Hornetcave oraz R129 tiling. W każdym z dziewięciu światów podłączyć source ciała `MAPB/MAPO` w fizyce docelowej, w world pose i materiałach/filtrowaniu, unikać sztucznego spłaszczania jaskiń/underground. Dla pozostałych siedmiu nie kopiować R142 MOPP, jeżeli profil nie jest udowodniony. Nie stosować ogólnego Heigen/7SK experimental flag jako produkcyjnego zastępstwa.  
**Wyjście:** 9 kompletów MAC/MAD/RAB z rozmieszczonymi źródłowymi static bodies, collision ownership, material fidelity i verified MOPP tylko zgodnie z zakresem dowodów.  
**PASS:** 9/9 collision source + gameplay surface/props; jaskinie mają poprawną separację warstw i fizycznie drożne przejścia.

### B06 — dziewięć non-SK: pełny source-active NAV LOW/HIGH

**Wykonać:** full-world nav dla każdej non-SK mapy, nie mieszać ROI M304 z pełnym pokryciem. Build/source tiling, stitching, B owners, C face links, capsule/path filters, multilayer physics. Wykrywać zablokowane trasy przez budynki, place, przejścia, jaskinie i podziemia. Każda rodzina wymaga NPC reprezentującego różne collision/capsule profile; testy na prawdziwych misjach, a nie wyłącznie na sztucznej ścieżce.  
**Wyjście:** 9×4 HKT/NVMD, source collision path ledger i 9 osobnych raportów NPC runtime.  
**PASS:** 9/9 aktywnych map bez donor geometry/nav; zero nieuzasadnionych przejść przez budynki/walls, brak przejścia między poziomami bez łącznika.  
**Bramka wspólna B04+B06:** **16/16 map aktywny source NAV**, **64/64 pliki NAV**, 16/16 scenariusze NPC runtime.

### B07 — jedna produkcyjna ścieżka map i zamknięcie donor fallback

**Wykonać:** usunąć produkcyjny `e6.read(donor)` w zakresie mapowych weather/nav i wszelki niejawny import scen z SK template. Ustawić `--require-original-source-maps` / fail-closed w pełnym konwerterze. Zmienić `run_full_map_conversion.py`, `edf41_maps_r4.py`, `upstream/edf41_maps.py`, `validate_bundle.py` i test fixtures tak, by walidator wymagał **16 exact map provenance** i **245 wymaganych produktów**, aktywnego NAV i source weather; docelowy manifest nie może mieć `PENDING`/`DONOR_FALLBACK`. Zostawić tryb historycznego donor debug poza shipping, jeśli potrzebny do regresji — bez ścieżki do release.  
**Wyjście:** jeden produkcyjny build map, deterministyczny source ledger, manifest per-member SHA/dependencies, raport donor scan dla plików własnych; niezależny fresh-process replay.  
**PASS:** 16/16 original map resources + 63/63 weathers + 64 NAV + 7 FMB; brak skopiowanego payloadu EDF6; complete reference closure; z dwóch takich samych wejść zgodne SHA; obecne statusy donor-pending już nie są akceptowane.  
**Warunek kolejności:** nie zmieniać `validate_bundle.py` na `SOURCE_ONLY_PASS` wcześniej niż faktyczne zasoby z B01–B06 istnieją i zostały sprawdzone.

### B08 — rzeczywisty pełny Windows build 147 i 294 sloty

**Wykonać:** przeprowadzić dostarczony `tools/build_full_missionbundle.py` w kwalifikowanym Windows+MSVC/EDF6 SDK/EDF.dll środowisku, na prawdziwych własnych zasobach EDF4.1. Sekwencja budowniczego: **missions 138 → online_extra 9 → objects → audio → maps → metadata → compatibility DLL → bundle validator → transactional stage**. Twarde preflight `EDF.dll` SHA256 `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916`. Nie pomijać jednej fazy przez syntetyczny fixture PASS.  
**Skontrolować:** 147 unikalnych źródłowych AC/RMPA, prawidłowe BEFORE, źródłowe map/weather referencje, wszystkie 9 extra offline, `mission.json` / `pack.json` / LIST i `ModeList` o źródłowych profilach graczy/difficulty/drop/limit, tytuły/opisy i thumbnail identity (nie donor thumbnails), override source audio, references to 114 object families i zależności broni/pojazdów.  
**Wyjście:** faktyczny `Mods/MissionBundles/EDF41_Full/` + `BUILD_SHA_MANIFEST`, niezależna walidacja i instalacyjny rollback checkpoint.  
**PASS:** dwa tryby widzą 147 różnych poprawnych pozycji i metadanych, bez wycieku prywatnych źródeł do publicznego repo; 16 map bez donorów; validator PASS; DLL ładuje się w kwalifikowanym EDF6. **To nadal `BUILD_PASS`, nie 294 gameplay PASS.**

### B09 — pierwszy gameplay vertical slice w grze i bezpieczna pętla napraw

**Kolejność uruchomienia:** M304 `NW_HILLYCITY_LIGHT` (NPC + MAPB), wybrana misja `SK_HEIGEN02` (terrain), Hornetcave (jaskinia), Kasenjiki (miasto/nadrzecze), jedna misja z DLC1 i jedna z DLC2, następnie misja z dziewiątki online-only uruchomiona także OFFLINE.  
**Test dla każdej:** start z menu; tekst/miniatura/tryb; spawn player i NPC; collisions; cel, przynajmniej jedna walka i kluczowa fala/skrypt; audio + weather; `CLEAR`; restart/retry; zapis; brak AV i błędów loga.  
**Wyjście:** `B09_FIRST_RUNTIME_MATRIX` z linkiem do logu/build SHA, statusami nie agregowanymi ponad rzeczywiste dowody.  
**PASS:** wszystkie siedem rodzin scenariuszy pozytywne, M304 Ranger/Fencer/Hector oraz source weather widoczne/działające.  
**FAIL:** zreprodukować, naprawić jeden root-cause w jego komponencie i powtórzyć affected missions; nie robić kolejnego szerokiego „research round” bez dowodu.

### B10 — NPC: domknięcie zachowania i interakcji (P0)

**P0 obowiązkowe:**

1. Ranger, Fencer, Hector idą po oryginalnym NAV, omijają obstacles i reagują na cel/AI path. Sprawdzić osobno wejście w ciasne przejście, zakręt, zejście, przeszkodę MAPB i invalid/unreachable target.
2. Oryginalnie rekrutowani Ranger i Wing Diver mogą zostać zrekrutowani i podążają za graczem; różne zachowania ruchu/lotu nie mogą być wymuszone tym samym filtrem. Wybrać rzeczywiste misje z rosteru, nie nieistniejącą w 147 `M001`.
3. Wykorzystać istniejące R131/R157–R183 source RMPA weryfikatory do skierowania spawn/route do odpowiednich map, bez fałszywych `VsPlayer` i bez zmiany oryginalnych XYZ.
4. Rozwiązać w runtime (lub udokumentowanym odpowiedniku) wcześniejsze szczególne rozbieżności: `M806` duplicate waypoint, `M305` duplicated UFO Carrier, `M158` ground-ray hits, `MP001` event sibling order, `M153` SetAiPath alias — wyłącznie gdy faktycznie powodują nieprawidłową akcję.

**Artefakt:** `B10_NPC_RUNTIME_CASES` z misją, mapą, aktorem, trasą, przeszkodą, wynikiem i logiem.  
**PASS:** wszystkie P0 zachowania pozytywne na reprezentatywnych mapach SK/non-SK/jaskinie oraz bez niedopuszczalnych „NPC stuck/ghost through wall”.

### B11 — skrypty, bossowie, pojazdy, efekty i audio (P0/P1)

**Cel:** nie dopuścić do „147 w menu, lecz misje nie dają się skończyć”. Prowadzić per-mission event ledger od oryginalnych `BVM → ASM → AC`; poprawki generyczne, nie 147 ręcznych wyjątków, chyba gdy source rzeczywiście jest unikalne.

**Blokujące rodziny przypadków:**

- Mothership/Starship: fazy starcia i **Genocide Cannon** (historyczny test z oryginalnym ID misji, bez mylenia ordinal i source ID), reakcje po zniszczeniu części i `CLEAR`.
- Shield Bearer, Shield Hector: interakcje shield/VFX/death, brak niewidzialnej nieśmiertelności.
- Earth Eater: panele, podmiany, otwieranie, przeciwnicy/spidery, właściwe source eventy i skrypty.
- Spawn/despawn i fazowanie carrierów, bossów i generatorów, licznik wydarzeń oraz stany fal.
- Transporty, pojazdy, wejście/wyjście, seats/class masks, kolizje, weapons/projectile dependencies; bez pozornego supportu z samej tekstury/modelu.
- Audio: pojawianie się niespodziewanego „boarding” przy spawnie, DragonBig401 roar i role SFX; VFX Hectors, bosses i hit/death; weryfikacja 10 wynikowych outputów audio i 114 rodzin obiektów względem manifestu, nie bezrefleksyjne wymuszenie licznika.
- Identyfikatory, tłumaczenia, voice lines, tytuły, opisy, miniatury i audio w misjach DLC; brak aliasów do EDF6 donor content.

**PASS:** udokumentowany representative matrix dla każdej rodziny + zero znanych P0/P1 błędów blokujących ukończenie lub podstawową walkę; poprawki na źródłowym skrypcie/obiekcie i regresja dotkniętych misji.

### B12 — integralność trybów, balans i multiplayer

**Wykonać:** skonfrontować source `LIST`/`ModeList` i difficulty/campaign progression, `field9`, limity broni i pancerza, drop curves, scaling player-count/enemy/NPC/vehicle. Upewnić się, że dziewięć oryginalnych online-only jest rzeczywiście obecnych i uruchamialnych OFFLINE, nie wyłącznie metadanymi widocznymi na ekranie. Przetestować online z **dwoma rzeczywistymi klientami**, oba z identycznym build SHA; join/host, late join (o ile przewidziane), host/client spawn, NPC ownership, sync ważnych wydarzeń, `CLEAR`, reward i restart.  
**Wyjście:** `B12_MODELIST_SOURCE_PROFILE_LEDGER`, `B12_TWO_CLIENT_LOGS`, dziewięć special-case `OFFLINE_GAMEPLAY` dowodów.  
**PASS:** brak list/clear/save/host/client desynchronizacji; profile źródłowe spójne i potwierdzone, nie generowane sztucznie z bazowych profili EDF6.

### B13 — pełna macierz 147×2 misji i 16×map scenariuszy

**Macierz misji ma 294 wiersze** (`source_mission_id`, `category`, `mode`, `map`, `weather`, `build_sha`, `start`, `load`, `key_events`, `npc`, `clear`, `restart`, `save/progression`, `crash`, `log_uri`, `tester`, `timestamp`). Każda z 294 pozycji musi mieć realny dowód **START + gameplay kluczowej mechaniki + CLEAR + RESTART/RETRY**. Dla **każdej z 147 pozycji ONLINE** wykonujemy test na **dwóch rzeczywistych klientach** (`ONLINE_TWO_CLIENTS=PASS`) obejmujący wspólne wejście, istotne wydarzenia, `CLEAR` i restart. Pierwszy etap dwuklientowy B12 może być reprezentatywny, ale **końcowy B13 nie może**. Nie wolno zastąpić testów online samotnym „IsOnlineMode” mockiem.  

**Macierz map ma 16 głównych wierszy + 63 wiersze pogody:** dla mapy source collision, full LOW/HIGH, B/C, NPC walk, texture/model/plant/props, draw distance/LOD, original weather, performance. 63 weather profiles muszą być **wczytane** i sprawdzone pod kątem wizualnych/skryptowych anomalii; dla profili z aktywną zmianą pogody wykonać przejście w scenie, dla statycznych sprawdzić właściwe światło/sky/fog.  

**PASS:** 294/294 grywalnych i zaliczonych misji, w tym 147/147 ONLINE przetestowanych na dwóch klientach, 16/16 map zaliczonych w grze, 63/63 weather profiles sprawdzonych, wszystkie P0/P1 zamknięte, synchronizacja bez blokerów. Gdy rzeczywisty tester wykryje niemożliwy `CLEAR`, status ma być FAIL, nawet jeśli converter PASS.

### B14 — stabilność, wydajność, zgodność modów, odtwarzalność

**Wykonać:** test ciągłej gry kilku godzin, przejścia przez kolejne misje i restart, powtórny loading jednej mapy z inną pogodą, leak/AV/LOD/pop-in, duże hordy i koszt aktywnego NAV, source-heavy weather, wielopiętrowe cave. Sprawdzić, czy `Mods/MAP` i MissionBundles nie nadpisują plików innych modów; instalacja/uninstall/rollback rejestrują własne pliki i odzyskują poprzedni stan. Przeprowadzić clean rebuild z legalnych instalacji źródła, a następnie porównać SHA/logi.  
**PASS:** brak krytycznych crash/stuck, brak uszkodzeń instalacji, stabilne load/clear, brak map donorów, brak niezauważalnych braków resources, akceptowalna wydajność wobec referencyjnych map EDF6 na ustalonych konfiguracjach testowych; dokładne progi FPS/VRAM ustalić **po pierwszym realnym profilowaniu**, nie wpisywać arbitralnych wartości bez sprzętu.

### B15 — końcowy audyt „NO DONORS” i kompletności dowodów

**Niezależny przebieg** nad rzeczywiście wystawionym pakietem, a nie nad folderem źródłowym:

- 16/16 nazwy `MAPS` bez EDF6 donor payload; rozpakowanie wszystkich kontenerów z rekurencyjnym śledzeniem dependencies; identyfikacja hash reuse dopuszczalnych tylko dla inert native ABI constants, nie sceny/tekstur/collider/weather/nav.
- 63/63 source MAE/RAB + embedded source `weathers.dsgo`, 16/16 map source MAC/MAD/RAB +7 SK FMB, 64/64 NAV files active+original; brak `DONOR_FALLBACK_PENDING`, `PENDING_EXACT_*`, eksperymentalnych nieinstallowalnych flag, ani kodu kopiującego donor w produkcji.
- 147/147 mission identity `BVM→ASM→AC→installed`, 147/147 OFFLINE +147/147 ONLINE na dwóch klientach, wszystkie zależności obiektów/audio/thumbnails, metadane i 294/294 runtime ledger.
- Weryfikacja hash provenance, build SHA, wersji EDF.dll, public/private isolation, prawa cofnięcia zmian, powtarzalny build, zip/bundle integrity.

**PASS:** formalny raport `B15_BETA_RELEASE_GATES.json` z **zerem** P0/P1 i wszystkimi wymaganymi podpisanymi testami. Nie przyjmować PASS opierającego się na labelu, którego payload nie odpowiada.

### B16 — zamrożenie i wydanie grywalnej bety

**Wyjście dla użytkownika:** beta Full MissionPack, instrukcja instalacji i build z oryginalnych własnych plików, manifest SHA, changelog, known non-blocking P2, formularz bug-report z ID misji/mapy, `uninstall/rollback`, oraz kompletne rozliczenie GATES.  
**Warunek:** B00–B15 zaliczone we właściwym zakresie, zwłaszcza **294 rzeczywiste przebiegi misji (147 online z dwoma klientami), 16 source maps, brak donorów**, PC/EDF6 build i jasny brak blockerów. Dopiero wtedy używamy nazwy `PLAYABLE_BETA_147_16_NO_DONORS`.

## 6. Rzeczywiste zależności i praca offline równolegle do Windows

| Zależność | Co można wykonywać offline już teraz | Co wymaga Windows / oracle / gry |
|---|---|---|
| B00 → B01 | Source integration M304 full-map, reusing R185; serializacja HKT/NVMD, graficzny/mapowy build bez donorów; capsule tests i per-file SHA | Potwierdzenie aktywnego agent/filter w native EDF6, NPC path, `CLEAR`, realną kolizję w M304 |
| B02 może ruszyć od razu | Odzyskać R72/R73/R74 i Map Tools v0.5, przepiąć source weather, wygenerować 63 profile, graph/roundtrip, no-donor | Wczytanie, nie-crash, sky/fog, przejścia sceny na reprezentantach i finalnie 63 profile |
| B03+B05 | Wykorzystać R120/R142/145: surface & collider products, własne FMB/normal; clean deterministic build | Kolizja w silniku, brak przenikania i niepoprawnej powierzchni |
| B04+B06 | Full-world LOW/HIGH, B/C/agent, source route/mesh/owner test dla 16 map | NPC rzeczywiście idą w grze, route/stop/recruit, profile kapsuł |
| B07 → B08 | Fail-closed no-donor map pipeline, manifest, 294 identity/list/static validators, regression | Rzeczywisty 147 build/staging i kontrola DLL na Windows |
| B09–B13 | Przygotować test harness i pełną macierz 294+63, skorygować source code po logach | Gra w EDF6, dwóch klientów, test `CLEAR`/restart, bossowie i sfx |
| B14–B16 | Deterministic rebuild, provenance, packaging, rollback tools | Stress, performance, final clean install, beta acceptance |

**Priorytet bez dostępu do gry:** produkcyjny port 63 pogodowych produktów i jednocześnie integracja istniejącego R185 do **całego świata M304**, nie następny osobny zeszyt o detour. Jeżeli historyczny backend pogody jest w Library, przenosimy go; jeśli brakuje dokładnego pliku, wpisujemy konkretny brak SHA i idziemy z innymi pracami zamiast wymyślać identyczny parser.

**Stop condition:** jeśli nie ma źródłowego MAP lub rzeczywistego private oracle, można dostarczyć generatory i ich testy, ale **nie** deklarować ukończenia B01/B04/B06. Logi z Windows są warunkiem późniejszych gates.

## 7. Standard testów, które trzeba fizycznie wykonać

### 7.1 Jeden test mapy

1. Rebuild mapy z prawdziwych EDF4.1 źródeł; zapis wszystkich **wymaganych** produktów i źródłowego `input SHA`.
2. Niezależne wczytanie `MAC/MAD/RAB`, `FMB` jeśli SK, `MAE/RAB` dla pogody, LOW/HIGH `HKT/NVMD` (w tym B/C). Test pełnego zasięgu/wysokości, source obstacles i owner/filter/pose.
3. Ujęcie w manifest mapy, brak donorowego payloadu, brak dysfunkcyjnych grafik/wires/props/LOD.
4. Reprezentatywna misja realnie uruchomiona na mapie; dwa typy NPC i później pełna matryca P0. Obserwacja ruchu względem obstacle; nie zgłaszać `NPC PASS` tylko z `path points PASS`.
5. Pozytywne load/crash, surface, world bounds, weather, npc, restart, clear i evidence capture. Osobna kwalifikacja online dla map reprezentatywnych.

### 7.2 Jeden test misji

1. Jednoznaczne przypisanie `source_id`, source BVM hash, RMPA hash, AC hash, map/weather, mode/difficulty, key events, spawny.
2. Weryfikacja konsystencji `Map(path,weather)` i `CreateFriend` z **oryginalnych** RMPA i wejść; brak dynamic/map hard-coded guesses.
3. Windows menu i start, cała podstawowa pętla misji (fale/fazy, cele, NPC, boss/pojazd jeśli w źródle), `CLEAR`, reward/progression, `RESTART`.
4. Ten sam oryginalny ID w drugim trybie; osobna obserwacja, nie przepisanie PASS z offline.
5. Zapis `build SHA`, gry/docelowego build, daty, operatora, log i końcowego statusu. Dowód oparty na filmie/logu dla reguły P0/P1; log ścieżki instalacji.

### 7.3 Niedopuszczalne skróty statusów

| To mamy | Czego **nie** dowodzi |
|---|---|
| `147 BVM→AC PASS`, 0 warning | grywalności nawet jednej misji |
| `16 MAP BUILD PASS` przy donor fallback | 16 map bez donorów |
| R97–R113 `HKT TagReader PASS` | poprawnego NPC active B/C/agent/filter |
| R185 `6/6 detour/face path` w ROI | pełnego NAV HillyCity, omijania budynków przez kapsułę |
| EDF5 R74 widoczna pogoda | 63 pogodowych EDF4.1 profili w grze |
| R73/Map Tools v0.5 offline source weather PASS | runtime fidelity wszystkich map |
| `147 offline entries + 147 online entries` | działających 294 misji i multiplayer sync |
| Wygenerowany ZIP z etykietą „beta” | release gate B15/B16 |

## 8. Rejestr wykonania — jeden, nie 180 handoffów

Każda realizacja aktualizuje **jedną tabelę postępu** w pliku `BETA147_EXECUTION_LEDGER.json`, obok roadmapy. Minimalny rekord:

```json
{
  "gate": "B01",
  "task": "M304-full-world-source-nav-integrated",
  "status": "NOT_STARTED",
  "source_wip": "WIP67",
  "input_sha256": {},
  "changed_source_files": [],
  "emitted_artifacts": [],
  "checks": {"offline": "NOT_RUN", "windows_build": "NOT_RUN", "runtime": "NOT_RUN"},
  "evidence_paths": [],
  "known_blockers": [],
  "next_unfinished_action": "B00-lock-input-then-B01-full-M304",
  "regressions": []
}
```

**Stany:** `NOT_STARTED` → `IN_PROGRESS` → `OFFLINE_PASS` → `WINDOWS_BUILD_PASS` → `RUNTIME_PASS` → `DONE`; `BLOCKED_EXTERNAL` i `FAIL` nie są ukrytymi PASS. Dla B02 osobno 63/63, dla B04/B06 7/7 i 9/9, dla B13 294/294. Żadnego procentu pracy bez mianownika i faktycznego dowodu.

**Schemat codziennej sesji:**

1. Odczytać *tylko* bieżący ledger, Master §0/§6/§7, aktualny WIP SHA i najbliższą bramkę; zajrzeć do megawiki, EDF5→EDF6 i Map Tools tylko po istniejące implementacje związane z tą bramką.
2. Wziąć **pierwszą niezakończoną pracę** mającą dostępne wejścia; implementować, uruchomić test w możliwym środowisku, zapisać SHA i wynik.
3. Jeśli test FAIL, naprawić problem, a nie generować kolejne „kompleksowe reconciliation”. Jeżeli sprzęt/Windows blokuje, opisać konkretny brak, kontynuować **inną zależność offline**.
4. Zaktualizować ledger oraz *istniejący* Master jednym krótkim wpisem faktów z linkiem do artefaktu. Nie tworzyć nowych competing Master, rewrites czy ad-hoc checklist.
5. W odpowiedzi raportować tylko: **co faktycznie zmieniono**, jaki test zaliczono i **następny ID Bxx**. Wszystko „można by” jest otwarte, nie DONE.

## 9. Szczególne bloki ryzyka i reguły eskalacji

| Bloker | Objaw/dowód | Co robić, nie tracąc czasu |
|---|---|---|
| **Havok active B/C/agent/filters/pose** | Native serializacja przechodzi, ale NPC idzie przez budynek/stoi | Użyć prywatnego oracle Havok, R129–R185; uzyskać precyzyjny reproducer na jednej mapie. Nie mnożyć mock path tests |
| **M304 3D pełny świat** | R185 ROI ma brakujące anchors i dotychczasowe 0-radius trasy | Ukończyć pełną geometrię i kapsułę, wpiąć do product. Nie podpisywać `full` na podstawie ROI |
| **Source weather** | **Kod R72/R73/R74/R1D/A1 i WIP68–WIP70 już jest**; 63/63 source SGO, 6/6 M304 DSGO i 6/6 oryginalnych RAB kwalifikowane; nadal 0/63 pełnych MAE/RAB, bo prawdziwe wygenerowane `local_cubemap` weather RMPA nie jest jeszcze osobno SHA-zweryfikowane | W pierwszej kolejności WIP70 `source_weather_mae_b02.py`, oryginalne Library i historyczny SHA R1D, megawiki weather; **nie** pisać od zera DSGO/parsera ani nie prosić ponownie o checkpoint Oct01 NAV |
| **SK template donor** | Część binarnego payloadu EDF6 pozostaje w FMB/normal RAB | Wygenerować z EDF4.1 albo odtworzyć semantycznie neutralny ABI; nie ukrywać w source-only label |
| **Windows runtime** | Bez MSVC/EDF.dll/uruchomionej gry nie ma 294 przejść | Oznaczyć bramkę zewnętrzną, budować i testować offline tylko co możliwe; przywrócić test w pierwszym dostępnym oknie |
| **Misja utknęła po zabiciu wrogów** | `CLEAR` nie przechodzi, nawet gdy AC statycznie poprawny | Łańcuch source event/factor/registration/counter; replay na minimalnym source ID, potem regresja innych wystąpień |
| **Pojazdy, bossowie, drop, online** | Model widać, mechanika nie działa / klient odbiega | Rzetelnie testować action/weapon owner, seats/class masks, phase transitions, source ModeList i state sync |
| **Spadki wydajności i LOD** | NPC/draw/sky obciążają grę | Profiling i regressions *po* działającym source product; nie przedłużać prac nad ogólną geometrią bez wpływu na grę |

## 10. Źródła, do których wracamy przed pisaniem czegokolwiek od nowa

**Główna baza / replay:**

- Master **v2.17** z indeksem źródeł (ta sama Library identity: `libfile_35c2401ddd548191a2234b4c76a58547`), ledger `libfile_2e94fbc07f60819187638a17e96de194`, R185/WIP67 bazowy ZIP `libfile_447d6f69e4888191be638ef0c7da7ea8`; ponad nim **WIP68→WIP70 weather oraz WIP71 B01 original fullworld HKT** `libfile_a8c4908996708191af945097d7817673`. Prywatny **R186 HKT/NVMD DO_NOT_INSTALL** `libfile_55537219ee348191a1d9f903d76d6085`; historyczne R185 ROI i R128 handoff pozostają starszym dowodem, nie bieżącym produkcyjnym NAV.
- `r183_source/components/maps/upstream/edf41_maps.py`, `components/maps/tools/edf41_maps_r4.py`, `components/maps/tools/run_full_map_conversion.py`, `components/maps/pylib/sk_map.py`, `components/maps/nav_backend/`, `tools/validate_bundle.py`.
- `r183_source/tools/build_full_missionbundle.py`, `tools/stage_runtime_bundle.ps1`, `RUN_FULL147_RUNTIME_MATRIX_R115.cmd`, `RUNTIME_FIRST_PASS.md`; `components/missions/` + `EXPECTED_MISSION_ORDER.json`, `edf41_online_98_reference.json`.
- R97–R113, R120, R129, R142, R145, R153/R156, R157–R185 (szczególnie R184/185 M304), wszystkie SHA/negative controls, megawiki i prywatny oracle Havok; dowód obecności nie oznacza automatycznie aktywnej instalacji.

**Bezpośrednie użycie EDF5→EDF6 dla pogody (zamiast kolejnego RE):**

- `EDF5_EDF6_WEATHER_DSGO_PYTHON_BACKEND_R72_OFFLINE_AUDIT_2026-09-05.md` (`weather_dsgo_min.py`), JSON→DSGO byte-exact na znanych próbkach; R72 `RUNTIME_PENDING` jako historyczny test, nie porażka formatu.
- `EDF5_EDF6_M020_5_R73_E5EVENING_ISOLATED_WEATHER_OFFLINE_AUDIT_2026-09-05.md`: source-built `MAE`, RMPA, DSGO, source RAB; odizolowana nazwa `E5EVENING`, żadnych MAE donorów z EDF6.
- `EDF5_EDF6_M020_5_R74_BRIGHTNESSFOG_ABI_OFFLINE_AUDIT_2026-09-05.md` oraz `EDF5_EDF6_FULL_SESSION_HANDOFF_R75_M020_5_EVENT_COUNTER_RUNTIME_FRONTIER_2026-09-05.md`: `_brightnessFog` i **pozytywny load + widoczna pogoda R74**; pozostała w M020_5 blokada była źródłowym event counter w misji.
- `EDF6_MAP_TOOLS_V0_5_WEATHER_SOURCE_OFFLINE_CLOSURE_2026-09-13.md`: source weather już w integracji Blender export → full-map build → graph check; **offline PASS**, a same Map Tools runtime source-weather było wtedy jeszcze PENDING. Hashy referencyjnych backendów: R74 bridge `c9348fbb3ad9fdb8b92ced37d2316dbd8633b8f5a663fab1b5639e6d3083f9d4`, R73 DSGO compiler `2dd78b37e007448fcf182b69e9761d2da2f09ff259fe376757494c29d658bba9`, source RMPA bridge `4ed106ce4775da96933a02e4cada4a41e062ad8b88cefbe7143584761a5565ba`.
- EDF4.1 `EDF41_R1D_WEATHER_BRIGHTNESSFOG_ABI_A1_CHECKPOINT_2026-10-03.md`: źródłowa pogoda i sześć profili z wymaganym `_brightnessFog`; **historyczny runtime PENDING**. Zintegrować z EDF5 backendem, nie odtwarzać z pamięci.

**Zasoby wiedzy:** megawiki EDF Technical Knowledge Wiki, EDF5→EDF6 Knowledge Base i historyczne handoffy, prywatne native oracles HKT/Havok, EDF6 map-editor / shader-tools, `hajisensai/edf6-vanilla-re`, `hajisensai/edf6-shader-tools`; każdy wykorzystać przy **konkretnej brakującej funkcji**, nie robić pobocznego research sprintu.

### 10.1 Stały katalog „gdzie i czego szukać” — przeczytać przed każdą Bxx

**Więcej szczegółów, źródłowe file paths, poziomy pewności i Library IDs:** Master **v2.17 / „Stały indeks źródeł technicznych i antyduplikacyjny routing B00–B16”**. Poniższa tablica jest operacyjnym skrótem **bez zmiany kolejności, zakresu czy kryteriów Bxx**.

| Problem / gate | Najpierw nasz już istniejący kod i wiki | Konkretny zewnętrzny projekt, plik lub oryginalne archiwum |
|---|---|---|
| **Źródła w ogóle, B00 i każdy Bxx** | Bieżący ledger `libfile_2e94fbc07f60819187638a17e96de194` → `B00_INPUT_LOCK_2026-11-25.json` → aktualny WIP `components/`, `tools/` → Master v2.17. Nie przepisywać kompletnego historycznego audytu | **147 oryginalnych** BVM/RMPA (98+26+23) oraz **18 oryginalnych** rodzin MAC/MAD `libfile_85656653056081919b3e0d8c39b6e583` są w Library. HillyCity z oryginalnymi RAB: `libfile_18333785605881919f86bb12520e1e7f`. `edf6-all-forces-main.zip` to odrębne **138 po konwersji**, nie oryginalne 147 |
| **FMB/FieldRender/Mass/MAPB, B01/B03/B05/B07** | `components/maps/{backend,nav_backend,tools}/`, R6/R58/R120/R185/R186; **EDF Technical Knowledge Wiki**: `docs-maps`, `docs-collision`, `docs-file-formats`, `docs-shaders`; Map Tools v0.5 | **[Ktaro/EDFModelUtility](https://codeberg.org/Ktaro/EDFModelUtility)**: `FmbFile.cs`, `TerrainGpuData.cs`, `terrain.hlsl`, `GameRenderer.Terrain.cs`, `Specification.md` §6.26. Sprawdzić struktury sceny, geometrię, shader terenu, atrybuty wierzchołków i materiałów. Codeberg public fetch był obecnie blokowany robots.txt — to **nie** „brak oryginalnych plików” |
| **HKT/NVMD, NPC ground, active B/C, B01/B04/B06** | R129/R138/R139/R145/R150–R156/R184–R186 + `components/maps/nav_backend/`; **EDF Technical Knowledge Wiki**: `docs-navigation` i `docs-collision`; **EDF5→EDF6 Mega Wiki** R6 i wyjątek R2O | **[hajisensai/edf6-vanilla-re](https://github.com/hajisensai/edf6-vanilla-re)**: `shared/functions/EDF.dll.tsv`, `shared/types/`, `shared/notes/`, `vanilla.py` `show/c/refs/vtable/bvm`, `verify_install.py`. Native RVA tylko po zgodności Steam buildid/SHA; Ghidra C wymaga potwierdzenia w assemblerze |
| **Weather / RMPA/MAE/RAB, B02** | **EDF5→EDF6 R72/R73/R74**, EDF4.1 R1D/A1, `source_weather_{sgo,mae,products}_b02.py` z WIP68–WIP70, megawiki `local_cubemap`/`_brightnessFog`, **EDF6 Map Tools v0.5 source-derived weather** | Oryginalne `map.mapb` SGO i RAB/RMPA z archiwów Library; **nie** `edf6-shader-tools` do mission weather: obsługuje DXBC shader-SGO, nie R74 pogodowe DSGO |
| **Shader/material ABI, B03/B05/B07/B11/B14** | Megawiki `docs-shaders`, istniejące backendy RAB/MDB/texture i FMEP z Map Tools; nie wymyślać kolejnych nazw materiałów | **[hajisensai/edf6-shader-tools](https://github.com/hajisensai/edf6-shader-tools)**: `shader_sgo.py`, `edf6shader/`, `verify_install.py`, `known-builds.tsv` — SGO z `DX11.cpk`, 485 shader SGOs, 2237 VS + 2237 PS, DXBC/reflection/signatures/repack. Osobno Ktaro `terrain.hlsl` |
| **BVM/AngelScript, NPC/recruit, event, pojazd/boss, B08–B11** | `components/missions/`, R126/R131/R157–R183, R165 oryginalny 147, megawiki `docs-missions`, `docs-scripting`, `docs-gameplay`; nie używać derived 138 jako raw 147 | **[edf6-vanilla-re](https://github.com/hajisensai/edf6-vanilla-re)** (AngelScript/BVM native, RVA, Ghidra + SQLite) i **[hajisensai/edf6-all-forces](https://github.com/hajisensai/edf6-all-forces)**: `src/` NPC/Vehicle, `docs/re-notes.md`, `pylib/{sgo,dsgo,mdb,hkfile,hkshape,shkt_check}.py`, `testrange/`. Reuse implementacji i testów, nie donor misji |
| **Online, installer/rollback i compat, B12–B16** | `tools/validate_bundle.py`, `build_full_missionbundle.py`, `stage_runtime_bundle.ps1`, EDF megawiki networking, 294 clear matrix; pełne realne dwóch klientów | `edf6-all-forces/tools/` manifest/atomowy install; **[hajisensai/edf-coop-stable](https://github.com/hajisensai/edf-coop-stable)** i **[BlueAmulet/EDFModLoader](https://github.com/BlueAmulet/EDFModLoader)** tylko jako niezależne źródła EOS/loader/log/konfliktów, **nie** wymagane zależności bety ani dowód online PASS |

**Dwie konkretne wiki techniczne, które już mamy:**

- **EDF Technical Knowledge Wiki / megawiki EDF4.1/5/6:** Library `/EDF_FULL_KNOWLEDGE_WIKI/current/EDF_TECHNICAL_KNOWLEDGE_WIKI_CURRENT.zip` (ID `libfile_4bb46f7a4cb08191af3681803ca8fa4e`); szukać po klasie, formacie, nazwie pliku, symbolu i *evidence level*, potem sprawdzać nowszy `current/`/historię `/EDF_FULL_KNOWLEDGE_WIKI/`. Zawiera również pochodzenie **EDF Knowledge Hub** i japońskiego arkusza technicznego / „Materials Used” — nie wymyślać ich bezpośrednich linków.
- **EDF5→EDF6 Mega Wiki R6:** Library `/EDF5_EDF6_RESEARCH/wiki/r6/EDF5_EDF6_MEGA_WIKI_R6_2026-08-26.md` (ID `libfile_0746dd6fd8588191bb8364e7199214a7`); szczególnie NAV/LOS/R2O, weather R72–R74, source-backed MAE, wyjątki i wcześniejsze runtime FAIL. Dodatkowo `/EDF5_EDF6_RESEARCH/research/active/MAP_AUTHORING/EDF6_MAP_TOOLS_V0_5_WEATHER_SOURCE_OFFLINE_CLOSURE_2026-09-13.md` (ID `libfile_9555d06a21688191972d4321b627a4d3`).

**Wymagane minimum w ledgerze przed napisaniem nowego parsera, generatora lub NAV poprawki:** `Bxx → EXISTING_CODE (ścieżka/symbol albo brak po rg) → WIKI_EVIDENCE (artykuł/poziom) → EXTERNAL_SOURCE (repo + plik lub N/A) → ORIGINAL_LIBRARY_INPUT (ID/SHA) → reprodukowalna luka → test`. Jeśli internet nie odczytuje Codeberg lub scratch się wyczyścił, oznaczamy `NOT_VERIFIED_HERE` i sprawdzamy Library/istniejący projekt — **nie** `MISSING_FROM_USER` ani automatyczne `BLOCKED_EXTERNAL`. Źródła zewnętrzne nie są dowodem runtime i nie wolno kopiować z EDF6 obcych map jako donorów.

## 11. Pierwsze ruchy po przyjęciu dokumentu

**Aktualizacja wejścia 25.11 po B00 i R186:** **B00 DONE** — nie powtarzać blokady/locku, tylko odczytać istniejący `B00_INPUT_LOCK`. **B01 IN_PROGRESS:** R186/WIP71 już wygenerował na oryginalnym HillyCity fullworld **64-kaflowe neutralne HKT/NVMD LOW/HIGH** i je odczytał, ale to **nie** active B/C/3D MAPB/9 NPC anchors/Windows gameplay. **B02 IN_PROGRESS:** WIP68–WIP70 potwierdziły source 63 SGO i 6 M304 R74 DSGO/RAB; nadal brak kompletnych source weather MAE/RAB 63/63. Następna realna praca: original active collider pose/filter + NPC agent B/C w B01 i oryginalne pogodowe `local_cubemap` RMPA w B02, z użyciem indeksu §10.1, bez powtórnego RE.

Kolejność rozliczenia: `B00 → B01 [z B02] → B03/B05 → B04/B06 → B07 → B08 → B09 → B10/B11/B12 → B13 → B14 → B15 → B16`. W razie braku Windows należy realizować gotowe części B02/B03/B05/B07 zgodnie z zależnościami, a status B01 i B09+ utrzymać otwarty. **Nie wolno omijać niezakończonej bramki w komunikacie o gotowości bety.**

---

**Decyzja produktowa:** wykonujemy 147 oryginalnych misji × dwa tryby na 16 własnych mapach EDF4.1. Następne prace idą przez `Bxx`, a każde `DONE` to konkretne pliki + sprawdzalny runtime w wymaganej kategorii. To jest plan obowiązujący do bety, nie kolejny punkt startowy do następnego reconcile.
