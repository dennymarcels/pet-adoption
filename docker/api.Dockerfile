# A imagem da API: o pacote com o extra serving, sem os grupos de dependências.
# Construída a partir da raiz do repositório:
#   docker build -f docker/api.Dockerfile -t pet-adoption-api .

# Estágio 1: o ambiente virtual com as dependências e o projeto, instalados pelo uv.
# A base é a imagem oficial do Python, na versão do .python-version, enxuta
# (slim) e no Debian 13 (trixie), fixada pelo digest: python:3.12-slim-trixie
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder

# o uv, copiado da imagem oficial, na versão do required-version: uv:0.12.22
COPY --from=ghcr.io/astral-sh/uv:0.12.22@sha256:f513a91fc62fe7c17567eee97230dd198e43edb8a9fbecca843714a4358fe1bc /uv /bin/uv

# compila o bytecode, para a API subir mais rápido; copia os pacotes do cache,
# que só existe durante a construção; e usa o Python da imagem, sem baixar outro
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# as dependências numa camada antes da do código, que muda mais: uma mudança no
# código não as reinstala. Só o uv.lock e o pyproject.toml, montados, sem o
# projeto; o cache do uv montado fica fora da imagem
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-default-groups --extra serving

# o projeto: os arquivos que o uv_build lê, o código e a configuração versionada
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src/ src/
COPY configs/ configs/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --extra serving

# Estágio 2: a imagem final, só com o ambiente e o código, sem o uv.
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# a data do dia, passada pelo CI e pelo deploy: a camada seguinte é refeita uma
# vez por dia, e não reaproveitada do cache, para as correções do Debian
# entrarem no mesmo dia
ARG APT_DATE
# as correções de segurança do Debian publicadas depois da imagem base
RUN apt-get update && apt-get upgrade --yes && rm -rf /var/lib/apt/lists/*

# o processo roda com um usuário sem privilégios, de UID fixo
RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app app

# o ambiente e o código pertencem ao root: o processo os lê, mas não os altera
COPY --from=builder /app /app
# a pasta dos registros em arquivo, a única do usuário app: o volume montado
# nela nasce com o mesmo dono
RUN mkdir /app/logs && chown app:app /app/logs
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH"
# o cliente do MLflow sem enviar dados de uso, com os registros no formato do
# projeto, como no justfile, e sem a barra de progresso dos downloads, que sairia
# no meio dos registros
ENV MLFLOW_DISABLE_TELEMETRY=true \
    MLFLOW_CONFIGURE_LOGGING=false \
    MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR=false
USER app

EXPOSE 8000
# saudável quando o modelo está carregado; a imagem enxuta não tem o curl
HEALTHCHECK --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)"]
CMD ["pet-adoption", "serve", "--host", "0.0.0.0"]
