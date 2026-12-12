# A imagem do Gerador de Anúncios: a interface em app/, só com o grupo ui, sem o
# projeto. Construída a partir da raiz do repositório:
#   docker build -f docker/ui.Dockerfile -t pet-adoption-ui .

# Estágio 1: o ambiente virtual com as dependências da interface, instaladas pelo uv.
# A base e o uv são os da imagem da API: python:3.12-slim-trixie e uv:0.12.22
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder

COPY --from=ghcr.io/astral-sh/uv:0.12.22@sha256:f513a91fc62fe7c17567eee97230dd198e43edb8a9fbecca843714a4358fe1bc /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# só o grupo ui: sem o projeto, e por isso sem o scikit-learn e o MLflow
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --only-group ui

# Estágio 2: a imagem final, com o ambiente e os arquivos da interface.
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# a data do dia, passada pelo CI e pelo deploy: a camada seguinte é refeita uma
# vez por dia, e não reaproveitada do cache, para as correções do Debian
# entrarem no mesmo dia
ARG APT_DATE
# as correções de segurança do Debian publicadas depois da imagem base
RUN apt-get update && apt-get upgrade --yes && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app app

WORKDIR /app
COPY --from=builder /app/.venv .venv
# a interface, a configuração dela e a do servidor do Streamlit, lida na pasta
# em que ele é executado
COPY app/ app/
COPY configs/listing_generator.yaml configs/listing_template.j2 configs/
COPY .streamlit/ .streamlit/
ENV PATH="/app/.venv/bin:$PATH"
# atende na rede do container, e não só no 127.0.0.1 dele, como fixa o
# .streamlit/config.toml para quem roda a página fora do container
ENV STREAMLIT_SERVER_ADDRESS=0.0.0.0
USER app

EXPOSE 8501
# a sonda de saúde do servidor do Streamlit
HEALTHCHECK --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=2)"]
CMD ["streamlit", "run", "app/listing_generator.py"]
