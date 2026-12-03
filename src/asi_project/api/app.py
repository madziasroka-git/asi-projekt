"""Aplikacja API korzystająca z zapisanego pakietu modelu."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from asi_project.api.repository import PredictionRepository, create_repository
from asi_project.api.schemas import HealthResponse, PredictRequest, PredictResponse
from asi_project.api.settings import Settings
from asi_project.model_package import load_model_package, predict

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


def create_app(
    model_path: Path,
    api_key: str,
    repository: PredictionRepository,
) -> FastAPI:
    """Tworzy aplikację korzystającą ze wskazanego pakietu modelu."""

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
        return response

    return app


def create_app_from_settings(settings: Settings | None = None) -> FastAPI:
    """Tworzy aplikację z konfiguracji env (uvicorn --factory)."""
    settings = settings or Settings()
    repository = create_repository(settings.persistence, settings.database_url)
    return create_app(settings.model_path, settings.api_key, repository)
