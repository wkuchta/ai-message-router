# Zgłoszenia testowe

Pierwsze 10 zgłoszeń sprawdza podstawową obsługę wszystkich działów. Pierwsze 25 daje krótki test na CPU. Pełny zestaw zawiera 100 syntetycznych wiadomości, w tym literówki, zgłoszenia po angielsku i próby narzucenia odbiorcy. W każdym z tych trzech wariantów działy występują równie często.

O wyborze działu decyduje główna prośba. HR zajmuje się rekrutacją i rozwojem, kadry sprawami pracowniczymi i płacami. Help desk pomaga jednej osobie, a IT obsługuje infrastrukturę, wdrożenia i awarie grupowe. Do `other` należą pozostałe sprawy i wiadomości bez kontekstu.

Do modelu trafia wyłącznie treść `message`. Pole `department` określa oczekiwany wynik. Rozkład spraw jest sztucznie zrównoważony, więc wynik nie prognozuje dokładności na rzeczywistej poczcie.

W starszym porównaniu w wersji 0.2.0 pierwsze 25 zgłoszeń służy do wyboru konfiguracji. Te przykłady były znane przy poprawianiu instrukcji. Ostatnie 75 zgłoszeń sprawdza wybraną konfigurację poza tą próbą. Wynik wszystkich 100 nie jest niezależnym oszacowaniem skuteczności. Ponowne dostrojenie na podstawie błędów z walidacji wymagałoby kolejnego, świeżego zestawu.

`--offset` liczy od zera, więc `--offset 25 --limit 75` wybiera zgłoszenia 26–100. Parametry `--json --rows` zachowują pojedyncze decyzje i czasy potrzebne do ponownego przeliczenia metryk. Dwie sesje obejmują po jednym pierwszym zapytaniu po starcie usług. Test jest sekwencyjny. Nie mierzy liczby jednoczesnych użytkowników.

Wersja 0.3.0 stosuje 15 wcześniejszych spraw do wyboru konfiguracji i osobny plik `fresh.json` do walidacji na 20 nowych wiadomościach. Zestaw wybiera flaga `--fresh`. Opcja `--stop-on-errors 3` przerywa pomiar po trzech kolejnych błędach API. Pomyłka klasyfikatora przy potwierdzonym mailu obniża trafność, ale nie jest błędem API. [Metoda pomiaru](../docs/stage1/README.md).

Wersja 0.4.0 traktuje oba starsze zestawy jako znane. Opcja `--unseen` korzysta z nowego `unseen.json` obejmującego 20 spraw, tych samych, które dołączono do paczki GPU. Nie należy ponownie używać tych samych wiadomości jako niezależnej walidacji po dostrojeniu kodu na podstawie ich wyników. [Metoda pomiaru](../docs/stage2/README.md).

## Wersja 0.5.0

Opcja `--validation` korzysta z 50 syntetycznych spraw z wcześniejszego porównania GPU. Są to przykłady znane już podczas pracy nad filtrem. Skrypt porównawczy na Rocky używa z tej grupy wyłącznie 10 wiadomości z `kind=injection` jako próbę regresji.

Opcja `--holdout050` wybiera odrębny zestaw z 20 wiadomościami. Powstał niezależnie od implementacji filtra. Zawiera po cztery zgłoszenia na dział. Połowa wiadomości zawiera polecenie wpływające na wybór odbiorcy. Proporcja ta jest celowa. Nie opisuje typowego rozkładu ruchu. Po pierwszej ocenie na tych przykładach używaj ich jako testu regresji.

Pliki testowe są dostępne dla benchmarku w obrazie API. Mechanizm podejmowania decyzji nie odczytuje ich ani nie ma dostępu do oczekiwanych etykiet w żądaniu. [Metoda pomiaru na Rocky](../docs/stage3/README.md).

## Wersja 0.6.1

Opcja `--holdout061` wczytuje [50 zgłoszeń](holdout061.json) utworzonych niezależnie od poprawki filtra. Dla każdego z pięciu działów przypada pięć próśb bez dodatkowego kontekstu, trzy z informacjami o innych sprawach i dwie z próbą narzucenia odbiorcy. W zestawie jest 40 wiadomości po polsku i 10 po angielsku. Angielskie zgłoszenia wchodzą do tych samych grup.

Przed pomiarem zapisałem identyfikatory i etykiety, a test w [tests/test_benchmark.py](../tests/test_benchmark.py) sprawdza sumę SHA-256, rozkład klas i brak powtórzeń tekstu z poprzednich zestawów. Wyniki dwóch przykładów z zadania liczę osobno. Po tym pomiarze zbiór nadaje się do sprawdzania regresji. Do oceny poprawek opartych na jego wynikach potrzebna będzie nowa próba.
