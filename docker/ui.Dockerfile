FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8501

WORKDIR /app

COPY ui/requirements.txt ui/requirements.txt
RUN pip install -r ui/requirements.txt \
    && pip check

COPY ui/app.py ui/app.py

RUN useradd --create-home --uid 10002 ui
USER ui

EXPOSE 8501
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/_stcore/health', timeout=2)"
CMD ["sh", "-c", "exec python -m streamlit run ui/app.py --server.address=0.0.0.0 --server.port=\"$PORT\" --server.headless=true --browser.gatherUsageStats=false"]
