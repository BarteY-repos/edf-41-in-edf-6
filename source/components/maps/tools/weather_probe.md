# Reguła konwersji odbić map EDF 4.1 do EDF 6

Moduł weather_probe.py jest częścią [standardu renderowania map](map_render41.md). Przelicza wyłącznie zawartość sondy. Osobny etap lighting w map_render41.py ustawia kolor specular światła głównego.

1. Wybierz preset z Map i PreloadMap. Z MAE odczytaj _envMap. Weryfikuj RMPA i dokładnie jeden punkt przechwytywania. Archiwum źródłowe pochodzi z EDF 4.1 Chunk01.cpk. Obsługiwany jest jeden sześcian DXT1 1024 bez dodatkowych poziomów. Inne układy wymagają osobnego profilu.
2. Zachowaj wszystkie materiały MDB i ich oryginalne maski. Nie dopisuj globalnie metallic ani roughness. Nie zmieniaj sky, świateł, tonemappingu, słońca ani RMPA. Metoxys i ktaro opisują wybór poziomu mip przez shader. Nie nakładaj tego przeliczenia drugi raz przy generowaniu tekstury.
3. Zmniejsz poziom bazowy do 512. Zachowaj zakres zakodowanych wartości RGB 0–1. To założenie o kolorze, bez rekonstrukcji HDR. Twórz każdy niższy poziom HD niezależnie z podstawy HD. Filtr próbkuje kierunki na sferze ponad granicami ścian. Zapisz BC6H_UF16, osiem poziomów w jednym DDS w oryginalnym wpisie TEXTURE z kompresją CMPL. Profil LOD jest wyłącznie badawczy.
4. Wagi w weather_probe_profile.json pochodzą z dopasowania nieujemnego do dwóch pierwszych sond NW_DANTI01 i IG_2000MCITY dla evening. Kalibracja używa dekodera RGB8, więc nie mierzy energii powyżej 1. Jest przybliżeniem na podstawie natywnych map. Zanim rozszerzymy użycie na inne presety, trzeba zweryfikować jakość w grze i profil ich źródeł.

## Powtórzenie pilota w PowerShell z katalogu projektu

Wymagane są Python, NumPy, texture2ddecoder 1.0.6, ispc_texcomp 1.0.1 oraz SciPy do kalibracji. Katalog wynikowy musi być wolny od wcześniej utworzonego pliku RAB.

~~~powershell
$env:PYTHONPATH="m515_test_2026_12_15/pass3/libs"
$tools="source/components/maps/tools"
$game="H:/Games/EARTH DEFENSE FORCE 6"
python "$tools/test_weather_probe.py"
python "$tools/weather_probe.py" calibrate "$game" ./profil-kontrolny.json
python "$tools/weather_probe.py" build "$game/Mods/MissionBundles/EDF41_Standalone/override/MAP/NW_HILLYCITY_LIGHT_EVENING.MAE" evening ./pilot
~~~


## Korekta po awarii EDF.dll+1636CB

W zrzucie EDF6.exe.21052.dmp RSI wynosi zero. Instrukcja czyta [RSI+8] po nieudanym pozyskaniu zasobu środowiska. Warianty pass3 i pass4 przenosiły nazwę podaną w MAE do HD-TEXTURE i zapisywały surowe DDS. Nie używać tych wariantów. Nie ustalono, która z tych różnic decydowała o błędzie.

W pass5 pojedynczy wpis TEXTURE zachowuje nazwę, flagę i kompresję CMPL. Po podstawieniu pierwotnego strumienia archiwum odtwarza oryginał EDF 4.1 bajt w bajt. Zawartość BC6H po dekompresji jest taka sama jak w pass4 HD. Pięć testów przeszło. 
