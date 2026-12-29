# ui/ — interfejs użytkownika

> Scaffold Sprintu 5: implementacja Streamlit należy do zespołu.

`ui/requirements.txt` zawiera minimalne zależności **samego obrazu UI**.
Nie instalujcie tam Kedro, AutoGluona, sterownika PostgreSQL ani zależności modelu.
Model działa po stronie API, a UI jest wyłącznie klientem HTTP.

Kontrakt UI:

- Formularz odpowiada cechom oczekiwanym przez `POST /predict`.
- Wynik prezentuje etykietę i prawdopodobieństwo klasy pozytywnej.
- Adres API i token dostępu pochodzą ze zmiennych środowiskowych (nazwy ustala zespół).
- W sieci Compose UI wywołuje API po nazwie usługi `api`, nie `localhost`.
- Klucz API ma pozostać po stronie procesu serwera Streamlit; nie wyświetlajcie go w UI ani logach.
- UI nie importuje `asi_project`, modelu ani bibliotek ML.
- Manualny UI check: otwarcie strony, wypełnienie formularza, predykcja i wynik.
- Automatyczny smoke testuje API i zapis w PostgreSQL, nie interfejs Streamlit.

Zespół tworzy aplikację Streamlit i `docker/ui.Dockerfile` we własnym repozytorium.
W obrazie UI instalujcie tylko `ui/requirements.txt`.

## Formularz Streamlit

`app.py` zbiera 11 cech zgodnych z `PredictRequest` i wysyła JSON do
`POST /predict` z nagłówkiem `X-API-Key`. Wynik zawiera etykietę, prawdopodobieństwo
klasy 1 (odejście klienta) i wersję modelu. Pola kategorii używają kodów ze schematu API.

Uruchomienie lokalne w PowerShell, w katalogu repozytorium:

```powershell
python -m pip install -r ui/requirements.txt
$env:API_URL = "http://127.0.0.1:8000"
# Ustaw API_KEY w środowisku terminala na ten sam sekret co w API.
python -m streamlit run ui/app.py
```

Otwórz `http://localhost:8501`. Zmienne `API_URL` i `API_KEY` są wymagane.
W Compose osoba przygotowująca usługę UI powinna ustawić `API_URL=http://api:8000`
(lub port zgodny z konfiguracją API) i przekazać wspólny `API_KEY`.
Formularz pokazuje komunikaty przy braku konfiguracji, niedostępnym API,
przekroczeniu czasu oczekiwania oraz błędach autoryzacji lub walidacji.

## Obraz UI

Budowanie z głównego katalogu repozytorium:

```powershell
docker build -f docker/ui.Dockerfile -t asi-ui:s5 .
```

`docker/ui.Dockerfile.dockerignore` ogranicza kontekst tego obrazu do aplikacji UI
i jej listy zależności. Obraz instaluje tylko `ui/requirements.txt`.
Domyślny port to 8501, można go zmienić przez `PORT`. Proces działa jako użytkownik
`ui`, a healthcheck sprawdza `/_stcore/health`.

Przy API działającym na komputerze z Docker Desktop ustaw w terminalu `API_KEY`
i uruchom:

```powershell
docker run --rm --name asi-ui -p 8501:8501 -e API_KEY -e API_URL=http://host.docker.internal:8000 asi-ui:s5
```

Otwórz `http://localhost:8501`. Zatrzymaj przez Ctrl+C.

Dla osoby przygotowującej Compose usługa `ui` powinna używać
`docker/ui.Dockerfile` z kontekstem głównego katalogu repozytorium,
przekazywać `API_URL` i `API_KEY` oraz udostępniać port 8501.
W sieci Compose `API_URL` wskazuje nazwę usługi API, np. `http://api:8000`.
Gotowy obraz zawiera healthcheck do wykorzystania przez Compose.

## Ręczne sprawdzenie

Po uruchomieniu UI i prawdziwego API:

1. Otwórz stronę i sprawdź obecność 11 pól formularza.
2. Wprowadź dane klienta i kliknij „Wykonaj predykcję”.
3. Sprawdź etykietę oraz prawdopodobieństwo odejścia klienta.
4. Porównaj wynik z odpowiedzią `/predict` dla dokładnie tych samych danych.

Sprawdzenie całego systemu Compose i PostgreSQL wykonuje zespół po integracji usług.
