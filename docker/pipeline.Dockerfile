# A imagem dos treinos na nuvem: cada execução do fluxo roda num Cloud Run Job
# com ela. A imagem não traz o projeto: o script run-flow.sh clona o
# repositório e instala as dependências travadas no começo de cada execução, e
# o treino roda sempre o código da branch main do momento. Publicada pelo
# workflow Deploy a cada versão, construída a partir da raiz do repositório:
#   docker build -f docker/pipeline.Dockerfile -t pet-adoption-pipeline .

# a imagem oficial do Python, a mesma da API: python:3.12-slim-trixie
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# o uv, copiado da imagem oficial, na versão do required-version: uv:0.12.22
COPY --from=ghcr.io/astral-sh/uv:0.12.22@sha256:f513a91fc62fe7c17567eee97230dd198e43edb8a9fbecca843714a4358fe1bc /uv /bin/uv

# a data do dia, passada pelo CI e pelo deploy: a camada seguinte é refeita uma
# vez por dia, e não reaproveitada do cache, para as correções do Debian
# entrarem no mesmo dia
ARG APT_DATE
# as correções de segurança do Debian publicadas depois da imagem base, como
# nas imagens da API e da interface; o Git, para clonar o repositório e
# registrar os dados, e a CLI do GitHub, para abrir o pull request
RUN apt-get update \
    && apt-get upgrade --yes \
    && apt-get install --yes --no-install-recommends git gh ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# o uv copia os pacotes para o ambiente, em vez de ligá-los ao cache: o cache
# não sobrevive à execução
ENV UV_LINK_MODE=copy

COPY docker/run-flow.sh /usr/local/bin/run-flow

# o treino roda com um usuário sem privilégios, como a API e a interface, com
# a pasta de trabalho, onde o repositório é clonado, e a pasta pessoal (o cache
# do uv e a configuração do Git) dele
RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app --create-home app \
    && mkdir /work \
    && chown app:app /work
USER app
WORKDIR /work
CMD ["run-flow"]
