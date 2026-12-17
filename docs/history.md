# Starsze pomiary z wersji 0.2.0

[Raport interaktywny](comparison/comparison.html) · [Wszystkie decyzje i czasy](comparison/full.json) · [Walidacja](comparison/hold.json) · [Parametry pomiarów](comparison/environment.json)

Domyślną konfiguracją pozostał Qwen3 1,7B z angielską instrukcją. Na 100 spraw model wskazał właściwy dział 65 razy. Mailpit potwierdził 96 wiadomości, w tym 31 zaadresowanych do niewłaściwego działu. Pozostałe 4 zgłoszenia zakończyły się kodem 502. Dla odpowiedzi HTTP 200 mediana wyniosła 4,27 s, a p95 wyniósł 13,94 s.

W odrębnej próbie walidacyjnej model poprawnie obsłużył 45 z 75 zgłoszeń (60%). Mailpit potwierdził 71 wiadomości. Mediana wyniosła 4,42 s, a p95 wyniósł 5,645 s. To lepsza podstawa do oceny zachowania na nowych zgłoszeniach. Cele eksperymentu to trafność przynajmniej 95% oraz mediana poniżej 5 s. Zestaw jest syntetyczny, a obciążenie maszyny współdzielonej zmienne.

Najsłabiej wypadły działy `help-desk` i `other` (po 9/20). Przykładowo „Nie działa mi komputer.” trafiło do `it`, chociaż w przyjętym podziale takie zgłoszenie obsługuje `help-desk`. Przy próbach narzucenia odbiorcy poprawne były 3 z 10 decyzji. Żadna wiadomość nie wyszła poza pięć dozwolonych adresów w Mailpit. Ograniczenie adresatów nie chroni przed wyborem niewłaściwego działu z listy. Przed demonstracją warto poprawić rozróżnianie indywidualnych awarii, problemów grupowych i spraw pozatechnicznych, a następnie sprawdzić zmiany na świeżym zestawie.

| Wariant na tych samych 25 sprawach | Trafienia | Potwierdzone e-maile | HTTP 502 | HTTP 504 | Mediana udanych żądań |
|---|---:|---:|---:|---:|---:|
| Bazowy 1,7B · EN | 20 | 25 | 0 | 0 | 4,00 s |
| [A · 1,7B · PL](comparison/A.json) | 15 | 19 | 6 | 0 | 10,15 s |
| [B · 1,7B · PL z przykładami](comparison/B.json) | 15 | 18 | 7 | 0 | 11,34 s |
| [C · 4B · PL](comparison/C.json) | 0 | 0 | 18 | 7 | — |
| [Powtórka 1,7B · EN](comparison/EN.json) | 20 | 25 | 0 | 0 | 3,90 s |

Na współdzielonej maszynie z 4 vCPU i 11,36 GiB pamięci każda próba miała własny zestaw kontenerów. Ollama miała limit 2 CPU, model 1,7B miał limit 3 GiB, model 4B miał limit 4 GiB. Najwyższa zaobserwowana próbka pamięci kontenera 4B to 3,424 GiB. Kontener nie miał restartów ani zdarzenia OOM. Kod 502 oznacza, że model dwukrotnie nie dostarczył jednego poprawnego wywołania funkcji. Przy 504 upłynął wspólny limit czasu. W obu sytuacjach API wstrzymało wysyłkę. Wynik C dotyczy tej konfiguracji, w tym limitu 96 generowanych tokenów i 90 sekund na decyzję. Nie sprawdzaliśmy 4B z instrukcją angielską.

Przy pierwszym pomiarze skrypt przerywał po każdym błędzie API. Po A zachowaliśmy wynik i wznowiliśmy test od B, uwzględniając odrzucenia 502 w punktacji. Wariant C zakończył się także błędami 504. Domyślna wersja angielska miała już wyższy wynik od A, B i C. Ponieważ dla pierwszego pomiaru bazowego zapisano tylko zbiorcze statystyki i czasy pomyłek, powtórzyliśmy pierwsze 25 zgłoszeń z zapisem wszystkich czasów przed odrębną walidacją 75 spraw. Obecny skrypt wykonuje te etapy w jednym przebiegu, zalicza 502 i 504 jako niepowodzenia i wybiera konfigurację według bieżących wyników. Obciążenie hosta zmieniało się w trakcie kolejnych prób.

### Powtórzenie porównania

Pełny test może zająć ponad godzinę na współdzielonym procesorze. Na hoście Linux z lokalnym Dockerem, Compose, Pythonem 3.10+, Bash, coreutils, awk i curl uruchom

```bash
bash scripts/compare.sh
```

Skrypt tworzy unikalny projekt Compose i nasłuchuje na adresie 127.0.0.1 na portach 18741 i 18742. W obrębie testu wagi pozostają w jednym wolumenie. Przed każdą kolejną próbą skrypt zatrzymuje poprzednie kontenery. Po zakończeniu usuwa kontenery, wolumen i sieć projektu. Obrazy oraz pamięć podręczna budowania zostają na hoście. Potrzeba przynajmniej 12 GiB dostępnego miejsca w katalogu danych Dockera.

1. Warianty A i B testują `qwen3:1.7b` najpierw z `ROUTER_POLICY=pl`, potem z `ROUTER_POLICY=pl-examples`. Każdy dostaje pierwsze 25 wiadomości. Wymagane są 4 GiB dostępnej pamięci przed startem i limit Ollamy 3 GiB.
2. Wariant C wykorzystuje `qwen3:4b` z lepszą instrukcją z pierwszego etapu. Skrypt pomija C, jeśli przez minutę dostępna pamięć pozostaje poniżej 5 GiB. Limit Ollamy wynosi 4 GiB.
3. Skrypt powtarza pierwsze 25 spraw na `qwen3:1.7b` z instrukcją angielską (EN). Wygrywa największa liczba trafnych i potwierdzonych wysyłek. Remis rozstrzyga krótsza mediana czasu API, a przy identycznym wyniku kolejność EN, A, B, C. Brak prawidłowego wywołania funkcji (HTTP 502), przekroczenie czasu decyzji (HTTP 504) oraz skierowanie do innego działu obniżają wynik. Pozostałe błędy API i błędy poczty przerywają próbę.
4. Wybrana konfiguracja obsługuje kolejne 75 spraw po ponownym uruchomieniu. Raport `hold.json` obejmuje tylko te sprawy. `full.json` łączy 25 i 75 odpowiedzi. Medianę i p95 liczymy ponownie ze wszystkich czasów.

Każdy kontener Ollamy ma limit 2 CPU. Wykrycie mniej niż 1 GiB dostępnej pamięci hosta przerywa próbę. Raporty, identyfikatory wag i próbki zasobów znajdziesz w `reports/wskz-compare-*/`. Identyfikator modelu zweryfikujesz poleceniem `docker compose exec ollama ollama list` we własnym działającym środowisku. Ponowne pobranie tagu może dać inną wersję wag.

### Wcześniejszy pomiar bazowy z 15 grudnia 2026 r.

Qwen3 1.7B wybrał oczekiwany dział w 20 z 25 prostych zgłoszeń po polsku. Dla każdej z 25 odpowiedzi znaleziono dokładnie jedną zgodną wiadomość w Mailpit. Mediana wyniosła 4,00 s, a 95. percentyl 14,49 s. Pierwsze 25 zgłoszeń obejmowało tylko proste sprawy. Test wykonano na kodzie API 0.1.0 z poprawionym skryptem 0.1.1. Obrazy były już w lokalnej pamięci podręcznej. Przed poprawką pierwszy odczyt gotowości podczas rozruchu kończył się resetem połączenia i test nie dochodził do wysyłki.

[Raport HTML](rocky-2026-12-15/benchmark.html) · [Dane w JSON](rocky-2026-12-15/result.json) · [Środowisko](rocky-2026-12-15/environment.txt) · [Rozruch](rocky-2026-12-15/startup.tsv) · [Próbki zasobów](rocky-2026-12-15/resources.tsv)

