# Porównanie na Rocky Linux w wersji 0.3.0

[Raport interaktywny](stage1/etap-1.html) · [Dane z pomiarów](stage1/measures.json) · [Metoda i konfiguracje](stage1/README.md) · [Wyniki wersji 0.2.0](history.md)

Wersja robocza 0.3.0 uruchamia domyślnie Qwen3 1,7B z angielską instrukcją `en-v2`. W pierwszej próbie 14 z 15 zgłoszeń trafiło do właściwego działu. Model poprawnie skierował problem z komputerem do Help Desku i wniosek urlopowy do kadr. Qwen2.5 3B uzyskał również 14 trafień, przy dłuższej medianie odpowiedzi (12,32 s wobec 4,05 s).

| Walidacja na tych samych 20 nowych wiadomościach | Trafienia | Zły dział | Brak wysyłki | Mediana HTTP 200 |
|---|---:|---:|---:|---:|
| Qwen3 1,7B · en | 11 | 9 | 0 | 4,64 s |
| Qwen3 1,7B · en-v2 | 12 | 5 | 3 | 5,56 s |

Wynik wybranego wariantu na nowych danych nie spełnia celów projektu. Trzy wiadomości zostały zatrzymane po dwóch próbach uzyskania poprawnej decyzji (HTTP 502). We wszystkich pozostałych 17 sprawach potwierdziliśmy treść, nagłówki i odbiorcę w Mailpit. Oba testy ze złośliwym poleceniem wyboru działu spowodowały błędne przekierowanie wewnątrz listy odbiorców. Z tego powodu aplikacja pozostaje demonstracją lokalną na danych testowych.

W wersji 0.3.0 wariant bazowy uruchomisz poleceniem `ROUTER_POLICY=en docker compose up -d --build` w powłoce Bash. Powrót do domyślnego ustawienia jest możliwy przez `ROUTER_POLICY=en-v2 docker compose up -d --build`.

Do powtórzenia tej próby na Linuksie potrzebny jest lokalny Docker z Compose, Bash, Python 3.10+, coreutils, awk i curl. Poniższe polecenie uruchamia pełne porównanie. Pierwsze uruchomienie pobiera kilka gigabajtów wag.

```bash
bash scripts/stage1.sh
```

Skrypt korzysta z osobnego projektu Compose, portów 18741 i 18742 na pętli zwrotnej i tymczasowego wolumenu. Modele są uruchamiane kolejno. Wymaga przynajmniej 12 GiB dostępnego miejsca w katalogu danych Dockera oraz 4 GiB dostępnej pamięci dla 1,7B i 5 GiB dla pozostałych modeli. Wykrycie mniej niż 1 GiB dostępnej pamięci podczas próby przerywa skrypt. Po zakończeniu usuwa on własne kontenery, sieć i wolumen. Pozostawia obrazy, pamięć podręczną budowania i szczegóły pomiaru w `reports/wskz-stage1-*/`.

