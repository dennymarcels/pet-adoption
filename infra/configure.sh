#!/usr/bin/env bash
# Configura a aplicação do pet-adoption no Google Cloud, depois do terraform
# apply: o que não é um recurso da nuvem e fica fora do Terraform. Os usuários
# do MLflow, com as senhas dos segredos que o Terraform grava (a do
# administrador, que só vale na primeira subida do servidor; a da API, que só
# lê o registro; a do treino, que registra as avaliações e promove as versões;
# e a do monitoramento, que lê o modelo e grava no experimento dele); os
# usuários do banco das predições, pelo Job da migração; os valores dos tokens
# do GitHub, que o Terraform não guarda; e o work pool do Prefect, que diz como
# cada fluxo roda.
#
# Uso, da raiz do repositório, com a CLI gcloud autenticada na sua conta:
#   PROJECT_ID=<seu-projeto> GITHUB_REPOSITORY=<seu-usuario>/pet-adoption bash infra/configure.sh
# Na primeira vez, com os tokens fine-grained do GitHub, só deste repositório:
# o do treino, com a escrita no conteúdo e nos pull requests, em
# GITHUB_TOKEN=<o-token>, e o do monitoramento, só com a leitura do conteúdo,
# em GITHUB_READ_TOKEN=<o-token>.
#
# Ao contrário dos scripts dos Capítulos 5.1 e 5.2, este pode rodar de novo:
# ele confere o que já existe e só acerta o que difere dos segredos.

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

# --- As variáveis -------------------------------------------------------------

: "${PROJECT_ID:?Defina PROJECT_ID com o ID do seu projeto do Google Cloud.}"
: "${GITHUB_REPOSITORY:?Defina GITHUB_REPOSITORY com <seu-usuario>/pet-adoption.}"
REGION="${REGION:-southamerica-east1}"

# todo comando gcloud usa o projeto e conta na cota dele, sem mudar a CLI
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
export CLOUDSDK_BILLING_QUOTA_PROJECT="$PROJECT_ID"

MLFLOW_URL="$(gcloud run services describe pet-adoption-mlflow --region="$REGION" --format='value(status.url)')"
SERVER_URL="$(gcloud run services describe pet-adoption-prefect --region="$REGION" --format='value(status.url)')"
BUCKET="gs://$PROJECT_ID-data"
TRAINING_ACCOUNT="pet-adoption-training@$PROJECT_ID.iam.gserviceaccount.com"
WORK_POOL="pet-adoption"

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

# chama a API do MLflow com o usuário e a senha dados e mostra a resposta
mlflow_get() {
    curl --fail --silent --show-error --user "$2" "$MLFLOW_URL/api/$1"
}

# chama a API do MLflow com o usuário e a senha dados, sem mostrar a resposta
mlflow_api() {
    local method="$1" path="$2" credentials="$3" body="${4:-}"
    curl --fail --silent --show-error --output /dev/null --request "$method" \
        --user "$credentials" ${body:+--json "$body"} "$MLFLOW_URL/api/$path"
}

# --- Os tokens do GitHub ------------------------------------------------------

# o treino clona o repositório e abre o pull request dos dados com o dele; o
# monitoramento só clona, com um token só de leitura. O Terraform cria só os
# segredos, vazios, para os tokens não passarem pelo estado: cada valor entra
# aqui, como uma versão do segredo, se ainda não há uma
store_token() {
    local secret="$1" variable="$2"
    if [[ -n "$(gcloud secrets versions list "$secret" --filter=state=enabled --limit=1 --format='value(name)')" ]]; then
        echo "O segredo $secret já tem um token."
    elif [[ -n "${!variable:-}" ]]; then
        printf '%s' "${!variable}" | gcloud secrets versions add "$secret" --data-file=- --format=none
        echo "O token foi gravado no segredo $secret."
    else
        echo "Defina $variable com o token do GitHub: o segredo $secret ainda não tem um." >&2
        exit 1
    fi
}

echo "Conferindo os tokens do GitHub..."
store_token github-token GITHUB_TOKEN
store_token github-read-token GITHUB_READ_TOKEN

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

# --- Os usuários da API, do treino e do monitoramento -------------------------

# cria o usuário, se não existe, ou acerta a senha dele com a do segredo
sync_user() {
    local username="$1" password
    password="$(secret "$2")"
    local user="{\"username\": \"$username\", \"password\": \"$password\"}"
    if curl --fail --silent --output /dev/null --user "$ADMIN" \
        "$MLFLOW_URL/api/2.0/mlflow/users/get?username=$username"; then
        mlflow_api PATCH 2.0/mlflow/users/update-password "$ADMIN" "$user"
        echo "A senha do usuário $username foi acertada com a do segredo."
    else
        mlflow_api POST 2.0/mlflow/users/create "$ADMIN" "$user"
        echo "O usuário $username foi criado."
    fi
}

# a API e o monitoramento, com a permissão padrão, só leem o registro
echo "Conferindo os usuários da API, do treino e do monitoramento no MLflow..."
sync_user pet-adoption-api mlflow-api-password
sync_user pet-adoption-training mlflow-training-password
sync_user pet-adoption-monitoring mlflow-monitoring-password

# o usuário passa a editar um recurso. A API recusa conceder uma permissão que
# já existe: o script confere antes
grant() {
    local username="$1" permission
    permission="$(mlflow_get "3.0/mlflow/users/permissions/get?username=$username&resource_type=$2&resource_id=$3" "$ADMIN" 2>/dev/null |
        python3 -c 'import json, sys; print(json.load(sys.stdin)["permission"])' 2>/dev/null || true)"
    if [[ "$permission" == EDIT || "$permission" == MANAGE ]]; then
        echo "O usuário $username já edita: $2 $3."
    else
        mlflow_api POST 3.0/mlflow/users/permissions/grant "$ADMIN" \
            "{\"username\": \"$username\", \"resource_type\": \"$2\", \"resource_id\": \"$3\", \"permission\": \"EDIT\"}"
        echo "O usuário $username passou a editar: $2 $3."
    fi
}

# o identificador de um experimento, se ele já existe
experiment_id() {
    mlflow_get "2.0/mlflow/experiments/get-by-name?experiment_name=$1" "$ADMIN" 2>/dev/null |
        python3 -c 'import json, sys; print(json.load(sys.stdin)["experiment"]["experiment_id"])' 2>/dev/null
}

# o treino edita o experimento e o modelo do pipeline, e o monitoramento, o
# experimento dele, quando já existem: o primeiro treino e o primeiro
# monitoramento os criam, como donos, e este comando, rodado de novo, confere
if ID="$(experiment_id pet-adoption)"; then
    grant pet-adoption-training experiment "$ID"
fi
if curl --fail --silent --output /dev/null --user "$ADMIN" \
    "$MLFLOW_URL/api/2.0/mlflow/registered-models/get?name=pet-adoption"; then
    grant pet-adoption-training registered_model pet-adoption
fi
if ID="$(experiment_id pet-adoption-monitoring)"; then
    grant pet-adoption-monitoring experiment "$ID"
fi

# --- Os usuários do banco das predições ---------------------------------------

# o banco só tem o endereço privado: o Job da migração, que o Terraform cria
# na rede privada, cria os usuários da gravação e da leitura e acerta as
# senhas com as dos segredos. Pode rodar de novo
echo "Conferindo os usuários do banco das predições..."
gcloud run jobs execute pet-adoption-predictions-migration --region="$REGION" --wait --format=none
echo "Os usuários do banco das predições estão prontos."

# --- O work pool --------------------------------------------------------------

# o work pool diz como cada fluxo roda: um Cloud Run Job com a conta do
# treino, 2 CPUs e 4 GiB, até meia hora, a saída direta para a rede privada,
# onde ficam o banco e o Prometheus, e as variáveis e os segredos do fluxo. A
# imagem dos treinos fica nas implantações dos fluxos, que o workflow Deploy
# aplica a cada versão; a implantação do monitoramento troca a conta, o
# usuário do MLflow e os segredos, e acrescenta as variáveis dela às do work
# pool. O modelo padrão do tipo cloud-run-v2, com os valores do projeto, criado
# ou atualizado a cada execução
echo "Conferindo o work pool do Prefect..."
export PREFECT_API_URL="$SERVER_URL/api"
PREFECT_API_AUTH_STRING="$(secret prefect-auth-string)"
export PREFECT_API_AUTH_STRING
TEMPLATE="$(mktemp)"
uv run prefect work-pool get-default-base-job-template --type cloud-run-v2 --file "$TEMPLATE"
# o receptor das métricas dos fluxos: o Prometheus da VM, pelo endereço interno
# fixo dela, como o da API
OBSERVABILITY="$(gcloud compute addresses describe pet-adoption-observability --region="$REGION" --format='value(address)')"
REGION="$REGION" TRAINING_ACCOUNT="$TRAINING_ACCOUNT" BUCKET="$BUCKET" \
    MLFLOW_URL="$MLFLOW_URL" GITHUB_REPOSITORY="$GITHUB_REPOSITORY" \
    OTLP_ENDPOINT="http://$OBSERVABILITY:9090/api/v1/otlp/v1/metrics" \
    uv run python - "$TEMPLATE" <<'PYTHON'
import json
import os
import sys

path = sys.argv[1]
with open(path) as file:
    template = json.load(file)
bucket = os.environ["BUCKET"]
defaults = {
    "region": os.environ["REGION"],
    "service_account_name": os.environ["TRAINING_ACCOUNT"],
    "cpu": "2000m",
    "memory": "4Gi",
    "timeout": 1800,
    "command": "run-flow",
    "env_from_secrets": {
        "MLFLOW_TRACKING_PASSWORD": {"secret": "mlflow-training-password", "version": "latest"},
        "GH_TOKEN": {"secret": "github-token", "version": "latest"},
    },
    "prefect_api_auth_string_secret": {"secret": "prefect-auth-string", "version": "latest"},
}
for name, value in defaults.items():
    template["variables"]["properties"][name]["default"] = value
configuration = template["job_configuration"]
# as variáveis de todos os fluxos, no lugar do {{ env }} do modelo: o Prefect
# junta a elas as da implantação, em vez de trocar todas
configuration["env"] = {
    "GITHUB_REPOSITORY": os.environ["GITHUB_REPOSITORY"],
    "DVC_REMOTE_URL": f"{bucket}/dvc",
    "PET_ADOPTION_PATHS__INCOMING": f"{bucket}/incoming",
    "PET_ADOPTION_MLFLOW__TRACKING_URI": os.environ["MLFLOW_URL"],
    "MLFLOW_TRACKING_USERNAME": "pet-adoption-training",
    "MLFLOW_DISABLE_TELEMETRY": "true",
    "MLFLOW_CONFIGURE_LOGGING": "false",
    "MLFLOW_HTTP_REQUEST_MAX_RETRIES": "2",
    "MLFLOW_HTTP_REQUEST_TIMEOUT": "60",
    # sem a telemetria do Evidently, como a do MLflow
    "DO_NOT_TRACK": "1",
    # as métricas de cada execução, enviadas no fim, pela rede privada
    "PET_ADOPTION_TELEMETRY__ENDPOINT": os.environ["OTLP_ENDPOINT"],
}
# a saída direta para a rede privada, como a da API, no lugar do conector do
# VPC do modelo; o resto (o Cloud Storage, a internet) segue o caminho de sempre
configuration["job_body"]["template"]["template"]["vpcAccess"] = {
    "networkInterfaces": [{"network": "pet-adoption", "subnetwork": "pet-adoption-run"}],
    "egress": "PRIVATE_RANGES_ONLY",
}
with open(path, "w") as file:
    json.dump(template, file, indent=2)
PYTHON
if uv run prefect work-pool inspect "$WORK_POOL" >/dev/null 2>&1; then
    uv run prefect work-pool update "$WORK_POOL" --base-job-template "$TEMPLATE"
else
    uv run prefect work-pool create "$WORK_POOL" --type cloud-run-v2 --base-job-template "$TEMPLATE"
fi
rm "$TEMPLATE"

# os valores do projeto que a implantação do monitoramento usa (prefect.yaml):
# a conta de serviço dele e a conexão do Cloud SQL, como variáveis do Prefect
uv run prefect variable set monitoring_account \
    "pet-adoption-monitoring@$PROJECT_ID.iam.gserviceaccount.com" --overwrite
uv run prefect variable set sql_connection "$PROJECT_ID:$REGION:pet-adoption" --overwrite

echo
echo "Pronto. O MLflow está em $MLFLOW_URL, e o Prefect, em $SERVER_URL, com o usuário admin e as senhas que estes comandos mostram:"
echo "  gcloud secrets versions access latest --secret=mlflow-admin-password --project=$PROJECT_ID"
echo "  gcloud secrets versions access latest --secret=prefect-auth-string --project=$PROJECT_ID"
