#!/usr/bin/env bash
# Cria, uma vez, o orquestrador do pet-adoption no Google Cloud: o bucket dos
# dados, o banco do Prefect no Cloud SQL do MLflow, os segredos, as contas de
# serviço, o usuário do treino no MLflow, a imagem dos treinos, o servidor do
# Prefect, o work pool e o worker, que cria um Cloud Run Job para cada treino.
#
# Uso, da raiz do repositório, depois do infra/gcloud/bootstrap.sh, com a CLI
# gcloud autenticada na sua conta e o token do GitHub que o fluxo usa para
# abrir os pull requests:
#   PROJECT_ID=<seu-projeto> GITHUB_REPOSITORY=<seu-usuario>/pet-adoption \
#     GITHUB_TOKEN=<o-token> bash infra/prefect/bootstrap.sh
#
# Como o infra/gcloud/bootstrap.sh, o script não é idempotente: rode-o uma vez.
# O Capítulo 5.3 troca os 2 scripts pelo Terraform.

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

# --- As variáveis -------------------------------------------------------------

: "${PROJECT_ID:?Defina PROJECT_ID com o ID do seu projeto do Google Cloud.}"
: "${GITHUB_REPOSITORY:?Defina GITHUB_REPOSITORY como <seu-usuario>/pet-adoption.}"
: "${GITHUB_TOKEN:?Defina GITHUB_TOKEN com o token do GitHub do fluxo.}"
REGION="${REGION:-southamerica-east1}"

# todo comando gcloud usa o projeto e conta na cota dele, sem mudar a CLI
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
export CLOUDSDK_BILLING_QUOTA_PROJECT="$PROJECT_ID"

# os recursos do infra/gcloud/bootstrap.sh que o orquestrador usa
REGISTRY="$REGION-docker.pkg.dev/$PROJECT_ID/pet-adoption"
SQL_INSTANCE="pet-adoption"
SQL_CONNECTION="$PROJECT_ID:$REGION:$SQL_INSTANCE"
MLFLOW_URL="$(gcloud run services describe pet-adoption-mlflow --region="$REGION" --format='value(status.url)')"

# os recursos novos
BUCKET="gs://$PROJECT_ID-data"
SERVER="pet-adoption-prefect"
WORKER="pet-adoption-worker"
WORK_POOL="pet-adoption"
PIPELINE_IMAGE="$REGISTRY/pipeline:1"
# a imagem oficial do Prefect, na versão do uv.lock, fixada pelo digest: o
# servidor e o worker; o Cloud Run a busca direto no Docker Hub
PREFECT_IMAGE="docker.io/prefecthq/prefect:3.8.8-python3.12@sha256:57e02b3f63d663e02b06d4127362ea48d92d4b361fbd96c8ba8f01e5702755f4"
SERVER_ACCOUNT="pet-adoption-prefect@$PROJECT_ID.iam.gserviceaccount.com"
WORKER_ACCOUNT="pet-adoption-worker@$PROJECT_ID.iam.gserviceaccount.com"
TRAINING_ACCOUNT="pet-adoption-training@$PROJECT_ID.iam.gserviceaccount.com"

# --- O bucket dos dados -------------------------------------------------------

# privado, como o dos artefatos: o remoto do DVC, em dvc/, e a zona de chegada
# dos lotes, em incoming/
echo "Criando o bucket dos dados..."
gcloud storage buckets create "$BUCKET" \
    --location="$REGION" \
    --uniform-bucket-level-access \
    --public-access-prevention

# --- O banco do Prefect -------------------------------------------------------

# a mesma instância do MLflow, ligada, com uma base e um usuário próprios; o
# Prefect cria as tabelas e a extensão pg_trgm, que ele pede, ao subir
echo "Criando o banco do Prefect..."
gcloud sql instances patch "$SQL_INSTANCE" --activation-policy=ALWAYS --quiet
gcloud sql databases create prefect --instance="$SQL_INSTANCE"
DB_PASSWORD="$(openssl rand -hex 24)"
gcloud sql users create prefect --instance="$SQL_INSTANCE" --password="$DB_PASSWORD"

# --- Os segredos --------------------------------------------------------------

create_secret() {
    gcloud secrets create "$1" \
        --replication-policy=user-managed \
        --locations="$REGION" \
        --data-file=-
}

# o endereço do banco, com a senha, pelo socket do Cloud SQL
printf '%s' "postgresql+asyncpg://prefect:$DB_PASSWORD@/prefect?host=/cloudsql/$SQL_CONNECTION" |
    create_secret prefect-database-url
# o usuário e a senha do servidor do Prefect, no formato usuário:senha
printf '%s' "admin:$(openssl rand -hex 16)" | create_secret prefect-auth-string
# a senha do usuário do treino no MLflow, que registra e promove os modelos
TRAINING_PASSWORD="$(openssl rand -hex 16)"
printf '%s' "$TRAINING_PASSWORD" | create_secret mlflow-training-password
# o token do GitHub, que o fluxo usa para clonar o repositório e abrir o pull
# request dos dados
printf '%s' "$GITHUB_TOKEN" | create_secret github-token

# --- As contas de serviço -----------------------------------------------------

echo "Criando as contas de serviço..."
gcloud iam service-accounts create pet-adoption-prefect --display-name="Servidor do Prefect"
gcloud iam service-accounts create pet-adoption-worker --display-name="Worker do Prefect"
gcloud iam service-accounts create pet-adoption-training --display-name="Treino do pet-adoption"

# o servidor: conectar-se ao Cloud SQL e ler os 2 segredos dele
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:$SERVER_ACCOUNT" --role=roles/cloudsql.client --condition=None --format=none
for secret in prefect-database-url prefect-auth-string; do
    gcloud secrets add-iam-policy-binding "$secret" \
        --member="serviceAccount:$SERVER_ACCOUNT" --role=roles/secretmanager.secretAccessor --format=none
done
# o worker: ler a senha do servidor, criar e acompanhar os Jobs do Cloud Run,
# com a imagem dos treinos, e rodá-los com a conta do treino
gcloud secrets add-iam-policy-binding prefect-auth-string \
    --member="serviceAccount:$WORKER_ACCOUNT" --role=roles/secretmanager.secretAccessor --format=none
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:$WORKER_ACCOUNT" --role=roles/run.developer --condition=None --format=none
gcloud iam service-accounts add-iam-policy-binding "$TRAINING_ACCOUNT" \
    --member="serviceAccount:$WORKER_ACCOUNT" --role=roles/iam.serviceAccountUser --format=none
gcloud artifacts repositories add-iam-policy-binding pet-adoption --location="$REGION" \
    --member="serviceAccount:$WORKER_ACCOUNT" --role=roles/artifactregistry.reader --format=none
# o treino: ler e gravar os dados no bucket e ler os segredos que o Job recebe
gcloud storage buckets add-iam-policy-binding "$BUCKET" \
    --member="serviceAccount:$TRAINING_ACCOUNT" --role=roles/storage.objectUser --format=none
for secret in prefect-auth-string mlflow-training-password github-token; do
    gcloud secrets add-iam-policy-binding "$secret" \
        --member="serviceAccount:$TRAINING_ACCOUNT" --role=roles/secretmanager.secretAccessor --format=none
done

# --- O usuário do treino no MLflow --------------------------------------------

# criado pelo administrador, com a permissão de editar o experimento e o
# modelo do pipeline: registra as avaliações e promove as versões
echo "Criando o usuário do treino no MLflow..."
ADMIN="admin:$(gcloud secrets versions access latest --secret=mlflow-admin-password)"
mlflow_api() {
    curl --fail --silent --show-error --user "$ADMIN" --json "$2" "$MLFLOW_URL/api/$1"
    echo
}
mlflow_api 2.0/mlflow/users/create \
    "{\"username\": \"pet-adoption-training\", \"password\": \"$TRAINING_PASSWORD\"}"
EXPERIMENT_ID="$(curl --fail --silent --show-error --user "$ADMIN" \
    "$MLFLOW_URL/api/2.0/mlflow/experiments/get-by-name?experiment_name=pet-adoption" |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["experiment"]["experiment_id"])')"
grant() {
    mlflow_api 3.0/mlflow/users/permissions/grant \
        "{\"username\": \"pet-adoption-training\", \"resource_type\": \"$1\", \"resource_id\": \"$2\", \"permission\": \"EDIT\"}"
}
grant experiment "$EXPERIMENT_ID"
grant registered_model pet-adoption

# --- A imagem dos treinos -----------------------------------------------------

echo "Construindo a imagem dos treinos..."
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker build --platform linux/amd64 -f infra/prefect/pipeline.Dockerfile -t "$PIPELINE_IMAGE" infra/prefect
docker push "$PIPELINE_IMAGE"

# --- O servidor do Prefect ----------------------------------------------------

# aberto na internet, com usuário e senha (a autenticação básica do Prefect) e
# a proteção contra CSRF; sempre com a CPU e 1 instância enquanto ligado,
# porque o agendador e os gatilhos rodam nele, e não a cada requisição; o banco
# pelo socket do Cloud SQL
echo "Implantando o servidor do Prefect..."
gcloud run deploy "$SERVER" \
    --image="$PREFECT_IMAGE" \
    --region="$REGION" \
    --service-account="$SERVER_ACCOUNT" \
    --no-invoker-iam-check \
    --args=prefect,server,start,--host,0.0.0.0,--port,4200 \
    --port=4200 \
    --memory=1Gi \
    --no-cpu-throttling \
    --min-instances=1 \
    --max-instances=1 \
    --add-cloudsql-instances="$SQL_CONNECTION" \
    --set-secrets="PREFECT_SERVER_DATABASE_CONNECTION_URL=prefect-database-url:latest,PREFECT_SERVER_API_AUTH_STRING=prefect-auth-string:latest" \
    --set-env-vars="PREFECT_SERVER_API_CSRF_PROTECTION_ENABLED=true,PREFECT_SERVER_ANALYTICS_ENABLED=false,PREFECT_UI_API_URL=/api"
SERVER_URL="$(gcloud run services describe "$SERVER" --region="$REGION" --format='value(status.url)')"

# --- O work pool --------------------------------------------------------------

# o work pool diz como cada treino roda: um Cloud Run Job com a imagem dos
# treinos, a conta do treino, 2 CPUs e 4 GiB, até meia hora, e as variáveis e
# os segredos do fluxo. O modelo padrão do tipo cloud-run-v2 recebe os valores
echo "Criando o work pool..."
export PREFECT_API_URL="$SERVER_URL/api"
PREFECT_API_AUTH_STRING="$(gcloud secrets versions access latest --secret=prefect-auth-string)"
export PREFECT_API_AUTH_STRING
TEMPLATE="$(mktemp)"
uv run prefect work-pool get-default-base-job-template --type cloud-run-v2 --file "$TEMPLATE"
uv run python - "$TEMPLATE" <<EOF
import json, sys

path = sys.argv[1]
template = json.load(open(path))
defaults = {
    "image": "$PIPELINE_IMAGE",
    "region": "$REGION",
    "service_account_name": "$TRAINING_ACCOUNT",
    "cpu": "2000m",
    "memory": "4Gi",
    "timeout": 1800,
    "command": "run-flow",
    "env": {
        "GITHUB_REPOSITORY": "$GITHUB_REPOSITORY",
        "DVC_REMOTE_URL": "$BUCKET/dvc",
        "PET_ADOPTION_PATHS__INCOMING": "$BUCKET/incoming",
        "PET_ADOPTION_MLFLOW__TRACKING_URI": "$MLFLOW_URL",
        "MLFLOW_TRACKING_USERNAME": "pet-adoption-training",
        "MLFLOW_DISABLE_TELEMETRY": "true",
        "MLFLOW_CONFIGURE_LOGGING": "false",
        "MLFLOW_HTTP_REQUEST_MAX_RETRIES": "2",
        "MLFLOW_HTTP_REQUEST_TIMEOUT": "60",
    },
    "env_from_secrets": {
        "MLFLOW_TRACKING_PASSWORD": {"secret": "mlflow-training-password", "version": "latest"},
        "GH_TOKEN": {"secret": "github-token", "version": "latest"},
    },
    "prefect_api_auth_string_secret": {"secret": "prefect-auth-string", "version": "latest"},
}
for name, value in defaults.items():
    template["variables"]["properties"][name]["default"] = value
json.dump(template, open(path, "w"), indent=2)
EOF
uv run prefect work-pool create "$WORK_POOL" --type cloud-run-v2 --base-job-template "$TEMPLATE"
rm "$TEMPLATE"

# --- O worker -----------------------------------------------------------------

# consulta o work pool e cria um Job para cada execução; não recebe
# requisições (a verificação do invocador continua ligada), só responde à
# sonda de saúde do Cloud Run, na porta 8080; o pacote do Google Cloud do
# Prefect, que só o worker usa, é instalado ao subir, pelo começo da imagem
# oficial (por isso, os argumentos começam com o comando prefect, em vez de
# trocar o comando da imagem), com o Prefect fixado na versão do uv.lock
echo "Implantando o worker..."
gcloud run deploy "$WORKER" \
    --image="$PREFECT_IMAGE" \
    --region="$REGION" \
    --service-account="$WORKER_ACCOUNT" \
    --no-allow-unauthenticated \
    --args=prefect,worker,start,--pool,"$WORK_POOL",--type,cloud-run-v2,--with-healthcheck,--install-policy,never \
    --port=8080 \
    --memory=1Gi \
    --no-cpu-throttling \
    --min-instances=1 \
    --max-instances=1 \
    --set-secrets="PREFECT_API_AUTH_STRING=prefect-auth-string:latest" \
    --set-env-vars="PREFECT_API_URL=$SERVER_URL/api,EXTRA_PIP_PACKAGES=prefect-gcp==0.6.22 prefect==3.8.8"

echo
echo "Pronto. O Prefect está em $SERVER_URL, com o usuário admin e a senha que este comando mostra:"
echo "  gcloud secrets versions access latest --secret=prefect-auth-string --project=$PROJECT_ID"
echo "O remoto do DVC é $BUCKET/dvc, e a zona de chegada dos lotes, $BUCKET/incoming."
