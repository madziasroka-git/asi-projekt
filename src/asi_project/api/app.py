"""Aplikacja API korzystająca z zapisanego pakietu modelu."""

import json
import logging
import secrets
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from asi_project.api.repository import PredictionRepository, create_repository
from asi_project.api.schemas import HealthResponse, PredictRequest, PredictResponse
from asi_project.api.settings import Settings
from asi_project.model_package import load_model_package, predict

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)
logger = logging.getLogger("asi_project.api")


def _configure_logging() -> None:
    """Logi predykcji jako surowe linie JSON na stdout (Docker, później Cloud Logging)."""
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def create_app(
    model_path: Path,
    api_key: str,
    repository: PredictionRepository,
) -> FastAPI:
    """Tworzy aplikację korzystającą ze wskazanego pakietu modelu."""
    _configure_logging()

    def require_api_key(key: str | None = Security(API_KEY_HEADER)) -> None:
        if key is None or not secrets.compare_digest(key, api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Brak lub niepoprawny API_KEY.",
            )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.model_package = load_model_package(model_path)
        try:
            yield
        finally:
            del app.state.model_package

    app = FastAPI(title="Iranian Churn API", lifespan=lifespan)
    app.state.repository = repository

    @app.get("/healthz", response_model=HealthResponse)
    def healthz() -> HealthResponse:
        """Zwraca status usługi, wersję modelu i tryb persistence."""
        metadata = app.state.model_package.metadata
        run_id = metadata.get("experiment_id", metadata["git_sha"])

        return HealthResponse(
            model_version=f"{metadata['model_name']}:{run_id}",
            persistence=repository.mode,
        )

    @app.post(
        "/predict",
        response_model=PredictResponse,
        dependencies=[Depends(require_api_key)],
    )
    def predict_endpoint(body: PredictRequest) -> PredictResponse:
        """Wykonuje predykcję dla jednego klienta."""
        started = time.perf_counter()
        package = app.state.model_package

        data = pd.DataFrame([body.model_dump(by_alias=True)])
        result = predict(package, data)
        row = result.iloc[0]

        metadata = package.metadata
        run_id = metadata.get("experiment_id", metadata["git_sha"])
        model_version = f"{metadata['model_name']}:{run_id}"

        response = PredictResponse(
            prediction=int(row["prediction"]),
            probability=float(row["probability"]),
            model_version=model_version,
        )
        repository.save(
            payload=body.model_dump(by_alias=True),
            prediction=response.prediction,
            probability=response.probability,
            model_version=response.model_version,
        )
        logger.info(
            json.dumps(
                {
                    "event": "prediction",
                    "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                    "model_version": response.model_version,
                    "prediction": response.prediction,
                    "probability": round(response.probability, 6),
                    "persistence": repository.mode,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                },
                ensure_ascii=False,
            )
        )
        return response

    return app


def create_app_from_settings(settings: Settings | None = None) -> FastAPI:
    """Tworzy aplikację z konfiguracji env (uvicorn --factory)."""
    settings = settings or Settings()
    repository = create_repository(settings.persistence, settings.database_url)
    return create_app(settings.model_path, settings.api_key, repository)
