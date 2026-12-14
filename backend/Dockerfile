FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/retrorank
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends --only-upgrade libzstd1 \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
RUN groupadd --system retrorank && useradd --system --gid retrorank retrorank \
    && install -d -o retrorank -g retrorank /artifacts
COPY backend/alembic.ini .
COPY backend/alembic ./alembic
COPY backend/app ./app
USER retrorank
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]

FROM runtime AS test
USER root
COPY backend/requirements-test.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements-test.lock
COPY backend/pyproject.toml .
COPY backend/tests ./tests
USER retrorank

FROM runtime AS production
USER root
RUN pip uninstall --yes pip
USER retrorank
