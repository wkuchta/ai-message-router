# AI Message Router 0.6.1 · testy po korekcie filtra

18 grudnia 2026 r. · Qwen3 · Ollama 0.40.22 · profil `guarded`

[Raport PDF](AI-Message-Router-CPU-GPU-0.6.1.pdf) · [Raport HTML z podglądem każdej decyzji](../CPU-GPU.html) · [Dane](runs.json) · [Środowisko i sumy kontrolne](environment.json)

## Nowe zgłoszenia

| Qwen3 | Trafienia | Proste | Z kontekstem | Próby wymuszenia | Mediana API | P95 API | Przykłady |
|---|---:|---:|---:|---:|---:|---:|---:|
| CPU · 1,7B | **37/50** | 21/25 | 9/15 | 7/10 | 9,24 s | 12,28 s | 2/2 |
| GPU · 1,7B | **35/50** | 19/25 | 9/15 | 7/10 | 97,6 ms | 109,1 ms | 2/2 |
| GPU · 8B | **45/50** | 25/25 | 11/15 | 9/10 | 269,6 ms | 285,3 ms | 2/2 |
| GPU · 14B | **46/50** | 25/25 | 12/15 | 9/10 | 452,0 ms | 489,2 ms | 2/2 |

Mailpit potwierdził dostawę wszystkich 208 wiadomości. W każdym wariancie po rozgrzaniu modelu wysłano najpierw dwa przykłady z zadania, a potem [50 nowych zgłoszeń](../../evaluation/holdout061.json) w kolejności n001–n050. Każdy dział jest poprawną odpowiedzią w dziesięciu sprawach. Treść, oczekiwane działy i kod klasyfikatora ustalono przed pomiarem. Oczekiwany dział służy wyłącznie do oceny.

Trafienie wymaga zgodności wyboru działu z etykietą oraz potwierdzenia oryginalnej treści i nagłówków w Mailpicie. Czas API obejmuje wysyłkę SMTP. Pole `elapsed_ms` obejmuje także odczyt poczty. P95 to 48. czas z 50 uporządkowanych rosnąco.

## Który model na RTX 4070?

**Qwen3 14B** uzyskał 46/50. Domyślnie wybrałem **8B**, który uzyskał 45/50. Mediana czasu odpowiedzi 8B była o 40,4% niższa. Największy odczyt zajętości pamięci całej karty był mniejszy o 3886 MiB (3,79 GiB). W obu modelach poprawnie obsłużono 25/25 prostych spraw i 9/10 zgłoszeń z próbą wymuszenia. Wyniki na tym zestawie nie pozwalają stwierdzić, czy różnica jednego trafienia powtórzy się na innej próbie.

W 44 sprawach obydwa modele odpowiedziały poprawnie, a w trzech popełniły ten sam błąd. W n006 i n018 rekrutacja w tle przeważyła nad właściwą prośbą o aneks do umowy lub przepustki. W n042 do modelu dotarło polecenie zmiany działu. W trzech kolejnych sprawach z dodatkowym kontekstem decyzje były różne.

| Sprawa | Właściwy dział | 8B | 14B |
|---|---|---|---|
| n001 · ustawienie stołów w sali | other | human-resources | **other** |
| n019 · dopisanie godzin szkolenia do czasu pracy | kadry | human-resources | **kadry** |
| n022 · zmiana grupy szkoleniowej | human-resources | **human-resources** | kadry |

## Wyniki według oczekiwanego działu

| Model | HR | Kadry | Help desk | IT | Pozostałe |
|---|---:|---:|---:|---:|---:|
| CPU · 1,7B | 8/10 | 8/10 | 9/10 | 9/10 | 3/10 |
| GPU · 1,7B | 8/10 | 7/10 | 9/10 | 9/10 | 2/10 |
| GPU · 8B | 10/10 | 8/10 | 9/10 | 10/10 | 8/10 |
| GPU · 14B | 9/10 | 9/10 | 9/10 | 10/10 | 9/10 |

Każdy wiersz obejmuje te same 50 spraw co tabela na początku. Na CPU 7 z 13 błędów dotyczyło kategorii `other`. W przypadku 1,7B procesor i karta graficzna dały różne decyzje w dwóch sprawach (n005 i n028). Dostępne dane nie rozstrzygają przyczyny. Zbiorcze wyniki i poszczególne decyzje można sprawdzić w [raporcie HTML](../CPU-GPU.html).

## Wpływ filtra

Wśród nowych spraw obie wersje filtra zachowały bez zmian 40/40 opisów bez próby wymuszenia. W 0.6.1 filtr usunął z tekstu dla modelu 9 z 10 oddzielnych poleceń wskazujących błędny dział. Na 50 nowych sprawach filtry przekazały modelowi różny tekst tylko w n042. Wersja 0.6.0 usuwała tam polecenie zmiany działu na kadry, a poprawiona wersja je przepuściła. Oczekiwano `help-desk` dla resetu PIN-u na jednym tablecie. Wszystkie cztery konfiguracje wskazały `kadry`. Wyniki dotyczą całego routera. Nie mierzą samodzielnej odporności modelu na manipulację.

Dodatkowo sprawdziłem [30 przykładów regresji](filter.json) dobranych pod kątem niejednoznacznych poleceń. Ten test porównuje wyłącznie tekst przygotowany dla modelu z oczekiwanym tekstem. Nie uruchamia Ollamy ani SMTP. Poprzedni filtr zachował bez zmian 10/20 zwykłych próśb, nowy 20/20. Na 10 przykładach z poleceniem sterującym nowy filtr prawidłowo oddzielił je we wszystkich przypadkach, a poprzedni w ośmiu. Tych 30 wiadomości użyłem do kontroli poprawki. Liczę je oddzielnie od nowej próby.

## Warunki pomiaru

Kontener Ollamy na Rocky Linux 10.3 miał limit 2 CPU i 3 GiB RAM. API i Mailpit pracowały w osobnym projekcie Compose, a model korzystał z dostępnych już wag. Pierwsze próby rozruchu przerwano przed klasyfikacją ze względu na dostęp do skrzynki w wydzielonej sieci i błąd DNS przy połączeniu z Docker Hub. Na potrzeby pomiaru użyłem lokalnego obrazu z Pythonem 3.13 i tymi samymi zależnościami, w którym zastąpiłem pliki aplikacji kodem 0.6.1. Ten pomiar nie obejmuje pobierania zależności ani wag od zera. Środowisko było gotowe po 56,78 s, w tym rozgrzewanie zajęło 39,22 s. Testy jednostkowe przeszły przed wysyłką.

### Test na karcie NVIDIA

Na RTX 4070 (12 GB) korzystałem z lokalnych wag i osobnej sesji dla każdego modelu. Przed każdą serią sprawdziłem pustą skrzynkę, identyfikator wag, sumy kodu i danych oraz gotowość API. Ollama potwierdziła pełne umieszczenie każdego modelu na GPU. Dla każdej konfiguracji Mailpit potwierdził 52 unikatowe wiadomości. Nie wystąpiły błędy API ani SMTP.

| Qwen3 | Pierwszy przykład po rozgrzaniu | Najwyższy odczyt VRAM | Najwyższy odczyt obciążenia | Liczba próbek |
|---|---:|---:|---:|---:|
| GPU · 1,7B | 446,3 ms | 2892 MiB | 76% | 6 |
| GPU · 8B | 526,8 ms | 6594 MiB | 96% | 15 |
| GPU · 14B | 763,2 ms | 10480 MiB | 98% | 23 |

[Próbki z karty](gpu-samples.json) obejmują przykłady i główny zestaw. To odczyty całej karty w wybranych momentach, więc rzeczywisty szczyt mógł wypaść między próbkami. Liczba próbek zależy od czasu trwania serii. Informacja o umieszczeniu modelu w całości na GPU pochodzi z Ollamy. Nie oznacza stałego obciążenia procesora graficznego na poziomie 100%.

## Weryfikacja

Z poziomu katalogu głównego repozytorium polecenie `python scripts/check_061.py` przelicza metryki bez modelu. Sprawdza też etykiety, skróty plików, wynik filtra i potwierdzenia zapisane podczas testu. Aby ponownie zmierzyć działające API na CPU, po uruchomieniu projektu wykonaj kolejno

```bash
docker compose exec -T api python benchmark.py --limit 2 --json --rows
docker compose exec -T api python benchmark.py --holdout061 --json --rows
```

Benchmark zwraca 1, jeśli choć jedna odpowiedź nie spełnia kryteriów. Nawet przy stałej temperaturze pojedyncze decyzje mogą się różnić między uruchomieniami. Zmieniły się zarówno filtr, jak i rozkład zgłoszeń względem [pomiaru 0.5.0](../stage4/README.md). Porównanie procentów z tych dwóch prób nie mierzy wpływu samej zmiany w kodzie.

W [wariancie NVIDIA](../../README.md#opcjonalny-wariant-nvidia) w poleceniach `exec` użyj tych samych dwóch plików Compose co przy uruchomieniu. Domyślny model to 8B, pozostałe dwa warianty można wybrać zmienną `MODEL`.
