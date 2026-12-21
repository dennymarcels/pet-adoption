#!/usr/bin/env bash
# O começo de cada treino na nuvem, no Cloud Run Job que o worker do Prefect
# cria: clona o repositório, aponta o DVC para o bucket e roda a execução do
# fluxo dentro do ambiente do projeto, o da imagem, com as dependências do
# uv.lock.
#
# As variáveis vêm do work pool (infra/configure.sh): o repositório
# (GITHUB_REPOSITORY), o token do GitHub (GH_TOKEN, um segredo), o remoto do
# DVC (DVC_REMOTE_URL) e a execução (PREFECT__FLOW_RUN_ID, do worker).

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

# o Git usa o token da CLI do GitHub, sem ele no endereço do repositório
gh auth setup-git
git clone --quiet "https://github.com/$GITHUB_REPOSITORY.git" pet-adoption
cd pet-adoption
# o autor dos commits do fluxo: a equipe, como nos arquivos do projeto
git config user.name "Equipe pet-adoption"
git config user.email "pet-adoption@example.com"

# o projeto no ambiente da imagem, que já tem as dependências da versão: o uv
# só instala o projeto e o que o uv.lock da main mudou desde a imagem, sem
# atualizar o uv.lock, com os grupos que os fluxos usam (os da imagem)
uv sync --frozen --all-extras --no-default-groups --group orch --group pipeline --quiet
# os comandos seguintes usam o ambiente como está (--no-sync): o uv run
# instalaria os grupos padrão, com as ferramentas de desenvolvimento
# o remoto do DVC é o bucket, só neste clone: o .dvc/config versionado não muda
uv run --no-sync dvc remote add --local --default cloud "$DVC_REMOTE_URL"

# a execução do fluxo, com o Python e os comandos do ambiente do projeto
exec uv run --no-sync prefect flow-run execute
