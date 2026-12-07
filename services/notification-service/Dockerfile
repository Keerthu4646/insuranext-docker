# syntax=docker/dockerfile:1.7
# Build from the repository root:
#   docker build -f services/notification-service/Dockerfile -t ghcr.io/<org>/insurance/notification-service:<tag> .
ARG PYTHON_IMAGE=python:3.12-slim

FROM ${PYTHON_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY libs/insurance_common ./libs/insurance_common
COPY services/notification-service/requirements.txt ./requirements.txt
RUN pip install --prefix=/install ./libs/insurance_common -r requirements.txt

FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="notification-service" org.opencontainers.image.source="insurance-platform"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 RUN_MIGRATIONS=true SERVICE_NAME=notification-service
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home-dir /app app \
 && mkdir -p /app/data && chown app:app /app/data
COPY --from=build /install /usr/local
WORKDIR /app
COPY --chown=app:app services/notification-service/alembic.ini ./
COPY --chown=app:app services/notification-service/migrations ./migrations
COPY --chown=app:app services/notification-service/app ./app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).status == 200 else 1)"
# Migrations run here for docker compose; in Kubernetes a Helm pre-upgrade Job runs them (RUN_MIGRATIONS=false).
CMD ["sh", "-c", "if [ \"$RUN_MIGRATIONS\" = true ]; then alembic upgrade head; fi && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
