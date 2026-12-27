# API et worker de calcul (même image, commandes différentes : render.yaml).
FROM ghcr.io/astral-sh/uv:0.14-python3.14-trixie-slim
# Mêmes bibliothèques que la CI : WeasyPrint (Pango), puis le mailleur Gmsh.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
      libgl1 libglu1-mesa libxcursor1 libxft2 libxinerama1 libxrender1 libxi6 libgomp1 \
  && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY apps/api apps/api
RUN uv sync --locked --no-dev && useradd --system app
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
CMD ["sh", "-c", "exec uvicorn industria_api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
