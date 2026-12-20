# R340 — builder czytający instalacje gier (etap źródłowy)

Standard 147 misji od 16.12.2026 obejmuje [renderowanie map EDF 4.1 według pass10](components/maps/tools/map_render41.md). Reguły obowiązują dla kampanii oraz DLC1 i DLC2.

Bieżący etap 147 misji i jego dowody: `../SOURCE_BUILD_PL.md`, `../LOCAL_RECONCILIATION.md`, `docs/`.

## Kontrakt docelowy

- Wejście użytkownika: katalog instalacji **EDF4.1** i katalog instalacji **EDF6**.
- Dane gry odczytywane z oryginalnych CPK w tych katalogach. Żadnych ZIP-ów
  z już przekonwertowanymi mapami lub misjami; żadnego ręcznego rozpakowywania.
- Dystrybucja: kod, skrypty, profile i raporty bez binarnych danych gry.
- Wynik końcowy (po domknięciu wszystkich bramek): lokalnie zbudowany MissionBundle.

## Co działa w tym commicie

`build_original_21_from_installs_r340.py` wykorzystuje **istniejące** parsery CPK,
konwerter BVM→AC i RMPA oraz generatory EDF6 SGO/RAB. Odczytuje 21 misji
z 4 oryginalnych rodzin map z instalacji EDF4.1, 147 natywnych miniatur i
szablony metadanych z instalacji EDF6. Tworzy 42 pliki AC/RMPA oraz 17
plików metadanych. Zabezpiecza zgodność list, liczbę oryginalnych miniatur,
pochodzenie każdej grafiki, kompletność konwersji i prywatny katalog wyjściowy.

Konwerter misji pochodzi z zachowanego **WIP67 (R185)**, nie z wcześniejszego
R328: produkcyjny `build_one()` zawiera kwalifikacje R131/R157/R163/R171 oraz
R178–R183 (tożsamość aktorów, punkty spawnu, trasy i wartości AI speed).
W paczce wykonano **118/118** związanych testów misji plus **4/4** testy
interfejsu R340; to wciąż testy offline, nie test na instalacji gry.

Na Windows z katalogu głównego paczki:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\BUILD_FROM_INSTALLED_GAMES_R340.ps1 `
  -EDF41 'D:\SteamLibrary\steamapps\common\Earth Defense Force 4.1' `
  -EDF6 'D:\SteamLibrary\steamapps\common\EARTH DEFENSE FORCE 6' `
  -PreflightOnly
```

Po pozytywnym preflight usuń `-PreflightOnly`, żeby zbudować prywatny etap
źródłowy. Wymagany Python 3 i Pillow (`python -m pip install Pillow`). Jeśli domyślny launcher
`py` wybiera inną instalację, podaj `-Python` ze ścieżką interpretera.

Konwerter przed zapisaniem AC sprawdza też wszystkie źródłowe argumenty
1011 (R240) oraz 1010/1012 (R241).

## Bramka jeszcze niedomknięta

**To nie jest gotowy MissionBundle i nie wolno instalować tych plików do EDF6.**

Brakuje pełnego automatycznego odtworzenia **38 fizycznych plików map i
pogody**, w tym rygorystycznie zweryfikowanego natywnego MAD dla HillyCity
(R195b), mapowych NAV (aktywny filtr właściciela/B/C) oraz potwierdzenia
runtime. Istniejące R326/R333/R337 to materiał porównawczy do testów
identyczności, **nie** dane wejściowe docelowego buildera. R6 (obiekty), R5
(audio) i DLL również muszą zostać odtworzone w tym samym przebiegu przed
publikacją MissionBundle.

R339, który kopiował już przekonwertowane dane, jest archiwalnym testem i
nie realizuje kontraktu docelowej dystrybucji.
