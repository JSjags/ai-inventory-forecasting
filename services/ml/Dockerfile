# syntax=docker/dockerfile:1
# Serving image installs base dependencies only from pinned uv.lock (ADR-013).
# E05/E07 add the `forecast` and `nlp` extras when models ship.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy
WORKDIR /srv
RUN pip install --no-cache-dir uv==0.13.15
COPY pyproject.toml uv.lock ./
COPY app ./app
COPY pipelines ./pipelines
RUN uv sync --frozen --no-dev --no-editable
ENV PATH="/srv/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
