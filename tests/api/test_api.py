"""Testy API: lekki model sklearn zamiast modelu produkcyjnego i tymczasowa SQLite.

Nie wymagają W&B, AutoGluona ani pełnych danych, więc działają także w CI.
"""

import json
import logging

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from asi_project.api import app as app_module
from asi_project.api.app import create_app, create_app_from_settings
from asi_project.api.repository import (
    DisabledPredictionRepository,
    PredictionRecord,
    SqlPredictionRepository,
)
from asi_project.api.schemas import PredictResponse
from asi_project.api.settings import Settings
from asi_project.model import build_baseline_pipeline
from asi_project.model_package import build_metadata, save_model_package

API_KEY = "test-api-key"
MODEL_NAME = "test_logreg"
RUN_ID = "test-run"
MODEL_VERSION = f"{MODEL_NAME}:{RUN_ID}"

NUMERIC_FEATURES = [
    "Call Failure",
    "Subscription Length",
    "Seconds of Use",
    "Frequency of use",
    "Frequency of SMS",
    "Distinct Called Numbers",
]
CATEGORICAL_FEATURES = ["Complains", "Tariff Plan", "Status", "Age Group", "Charge Amount"]

VALID_PAYLOAD = {
    "Call Failure": 3,
    "Subscription Length": 38,
    "Seconds of Use": 4370,
    "Frequency of use": 71,
    "Frequency of SMS": 5,
    "Distinct Called Numbers": 17,
    "Complains": 0,
    "Tariff Plan": 1,
    "Status": 1,
    "Age Group": 3,
    "Charge Amount": 0,
}


def _training_frame(rows: int = 40) -> tuple[pd.DataFrame, pd.Series]:
    frame = pd.DataFrame(
        {
            "Call Failure": [i % 5 for i in range(rows)],
            "Subscription Length": [10 + i for i in range(rows)],
            "Seconds of Use": [100 * i for i in range(rows)],
            "Frequency of use": [2 * i for i in range(rows)],
            "Frequency of SMS": [i % 7 for i in range(rows)],
            "Distinct Called Numbers": [i % 11 for i in range(rows)],
            "Complains": [i % 2 for i in range(rows)],
            "Tariff Plan": [1 + i % 2 for i in range(rows)],
            "Status": [1 + (i // 2) % 2 for i in range(rows)],
            "Age Group": [1 + i % 5 for i in range(rows)],
            "Charge Amount": [i % 11 for i in range(rows)],
        }
    )
    target = pd.Series([i % 2 for i in range(rows)], name="Churn")
    return frame, target


@pytest.fixture(scope="module")
def model_path(tmp_path_factory):
    """Pakiet modelu w tym samym formacie co produkcyjny, ale z lekkim modelem sklearn."""
    frame, target = _training_frame()
    model = build_baseline_pipeline(NUMERIC_FEATURES, CATEGORICAL_FEATURES).fit(frame, target)
    metadata = build_metadata(
        model_name=MODEL_NAME,
        framework="sklearn",
        numeric_features=NUMERIC_FEATURES,
        categorical_features=CATEGORICAL_FEATURES,
        target="Churn",
        positive_class="1",
        metrics={"recall": 1.0},
        git_sha="0" * 40,
        data_fingerprint="f" * 64,
        experiment_id=RUN_ID,
    )
    return save_model_package(model, metadata, tmp_path_factory.mktemp("model") / "package")


@pytest.fixture
def database_url(tmp_path):
    return f"sqlite:///{(tmp_path / 'predictions.db').as_posix()}"


@pytest.fixture
def sql_repository(database_url):
    repository = SqlPredictionRepository(database_url)
    yield repository
    repository.engine.dispose()


@pytest.fixture
def sql_client(model_path, sql_repository):
    with TestClient(create_app(model_path, API_KEY, sql_repository)) as client:
        yield client


@pytest.fixture
def disabled_client(model_path):
    with TestClient(create_app(model_path, API_KEY, DisabledPredictionRepository())) as client:
        yield client


def _predict(client, payload=None, key=API_KEY):
    headers = {} if key is None else {"X-API-Key": key}
    body = VALID_PAYLOAD if payload is None else payload
    return client.post("/predict", json=body, headers=headers)


def test_healthz_works_without_token(sql_client):
    response = sql_client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "model_version": MODEL_VERSION,
        "persistence": "sql",
    }


def test_healthz_reports_disabled_mode(disabled_client):
    response = disabled_client.get("/healthz")

    assert response.status_code == 200
    assert response.json()["persistence"] == "disabled"


def test_predict_returns_valid_response(sql_client):
    response = _predict(sql_client)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"prediction", "probability", "model_version"}
    parsed = PredictResponse.model_validate(body)
    assert parsed.prediction in (0, 1)
    assert 0.0 <= parsed.probability <= 1.0
    assert parsed.model_version == MODEL_VERSION


def test_predict_is_deterministic(sql_client):
    assert _predict(sql_client).json() == _predict(sql_client).json()


@pytest.mark.parametrize(
    "key",
    [None, "", "wrong-key", API_KEY.upper()],
    ids=["brak", "pusty", "zly", "wielkosc-liter"],
)
def test_predict_rejects_missing_or_wrong_token(sql_client, sql_repository, key):
    response = _predict(sql_client, key=key)

    assert response.status_code == 401
    assert sql_repository.count() == 0


@pytest.mark.parametrize(
    "payload",
    [
        {k: v for k, v in VALID_PAYLOAD.items() if k != "Complains"},
        {**VALID_PAYLOAD, "Seconds of Use": "dużo"},
        {**VALID_PAYLOAD, "Call Failure": "3"},
        {**VALID_PAYLOAD, "Call Failure": 2.5},
        {**VALID_PAYLOAD, "Call Failure": -1},
        {**VALID_PAYLOAD, "Complains": 2},
        {**VALID_PAYLOAD, "Age Group": 0},
        {**VALID_PAYLOAD, "Churn": 1},
        {},
    ],
    ids=[
        "brak-pola",
        "tekst-zamiast-liczby",
        "liczba-jako-tekst",
        "float-zamiast-int",
        "ujemna-wartosc",
        "poza-zakresem",
        "kategoria-spoza-zakresu",
        "dodatkowe-pole-target",
        "puste-zadanie",
    ],
)
def test_predict_rejects_invalid_input_with_422(sql_client, sql_repository, payload):
    response = _predict(sql_client, payload=payload)

    assert response.status_code == 422
    assert sql_repository.count() == 0


def test_predict_rejects_non_json_body(sql_client):
    response = sql_client.post(
        "/predict",
        content="to nie jest json",
        headers={"X-API-Key": API_KEY, "Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_sql_mode_saves_prediction_record(sql_client, sql_repository):
    response = _predict(sql_client)

    assert response.status_code == 200
    assert sql_repository.count() == 1
    with Session(sql_repository.engine) as session:
        record = session.scalars(select(PredictionRecord)).one()
    body = response.json()
    assert record.payload == VALID_PAYLOAD
    assert record.prediction == body["prediction"]
    assert record.probability == pytest.approx(body["probability"])
    assert record.model_version == MODEL_VERSION
    assert record.created_at is not None


def test_sql_mode_saves_every_prediction(sql_client, sql_repository):
    for _ in range(3):
        assert _predict(sql_client).status_code == 200

    assert sql_repository.count() == 3


def test_disabled_mode_predicts_without_saving(disabled_client):
    response = _predict(disabled_client)

    assert response.status_code == 200
    assert PredictResponse.model_validate(response.json()).model_version == MODEL_VERSION


def test_model_is_loaded_once(model_path, monkeypatch):
    calls = []
    original = app_module.load_model_package

    def counting_load(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(app_module, "load_model_package", counting_load)
    app = create_app(model_path, API_KEY, DisabledPredictionRepository())

    assert calls == []
    with TestClient(app) as client:
        client.get("/healthz")
        for _ in range(3):
            assert _predict(client).status_code == 200

    assert calls == [model_path]


def test_each_prediction_logs_one_json_line(sql_client, caplog):
    caplog.set_level(logging.INFO, logger="asi_project.api")

    body = _predict(sql_client).json()

    lines = [r.getMessage() for r in caplog.records if r.name == "asi_project.api"]
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["event"] == "prediction"
    assert entry["model_version"] == MODEL_VERSION
    assert entry["prediction"] == body["prediction"]
    assert entry["persistence"] == "sql"
    assert entry["latency_ms"] >= 0
    assert API_KEY not in lines[0]


def test_rejected_requests_are_not_logged_as_predictions(sql_client, caplog):
    caplog.set_level(logging.INFO, logger="asi_project.api")

    _predict(sql_client, key="wrong-key")
    _predict(sql_client, payload={})

    assert [r for r in caplog.records if r.name == "asi_project.api"] == []


def test_app_from_settings_in_sql_mode_creates_database(model_path, tmp_path):
    db_file = tmp_path / "volume" / "predictions.db"
    settings = Settings(
        api_key=API_KEY,
        model_path=model_path,
        persistence="sql",
        database_url=f"sqlite:///{db_file.as_posix()}",
    )

    app = create_app_from_settings(settings)
    with TestClient(app) as client:
        assert client.get("/healthz").json()["persistence"] == "sql"
        assert _predict(client).status_code == 200

    assert db_file.is_file()
    assert app.state.repository.count() == 1
    app.state.repository.engine.dispose()


def test_app_from_settings_in_disabled_mode_does_not_touch_database(model_path, tmp_path):
    db_file = tmp_path / "volume" / "predictions.db"
    settings = Settings(
        api_key=API_KEY,
        model_path=model_path,
        persistence="disabled",
        database_url=f"sqlite:///{db_file.as_posix()}",
    )

    with TestClient(create_app_from_settings(settings)) as client:
        assert client.get("/healthz").json()["persistence"] == "disabled"
        assert _predict(client).status_code == 200

    assert not db_file.exists()


def test_settings_require_api_key(monkeypatch, tmp_path):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError, match="api_key"):
        Settings()
