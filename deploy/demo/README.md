# Prywatna brama demonstracyjna

Opcjonalny dodatek do podstawowego Compose. Brama słucha na `127.0.0.1:18743`. Udostępnia panel, jego zasoby, stan gotowości, wysłanie zgłoszenia i odczyt konkretnej wiadomości z kluczem. Wymaga logowania HTTP Basic. Brama i API mają osobną wspólną sieć. Mailpit i Ollama pozostają poza tą siecią. Lokalny administrator nadal ma bezpośredni dostęp do API oraz skrzynki na portach z podstawowej konfiguracji.

## Uruchomienie na Linuksie

W katalogu głównym projektu użyj Bash jako zwykły użytkownik z dostępem do Dockera. Wymagane są Python 3.9 lub nowszy, OpenSSL z `passwd -6`, Docker i Compose v2 z obsługą montowań SELinux. Dla tej konfiguracji przyjęto Docker bez mapowania UID użytkownika. Jeśli używasz innego modelu uprawnień, sprawdź odczyt pliku przez proces bramy.

```bash
export DEMO_DIR="$HOME/.router-demo-$(date +%s)"
export DEMO_USER="$(id -u):$(id -g)"
export DEMO_PORT=18743
python3 deploy/demo/demo.py init "$DEMO_DIR"
dc=(docker compose -p router-demo -f docker-compose.yml -f deploy/demo/compose.yaml)
"${dc[@]}" up -d --build
python3 deploy/demo/demo.py check "$DEMO_DIR"
```

Wybierz wolne porty. Jeżeli równolegle działa podstawowy projekt, przed startem ustaw także `API_PORT` i `MAILPIT_PORT` na inne wolne numery. Zachowaj ścieżkę `DEMO_DIR` do dalszej obsługi. Polecenie `init` tworzy nowy katalog 0700 i dwa pliki 0600. Login to `demo`. Losowe hasło znajduje się w prywatnym pliku `password`. Brama otrzymuje jedynie plik `htpasswd` z solonym skrótem. Do kolejnego uruchomienia wykorzystaj istniejący katalog albo wygeneruj nowy i odtwórz kontener bramy. Nie dodawaj tych plików do repozytorium lub archiwum.

Otwórz [panel na hoście](http://127.0.0.1:18743/) albo użyj tunelu SSH do tej pętli zwrotnej. Zwykły test sprawdza uwierzytelnianie, dozwolone zasoby, niedostępność dokumentacji i skrzynki, typ danych i limit rozmiaru. Opcjonalny pełny test wykonuje dodatkowo jedną wysyłkę do testowego Mailpita, sprawdza zgodność podglądu i wymusza HTTP 429 serią pustych zgłoszeń.

```bash
python3 deploy/demo/demo.py check "$DEMO_DIR" --send --rate
```

Limity są wspólne dla całego dema. Nginx przyjmuje do 16 KiB na żądanie, ogranicza odczyty do 16 na sekundę z tolerancją krótkiego skoku oraz POST do 10 na minutę z dwoma dodatkowymi miejscami na nagłe żądania. Także próby bez logowania mogą zużywać ten budżet. Po teście limitu odczekaj 20 sekund przed kolejną próbą. Aplikacja równocześnie analizuje jedno zgłoszenie.

## Dostęp spoza hosta

Ten zestaw nie publikuje domeny i sam nie szyfruje HTTP. Przed zdalnym udostępnieniem wymagane są ciągła ochrona ruchu i prawidłowy certyfikat HTTPS na zewnętrznym proxy. Połączenie proxy z bramą prowadź przez pętlę zwrotną tego samego hosta lub chroniony tunel. W kontenerze proxy adres 127.0.0.1 wskazuje zwykle na sam kontener. Nie otwieraj portów API, Mailpita ani Ollamy w internecie. Ustaw pojedynczą trasę do bramy. Przekazuj nagłówki Authorization, X-Demo-Preview i X-Preview-Token, wyłącz buforowanie odpowiedzi i automatyczne ponawianie POST, a czas oczekiwania na odpowiedź ustaw na minimum 115 sekund. Sprawdź ochronę logowania i ograniczenie ruchu na brzegu przed dopuszczeniem użytkowników.

Brama wyłącza dziennik dostępu, odrzuca parametry w URL i nie przekazuje poświadczeń Basic do aplikacji. Sprawdź osobno ustawienia logów zewnętrznego proxy. Używaj tylko syntetycznych zgłoszeń. Jeden wspólny login jest przeznaczony do krótkiej prezentacji. Token dotyczy jednej wiadomości. Wcześniej odebrana treść może pozostać w przeglądarce do wygaśnięcia podglądu. Przy zmianie adresu API w sieci Compose odtwórz też bramę, aby Nginx ponownie rozwiązał nazwę usługi.

## Zakończenie

Najpierw wyłącz ewentualną trasę na zewnętrznym proxy. W tej samej sesji zatrzymaj dedykowany projekt. Wolumen z wagami pozostaje na dysku.

```bash
"${dc[@]}" down
```

Po zakończeniu dema usuń oba pliki z jego prywatnego katalogu. Przy następnej prezentacji wygeneruj nowe hasło.
