"""Smoke musi wykrywać brak zapisu i błędny kontrakt działającej usługi."""

import importlib.util
import json
from contextlib import nullcontext

import httpx
import pytest


@pytest.fixture
def smoke(repo_root):
    spec = importlib.util.spec_from_file_location("smoke_api", repo_root / "scripts/smoke_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def payload():
    return {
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


@pytest.mark.parametrize(
    ("mode", "persist", "probability", "succeeds"),
    [
        ("sql", True, 0.8, True),
        ("sql", False, 0.8, False),
        ("sql", True, 1.5, False),
        ("disabled", False, 0.8, True),
        ("disabled", True, 0.8, False),
    ],
)
def test_smoke_checks_response_and_database(smoke, payload, mode, persist, probability, succeeds):
    rows = []

    def handle(request):
        if request.url.path == "/healthz":
            return httpx.Response(
                200, json={"status": "ok", "model_version": "test:v1", "persistence": mode}
            )
        if request.headers.get("X-API-Key") != "test-key":
            return httpx.Response(401)
        if persist:
            rows.append(
                {
                    "id": 1,
                    "created_at": "2026-12-13T12:00:00",
                    "payload": json.dumps(payload),
                    "prediction": 1,
                    "probability": probability,
                    "model_version": "test:v1",
                }
            )
        return httpx.Response(
            200, json={"prediction": 1, "probability": probability, "model_version": "test:v1"}
        )

    with httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test") as client:
        if succeeds:
            smoke.run_smoke(client, payload, "test-key", mode, lambda: list(rows))
        else:
            with pytest.raises(ValueError):
                smoke.run_smoke(client, payload, "test-key", mode, lambda: list(rows))


def test_read_records_does_not_create_missing_database(smoke, tmp_path):
    import sqlite3

    missing = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        smoke.read_records(missing)
    assert not missing.exists()


def test_cli_preserves_linux_database_path_on_windows(smoke, payload, tmp_path, monkeypatch):
    payload_file = tmp_path / "input.json"
    payload_file.write_text(json.dumps(payload), encoding="utf-8")
    path = "/app/data/db/predictions.db"
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setattr(
        "sys.argv",
        [
            "smoke_api.py",
            "--container",
            "test-api",
            "--sqlite-path",
            path,
            "--payload",
            str(payload_file),
        ],
    )
    observed = []
    monkeypatch.setattr(
        smoke, "read_records", lambda db, container: observed.append((db, container))
    )
    monkeypatch.setattr(smoke, "run_smoke", lambda client, body, key, mode, records: records())
    monkeypatch.setattr(smoke.httpx, "Client", lambda **kwargs: nullcontext(object()))
    assert smoke.main() == 0
    assert observed == [(path, "test-api")]
