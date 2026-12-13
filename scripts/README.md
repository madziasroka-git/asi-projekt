# scripts/

## Skrypty bazowe (od Sprintu 1)

| Skrypt | Rola |
|---|---|
| `download_data.py` | pobranie pełnych danych wybranego datasetu i odcisk SHA-256 |
| `make_ci_sample.py` | próbka CI `data/01_raw/sample.csv` |
| `check_env.py` | kontrola środowiska; `--autogluon` to pre-flight gotowości do Sprintu 3 |
| `check_dod.py` | automatyczny raport tylko dla Sprintu 1; w S2–S6 wskazuje dokumentację i nie ocenia projektu |
| `check_metrics.py`, `project_status.py`, `run_notebook.py` | kroki CI |
| `build_issues.py` | generowanie `github_issues/` z `docs/sprints/` |
| `smoke_datasets.py` | narzędzie prowadzącej: smoke prawdziwych źródeł wszystkich datasetów |

## Kolejne etapy (Sprinty 3–6)

> Opis kontraktów. Implementacje przygotowują zespoły w odpowiednim sprincie.

| Skrypt | Sprint | Kontrakt |
|---|---|---|
| smoke modelu | S3 | pobranie pakietu `production` z W&B → wczytanie w czystym procesie → predykcja 5 wierszy → sprawdzenie schematu odpowiedzi |
| wspólny smoke API | S4 → S6 | `/healthz` → tryb persistence → `/predict` z tokenem → kontrakt odpowiedzi → w trybie `sql` zapisany rekord, w trybie `disabled` brak wymogu zapisu; ten sam skrypt na kontenerze, na compose i na Cloud Run |

Skrypt wdrożenia (`deploy.sh`, Sprint 6) znajdzie się w katalogu `deploy/`.

## Smoke API — Sprinty 4–6

`smoke_api.py` sprawdza działającą usługę przez HTTP. Wymaga zależności
`requirements/preflight-s4.txt` i zainstalowanego pakietu projektu.
Pobiera `API_KEY` ze środowiska terminala. Domyślne wejście to pierwszy rekord
`data/01_raw/sample.csv`, ograniczony do pól schematu API.
Można podać własny JSON przez `--payload plik.json`.

Po zbudowaniu obrazu i uruchomieniu kontenera według `docker/README.md`,
w PowerShell ustaw `$env:API_KEY` na ten sam sekret co w kontenerze.
Następnie uruchom:

```powershell
python scripts/smoke_api.py --base-url http://127.0.0.1:8000 --persistence sql --container asi-api --sqlite-path /app/data/db/predictions.db
```

Skrypt odczytuje SQLite przez `docker exec`, w trybie tylko do odczytu.
Sprawdza `/healthz`, oczekiwany tryb persistence i błędy 401 przy braku
lub błędnym tokenie. Wykonuje jedną poprawną predykcję i sprawdza odpowiedź
oraz nowy rekord zgodny z wejściem, wynikiem i wersją modelu.
Test pozostawia tę predykcję w bazie. Uruchamiaj go na lokalnym kontenerze testowym
bez równoległych żądań, aby kontrola odrzuconych żądań była jednoznaczna.

Dla SQLite dostępnej na hoście pomiń `--container` i podaj lokalną
`--sqlite-path`. Dla usługi bez persistence (np. później Cloud Run):

```powershell
python scripts/smoke_api.py --base-url https://adres-uslugi --persistence disabled
```

W trybie `disabled` dostęp do bazy jest opcjonalny. Jeśli podasz istniejącą
SQLite, skrypt sprawdzi również brak nowych rekordów. Zakończenie
`SMOKE API OK` oznacza powodzenie i kod wyjścia 0, błąd daje kod 1.
Brak wymaganych argumentów lub `API_KEY` daje kod 2.

Weryfikacja 13.12.2026: obraz z `docker/api.Dockerfile`, artefakt W&B
`iranian-churn-model:v0` wskazany aliasem `production`, model
`autogluon_catboost:2ca24ea984b947368f27501121965cc4`.
Smoke przeszedł w trybach `sql` i `disabled` przy limicie 512 MiB
z wyłączonym swapem. SQLite była na osobnym nazwanym wolumenie.
W `sql` potwierdzono nowy rekord, a po ponownym uruchomieniu w `disabled`
liczba rekordów pozostała bez zmian. Brak i błędny token zwracały 401.
