FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY constraints.txt ./
COPY requirements/api.txt requirements/
RUN pip install -r requirements/api.txt -c constraints.txt \
    && pip check

COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-deps . \
    && rm -rf build

COPY data/06_models/production/ data/06_models/production/

RUN useradd --create-home --uid 10001 api \
    && mkdir -p data/db \
    && chown api data/db
USER api

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn asi_project.api.app:create_app_from_settings --factory --host 0.0.0.0 --port \"$PORT\""]
