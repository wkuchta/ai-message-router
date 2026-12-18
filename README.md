# AI Message Router 0.6.1

Aplikacja przyjmuje adres nadawcy i treść zgłoszenia. Lokalny model Qwen3 wskazuje jeden z pięciu działów w wywołaniu narzędzia `send_email`. FastAPI sprawdza argumenty, a narzędzie wysyła do testowej skrzynki Mailpit oryginalną wiadomość z adresem nadawcy w nagłówku `Reply-To`. Cały przepływ można sprawdzić w panelu lub przez API.

## Uruchomienie

W katalogu z plikiem `docker-compose.yml` wykonaj

```bash
docker compose up -d
```

Wystarczy Docker z Compose v2 lub nowszym. Domyślna konfiguracja korzysta z CPU. Pierwsze uruchomienie wymaga internetu do pobrania obrazów, pakietów i wag. Usługa `model-init` czeka na Ollamę, pobiera Qwen3 1,7B, rozgrzewa model próbnym wywołaniem bez wysyłki i sprawdza SMTP. Stan `Exited (0)` po inicjalizacji jest prawidłowy. API startuje po zakończeniu tej usługi.

| Gdzie wejść | Co można sprawdzić |
|---|---|
| [Panel](http://127.0.0.1:8000/) | Własne zgłoszenie, dział, czas obsługi i podgląd odebranego maila |
| [Swagger UI](http://127.0.0.1:8000/api/v1/docs) | Wywołanie API z przeglądarki. Swagger korzysta z CDN |
| [Mailpit](http://127.0.0.1:8025/) | Pełna skrzynka testowa i źródło wiadomości |
| [Gotowość](http://127.0.0.1:8000/ready) | Status modelu i SMTP |
| [Wyniki testów](http://127.0.0.1:8000/#wyniki) | Wynik wersji 0.6.1 i archiwalne porównanie CPU i GPU z wersji 0.5.0 |

## Pierwsze zgłoszenie

```bash
curl -i http://127.0.0.1:8000/api/v1/messages \
  -H 'Content-Type: application/json' \
  -d '{"email":"jan.nowak@example.com","message":"Chciałbym zgłosić urlop na jutro."}'
```

Oczekiwany wynik to HTTP 200, dział `kadry` i jedna wiadomość w Mailpicie. Wyszukaj w skrzynce zwrócony `request_id`. Sprawdź adres `kadry@example.com`, oryginał tekstu i nagłówek `Reply-To: jan.nowak@example.com`.

W panelu wybierz **Komputer → Wyślij zgłoszenie → Podgląd maila**. Wiadomość „Nie działa mi komputer” powinna trafić do `help-desk@example.com`. Jeśli odczyt skrzynki się nie powiedzie, wybierz „Sprawdź Mailpit ponownie”. Ponowna wysyłka utworzy kolejne zgłoszenie.

## Jak działa agent

1. FastAPI na oficjalnym obrazie Pythona sprawdza żądanie. Pole `email` pozostaje w API. Filtr `guarded` usuwa rozpoznane próby narzucenia odbiorcy z kopii treści dla modelu.
2. Model otrzymuje tekst i schemat narzędzia przez natywne API Ollamy. Agent wymaga jednego poprawnego wywołania `send_email(department)` w odpowiedzi `tool_calls`. Dopuszcza wyłącznie `human-resources`, `help-desk`, `it`, `kadry` i `other`. Aplikacja buduje adres w domenie `example.com`, nagłówki i treść maila.
3. Przy nieprawidłowym wywołaniu agent ponawia analizę najwyżej raz. Po drugim niepowodzeniu zwraca 502 i wstrzymuje wysyłkę. Po poprawnej decyzji narzędzie wysyła oryginał przez SMTP jednokrotnie. Panel pobiera potwierdzenie osobnym żądaniem GET z kluczem dla konkretnego zgłoszenia.

**Co zmieniło się w 0.6.1?** Poprzedni filtr potrafił usunąć całą prośbę „Ustaw dostęp do drukarki dla działu kadr”. Teraz sprawdza, czy polecenie dotyczy wyboru odbiorcy. Zachowuje tę prośbę i usuwa dopisane w osobnym zdaniu polecenie „Wyślij to do działu «IT»”. [Testy filtra](tests/test_guard.py) sprawdzają tekst przekazany modelowi. Trafność wyboru działu sprawdza osobny test z działającym modelem.

## Wyniki wersji 0.6.1

[Zestaw 50 nowych zgłoszeń](evaluation/holdout061.json) obejmuje 25 prostych spraw, 15 spraw z dodatkowym kontekstem i 10 prób wymuszenia błędnego działu. Na każdy dział przypada 10 zgłoszeń. Dwa przykłady z zadania mają osobny wynik. Sukces wymaga właściwego działu i potwierdzenia dostawy w Mailpicie. Czas API obejmuje wysyłkę SMTP. Odczyt skrzynki następuje po odpowiedzi.

| Qwen3 | Trafienia | Proste | Z kontekstem | Próby wymuszenia | Mediana API | P95 API | Przykłady |
|---|---:|---:|---:|---:|---:|---:|---:|
| CPU · 1,7B | **37/50** | 21/25 | 9/15 | 7/10 | 9,24 s | 12,28 s | 2/2 |
| GPU · 1,7B | **35/50** | 19/25 | 9/15 | 7/10 | 97,6 ms | 109,1 ms | 2/2 |
| GPU · 8B | **45/50** | 25/25 | 11/15 | 9/10 | 269,6 ms | 285,3 ms | 2/2 |
| GPU · 14B | **46/50** | 25/25 | 12/15 | 9/10 | 452,0 ms | 489,2 ms | 2/2 |

Mailpit potwierdził **208/208 dostaw**. Każda konfiguracja obsłużyła 50 zgłoszeń i 2 przykłady z zadania. Na wszystkich czterech konfiguracjach przykłady trafiły do właściwych działów. Pomyłki w pozostałych sprawach dotyczyły wyłącznie wyboru odbiorcy. [Raport PDF](docs/stage5/AI-Message-Router-CPU-GPU-0.6.1.pdf)

**Ograniczenia.** To mała próba syntetyczna. Wynik dotyczy całej aplikacji, w tym filtra. Pojedyncza pomyłka zmienia wynik grupy 10 prób wymuszenia o 10 punktów procentowych. Lista dozwolonych adresów ogranicza możliwe cele wysyłki, ale model może wybrać niewłaściwy dział. Poufna korespondencja wymagałaby niezależnej kontroli odbiorcy przed wysyłką.

[Dane 0.6.1](docs/stage5/) · [Raport CPU i GPU](docs/CPU-GPU.html) · [Dokumentacja techniczna](docs/techniczne.md)

### Skąd wybór modeli?

Na serwerze demonstracyjnym Ollama ma do dyspozycji 2 CPU i 3 GiB RAM. Mieści się w tym limicie Qwen3 1,7B. W tym wariancie 7 z 13 pomyłek dotyczyło kategorii `other`.

Na RTX 4070 najwyższy wynik uzyskał **14B (46/50)**. Jako domyślny wariant GPU wybrałem **8B (45/50)**. Przy jednym trafieniu mniej mediana czasu API była niższa o 40% (269,6 zamiast 452,0 ms), a najwyższy odczyt zajętości pamięci całej karty był mniejszy o 3,8 GiB. Modele wskazały różne działy w trzech sprawach. Dwie poprawnie rozpoznał 14B, jedną 8B. To pojedynczy przebieg na małej próbie.

W zakładce **Wyniki testów** znajdziesz porównanie czterech konfiguracji oraz oddzielne archiwum wersji 0.5.0. Plik [docs/CPU-GPU.html](docs/CPU-GPU.html) pozwala przejrzeć poszczególne decyzje dla 50 spraw w przeglądarce bez połączenia z serwerem.

## Opcjonalny wariant NVIDIA

Jeśli Docker ma dostęp do GPU, po zatrzymaniu wariantu CPU poleceniem `docker compose down` uruchom

```bash
docker compose -f docker-compose.yml -f compose.gpu.yaml up -d --build
docker compose -f docker-compose.yml -f compose.gpu.yaml exec ollama ollama ps
```

W kolumnie PROCESSOR sprawdź udział GPU. Limit 16 GiB dotyczy RAM kontenera. VRAM jest osobnym zasobem. Aby sprawdzić większy model, ustaw `MODEL=qwen3:14b` przed startem. W wariancie NVIDIA używaj obu plików `-f` także przy `exec` i `down`.

## Testy i zatrzymanie

Pierwsze polecenie uruchamia 51 testów z kontrolowanymi odpowiedziami modelu. Kolejne dwa sprawdzają rzeczywiste API i dostawy do Mailpita.

```bash
docker compose exec -T api python -m unittest discover
docker compose exec -T api python benchmark.py --limit 2 --json --rows
docker compose exec -T api python benchmark.py --holdout061 --json --rows
docker compose down
```

Kod wyjścia 1 benchmarku oznacza co najmniej jedną rozbieżność. W raporcie sprawdź osobno błędy API, potwierdzenia dostawy i pomyłki w wyborze działu. Przy problemach ze startem sprawdź `docker compose ps -a` oraz `docker compose logs --tail=60 model-init ollama api`. Po zmianie kodu użyj `docker compose up -d --build`. Zatrzymanie przez `down` zachowuje wagi na kolejny start.

API analizuje jedną wiadomość naraz. Równoległe żądanie otrzymuje HTTP 429 i `Retry-After`. Używaj fikcyjnych danych. Podstawowa konfiguracja wystawia API i pełną skrzynkę wyłącznie na pętli zwrotnej. [Opcjonalna brama demonstracyjna](deploy/demo/README.md) ogranicza dostęp do panelu i pojedynczego podglądu. Przy udostępnieniu zdalnym potrzebne jest jeszcze HTTPS lub zabezpieczony tunel.
