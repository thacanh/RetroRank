FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TORCH_FORCE_WEIGHTS_ONLY_LOAD=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /srv/live-model
RUN apt-get update -qq && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY live_model/requirements.lock live_model/requirements-rerank.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock -r requirements-rerank.lock
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends libcairo2 libfontconfig1 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd --system retrorank && useradd --system --gid retrorank retrorank
COPY backend/app/live_targets.py live_model/unimol_encoder.py live_model/reranker.py live_model/server.py ./
USER retrorank
RUN python -c "import server"
CMD ["python", "server.py"]
