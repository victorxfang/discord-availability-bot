FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DB_PATH=/app/data/avail.db

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin bot
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml ./
COPY bot ./bot
COPY tests ./tests

RUN mkdir -p /app/data && chown -R 10001:10001 /app
USER 10001

CMD ["python", "-m", "bot.main"]
