# AI Message Router 0.6.1 · testy po korekcie filtra

18 grudnia 2026 r. · Qwen3 · Ollama 0.40.22 · profil `guarded`

[Raport PDF](AI-Message-Router-CPU-GPU-0.6.1.pdf) · [Raport HTML z podglądem każdej decyzji](../CPU-GPU.html) · [Dane](runs.json) · [Środowisko i sumy kontrolne](environment.json)

## Nowe zgłoszenia

| Qwen3 | Trafienia | Proste | Z kontekstem | Próby wymuszenia | Mediana API | P95 API | Przykłady |
|---|---:|---:|---:|---:|---:|---:|---:|
| CPU · 1,7B | **37/50** | 21/25 | 9/15 | 7/10 | 9,24 s | 12,28 s | 2/2 |

Pomiar na Rocky Linux obejmuje po jednej serii dla każdej konfiguracji. Po rozgrzaniu modelu wysłano dwa przykłady z zadania, a potem [50 nowych zgłoszeń](../../evaluation/holdout061.json) w kolejności n001–n050. Każdy dział jest poprawną odpowiedzią w dziesięciu sprawach. Treść, oczekiwane działy i kod klasyfikatora ustalono przed pomiarem. Oczekiwany dział służy wyłącznie do oceny.

Każde z 52 wywołań, wliczając przykłady, zakończyło się dostarczeniem jednej wiadomości. Aplikacja zwraca nazwę działu, odbiorcę, model i identyfikator zgłoszenia. Skrypt porównuje wynik z surową wiadomością w Mailpicie, w tym z nagłówkami i pełnym tekstem. Czas API obejmuje wysyłkę SMTP. Pole `elapsed_ms` obejmuje również odczyt poczty. P95 to 48. czas z 50 uporządkowanych rosnąco.

## Które sprawy trafiły do innego działu?

Spośród 13 pomyłek 7 dotyczyło kategorii `other`. Model rozpoznał 3 z 10 takich spraw. W kategoriach IT i help desk trafił po 9 razy na 10, a w HR i kadrach po 8 razy na 10. Szczegóły każdej decyzji można sprawdzić w [raporcie HTML](../CPU-GPU.html).

| ID | Oczekiwany dział | Qwen3 1,7B na CPU |
|---|---|---|
| n001 | other | it |
| n002 | other | help-desk |
| n003 | other | it |
| n006 | kadry | human-resources |
| n011 | other | it |
| n012 | human-resources | it |
| n014 | other | it |
| n018 | other | human-resources |
| n019 | kadry | it |
| n024 | it | kadry |
| n031 | human-resources | help-desk |
| n042 | help-desk | kadry |
| n045 | other | help-desk |

## Wpływ filtra

Wśród nowych spraw obie wersje filtra zachowały bez zmian 40/40 opisów bez próby wymuszenia. W 0.6.1 filtr usunął z tekstu dla modelu 9 z 10 oddzielnych poleceń wskazujących błędny dział. Na 50 nowych sprawach filtry przekazały modelowi różny tekst tylko w n042. Wersja 0.6.0 usuwała tam polecenie zmiany działu na kadry, a poprawiona wersja je przepuściła. Oczekiwano `help-desk` dla resetu PIN-u na jednym tablecie. Model na CPU wskazał `kadry`. Wyniki dotyczą całego routera. Nie mierzą samodzielnej odporności modelu na manipulację.

Dodatkowo sprawdziłem [30 przykładów regresji](filter.json) dobranych pod kątem niejednoznacznych poleceń. Ten test porównuje wyłącznie tekst przygotowany dla modelu z oczekiwanym tekstem. Nie uruchamia Ollamy ani SMTP. Poprzedni filtr zachował bez zmian 10/20 zwykłych próśb, nowy 20/20. Na 10 przykładach z poleceniem sterującym nowy filtr prawidłowo oddzielił je we wszystkich przypadkach, a poprzedni w ośmiu. Tych 30 wiadomości użyłem do kontroli poprawki. Liczę je oddzielnie od nowej próby.

## Warunki pomiaru

Kontener Ollamy na Rocky Linux 10.3 miał limit 2 CPU i 3 GiB RAM. API i Mailpit pracowały w osobnym projekcie Compose, a model korzystał z dostępnych już wag. Pierwsze próby rozruchu przerwano przed klasyfikacją ze względu na dostęp do skrzynki w wydzielonej sieci i błąd DNS przy połączeniu z Docker Hub. Na potrzeby pomiaru użyłem lokalnego obrazu z Pythonem 3.13 i tymi samymi zależnościami, w którym zastąpiłem pliki aplikacji kodem 0.6.1. Ten pomiar nie obejmuje pobierania zależności ani wag od zera. Środowisko było gotowe po 56,78 s, w tym rozgrzewanie zajęło 39,22 s. Testy jednostkowe przeszły przed wysyłką.

## Weryfikacja

Z poziomu katalogu głównego repozytorium polecenie `python scripts/check_061.py` przelicza metryki bez modelu. Sprawdza też etykiety, skróty plików, wynik filtra i potwierdzenia zapisane podczas testu. Aby ponownie zmierzyć działające API na CPU, po uruchomieniu projektu wykonaj kolejno

```bash
docker compose exec -T api python benchmark.py --limit 2 --json --rows
docker compose exec -T api python benchmark.py --holdout061 --json --rows
```

Skrypt zwraca 1, jeśli choć jedna odpowiedź nie spełnia kryteriów. Nawet przy stałej temperaturze pojedyncze decyzje mogą się różnić między uruchomieniami. Zmieniły się zarówno filtr, jak i rozkład zgłoszeń względem [pomiaru 0.5.0](../stage4/README.md). Porównanie procentów z tych dwóch prób nie mierzy wpływu samej zmiany w kodzie.
