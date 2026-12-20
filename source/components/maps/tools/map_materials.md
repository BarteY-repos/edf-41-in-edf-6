# M515 – kompensacja materiałów EDF 4.1 na rendererze EDF 6

## Zasięg

Aktualny standard wszystkich nowych paczek opisuje [renderowanie EDF 4.1](map_render41.md). Poniżej historyczny zakres próby pass8. W grze wyłącznie M515 wskazuje NW_HILLYCITY_M0515. W tej kopii 1618 z 1651 wpisów w 647 modelach MDB korzysta z 20 prywatnych shaderów. Pozostawiono 31 materiałów LOD bez odbić i dwa wpisy bez shaderów. Nie zmieniono tekstur, presetów oświetlenia, kodu DLL ani mapy używanej przez M122. Kopia MAE ma własną nazwę osadzonego RMPA i zgodne z nią odwołanie. Parametry i punkty są identyczne.

## Zasady

- Base RGB usuwa dodane w EDF 6 rozjaśnianie koloru bazowego w zależności od odbicia. Zachowuje mieszanie warstw, brud, maski i test przezroczystości. Dotyczy też odbijających modeli LOD. Dla okien wspólne obliczenie odbicia obejmuje ramę i wnętrze, tak jak w programie EDF 4.1.
- Peak ogranicza skrajne refleksy. W szczególnym przypadku patrzenia prostopadle do powierzchni i światła padającego prostopadle współczynnik GGX dla niemetalu wynosi w przybliżeniu 0,04 / (4 × r⁴). Oryginalny Phong osiąga 1. Stąd minimalna chropowatość około 0,316 zamiast 0,1. To przybliżenie dla innych kątów i materiałów o niezerowej metaliczności. Nie odtwarza całej krzywej Phonga.
- Field zachowuje mieszanie zabrudzeń. Dla Simple_Clip i Field_Basic z zerowym kolorem refleksu oraz zerowym odbiciem w EDF 4.1 wykładnik 0 wymusza chropowatość 1. W M515 dotyczy to jednego materiału liści. Proceduralne korony obsługuje osobny program.
- Base mip i untinted cube przywracają próbkę z bazowego poziomu mapy odbić bez zabarwienia kolorem obiektu w ścieżkach szkła, przezroczystych budynków i wody. Woda nie dostaje dodatkowego składnika otoczenia EDF 6. Zachowano pozostałe obliczenia EDF 6, w tym przezroczystość i mgłę.
- NoEnv pozostaje bez zmian. Nieznana nazwa shadera powoduje błąd konwersji. Reguły dotyczą materiałów MDB. Osobne programy terenu FMB, efektów i pojazdów pozostają poza tym etapem.

## Weryfikacja

Reguły powstały z porównania lokalnych DX11.cpk i kodu oświetlenia EDF41.exe oraz EDF.dll. Build_material_rules.py korzysta z obliczania sum DXBC projektu EDF All Forces. Dla 32 rodzin SND_MAP i TEST_WAVE sprawdzono 44 programy pikseli przez CreatePixelShader urządzenia Direct3D 11 WARP. Kontrolowane są sumy SHA-256 obu wersji SGO i wyniku. Na 16 mapach, 9100 wpisach, porównano modele przed zmianą i po niej, dopuszczając wyłącznie nazwę shadera i wskazane wyżej przypadki specular_pow. Weryfikacja nie potwierdza jeszcze załadowania aliasów przez grę ani wyglądu obrazu.

## Wykorzystanie w projekcie

Z katalogu projektu. Konwerter zapisuje wyniki w katalogu roboczym i nie publikuje sam innych map. Przestrzeń nazw to siedem wielkich liter lub cyfr i podkreślenie. Dołącz wygenerowane SHADER/DX11 razem z MAP. Skrypt testu pomija prywatną mapę pilota.

~~~powershell
$game="H:/Games/EARTH DEFENSE FORCE 6"
$maps="$game/Mods/MissionBundles/EDF41_Standalone/override/MAP"
$tools="source/components/maps/tools"
python "$tools/test_map_materials.py" "$game" "$maps"
python "$tools/map_materials.py" "$game" "$maps/NW_HILLYCITY_LIGHT.RAB" "./stage/override" NW_HILLYCITY_M0515 E41M515_
~~~

