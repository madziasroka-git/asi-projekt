# ADR-3: Dostarczanie modelu do API i obrazu

- **Status:** proponowany — szkic
- **Sprint:** S4, rozwijany w S5 i S6
- **Autor:** Aleksandra Sutyniec
- **Recenzent:** do wskazania przez zespół przed scaleniem

## Kontekst

API Iranian Churn ma korzystać z pakietu AutoGluon CatBoost wybranego w ADR-2.
Pakiet zawiera katalog `model/` i `metadata.json`. Usługa potrzebuje powtarzalnego
sposobu dostarczenia tego pakietu oraz zgodnych wersji bibliotek do jego wczytania.
Smoke API ma sprawdzać działającą usługę z modelem produkcyjnym i SQLite na wolumenie.

## Rozważone opcje

1. Pobranie wybranego pakietu przed budowaniem i skopiowanie go do obrazu.
2. Pobieranie artefaktu W&B przy każdym starcie kontenera.
3. Montowanie pakietu modelu z hosta jako dodatkowego wolumenu.

## Decyzja

W Sprincie 4 dostarczamy pakiet przed budowaniem obrazu do
`data/06_models/production/`. Źródłem jest artefakt W&B
`s30621-pjatk/asi_project/iranian-churn-model:production`.
Przed budowaniem należy zanotować konkretną wersję artefaktu i sprawdzić metadane.
Alias `production` może wskazywać kolejne wersje w przyszłości.

`docker/api.Dockerfile` kopiuje przygotowany pakiet do obrazu. Obraz korzysta
z Pythona 3.11 i przypiętych zależności `requirements/api.txt` oraz `constraints.txt`.
Fabryka `create_app_from_settings` tworzy aplikację, a jej `lifespan` raz wczytuje
pakiet przez `load_model_package`. Każde żądanie korzysta z tego samego obiektu.
Predykcja przechodzi przez wspólną funkcję `model_package.predict`, która wykonuje
normalizację wejścia i przetwarzanie wymagane przez zapisany model.

To doprecyzowuje plan z sekcji „Konsekwencje” ADR-2: pobranie z W&B odbywa się
przed budowaniem, a działający kontener korzysta z lokalnej kopii pakietu w obrazie.

| Wielkość | Wartość | Źródło |
|---|---:|---|
| Recall wybranego CatBoost | 86,52% | ADR-2 i porównanie modeli Sprintu 3 |
| Rozmiar pakietu CatBoost w pomiarze S3 | 809 KB | ADR-2 |
| RAM kontenera po predykcjach w pomiarze zespołu | około 173 MiB | `docker/README.md`, pomiar 10.12.2026 |
| Zalecany limit pamięci kontenera | 512 MiB | `docker/README.md` |

SQLite przechowujemy na wolumenie `/app/data/db`, wskazanym przez
`DATABASE_URL=sqlite:////app/data/db/predictions.db`. Konfiguracja trafia do usługi
przez zmienne środowiskowe, a `API_KEY` jest dostarczany podczas uruchamiania.
Wersja modelu zwracana przez API składa się z nazwy modelu i identyfikatora eksperymentu
z metadanych, z Git SHA jako wartością zastępczą.

## Odrzucone alternatywy

- Pobieranie przy starcie uzależnia gotowość usługi od W&B i sieci oraz wymaga
  poświadczeń W&B w uruchomionym kontenerze. Zmiana aliasu mogłaby zmienić model
  przy restarcie tego samego obrazu.
- Wolumen z modelem jest wygodny do lokalnych prób, ale wymaga osobnego dostarczania
  pakietu na każdą maszynę. Kopia w obrazie upraszcza przekazanie usługi zespołowi.
- Wczytywanie modelu przy każdym żądaniu zwiększa koszt i czas obsługi.
  Model jest wczytywany raz przy starcie zgodnie z kontraktem Sprintu 4.

## Konsekwencje

- Obraz zawiera konkretną kopię pakietu. Aktualizacja modelu wymaga przygotowania
  pakietu i ponownego zbudowania obrazu.
- Biblioteki modelowe zwiększają rozmiar obrazu i muszą odpowiadać metadanym modelu.
- Smoke API sprawdza HTTP, autoryzację, schemat odpowiedzi i zapis do SQLite.
  W trybie `disabled` predykcja działa bez wymogu zapisu.
- W S5 doprecyzujemy konfigurację wielousługowego systemu i PostgreSQL.
  W S6 uzupełnimy dostarczanie sekretów, deployment i persistence w chmurze.

## Historia

| Data | Zmiana |
|---|---|
| 2026-12-13 | Szkic S4 opisujący pakiet modelu w obrazie i wczytanie przy starcie API |
