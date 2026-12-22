# EDF4.1 → EDF6 Standalone — handoff aktywnego NAV B/C

### NAV — wzorzec zachowania EDF6, 12.12.2026

Decyzja właściciela projektu. Zachować oryginalne mapy EDF4.1 i stosować zachowanie nawigacji EDF6. W bind_source kontrolować pary stanów B dla używanych ścian C. HUMAN dopuszcza (0,0), (1,0), (0,2), (1,2). BIG dopuszcza (0,0), (0,1). Zapisane NAV_COST_AND_ROLE_VALIDATION obejmuje 100 światów. Nieużywane wiersze bazowe nie są ścianami. Nie wypełniać automatycznie dziur HUMAN po zniszczeniu budynków. Zmiana maski działa na istniejących ścianach. Test pięciu budynków sprawdza niezależność przypisania właścicieli dla 32 kombinacji na profil i neutralnego gruntu, bez wnioskowania o runtime.

Osobne wymaganie mostu Valley pozostaje w mocy. Wyłącznie dla potwierdzonych utraconych podpór MAPB 311 z bind_valley_support dopuszczamy także BIG (1,0). To wyjątek poza obserwowanym zbiorem EDF6, do potwierdzenia w grze. Brak automatycznej klasyfikacji kompletu powierzchni. Bez budowy plików gry.

### Aktualizacja układu A/B i wierszy C — 12.12.2026

W aktywnym wejściu wymagane jest też pole reserved_mapb z NAV_SOURCE_SLOT_LAYOUT.json dla wybranego profilu. Sprawdza je verify_layout. B powstaje w kolejności MAPB łącznie z lukami. A kończy się na ostatnim uwzględnionym wpisie. Nowe seed_rows zachowuje bazowe wiersze C bez przypisywania im ścian. Nie wracać do zwartego B ani przeliczać A jako pełnej liczby pozycji. Nadal brak pełnych progów i klasyfikacji C. W przyszłej próbie offline misji 43 Crossing M501 po zniszczeniu mostu MAPB 311 sonda powinna pokazać A311=0138 i zmianę maski 1→0 dla obu światów. Plan HUMAN ma a_count=636 i b_count=637, BIG 312 i 313. To przewidywania dla aktywnego kandydata, jeszcze bez testu w grze.

## Aktualizacja po sprawdzeniu końcowego grafu 12.12.2026

Ta sekcja zastępuje starsze zadania dotyczące podłączenia zapisu i testu ciągłości Valley. Starsze odczyty HKT poniżej odnoszą się do zachowanego kandydata. B01 pozostaje **IN_PROGRESS**. Nie eksportowano plików gry.

- W `source/components/maps/evidence/active_nav_source_2026_12_11/NAV_VALLEY_FINAL_IR.json` są ścieżki obu profili, utracone podpory i SHA-256 każdego końcowego kafla. Pełny graf po korekcie ma 273 kafle na profil. HUMAN 60 i BIG 56 trójkątów na górnej przeprawie. Po usunięciu 114/5 potwierdzonych utraconych podpór brak przejścia górą. Dołem w obu stanach 5/5 ścian. Identyfikatory starego HKT nie są przenośne. `check_valley_ir.py` korzysta z właściwego `plan_topology` i nie uruchamia serializacji. Obserwacja gracza dotyczy fizycznej utraty oparcia. Próba podążania przez lukę i upadek NPC w EDF4.1 nie dowodzą ani usunięcia, ani pozostawienia trasy przez AI.
- `active_nav_multitile.py` i obydwa moduły wielokafelkowe w R325 przenoszą aktywne B/C. W `audit_source_nav_recast_full_sk.py` opcja `--active-source` wymaga jednego `--profile`. Bez `--serialize-dir` przebiega tylko kontrola planu. Brak pliku aktywnego nadal wybiera dawny tryb neutralny. Dla SK potrzebne są oba pełne wejścia. Nie uruchamiać eksportu, dopóki nie ma kwalifikacji.
- Format wejścia obejmuje `map, profile, placement_count, mac_sha256, mad_sha256, production_ready, owners, retained_faces, tiles`. `owners` zawiera trójki [MAPB, stan B, wysokość]. A jest indeksowane według MAPB, B w kolejności dostarczonych właścicieli po zerowym strażniku. Każdy kafel ma `uid, ordered_ir_sha256, faces`. Ściany i dodatkowe wiersze używają [MAPB podpory lub null, MAPB przeszkody lub null, koszt 0/1/2]. Null oznacza potwierdzony brak roli. Nieznanych danych nie wolno wypełniać nullem. Dla potwierdzonych strat Valley znacznik `bridge_pending` przechodzi w 311. Walidator odrzuca blokowanie dolnej drogi przez 311 i niezgodne skróty. Nie wolno zmieniać statusu wstępnego spisu na gotowy.
- `NAV_SOURCE_GROUPS_AB_CANDIDATES.json` ma kandydatów w `maps → mapa → candidate_owners`, rozbieżności wyboru bryły w `choice_sensitive` i źródłowe grupy w `by_mapb`. Zacząć dalszą pracę od 301 wpisów HUMAN i 233 BIG. To zakres wpływu wyboru bryły, nie pełna lista błędów. W `NAV_GROUP_HEIGHT_VALIDATION.json` są także rozbieżności pojedynczych brył. Logi nowych funkcji Ghidry w `native_readback_logs_2026_12_12/edf41_mosb_group_assembly.txt` i `edf41_animated_registration.txt`. Ścieżki 127E60, 129AC0, 1275D0 pobierają części MAPO, +4 lub nazwę z +0x20, pozycję +0x0C i obrót +8. 118E00 dodaje kształt z każdego rekordu +8 przy kroku 0x100. 119200 stosuje transformację części. 118F00 grupuje duże listy od 66 kształtów w porcje po najwyżej 60. Nie wybiera jednej bryły dla B.
- `NAV_PROFILE_STATE_VALIDATION.json` potwierdza w EDF6 zgodność 369 744 stanów łącznie z nieaktywnymi. Dla braku FenceType w EDF4.1 użyto roboczo −1. Zweryfikować niezależnie brak tego pola. `NAV_COST_AND_ROLE_VALIDATION.json` ma obserwowane pary stanów i rozkłady kosztu, `NAV_BIG_RETAINED_SUPPORT.json` ma test wspólnego filtra. BIG nie miał w badanym materiale ścian odwołujących się do podpory. Jego obsługa w Valley wymaga weryfikacji runtime.
- `NAV_SOURCE_ROLE_BOUNDS_32.json` zawiera wstępne przecięcia obwiedni wszystkich 32 starych siatek, także dla Valley sprzed korekty. `source_nav_bounds.role_candidates` zwraca pary ściana/MAPB. Potrzeba jeszcze pełnej klasyfikacji po zmianie stanów z podziałem ścian częściowo pokrytych, weryfikacji przejścia po odsłoniętym podłożu i dowodu kosztu. Nie wybierać najbliższego obiektu ani nie zastępować producenta C obrysami. `NAV_NEUTRAL_TILE_READBACK.json` potwierdza walidator na 546 starych kaflach. Testy `source/components/maps/tools/test_active_nav_multitile.py` uruchamiać z katalogu projektu z deps w PYTHONPATH. Walidatory korzystają z lokalnych danych. MCP EDF i Wiki #4196, #29488, #17909 oraz #56378, lokalny kod Authoring Suite i zamrożony Recast All Forces służą do badań. Brak zależności gry od All Forces.
- Dopiero po kwalifikacji źródeł i budowie oddzielnego aktywnego kandydata właściciel uruchamia offline kampanię **43 Crossing (M501)**. Potwierdzono SK_VALLEY01 w MISSION.AC. Najpierw sprawdzić przejście po stojącym moście i suchym dnem. Następnie zniszczyć most raz, wrócić na przyczółek i przelecieć dawną trasą. W sondzie dla obu adresów świata oczekiwane A[311] różne od ffff oraz to samo B w BEFORE/AFTER, maska 1 → 0. Nie usztywniać indeksu B. Po zniszczeniu nie ma fizycznej przeprawy u góry, dolna pozostaje drożna. Zanotować reakcję NPC, także ewentualny upadek. Sonda nie wyjaśnia wyboru trasy. Obecny neutralny pakiet nie nadaje się do tego potwierdzenia.

Stan na 12.12.2026. Projekt jest w `<PROJECT>`. B01 pozostaje **IN_PROGRESS**. Kod źródłowy, diagnostyka i wyniki są zapisane lokalnie. Brakuje kompletnej klasyfikacji źródłowej B/C dla całego portu.

## Cel i decyzje właściciela

- Samodzielny MissionBundle obejmujący 147 misji kampanii i obu DLC na 16 oryginalnych mapach. Zgodność z EDF4.1, bez mapowych donorów i bez zależności runtime od All Forces. Jedyna celowa różnica to rozszerzone menu offline.
- Aktualny priorytet to aktywny NAV B/C ze źródeł dla HUMAN i BIG. Użytkownik polecił wstrzymać budowanie HKT, NVMD oraz MissionBundle do chwili skompletowania danych. Odczyty, edycje kodu i testy w emulatorze są już używane.
- Użytkownik sam uruchamia grę. Nie otwieraj jej za niego ani nie modyfikuj żywej instalacji. W EDF6 była prowadzona osobna sesja testowa Authoring Suite. Zestaw `<WORK>\InGameTest_2026-12-12` należy do osobnego testu.
- NAV i pakiet z dotychczasowego kandydata pozostały na dysku bez przebudowy. W 32 NVMD obu profili są neutralne modyfikatory. Pakiet zachowuje dotychczasowy stan normalnych BC3, UV, LOD, mieszania materiałów i kolizji SK.

## Punkty startowe

- Dokument nadrzędny `source/docs/EDF41_EDF6_FULL_MISSIONPACK_MASTER_PROJECT_BASELINE_V1_2026-11-18.md`. Najnowsze wyniki Valley i aktywnego NAV są na początku.
- Plan `source/docs/EDF41_EDF6_BETA147_16MAP_NO_EDF6_DONORS_EXECUTION_PLAN_V1_2026-11-25.md`, SHA256 `1c5958957828f9b3f729840afb3d9e0df9b423a60cefa4080e74c407e315fa01`.
- Ledger `source/docs/EDF41_EDF6_BETA147_EXECUTION_LEDGER_V1_2026-11-25.json`, klucze `local_active_nav_source_2026_12_11` i `local_sk_bc3_lod_missionbundle_2026_12_11`.
- Historyczne handoffy R340–R343 i ich rozbieżności `research_r343`. Ślady bezpośrednio z zainstalowanych archiwów `upstream_nav_2026_12_10/ORIGINAL_NAV_INPUTS_16_V2.json`.
- Kandydat lokalny `EDF41_Standalone_MissionBundle_2026-12-11_SK_BC3_LOD_Test_v2`, SHA256 `BUILD_REPORT.json` `86474584f79e2d78ef0ad26dd06294f5e2532209e037c597073867e881e098e4`.
- Źródło EDF4.1 `<EDF41>`, testowy EDF6 `<EDF6>`. Używany Python `C:\Program Files\Python312\python.exe` i pakiety `<PROJECT>\deps`. Narzędzia Authoring Suite `<AUTHORING_SUITE>\opt_base\Project\Automation\knowledge_integration`.
- Ghidra w `ghidra_b01`, projekty `EDF41_SK` i `EDF6_B01` oraz `scripts/AuditShfbRuntime.java`. Odczyty z emulatora używają lokalnego Unicorn. Referencyjny `EDF41.exe` ma SHA256 `39b4abf7fe722175741a5e0a154063b27ef8c589a1aa5f86c84853571ac7bda8`, a `EDF.dll` ma `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916`.

## Co już sprawdzono w MCP, Wiki i All Forces

- MCP `#29488` R259 ma zapis wielokafelkowego HKT i NVMD z jawnym B/C. `#31423` R260 ma dokładne śledzenie cięcia źródłowego trójkąta do końcowej ściany. R260 wymaga zgodności całego wielokąta po cięciu i nie zastępuje pochodzenia ścian po dowolnym przekształceniu Recast.
- MCP `#24304` R261 wiąże kolejność MAPB z maską A→B. `#17346` i `#30515` opisują natywną bramkę dostępu i koszt. `#56378` oraz `#56447` opisują Authoring Suite. Ta ścieżka przy edycji map EDF6 korzysta z istniejących danych B/C i obrysów. Dla źródłowego portu są użyteczne obliczenia geometryczne i odczyt, a regułę klasyfikacji trzeba potwierdzić niezależnie.
- MCP Wiki `#4196`, `#26535`, `#3951`, `#29662` oraz HF19/R78 `#604` pokazują klasy obiektów, MAPB/MAPO, warstwy kolizji, pozycje i historię mostu. `#1848` R63 ma istniejący protokół WinDbg oraz przypięty SHA.
- Archiwa zainstalowanego EDF4.1 objęto odczytem wraz z DLC. W wejściu nie znaleziono gotowych nazwanych `NVMD` ani zasobów `NAVMESH` do bezpośredniej migracji. Dostępne źródła to m.in. SHFB, MAC/MAPB/MAPO, oryginalna fizyka MAD oraz BVM/RMPA.
- All Forces `71a911c1173d` ma wypiek Recast z trójkątów i wieloma kafelkami. Jego osobny NVMD jest neutralny. Starsza ścieżka portu EDF4.1 kopiowała NAV z EDF6. Zmiana `a64d6a35ecb7` opisuje rozdzielenie podziału, dopasowania i wyrównania granic kafli. Używano lokalnych kopii i historii repo. [Historia generatora All Forces](https://github.com/hajisensai/edf6-all-forces/commit/71a911c1173d97d181cf021b95e5e643ad032615).

## Dane B/C gotowe do ponownego użycia

- `source/components/maps/pylib/source_collision_lifecycle.py` odczytuje zdarzenia i uporządkowane powiązania z oryginalnego MAPB/MAPO. W 16 mapach potwierdzono 18 rodziców i 193 dzieci. Most Valley ma 24 odwołania.
- Odczyt Preload_Model znalazł 19 073 żądania kolizji. R138 obliczył 18 528 wysokości B dla przypadków z rozpoznanym pojedynczym ciałem. Z 307 żądań zwykłego modelu odmiennych od jawnej nazwy MAPO wszystkie wskazują własne oryginalne bryły. W pełnym odczycie pozostało 56 nierozpoznanych kształtów po dopasowaniu nazwy, 16 żądań wielobryłowych i 473 bez dokładnej nazwy. Wartości są kandydatami na B. Nawigacyjne znaczenie dla konkretnej ściany wymaga powiązania z rzeczywistym stanem kolizji.
- Odczyt MAPO wykazał 6371 par modelu i kolizji pozostałości. W tym 6064 `.mosb` i 307 `.mdx`. Zidentyfikowano 6352 przypadki pojedynczej bryły oraz 19 wpisów używających dziewięciu oryginalnych siatek w trzech zasobach wielobryłowych. Kod `source/components/maps/pylib/source_model_nav_geometry.py` zachowuje oryginalne identyfikatory i geometrię. Zdekodowano obie bryły wszystkich 307 zwykłych modeli. 245 ma warstwy 13→16, a 62 warstwy 17→16.
- Odtworzenie `EDF.dll+F3E60/EF060/EEF80/F39A0` potwierdziło działanie na oryginalnych danych EDF6. `C.field0` wiąże podporę z maską, a `C.field1` stosuje warunek wysokości aktywnej przeszkody. Połączenie dwóch ścian należących do tej samej przeszkody omija jej próg wysokości na granicy wewnętrznej. Próg pozostaje na granicach z innym właścicielem. Osobny odczyt `F1440` potwierdził znaczenie `C.field2` dla kosztu ruchu. Domyślne mnożniki to 4, 1 i 2, a przy obecnym agencie brane są jego własne wartości klas kosztu.
- Rozszerzony test odczytał 100 oryginalnych NVMD. W 14 mapach HUMAN było 1530 wierszy z różnymi właścicielami podpory i przeszkody. Natywny kod odtworzono dla wszystkich 1354 wierszy referencjonowanych przez rzeczywiste HKT, także dla 1039 par o wspólnym właścicielu przeszkody i pięciu neutralnych granic testowanych w obu kierunkach. Oryginalny EDF6 był źródłem **weryfikacji**, bez wykorzystania jego mapowych rekordów w porcie.
- `source/components/maps/pylib/active_nvmd_face_bindings.py` mapuje już obie jawne role z rzeczywistych indeksów MAPB na B i zachowuje klasę kosztu 0/1/2. Test przeszedł na rzeczywistych indeksach zapisanych ścian. Funkcja planuje wiersze i indeksy, a jej wynik nie jest jeszcze przekazywany przez uruchamiany produkcyjnie zapis wielokafelkowy.
- Częściowa kwalifikacja geometryczna z natywnych map EDF6 daje 1800/1800 trafień właściwego właściciela `field0` i 3204/3266 `field1`. Zdarzają się też neutralne ściany pokrywające rzut kolizji. Sam wspólny obrys nie daje kompletnej reguły roli. Nie awansuj tych liczb do potwierdzenia gameplayu ani klasyfikacji całego portu.

## Valley — wynik z oryginalnej gry i konkretna naprawa wejścia

- Próba użytkownika w oryginalnym EDF4.1. Gracz i NPC przechodzą po stojącym moście. Pod mostem jest otwarte przejście w obu stanach. NPC potrafią zeskoczyć z mostu. Po zniszczeniu górą nie można przejść. Przy próbie podążania za graczem po dawnym przebiegu mostu NPC wszedł w przerwę i spadł. Przyczyna wyboru trasy pozostaje otwarta.
- Oryginalny NAV wejściowy dla obiektu MAPB 311. Stojąca bryła `sk_valleybridge1.hkt` zawiera 2738 trójkątów i jest rejestrowana na warstwie 13. Stały wrak `sk_valleybridge1_gr.hkt` zawiera 980 trójkątów i jest rejestrowany na warstwie 16 w tej samej pozycji. Natywny kod zastępuje przesunięcie z szablonu Havoka pozycją aktora. Zwykła bryła zawiera zapisane lokalnie 0,30156887 m po Z, ale ten offset nie trafia do natywnej rejestracji. Obie rejestracje odtworzono z oryginalnym rekordem MAPO aż do przekazania opisu ciała do Havoka.
- Przyczyna wykrytej domieszki. Poprzednie wejście sumowało 2738 trójkątów bryły stojącej i 578 trójkątów odłamków. Każda z trzech przerw na osi HUMAN miała przecięcie z tak włączonymi odłamkami. Najdłuższa miała 2,77 m i 56 przecinających trójkątów. W BIG odłamki przecinały dwie z czterech takich przerw.
- Zmiana jest już w `upstream_nav_2026_12_10/audit_source_nav_recast_full_sk.py` przez `source/components/maps/pylib/valley_bridge_nav_input.py`. Wejście stojącego mostu bierze właściwą bryłę z oryginalnego MAD, a odłamki wypadają z tej fazy. Wrak jest zachowany oddzielnie. Audyt potwierdził niezmienione dane wszystkich 24 dzieci i 202 644 ich trójkątów. Tę zmianę testowano na wejściu. Po zmianie nie wykonano wypieku.
- Rozgraniczenie trasy. W obecnym HKT dolne przejście ma dla HUMAN i dla BIG osobny ciąg pięciu połączonych ścian, wolny od stojącej bryły i nieruchomego wraku przy wymiarach użytych we wcześniejszym wypieku. Nie przypisuj temu przejściu blokady należącej do mostu. Górna droga w obecnym nieprzebudowanym HKT nie ma pełnego połączenia. W źródłowym przekroju stojący pomost jest ciągły. Kandydat zawiera 96 ścian HUMAN i 3 BIG o potwierdzonej utracie podpory po zastąpieniu mostu stałym wrakiem. To częściowy odczyt, a nie kompletna lista finalnych indeksów C.
- Dwie pozostałe przerwy osi BIG o długości 0,657 m i 3,397 m okazały się **miejscowymi przesunięciami trasy na bok**. Odczyt HKT znalazł działające połączenia ścian w sekcji 136, odpowiednio 221→222 i 241→242. Natywne ściany pokrywają sąsiedni pas mimo opuszczenia ścisłej osi. Dwie oryginalne latarnie MAPB 454 i 443 wchodzą tylko do powiększonej obwiedni komórki rasteryzacji. Dokładna przyczyna przesunięcia w Recast pozostaje niezmierzona. Nie trzeba uzupełniać ścian przy tych dwóch lokalnych objazdach ani usuwać latarni. Pełna przeprawa BIG przez właściwe przerwy odłamków pozostaje do sprawdzenia po kwalifikowanym wypieku.

## Kod i odczyty do uruchomienia bez budowania

Wyniki są w `source/components/maps/evidence/active_nav_source_2026_12_11/`.

| Odczyt | Plik |
|---|---|
| Oryginalne zasoby, fazy i grupy z MAPO | `NVMD_EDF41_MODEL_PHASES_VERIFIED.json` |
| Natywna rejestracja stojącej bryły i wraku | `NVMD_EDF41_MODEL_AND_WRECK_POSE_REPLAY.json` |
| Geometria Valley, obserwacja użytkownika i zestawienie dróg | `NVMD_VALLEY_ORIGINAL_BRIDGE_GAMEPLAY_RECONCILIATION.json` |
| Przerwy, przecięcia z odłamkami i kontrola prześwitu | `NVMD_VALLEY_ORIGINAL_BRIDGE_CLEARANCE_READBACK.json` |
| Dwie lokalne drogi obok osi BIG i odczyt kolizji sąsiadów | `NVMD_VALLEY_BIG_GAP_TOPOLOGY.json` |
| Dwie role w C, klasy kosztu i natywny replay | `NVMD_NATIVE_MIXED_AND_COST_ALL.json` |
| Zachowanie maski B i pary rzeczywistych ścian | `NVMD_NATIVE_LIFECYCLE_EDGE_READBACK.json` |
| Pokrycie geometrii i wyjątki field0/field1 | `NVMD_POLYGON_SOURCE_GAPS.json` |

Odczyt geometrii i grafu BIG z uruchamianego kodu projektu:

```powershell
$p = '<PROJECT>'
$env:PYTHONPATH = "$p\deps"
& 'C:\Program Files\Python312\python.exe' -B "$p\source\components\maps\tools\audit_valley_big_gap_geometry.py" --project $p --edf41 '<EDF41>' --bundle "$p\EDF41_Standalone_MissionBundle_2026-12-11_SK_BC3_LOD_Test_v2" --suite-tools '<AUTHORING_SUITE>\opt_base\Project\Automation\knowledge_integration' --output BIG_GAP_RECHECK.json
```

`source/components/maps/tools/audit_valley_bridge_nav_support.py` da się uruchomić z tymi samymi ścieżkami plus `--pose-replay` do odczytu rejestracji i opcjami `--route-check --clearance-check`. Zawsze podawaj nową nazwę pliku odczytu. `replay_edf41_model_collision_pose.py` i `replay_nvmd_mixed_owner_faces.py` wymagają lokalnego Unicorn. Te audyty niczego nie eksportują do HKT/NVMD.

Surowe odczyty Ghidry zapisano w `source/components/maps/evidence/active_nav_source_2026_12_11/native_readback_logs_2026_12_12`. Najważniejsze to `edf41_source_physics_part_selection.txt`, `edf41_rubble_queue.txt`, `edf41_fixed_crash_rubble_registration.txt` i `edf6_mixed_face_filter.txt`.

## Sonda do ręcznego uruchomienia

Sonda i instrukcja są w `source/components/maps/tools/VALLEY_NAV_BC_WINDBG.txt` i `VALLEY_NAV_BC_PROBE.md`. Na przypiętym `EDF.dll` dwa sprzętowe punkty przechwycenia przy `F39A0` i `F39D9` logują zdarzenie MAPB 311, adres świata, wielkości tablic, `A[311]` i maskę B przed/po. Wersja neutralna może zwrócić `ffff` i nie dojść do zapisu. Zwalidowano instrukcje i adresy na pliku. Sonda oczekuje pierwszego użycia w sesji offline, uruchomionej przez użytkownika. Przyda się do potwierdzenia faktycznego zdarzenia zniszczenia w obu światach po złożeniu aktywnego kandydata. Nie mierzy przyczyny wyboru drogi przez NPC.

## Co podjąć dalej

1. Podepnij nowy jawny model C z dwoma właścicielami i klasą kosztu do istniejącego zapisu wielokafelkowego. Aktualne `serialize()` w `upstream_nav_2026_12_10/audit_source_nav_recast_full_sk.py` kieruje się do neutralnego `build_multitile_bundle` z `collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend`. W tym checkoutcie `fresh_navmesh_multitile.py` zapisuje każdej ścianie indeks 1. R259 ma gotową strukturę opcjonalnych indeksów na `TileSpec`, a obecny `active_nvmd_face_bindings.py` przenosi również mieszane C i wszystkie trzy klasy kosztu. Użyj tych istniejących części i zachowaj sprawdzony wariant neutralny jako oddzielny tryb. Podłącz źródłowy B wraz z prawidłowym A→B i sprawdź tożsamość końcowej kolejności ścian per kafel.
2. Domknij producenta danych i klasyfikację przed wywołaniem zapisu. Brakuje pełnych reguł wyboru brył/wysokości dla wielobryłowych przypadków oraz przypisania aktywnych właścicieli, klas kosztu i ról do wszystkich finalnych wielokątów. W szczególności nie używaj domyślnego 1 dla wszystkich ścian, najbliższego obiektu ani stockowych rekordów jako źródeł portu. Wznowienie źródłowej ścieżki `.mosb` może użyć udokumentowanego `EDF41.exe+127E60/129AC0`, w tym `MAPO slot+0x04` i ścieżki wyprowadzającej nazwę z modelu `slot+0x20`, oraz potwierdzonych danych pozycji części.
3. Dla Valley zweryfikuj pełną górną przeprawę po przygotowaniu prawidłowej siatki stanu stojącego. Po zdarzeniu zniszczenia powiąż tylko rzeczywiście utracone podpory mostu z jego właścicielem `C.field0`. Sprawdź, że dolna trasa pozostaje połączona w HUMAN i BIG przed i po zdarzeniu. Zeskok NPC i upadek z przerwy są wynikami do porównania w grze, bez wymuszania dodatkowych portali na podstawie pojedynczej obserwacji.
4. Gdy komplet wejść jest gotowy, zbuduj i zweryfikuj nowy odizolowany kandydat. Porównaj parę HKT/NVMD ze źródłami na wszystkich mapach, wyniki sterowania AI w grze oraz aktywację w obu profilach. Zachowaj istniejący kandydat i dotychczasowe poprawki terenu. Użytkownik sam uruchamia testy w grze. Wyniki strukturalne, emulator i odtworzenie warstw nie stanowią jeszcze kwalifikacji grywalności.
