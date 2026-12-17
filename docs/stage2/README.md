# Druga próba na Rocky · Qwen3 1,7B

15 grudnia 2026 r. · 2 CPU i limit 3 GiB dla Ollamy na współdzielonej maszynie. Serwisy API i Mailpit mają odrębne limity. W każdym wariancie jedno zgłoszenie na raz, limit 128 generowanych tokenów, 4096 tokenów kontekstu i temperatura 0. Model może ponowić próbę wywołania funkcji przed wysłaniem. Limit czasu na decyzję wynosi 90 sekund łącznie. Wiadomości pozostają w testowej skrzynce Mailpit. Treści zgłoszeń są syntetyczne.

## Co się zmieniło

| Etap | Profil | Sposób podania zgłoszenia |
|---|---|---|
| BASE | en-v2 | Dotychczasowa instrukcja systemowa i wiadomość jako tekst użytkownika. Przy ponowieniu dodatkowy komunikat w instrukcji systemowej. |
| QUOTED | quoted | Ta sama instrukcja systemowa. Wiadomość jest polem obiektu JSON. Polecenie wywołania funkcji znajduje się po obiekcie, a przy ponowieniu zmienia się jego treść. |
| DISPATCH | dispatch | Ten sam sposób cytowania co w QUOTED. Nowa instrukcja systemowa z opisami odpowiedzialności działów, przykładami i wybranymi polskimi terminami. |

Cytowanie zmniejsza niejednoznaczność granic wiadomości. Nie gwarantuje odporności modelu na próby narzucenia działu. Model nadal decyduje o wywołaniu `send_email` i podaje jeden parametr `department`. Niezależny walidator sprawdza poprawność argumentu, dopuszcza pięć adresów i odrzuca wielokrotne wywołania. Aplikacja używa oryginalnego tekstu przy wysyłce. Nie przekazuje treści JSON ani polecenia sterującego do Mailpit.

## Kolejność

1. BASE, QUOTED i DISPATCH korzystają z 20 znanych wiadomości z [fresh.json](../../evaluation/fresh.json). Ten zestaw w poprzednim etapie był walidacyjny. Po obejrzeniu wyników służy wyłącznie do porównania i wyboru.
2. Do wyboru dopuszczamy pełne próby ze stabilnym kontenerem Ollamy, co najmniej jedną poprawną dostawą i bez błędów weryfikacji Mailpit. Kolejno decydują liczba poprawnych wysyłek, wszystkie potwierdzone wysyłki i niższa mediana czasu API. Przy identycznym wyniku wygrywa wcześniejszy wariant. Trzy kolejne błędy API przerywają próbę.
3. CHECK sprawdza wybrany wariant na pierwszych 15 wiadomościach z [cases.json](../../evaluation/cases.json). To kontrola zmian na znanych przykładach, w tym zgłoszeniu niedziałającego komputera i wniosku urlopowym.
4. HOLD mierzy wybrany wariant na [20 nowych zgłoszeniach](../../evaluation/unseen.json), po 4 na dział. Zestaw został przygotowany oddzielnie i zamknięty przed wykonaniem pomiaru. Jeśli wybrany wariant różni się od BASE, CONTROL powtarza nowy zestaw na `en-v2`. Sumy SHA-256 zestawu można porównać z próbą na GPU. Dla `unseen.json` oczekiwana wartość to `2d570d76ccbc12907670d2eb75e53e1fafaeebef5d6b981d5888282ac1c12108`.
5. Nie dodajemy do siebie wyników z różnych faz. Jeden przypadek zmienia trafność na 20 wiadomościach o 5 punktów procentowych. Cele zespołu dla nowych zgłoszeń to trafność przynajmniej 95% oraz mediana poniżej 5 s. Zestaw nie odzwierciedla częstości rzeczywistych spraw.

## Dane

W [measures.json](measures.json) każdy wiersz `rows` zawiera ID, wybrany dział, czas odpowiedzi HTTP 200 w milisekundach albo null, czas całej próby w milisekundach oraz błąd albo null. Dział oczekiwany jest zapisany w pliku testowym. Agent z danych przypadku otrzymuje wyłącznie tekst zgłoszenia.

- `passed` liczy trafienia z poprawną dostawą. `verified` obejmuje też wiadomości dostarczone do źle wybranego działu.
- Mediana i p95 dotyczą odpowiedzi HTTP 200 od pierwszej wiadomości po starcie usług. Błędy API pozostają w mianowniku trafności. Czas całej próby uwzględnia sprawdzenie poczty albo czas do błędu.
- `attempts` zlicza odebrane odpowiedzi modelu według typu wyniku. `second` liczy odpowiedzi na drugą próbę. Nie zapisujemy treści odpowiedzi ani procesu rozumowania.
- Zużycie CPU i RAM kontenera Ollamy pochodzi z próbek podczas przetwarzania. Minimum dostępnej pamięci maszyny obejmuje również uruchamianie kontenerów. Obciążenie hosta zmienia się, a próbki mogą nie uchwycić krótkich skoków.
