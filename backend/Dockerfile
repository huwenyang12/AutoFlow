
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai

WORKDIR /opt/autoflow/backend

RUN groupadd --gid 10001 autoflow \
    && useradd --uid 10001 --gid 10001 --create-home autoflow \
    && mkdir -p /opt/autoflow/storage/emails \
                /opt/autoflow/storage/reports \
                /opt/autoflow/storage/logs \
    && chown -R autoflow:autoflow /opt/autoflow/storage

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .

USER autoflow

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
