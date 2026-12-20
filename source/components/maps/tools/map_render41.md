# EDF 4.1 Standalone · standard renderowania map

16.12.2026 · edf41-pass10-v1 · kampania, DLC1 i DLC2

Wzorzec wizualny to zatwierdzona M515 z pass10. W logu widać udane utworzenie drugiego PS, rozpoznanie sk_tree10m01a z sk_leaf01_multi, akceptację MP49/M515 i wybór r=1 aż do bind=100. Zdjęcia pokazują ciemne wnętrza koron i zachowane złote krawędzie. To potwierdzenie dla M515. Pozostałe mapy wymagają jeszcze oceny wizualnej.

## Reguły obowiązujące w nowych kompilacjach

1. Zachowujemy własną pogodę każdego poziomu z EDF 4.1. Zerujemy tylko RGB specular pierwszego światła w _lights[0][1]. Jest to zaakceptowana kompensacja wizualna wpływająca także na jezdnię i inne materiały. Oryginalne wartości trafiają do raportu. Pozostawiamy kierunek, diffuse, dodatkowe światła, ekspozycję, niebo, słońce, halo i bloom.
2. Sonda pochodzi z właściwego presetu źródłowego. Zachowujemy nazwę, powiązanie RMPA, TEXTURE i CMPL. Profil pass5 przelicza pojedynczą cubemapę DXT1 1024 na BC6H 512 z ośmioma poziomami. Nie kopiujemy kolorów ani oświetlenia Hilly City na inne mapy.
3. Dla MDB obowiązują reguły pass8 z material_rules.json. Własne shadery mają prefiks E41MAPS_. Zostają oryginalne maski, warstwy i testy alfa. Dla Simple_Clip i Field_Basic z zerowym kolorem specular zerujemy nieaktywny w EDF 4.1 wykładnik zgodnie z kontraktem tych programów. NoEnv pozostaje bez zmian. Nieznany shader zatrzymuje publikację.
4. Wtyczka 0.7.23 rozpoznaje misję Standalone, parę pień–atlas z tree41::UsesAtlas i proceduralny obiekt. Do wyboru matowego PS wymaga zgodności identyfikatora bieżącej ścieżki misji oraz całego programu particle Deferred. Ustawia m=0, r=1 przy zachowaniu VS, odcięcia 0,8, koloru, wiatru i normalnych. To ogranicza GGX i usuwa wkład sondy na tych liściach. Zasięg obejmuje identyczny PS w danej misji. Wtyczka nie sprawdza atlasu osobno przy każdym rysowaniu. Diagnostyka używa LEAF41. Brak zgodności pozostawia oryginalny PS.
5. Reguła nie zastępuje programów terenu FMB, pojazdów ani postaci. Nie zmieniamy sposobu generowania koron, kolizji ani obsługi radia.

## Budowanie i kontrola

Nowy etap źródłowy 147 misji przez source/tools/build_original_147_from_install.py buduje wtyczkę i przygotowuje zweryfikowane programy z obu DX11.cpk. Następnie bundle_tools/build_standalone_missionbundle.py automatycznie wykonuje map_render41.publish po złożeniu modeli i pogody. Starszy etap bez map_render41 wymaga odtworzenia. Wyniki są zapisywane przez zastąpienie plików w nowym katalogu, również przy ponownym użyciu dowiązań twardych. Raport rendering zawiera liczbę map, materiały, aliasy, pierwotne kolory specular i sumę profilu sond. Wymagania dodatkowe obejmują NumPy, texture2ddecoder 1.0.6 i ispc_texcomp 1.0.1. Lokalne biblioteki kodeków dla Pythona 3.13 są w deps/render41.

Próby offline objęły 16 map, 9100 materiałów, 33 korekty Simple_Clip, odczyt 81 źródłowych sond i ponowne przetworzenie 81 MAE oraz pilota. Test Hilly City evening odtworzył bajtowo sondę i zmianę prywatnego MAE. Sprawdzono izolację pliku z dowiązaniem twardym. Przeszło pięć testów sondy oraz test WARP wyboru PS przy zmianie identyfikatora misji. Nie przebudowano całych 147 misji ani nie opublikowano nowej wersji do gry.

Katalog projektu map_rules_pass10 zawiera backup nadpisanych źródeł, zatwierdzone kadry, log pass10, testy i sumy. W grze pozostał pass10 z wtyczką 0.7.22 dla M515. Dokumentacja przywrócenia tego pilota jest w m515_test_2026_12_15/pass10/PASS10.md.
