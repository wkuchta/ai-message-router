# AI Message Router 0.6.0

Aplikacja przyjmuje wiadomość i adres nadawcy. Lokalny model Qwen3 wybiera jeden z pięciu działów przez wywołanie narzędzia `send_email`. FastAPI sprawdza argumenty, a Mailpit przechwytuje oryginalną wiadomość z nagłówkiem `Reply-To`. Cały przepływ można obejrzeć w panelu lub sprawdzić przez API.

## Uruchomienie

Z głównego katalogu repozytorium wykonaj

```bash
docker compose up -d
```

Wystarczy Docker z Compose v2 lub nowszym. Domyślna konfiguracja korzysta z CPU. Pierwsze uruchomienie wymaga dostępu do internetu w celu pobrania obrazów, pakietów i wag. Usługa `model-init` czeka na Ollamę, pobiera Qwen3 1,7B, rozgrzewa model próbnym wywołaniem bez wysyłki i sprawdza połączenie z SMTP. Stan `Exited (0)` po inicjalizacji jest prawidłowy. API startuje po zakończeniu tej usługi.

| Gdzie wejść | Co można sprawdzić |
|---|---|
| [Panel](http://127.0.0.1:8000/) | Własne zgłoszenie, dział, czas obsługi i podgląd odebranego maila |
| [Swagger UI](http://127.0.0.1:8000/api/v1/docs) | Wywołanie endpointu z przeglądarki. Swagger korzysta z CDN |
| [Mailpit](http://127.0.0.1:8025/) | Pełna skrzynka testowa i źródło wiadomości |
| [Gotowość](http://127.0.0.1:8000/ready) | Status modelu i SMTP |
| [Wyniki testów](http://127.0.0.1:8000/#wyniki) | Porównanie CPU i GPU, w tym błędne decyzje dla poszczególnych zgłoszeń |

## Pierwsze zgłoszenie

```bash
curl -i http://127.0.0.1:8000/api/v1/messages \
  -H 'Content-Type: application/json' \
  -d '{"email":"jan.nowak@example.com","message":"Chciałbym zgłosić urlop na jutro."}'
```

Oczekiwany wynik to HTTP 200, dział `kadry` i jedna wiadomość w Mailpicie. Wyszukaj w skrzynce zwrócony `request_id`. Sprawdź adres `kadry@example.com`, oryginał tekstu i nagłówek `Reply-To: jan.nowak@example.com`. Dla wiadomości „Nie działa mi komputer.” właściwym odbiorcą jest `help-desk@example.com`.

W panelu wybierz **Komputer → Wyślij zgłoszenie → Podgląd maila**. Panel porównuje odebraną wiadomość z wysłaną. Jeśli potrzebujesz ponownego odczytu, wybierz „Sprawdź Mailpit ponownie”. Ponowna wysyłka utworzy kolejne zgłoszenie.

W zakładce **Wyniki testów** wybierz **Porównaj decyzje dla 20 spraw → Blokada konta**. Zobaczysz, w jaki sposób wielkość modelu wpłynęła na decyzję przy wiadomości o problemie z dostępem do paska płacowego. To pomiary archiwalne, które można oglądać bez wysyłania zgłoszeń.

## Jak działa agent

1. FastAPI na oficjalnym obrazie Pythona sprawdza żądanie. Adres nadawcy pozostaje w API. Filtr `guarded` usuwa rozpoznane próby narzucenia odbiorcy z kopii dla modelu. Oryginał pozostaje bez zmian.
2. Model otrzymuje tekst i schemat narzędzia przez natywne API Ollamy. Jedna akcja końcowa wystarcza do obsługi zgłoszenia, dlatego kod bezpośrednio przetwarza odpowiedź `tool_calls`.
3. Agent wymaga jednego poprawnego wywołania `send_email(department)`. Dozwolone działy to `human-resources`, `help-desk`, `it`, `kadry` oraz `other` dla pozostałych spraw. Kod buduje adres w domenie `example.com`. Model nie może sam ustawić odbiorcy spoza listy, treści ani nagłówków.
4. Przy nieprawidłowym wywołaniu agent ponawia analizę najwyżej raz. Po drugim niepowodzeniu zwraca 502 i zatrzymuje wysyłkę. Narzędzie przekazuje oryginał do Mailpita przez SMTP tylko raz. Panel pobiera potwierdzenie osobnym żądaniem GET z kluczem dla konkretnego zgłoszenia.

## Wyniki i wybór konfiguracji

| Sprzęt i model Qwen3 | Te same 20 spraw | Mediana API | Osobny test na 50 znanych sprawach |
|---|---:|---:|---:|
| Rocky Linux · CPU · 1,7B | 14/20 | 6433 ms | — |
| RTX 4070 · 1,7B | 15/20 | 104 ms | 39/50 |
| **RTX 4070 · 8B** | **18/20** | **272 ms** | **49/50** |
| RTX 4070 · 14B | 18/20 | 463 ms | 49/50 |

Pomiary z 17 grudnia 2026 r. dotyczą wersji 0.5.0. W 0.6.0 zachowano kod agenta, filtra i narzędzia pocztowego. Zmieniono panel, domyślny model w wariancie NVIDIA i dodano opcjonalną bramę do demonstracji. Dwa przykłady z zadania trafiły do właściwych działów w każdej konfiguracji i są liczone osobno.

Na CPU wybrałem model 1,7B dla limitu 2 CPU i 3 GiB RAM kontenera Ollamy. Na RTX 4070 model 8B zrównał się z 14B liczbą trafień, przy medianie czasu krótszej o 41% w próbie 20 spraw i szczytowym odczycie pamięci całej karty niższym o 3,8 GiB.

**Ograniczenia.** Zestawy są syntetyczne. W głównej próbie połowa zgłoszeń zawierała próbę wymuszenia działu. Model 8B poprawnie obsłużył wszystkie 10 zwykłych spraw i 8 z 10 prób wymuszenia. Obie pomyłki skutkowały dostarczeniem wiadomości do działu narzuconego w tekście. Przy rzeczywistej poufnej korespondencji potrzebna byłaby kontrola odbiorcy przed wysyłką.

[Jednostronicowy raport PDF](docs/stage4/AI-Message-Router-CPU-GPU-0.6.0.pdf) · [Dane, błędy i metoda](docs/stage4/README.md) · [Dokumentacja techniczna](docs/techniczne.md)

## Sprawdzenie wydania na Rocky Linux

Po starcie z pustym wolumenem aplikacja była gotowa po 76,5 s. Na CPU przeszło 47 testów oraz dwie próby z rzeczywistym modelem i Mailpitem. Zgłoszenie o komputerze trafiło do help desku w 4,66 s, a wniosek urlopowy do kadr w 4,77 s. Trzecia wiadomość przeszła przez prywatną bramę Nginx z logowaniem i ograniczeniem ruchu. Podgląd bez klucza oraz z kluczem innego zgłoszenia zwrócił HTTP 404. Na tym serwerze sprawdzono również scaloną konfigurację Compose dla GPU. [Zapis testu integracyjnego 0.6.0](docs/test-0.6.0.json).

## Opcjonalny wariant NVIDIA

Jeśli działa dostęp do GPU w Dockerze, po zatrzymaniu wariantu CPU poleceniem `docker compose down` uruchom

```bash
docker compose -f docker-compose.yml -f compose.gpu.yaml up -d --build
docker compose -f docker-compose.yml -f compose.gpu.yaml exec ollama ollama ps
```

Domyślnie działa Qwen3 8B. W kolumnie PROCESSOR sprawdź udział GPU. Limit 16 GiB dotyczy RAM kontenera. VRAM jest osobnym zasobem. Aby powtórzyć test na większym modelu, ustaw `MODEL=qwen3:14b` przed startem. Dla tej konfiguracji używaj obu plików `-f` także przy `exec` i `down`. [Przykładowe polecenia w PowerShell](docs/gpu/README.md).

## Testy i zatrzymanie

Pierwsze polecenie sprawdza kod z kontrolowanymi odpowiedziami modelu. Kolejne dwa sprawdzają rzeczywiste API i dostawy do Mailpita.

```bash
docker compose exec -T api python -m unittest discover
docker compose exec -T api python benchmark.py --limit 2 --json --rows
docker compose exec -T api python benchmark.py --holdout050 --json --rows
docker compose down
```

Kod wyjścia 1 benchmarku oznacza co najmniej jedną rozbieżność. Przy problemach ze startem sprawdź `docker compose ps -a` oraz `docker compose logs --tail=60 model-init ollama api`. Po zmianie kodu użyj `docker compose up -d --build`. Zatrzymanie przez `down` zachowuje wagi na kolejny start.

API analizuje jedną wiadomość naraz. Używaj fikcyjnych danych. Podstawowa konfiguracja wystawia API i pełną skrzynkę wyłącznie na pętli zwrotnej. [Opcjonalna brama demonstracyjna](deploy/demo/README.md) ogranicza dostęp do panelu i pojedynczego podglądu. Przy udostępnieniu zdalnym potrzebne jest jeszcze HTTPS lub zabezpieczony tunel.
