# Sonda zniszczenia mostu Valley w EDF6

Sonda WinDbg mierzy zdarzenie zniszczenia rekordu MAPB 311 i stan bajtu aktywności przed i po zapisie wykonanym przez EDF6. Dwa sprzętowe punkty przechwycenia odczytują stan bez zmiany instrukcji gry. Każdy świat nawigacji zapisuje osobny adres `world`. W wersji z neutralnym NAV odczyt `A311=ffff` oznacza brak właściciela B dla tego rekordu, więc funkcja nie przechodzi do zapisu maski.

1. Sprawdź SHA256 zainstalowanego `EDF.dll`. Ta sonda dotyczy wersji `0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916`.
2. Uruchom samodzielnie EDF6 i dołącz WinDbg x64 do sesji offline. Otwórz misję na mapie `SK_VALLEY01` z testowanym pakietem.
3. Przerwij wykonanie i wpisz `lm m EDF`. Skopiuj adres początkowy **EDF.dll** z kolumny `start`. Ustaw go poleceniem `r @$t19 = 0xADRES`.
4. Wczytaj polecenia przez `$$><D:\EDF\EDF41_TO_EDF6_STANDALONE\source\components\maps\tools\VALLEY_NAV_BC_WINDBG.txt`. Sprawdź w `bl`, czy są dwa włączone punkty sondy. Wznów misję poleceniem `g`, a potem zniszcz most.
5. Zapisz wiersze `VALLEY_COLLAPSE`, `VALLEY_BEFORE` i `VALLEY_AFTER`. Przy odłączaniu wyczyść dwa punkty sondy według `bl`, wpisując `bc NUMERY`, a następnie użyj `.detach`.

Wynik dla aktywnego kandydata powinien pokazać tę samą parę `world` i `B` z maską 1 przed zmianą i 0 po niej w każdym profilu, którego ściany zależą od mostu. Zera już w pierwszym odczycie wskazują zdarzenie powtórzone albo wcześniejsze zniszczenie. Dostępność górnego przejścia i zachowanie dolnej trasy trzeba wtedy sprawdzić w samej misji. Sonda rejestruje mechanizm przełączenia, a decyzje NPC wymagają obserwacji w grze.

Adresy instrukcji zweryfikowano na lokalnym pliku. Ta wersja skryptu nie była uruchamiana w sesji gry. [Składnia sprzętowych punktów WinDbg](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/ba--break-on-access-).
