FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TORCH_FORCE_WEIGHTS_ONLY_LOAD=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /srv/retrorank
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends --only-upgrade libzstd1 \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.lock backend/requirements-worker.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock -r requirements-worker.lock \
    && pip uninstall --yes pip
RUN groupadd --system retrorank && useradd --system --gid retrorank retrorank
COPY backend/app ./app
USER retrorank
CMD ["python", "-m", "app.worker.main"]
