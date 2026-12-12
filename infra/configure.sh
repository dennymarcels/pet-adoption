#!/usr/bin/env bash
# Configura a aplicação do pet-adoption no Google Cloud, depois do terraform
# apply: o que não é um recurso da nuvem e fica fora do Terraform. Hoje, os
# usuários do MLflow, com as senhas dos segredos que o Terraform grava: a do
# administrador, que só vale na primeira subida do servidor, e a da API, que só
# lê o registro.
#
# Uso, da raiz do repositório, com a CLI gcloud autenticada na sua conta:
#   PROJECT_ID=<seu-projeto> bash infra/configure.sh
#
# Ao contrário dos scripts dos Capítulos 5.1 e 5.2, este pode rodar de novo:
# ele confere o que já existe e só acerta o que difere dos segredos.

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

# --- As variáveis -------------------------------------------------------------

: "${PROJECT_ID:?Defina PROJECT_ID com o ID do seu projeto do Google Cloud.}"
REGION="${REGION:-southamerica-east1}"

# todo comando gcloud usa o projeto e conta na cota dele, sem mudar a CLI
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
export CLOUDSDK_BILLING_QUOTA_PROJECT="$PROJECT_ID"

MLFLOW_URL="$(gcloud run services describe pet-adoption-mlflow --region="$REGION" --format='value(status.url)')"

# lê a versão mais recente de um segredo, ou a anterior a ela (previous)
secret() {
    if [[ "${2:-}" == previous ]]; then
        local version
        version="$(gcloud secrets versions list "$1" --filter=state=enabled \
            --sort-by=~createTime --limit=2 --format='value(name)' | tail -n 1)"
        gcloud secrets versions access "$version" --secret="$1"
    else
        gcloud secrets versions access latest --secret="$1"
    fi
}

# chama a API de usuários do MLflow com o usuário e a senha dados
mlflow_api() {
    local method="$1" path="$2" credentials="$3" body="${4:-}"
    curl --fail --silent --show-error --output /dev/null --request "$method" \
        --user "$credentials" ${body:+--json "$body"} "$MLFLOW_URL/api/$path"
}

# --- O administrador do MLflow ------------------------------------------------

# o servidor cria o admin na primeira subida, com a senha do segredo; depois, a
# senha fica no banco do MLflow. Se o segredo ganhou uma versão nova (a
# importação dos recursos dos scripts grava uma), a senha do banco é a da
# versão anterior: o admin entra com ela e passa a usar a nova. A primeira
# chamada espera o servidor subir
echo "Conferindo o administrador do MLflow..."
ADMIN_PASSWORD="$(secret mlflow-admin-password)"
if curl --fail --silent --output /dev/null --user "admin:$ADMIN_PASSWORD" \
    "$MLFLOW_URL/api/2.0/mlflow/users/current"; then
    echo "A senha do administrador já é a do segredo."
else
    PREVIOUS_PASSWORD="$(secret mlflow-admin-password previous)"
    mlflow_api PATCH 2.0/mlflow/users/update-password "admin:$PREVIOUS_PASSWORD" \
        "{\"username\": \"admin\", \"password\": \"$ADMIN_PASSWORD\", \"current_password\": \"$PREVIOUS_PASSWORD\"}"
    echo "A senha do administrador foi trocada pela do segredo."
fi
ADMIN="admin:$ADMIN_PASSWORD"

# --- O usuário da API ---------------------------------------------------------

# com a permissão padrão, só lê o registro: criado, se não existe, ou com a
# senha acertada com a do segredo
echo "Conferindo o usuário da API no MLflow..."
API_PASSWORD="$(secret mlflow-api-password)"
API_USER="{\"username\": \"pet-adoption-api\", \"password\": \"$API_PASSWORD\"}"
if curl --fail --silent --output /dev/null --user "$ADMIN" \
    "$MLFLOW_URL/api/2.0/mlflow/users/get?username=pet-adoption-api"; then
    mlflow_api PATCH 2.0/mlflow/users/update-password "$ADMIN" "$API_USER"
    echo "A senha do usuário da API foi acertada com a do segredo."
else
    mlflow_api POST 2.0/mlflow/users/create "$ADMIN" "$API_USER"
    echo "O usuário da API foi criado."
fi

echo
echo "Pronto. O MLflow está em $MLFLOW_URL, com o usuário admin e a senha que este comando mostra:"
echo "  gcloud secrets versions access latest --secret=mlflow-admin-password --project=$PROJECT_ID"
