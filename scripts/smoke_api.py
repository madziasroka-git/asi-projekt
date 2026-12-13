"""Smoke działającego API: healthz, autoryzacja, predykcja i zapis do SQLite."""

import argparse
import json
import math
import os
import sqlite3
import subprocess
import sys
from functools import partial
from pathlib import Path

import httpx

from asi_project.api.schemas import HealthResponse, PredictRequest, PredictResponse

SQLITE_READER = """
import json, sqlite3, sys
from pathlib import Path
uri = Path(sys.argv[1]).resolve().as_uri() + "?mode=ro"
with sqlite3.connect(uri) as db:
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "SELECT id, created_at, payload, prediction, probability, model_version "
        "FROM predictions ORDER BY id"
    ).fetchall()
print(json.dumps([dict(row) for row in rows]))
"""


def read_records(path: Path | str, container: str | None = None) -> list[dict]:
    """Odczytuje istniejącą SQLite bez tworzenia bazy ani zmiany rekordów."""
    if container:
        result = subprocess.run(
            ["docker", "exec", container, "python", "-c", SQLITE_READER, str(path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return json.loads(result.stdout)
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro") as database:
        database.row_factory = sqlite3.Row
        rows = database.execute(
            "SELECT id, created_at, payload, prediction, probability, model_version "
            "FROM predictions ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def run_smoke(client, payload: dict, api_key: str, expected_mode: str, records=None) -> None:
    """Sprawdza API przez HTTP oraz nowy rekord odpowiadający udanej predykcji."""
    payload = PredictRequest.model_validate(payload).model_dump(by_alias=True)
    health_response = client.get("/healthz")
    health_response.raise_for_status()
    health = HealthResponse.model_validate(health_response.json(), strict=True)
    if health.persistence != expected_mode:
        raise ValueError(f"Oczekiwano persistence={expected_mode}, otrzymano {health.persistence}.")
    print(f"healthz OK: model={health.model_version}, persistence={health.persistence}")

    if expected_mode == "sql" and records is None:
        raise ValueError("Tryb sql wymaga --sqlite-path, opcjonalnie z --container.")
    before = records() if records else []
    previous_ids = {row["id"] for row in before}

    for headers in ({}, {"X-API-Key": api_key + "-invalid"}):
        response = client.post("/predict", json=payload, headers=headers)
        if response.status_code != 401:
            raise ValueError(f"Brak lub błędny token: oczekiwano 401, jest {response.status_code}.")
    if records and {row["id"] for row in records()} != previous_ids:
        raise ValueError("Odrzucone żądania zmieniły zawartość bazy.")
    print("Autoryzacja OK: brak i błędny token zwracają 401.")

    response = client.post("/predict", json=payload, headers={"X-API-Key": api_key})
    response.raise_for_status()
    result = PredictResponse.model_validate(response.json(), strict=True)
    if result.model_version != health.model_version:
        raise ValueError("Wersje modelu w healthz i predict są różne.")
    print("predict OK: etykieta, prawdopodobieństwo i wersja modelu poprawne.")

    if records:
        added = [row for row in records() if row["id"] not in previous_ids]
        if expected_mode == "disabled":
            if added:
                raise ValueError("Tryb disabled zapisał rekord.")
        else:
            matching = [
                row
                for row in added
                if json.loads(row["payload"]) == payload
                and row["prediction"] == result.prediction
                and math.isclose(row["probability"], result.probability, abs_tol=1e-12)
                and row["model_version"] == result.model_version
                and row["created_at"]
            ]
            if not matching:
                raise ValueError("Brak nowego rekordu zgodnego z odpowiedzią i wejściem.")
            print(f"SQLite OK: zapisano predykcję id={matching[0]['id']}.")
    print("SMOKE API OK")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--persistence", choices=["sql", "disabled"], default="sql")
    parser.add_argument(
        "--payload", type=Path, help="JSON wejścia; domyślnie pierwszy wiersz próbki CI"
    )
    parser.add_argument("--sqlite-path", help="plik SQLite na hoście lub w kontenerze")
    parser.add_argument("--container", help="nazwa kontenera, w którym odczytać SQLite")
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    api_key = os.environ.get("API_KEY")
    if not api_key:
        parser.error("Ustaw API_KEY w środowisku terminala.")
    if args.container and not args.sqlite_path:
        parser.error("--container wymaga --sqlite-path.")
    try:
        if args.payload:
            payload = json.loads(args.payload.read_text(encoding="utf-8"))
        else:
            import csv

            sample = Path(__file__).resolve().parents[1] / "data/01_raw/sample.csv"
            with sample.open(encoding="utf-8", newline="") as stream:
                row = next(csv.DictReader(stream))
            payload = {
                field.alias: int(row[field.alias]) for field in PredictRequest.model_fields.values()
            }
        records = None
        if args.sqlite_path:
            records = partial(read_records, args.sqlite_path, args.container)
        with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=args.timeout) as client:
            run_smoke(client, payload, api_key, args.persistence, records)
    except (
        OSError,
        ValueError,
        StopIteration,
        httpx.HTTPError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as error:
        print(f"SMOKE API FAILED: {type(error).__name__}", file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError):
            print(error.stderr.strip(), file=sys.stderr)
        elif isinstance(error, ValueError):
            print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
