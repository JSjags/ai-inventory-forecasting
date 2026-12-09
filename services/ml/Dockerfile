# syntax=docker/dockerfile:1
# NOT YET BUILT on the scaffold machine (no Docker available). First job of epic E00: `make up` and fix.
# Serving image installs base dependencies only. E05/E07 add the `forecast` and `nlp` extras when models ship.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY pyproject.toml ./
COPY app ./app
COPY pipelines ./pipelines
RUN pip install --no-cache-dir .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
