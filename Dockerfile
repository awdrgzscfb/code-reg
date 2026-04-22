FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_HOST=0.0.0.0 \
    APP_PORT=5001

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt && \
    pip install gunicorn

COPY . /app

RUN mkdir -p /app/data /app/logs

EXPOSE 5001

CMD ["gunicorn", "-w", "2", "-k", "gthread", "--threads", "8", "--timeout", "180", "--bind", "0.0.0.0:5001", "app:app"]
