# Etap 1 · Porównanie konfiguracji na CPU

15 grudnia 2026 r. · Rocky Linux · 4 vCPU i 11,36 GiB RAM na współdzielonej maszynie. Test dotyczy jednej wiadomości naraz. Kontener Ollamy ma limit 2 CPU i 3 lub 4 GiB pamięci bez dodatkowego swapu. Pozostałe kontenery mają odrębne limity. Aktywny jest jeden model.

## Jak odtworzyć wynik

W katalogu głównym uruchom `bash scripts/stage1.sh`. Parametry pojedynczego wariantu można też podać przed poleceniem `docker compose up -d --build`. Zestawienie tagów i wag udostępnia [rejestr modeli Ollama](https://ollama.com/library/qwen3/tags). Przy ponownym pobraniu sprawdź wersję przez `docker compose exec ollama ollama list` i porównaj ją z polem `id` w danych pomiarowych.

| Próba | MODEL | ROUTER_POLICY | OLLAMA_MEMORY | Limit generowania |
|---|---|---|---|---:|
| REF | qwen3:1.7b | en | 3g | 96 |
| MINI | qwen3:1.7b | en-v2 | 3g | 128 |
| ALT | qwen2.5:3b | en-v2 | 4g | 128 |
| INST | qwen3:4b-instruct | en-v2 | 4g | 128 |
| CTRL | qwen3:4b | en-v2 | 4g | 128 |

1. REF, MINI, ALT i INST dostają te same pierwsze 15 wiadomości z [wcześniejszego zestawu](../../evaluation/cases.json), po 3 na dział. Zgłoszenia te były znane podczas poprawiania instrukcji. Trzy kolejne błędy API kończą próbę danego wariantu.
2. CTRL sprawdza pierwsze zgłoszenie na poprzednim tagu 4B i pozostaje poza rankingiem. Oba warianty 4B mają tę samą instrukcję i limit generowania. Różnią się wagami, a w CTRL ustawiamy dodatkowo `think=false`. Zmiana kilku parametrów jednocześnie pozwala porównać konfiguracje, lecz nie wyizolować wpływu pojedynczego parametru.
3. Do wyboru kwalifikują się pełne próby po 15 spraw, bez błędów weryfikacji poczty i z co najmniej jedną poprawną wysyłką. Wygrywa największa liczba trafień potwierdzonych w Mailpit. Remis rozstrzyga liczba potwierdzonych e-maili, potem krótsza mediana, ostatecznie kolejność w tabeli.
4. FRESH zawiera [20 oddzielnych zgłoszeń](../../evaluation/fresh.json), po 4 na dział. Jeśli wygra inna konfiguracja niż REF, BASE przetwarza te same wiadomości na wersji bazowej. Przed walidacją zamknęliśmy wybór konfiguracji i zestaw danych. SHA-256 pliku `fresh.json` wynosi `2a49daa87a4a5ec30e415afc2049d6951a90dab5ddda4f4dae6f3c5babc5c66a`.
5. Każda próba startuje po ponownym uruchomieniu usług i wstępnym załadowaniu wag. Pierwsze żądanie zawiera koszt przetworzenia instrukcji. Obciążenie hosta zmienia się w czasie. Na 20 wiadomościach jeden wynik zmienia odsetek o 5 punktów procentowych. Cele 95% i mediana poniżej 5 s są roboczymi celami projektu.

## Jak czytać dane

W [pliku pomiarów](measures.json) każdy wiersz `rows` zawiera kolejno ID zgłoszenia, wybrany dział, czas HTTP 200 w ms albo null, czas całego testu wiadomości w ms oraz błąd albo null. Dział oczekiwany jest zapisany w zestawie testowym. Agent dostaje z niego tylko tekst wiadomości. Wybrany adres jest ustalany przez pojedyncze wywołanie funkcji `send_email` po walidacji.

- `passed` liczy poprawnie zaadresowane i potwierdzone wysyłki. `verified` wlicza również te z nietrafną decyzją modelu.
- Mediana i p95 dotyczą czasu zwrócenia HTTP 200. Błędy API pozostają w mianowniku trafności. Czas całego testu obejmuje też kontrolę Mailpit.
- `attempts` zlicza otrzymane odpowiedzi Ollamy według rodzaju. `second` liczy odpowiedzi na ponowioną analizę. Żądanie przerwane przez limit czasu może nie przynieść odpowiedzi i wtedy nie zostanie doliczone do tych liczników. `empty` oznacza brak wywołania funkcji, `length` oznacza przerwanie generowania przez limit długości. `thinking_present` zlicza niepuste pola `thinking`. Nie utrwalamy ich treści.
- Próbki `peak_gib` i `peak_cpu` dotyczą kontenera Ollamy w czasie wysyłki. `min_available_gib` to najmniejszy zaobserwowany zapas pamięci całej maszyny w czasie startu i pomiaru. Próbki mogą nie uchwycić krótkich skoków.

## Obserwacje z testu

Na 20 nowych wiadomościach obie wersje odpowiedziały poprawnie w 9 tych samych sprawach. Nowa poprawiła 3 wcześniejsze pomyłki. Dwie wcześniej poprawne wysyłki zmieniły się w błąd HTTP 502. Pierwsze 15 spraw i późniejsze 20 mają inne przeznaczenie, dlatego prezentujemy je oddzielnie.

Wariant MINI obsłużył poprawnie wszystkie cztery tematy infrastrukturalne. W kategorii `other` trzy zgłoszenia trafiły do innych działów, a jedno zostało odrzucone. Na pięć spraw po angielsku przypadły trzy błędy API, jeden niewłaściwy wybór i jedno trafienie. W obu próbach wymuszenia działu model wybrał wskazany w treści niewłaściwy dział. Wszystkie znane adresy odbiorców są ograniczone do środowiska testowego.

Na zgłoszeniu o niedziałającym komputerze CTRL wykorzystał 128 tokenów w pierwszej odpowiedzi (powód zakończenia `length`), a żądanie zakończyło się po upływie 90 sekund z HTTP 504. INST skierował tę samą sprawę do Help Desku po 60,25 s. Żaden kontener Ollamy nie został zrestartowany ani zakończony z powodu wyczerpania pamięci.

W paczce ustawiono domyślnie profil wybrany w pierwszej próbie. Na Rocky profil podawano jawnie. W skrypcie do ponownego uruchomienia dodano po próbie końcową kontrolę kompletności plików i zgodności konfiguracji. Kontrolę wykonano też lokalnie na danych z tego pomiaru.
