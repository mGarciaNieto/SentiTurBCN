FROM python:3.12-slim

WORKDIR /app

# CPU-only PyTorch: same image on every machine and no CUDA libraries.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
RUN pip install --no-cache-dir '.[nlp]'

# Model and numba (UMAP) caches, kept in a volume and writable by any user.
ENV HF_HOME=/cache NUMBA_CACHE_DIR=/cache/numba
RUN mkdir /cache && chmod 777 /cache

CMD ["python", "-m", "sentiturbcn.embeddings", "--help"]
