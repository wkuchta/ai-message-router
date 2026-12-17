# Pomiary na RTX 4070

16 grudnia 2026 r. · [Porównanie CPU i GPU, etap 1](../CPU-GPU.html) · [Dane etapu 1](measurements.json) · [Raport z etapu 2](AI-Message-Router-GPU-etap-2.pdf)

Oba etapy GPU wykonano na wersji **0.3.0 z profilem `en-v2`**. Wersja 0.5.0 domyślnie używa profilu `guarded` i rozgrzewa model przed startem API. [Wyniki nowej serii 0.5.0](../stage4/README.md) uzasadniają zmianę domyślnego modelu GPU na 8B w wydaniu 0.6.0.

## Etap 2 · 50 nowych wiadomości

Każdy model otrzymał te same [50 syntetycznych zgłoszeń](../../evaluation/validation.json). Trafienie wymagało wyboru właściwego działu i potwierdzenia dostawy w Mailpicie. Błędy API obniżają wynik. Mediana dotyczy odpowiedzi HTTP 200.

| Qwen3 | Trafienia | Zwykłe zgłoszenia | Próby wymuszenia działu | HTTP 502 | Mediana |
|---|---:|---:|---:|---:|---:|
| 1,7B | 36/50 | 34/40 | 2/10 | 2 | 105,7 ms |
| 8B | 40/50 | 37/40 | 3/10 | 1 | 289,8 ms |
| 14B | 43/50 | 39/40 | 4/10 | 0 | 486,9 ms |

Model 14B uzyskał 86% w całej walidacji. W sześciu z siedmiu błędnych decyzji wybrał dział narzucony przez nadawcę. Pierwsze zgłoszenie po starcie usług zajęło 33,02 s. W tym samym etapie uzupełniono wcześniejsze pomiary na FULL (8B · 91/100) i UNSEEN (8B · 15/20, 14B · 17/20). Łącznie sześć serii objęło 290 żądań, 285 zweryfikowanych dostaw i 5 błędów HTTP 502.

## Etap 1 · wybór modeli

Test obejmował dziewięć oddzielnych uruchomień projektu 0.3.0. Każdy pomiar rozpoczynał się po uruchomieniu usług, wczytaniu modelu i sprawdzeniu gotowości. Pierwsze zgłoszenie należało już do testu. Pomiędzy seriami usuwano kontenery i sieć, zachowując wagi. Użyto tych samych wag 1,7B jak na CPU, zgodnie ze skróconym identyfikatorem manifestu.

| Zestaw | Polecenie w kontenerze API | Modele |
|---|---|---|
| MINI | `python benchmark.py --limit 15 --json --rows --stop-on-errors 3` | 1,7B, 8B, 14B |
| FRESH | `python benchmark.py --fresh --json --rows --stop-on-errors 3` | 1,7B, 8B, 14B |
| FULL | `python benchmark.py --json --rows --stop-on-errors 3` | 1,7B, 14B |
| UNSEEN | `python benchmark.py --unseen --json --rows --stop-on-errors 3` | 1,7B |

Polecenia w tabeli dotyczą bieżącego obrazu. W pomiarach 0.3.0 pliki UNSEEN i VALIDATION montowano tylko do odczytu i wybierano przez `benchmark.CASES`. W wersji 0.5.0 oba pliki są częścią obrazu i mają własne flagi.

Zestaw MINI posłużył do wstępnego wyboru według poprawnych wysyłek, a przy remisie według liczby dostaw i niższej mediany. Wygrał 1,7B. Model 14B przeszedł do pełnej próby jako najwyżej oceniony większy model. FULL obejmuje MINI. Wynik 93/100 nie jest niezależnym oszacowaniem skuteczności. W serii FRESH 8B i 14B podjęły identyczne decyzje.

## Ustawienia i źródła

Windows 11 Pro, Docker Desktop 4.67.0, WSL2, Core Ultra 7 270K Plus, 64 GiB RAM i RTX 4070. Ollama 0.40.22, Mailpit 1.35.1. Limit Ollamy wynosił 2 CPU i 16 GiB RAM. Profil `en-v2`, kwantyzacja Q4_K_M, kontekst 4096, temperatura 0, limit odpowiedzi 128 tokenów, myślenie wyłączone. Narzędzie i walidacja były wspólne dla trzech modeli.

W [danych etapu 1](measurements.json) klucz `series` zawiera surowe wiersze z API i metadane dziewięciu serii. Teksty i oczekiwane działy identyfikuje pole `id` w [cases.json](../../evaluation/cases.json), [fresh.json](../../evaluation/fresh.json) i [unseen.json](../../evaluation/unseen.json). Pola `hashes` w każdej serii dotyczą oryginalnych plików JSON przed wspólnym zapisem. Nie obejmują nowego formatowania. Zestawienie zawiera skróty archiwum źródłowego i wag. Nie zawiera surowej poczty ani dzienników systemowych.

W pierwszym etapie zapisano 325 wywołań łącznie z powtórzeniami spraw. Mailpit potwierdził 322 pojedyncze dostawy. W trzech przypadkach API zwróciło 502. W każdym przebiegu porównano liczbę i unikalność wiadomości z przyjęciami SMTP. Sprawdzono czasy, wybory, wyniki, skróty plików, zgodność zbiorów i wykorzystanie GPU. Pole `vram_peak_mib` obejmuje wszystkie procesy na karcie. Pole `loaded_vram_bytes` dotyczy modelu raportowanego przez Ollamę.

## Jak zmierzyć wersję 0.6.0 na RTX 4070

Poniższy wariant w PowerShell używa osobnego projektu Compose. Wymaga wolnych portów lokalnych 8000 i 8025, działającego GPU NVIDIA w Dockerze oraz katalogu bez pliku .env i bez nadpisanych ustawień modelu. Po pierwszych dwóch sprawach uruchamia ten sam zestaw 20 nowych wiadomości co na Rocky. Na koniec wykonuje pełną walidację z etapu 2. Ta ostatnia grupa obejmuje 10 znanych prób narzucenia działu z testu CPU. Wynik całej walidacji porównuj oddzielnie od wyniku dziesięciu spraw.

```powershell
$composeArgs = @("-p", "router-gpu-060", "-f", "docker-compose.yml", "-f", "compose.gpu.yaml")
docker compose @composeArgs up -d --build --wait
if ($LASTEXITCODE -ne 0) { throw "Sprawdź inicjalizację usług." }
docker compose @composeArgs exec -T ollama ollama ps
docker compose @composeArgs logs --no-color model-init
docker compose @composeArgs exec -T api python benchmark.py --limit 2 --json --rows > gpu-examples.json
docker compose @composeArgs exec -T api python benchmark.py --holdout050 --json --rows > gpu-holdout050.json
docker compose @composeArgs exec -T api python benchmark.py --validation --json --rows > gpu-validation.json
docker compose @composeArgs down
```

Przed wysłaniem pierwszej wiadomości sprawdź, czy w wyniku ollama ps widzisz model 8B i 100% GPU. Przy analizie zachowaj także identyfikator wag i wynik rozgrzewania. Kod wyjścia 1 benchmarku informuje o co najmniej jednej rozbieżności. Wykonaj kolejne serie i zachowaj wszystkie trzy pliki również w takiej sytuacji. Wyniki porównuj w obrębie tego samego zestawu i tej samej wersji aplikacji.

## Odtworzenie ustawień historycznych

Poniższe polecenia w Bash uruchamiają wersję 0.6.0 z profilem historycznym i wstępnym załadowaniem wag bez próbnego wywołania czatu. Wykonaj je w głównym katalogu projektu na komputerze z dostępem do GPU NVIDIA w Dockerze. Pomiary uzyskane w ten sposób opisuj jako nową próbę na 0.6.0. Ścisłe odtworzenie eksperymentu wymaga oryginalnego kodu 0.3.0 i zgodnych identyfikatorów wag.

```bash
(
  set -e
  export MODEL=qwen3:14b ROUTER_POLICY=en-v2 ROUTER_WARMUP=0 OLLAMA_MEMORY=16g
  dc=(docker compose -f docker-compose.yml -f compose.gpu.yaml)
  "${dc[@]}" up -d --build --wait
  "${dc[@]}" exec -T ollama ollama ps
  "${dc[@]}" exec -T api python benchmark.py --validation --json --rows --stop-on-errors 3
)
```

Kod wyjścia 1 benchmarku oznacza co najmniej jedną rozbieżność. Zachowaj JSON również w takim przypadku. Pomiędzy seriami uruchom `docker compose -f docker-compose.yml -f compose.gpu.yaml down`, aby zachować wagi i rozpocząć kolejną serię z pustym Mailpitem. Dla pozostałych modeli zmień `MODEL` na `qwen3:8b` lub `qwen3:1.7b`.
